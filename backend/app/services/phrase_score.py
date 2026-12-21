"""Write a 30 s instrumental topline from the first chorus, in concert pitch.

A phrase is a whole lyric line. The supplied humming is a sequence of note
onsets in beats, not the original microphone track. Repeated lines share one
score, including their rhythm. Harmony is selected after the melody is fixed.
"""
from collections import Counter
from dataclasses import dataclass
from math import ceil, floor, isfinite
from statistics import median

from app.schemas.blueprint import PersonaBlueprint
from .band import key_root
from .lyric_editor import PUNCTUATION, tone_profile
from .music_direction import MAJOR, MINOR


@dataclass(frozen=True)
class Note:
    midi: int
    start_sec: float
    end_sec: float
    velocity: float
    line_id: str


@dataclass(frozen=True)
class HookScore:
    notes: list[Note]
    cues: list[dict]
    chords: list[int]
    bpm: float

    def chord_names(self, key: str) -> list[str]:
        """One chord symbol per 4/4 bar, in concert pitch."""
        name, mode = key.split()
        root = key_root(name)
        minor = mode.lower() == "minor"
        scale = MINOR if minor else MAJOR
        names = ("C Db D Eb E F Gb G Ab A Bb B" if "b" in name or name == "F"
                 else "C C# D D# E F F# G G# A A# B").split()
        quality = ("m", "dim", "", "m", "m", "", "") if minor else ("", "m", "m", "", "", "m", "dim")
        return [names[(root + scale[i]) % 12] + quality[i] for i in self.chords]

    def lyric_cues(self) -> list[dict]:
        """Instrument attacks in lyric order. The microphone never supplies words."""
        starts = {cue["line_id"]: [] for cue in self.cues}
        for event in self.notes:
            starts[event.line_id].append(event.start_sec)
        return [{**cue, "onsets_sec": starts[cue["line_id"]]} for cue in self.cues]


def _humming(direction):
    """Reject an isolated short octave flip, but keep sustained register changes."""
    if not direction or not direction.from_humming:
        return []
    pitches, beats = list(direction.motif), direction.beats
    if len(pitches) < 3 or len(pitches) != len(beats) or any(
            not 24 <= p <= 96 or not isfinite(b) or not 0 < b <= 16
            for p, b in zip(pitches, beats)):
        return []
    for i in range(1, len(pitches)-1):
        a, x, b = pitches[i-1:i+2]
        if beats[i] <= .5 and abs(a-b) <= 3:
            jump = x - (a+b)/2
            if abs(jump) >= 10:
                pitches[i] -= 12*round(jump/12)
            elif beats[i] <= .25 and abs(jump) >= 7:
                pitches[i] = a
    return list(zip(pitches, beats))


def _weights(text, tones, index, lift):
    """Relative syllable lengths. A falling cadence gets room to resonate."""
    n = len(text)
    break_at = n//2
    if n in (5, 7, 9):
        break_at = n-3
    weights = []
    for i, (char, tone) in enumerate(zip(text, tones)):
        value = 1.
        if i == 0:
            value = .84 if lift else 1.4
        if i == break_at-1 and n >= 5:
            value = 1.7 if index % 2 == 0 else 1.35
        if i == break_at and lift:
            value = 1.45
        if tone == 5 or char in "了的着过和也就把在那":
            value *= .68
        if i == n-2:
            value *= .88
        if i == n-1:
            value = 2.8 if index % 2 else 2.35
        weights.append(value)
    return weights


def _rhythm(keys, tones, guide, beat, lift, swung):
    """Reserve the measured pickup first, then distribute the remaining bar space.

    Keep one onset per syllable. Only squeeze measured onsets if the lyric
    would otherwise leave too little time to pronounce the rest of the line.
    """
    counts = Counter(keys)
    pickup = .5 if lift and not guide else 0.
    budget = floor(29.22/beat*2)/2 - pickup
    grid = .25 if beat >= .78 else .5 if beat >= .39 else 1.
    prefix, weights = {}, {}
    offset = 0
    for i, text in enumerate(keys):
        if text not in prefix:
            prefix[text] = guide[offset:offset+len(text)]
            weights[text] = _weights(text, tones[text], i, lift)[len(prefix[text]):]
        offset += len(text)
    measured = sum(counts[k]*sum(b for _, b in prefix[k]) for k in counts)
    free = sum(counts[k]*len(weights[k]) for k in counts)
    minimum = min(.32/beat, .78*budget/sum(map(len, keys)))
    # On very short repeated lyrics, every syllable may already be in the
    # recording. Augment the rhythm as a whole rather than leaving half of
    # the preview empty, or stretching the last syllable for ten seconds.
    stretch = 1.
    if measured:
        stretch = min((budget-free*minimum)/measured,
                      max(1., (budget-free*1.25/beat)/measured))
    remaining = budget - measured*stretch
    mass = sum(counts[k]*sum(weights[k]) for k in counts)
    rhythm = {}
    # Rounding cumulative onsets (rather than durations) prevents drift.
    for text in counts:
        times = [b*stretch for _, b in prefix[text]]
        if lift:
            for i in range(1, len(times), 4):
                move = min(.25, .22*times[i-1])
                times[i-1] -= move
                times[i] += move
        unit = remaining/mass if mass else 0.
        local = grid
        while local > .68*unit and local > .0625:
            local /= 2
        pos = exact = sum(times)
        for w in weights[text]:
            exact += unit*w
            target = round(exact/local)*local
            if swung and abs(target % 1 - .5) < .001:
                target += min(local*.24, .13)
            end = max(pos+local, target)
            times.append(end-pos)
            pos = end
        rhythm[text] = times
        remaining -= counts[text]*(sum(times)-sum(b*stretch for _, b in prefix[text]))
        mass -= counts[text]*sum(weights[text])
    # Very high requested BPM can turn a measured eighth into an inaudible
    # grace note. Constrain the rare outliers, keeping duplicate phrases equal.
    avg = budget / sum(map(len, keys))
    short = min(.18/beat, .65*avg)
    long = max(3.35/beat, avg*1.65)
    if any(not short <= value <= long for k in counts for value in rhythm[k]):
        lo, hi = 0., max(long/min(rhythm[k]) for k in counts)
        for _ in range(32):
            factor = (lo+hi)/2
            total = sum(counts[k]*min(long, max(short, value*factor))
                        for k in counts for value in rhythm[k])
            if total < budget:
                lo = factor
            else:
                hi = factor
        rhythm = {k: [min(long, max(short, v*hi)) for v in row] for k,row in rhythm.items()}
    return pickup, prefix, rhythm


# Relative scale degrees at phrase landmarks, not a loop of individual notes.
# The answer recalls the opening and resolves below it. The bridge reaches
# the high point, then the last line approaches the tonic by step.
_ARCS = (
    (2, 2, 4, 5, 4, 2, 1, 2),
    (2, 2, 4, 5, 3, 2, 1, 0),
    (3, 4, 5, 7, 6, 5, 3, 2),
    (5, 4, 3, 2, 4, 5, 6, 4),
    (2, 2, 4, 5, 5, 7, 6, 5),
    (4, 5, 4, 2, 3, 2, 1, 0),
)


def _melody(tones, head, given, role, ending, lift, energy, center, previous):
    """Choose a smooth path through syllable targets; hummed pitches are anchors."""
    n = len(tones)
    arc = _ARCS[role]
    width = .67 + .5*energy + .18*lift
    targets = []
    for i in range(n):
        point = arc[round(7*i/max(1, n-1))]
        target = round(center + (point-2)*width)
        if role in (0, 1, -1) and i < min(len(head), max(1, n//2)):
            target = head[i]
        if i < len(given):
            target = given[i]
        targets.append(target)

    if ending:
        approach = targets[-2] if n > 1 else previous
        targets[-1] = 7*round((.64*approach + .36*center)/7)
        # Let a rising final arrive from below, a falling one from above.
        # An explicitly hummed penultimate pitch still takes precedence.
        if n-2 >= len(given) and tones[-1] in (2, 3, 4):
            targets[-2] = targets[-1] + (-1 if tones[-1] == 2 else 1)
    lo, hi = center-4, center+5+int(lift)
    pitch_level = {1: .38, 2: .18, 3: -.5, 4: -.1, 5: 0}
    states = {previous: (0., [])}
    for i, tone in enumerate(tones):
        fixed = i < len(given) or (ending and i == n-1)
        target = targets[i]
        candidates = (target,) if fixed else range(lo, hi+1)
        desired = target + pitch_level[tone]
        if i == n-1 and not fixed and role in (0, 1):
            desired = 2 if role == 0 else 0
        new = {}
        for p in candidates:
            def cost(prev):
                total, history = states[prev]
                gap = abs(p-prev)
                total += .85*(desired-p)**2 + .13*gap + .46*max(0, gap-2)**2
                if gap > 4:
                    total += 3*(gap-4)**2
                if i and p == prev:
                    total += .3 + (1.85 if i > 1 and history[-2] == p else 0)
                if i and ((tone == 2 and p < prev) or (tone in (3, 4) and p > prev)):
                    total += .48
                if i+2 == n and ending and tones[-1] in (2, 3, 4):
                    total += 1.1*abs(p-target)
                return total
            best = min(states, key=cost)
            new[p] = (cost(best), states[best][1]+[p])
        states = new
    return min(states.values())[1]


def _harmony(notes, bpm, degree, minor, progression):
    """Find a chord path. Sustain across a barline counts in both bars."""
    bars = ceil(bpm/8)
    weights = [[0.]*7 for _ in range(bars)]
    for note in notes:
        begin, end = note.start_sec*bpm/60, note.end_sec*bpm/60
        for bar in range(int(begin//4), min(bars, ceil(end/4))):
            length = min(end, 4*bar+4) - max(begin, 4*bar)
            accent = .34 if abs(begin-4*bar) < .14 else 0.
            weights[bar][degree(note.midi)%7] += length+accent
    cadence = int(notes[-1].start_sec*bpm/240)
    states = {None: (0., [])}
    for bar, energy in enumerate(weights):
        new = {}
        for root in range(7):
            if root == (1 if minor else 6) or (bar >= cadence and root != 0):
                continue
            chord = {root, (root+2)%7, (root+4)%7}
            fit = sum(energy[p] for p in chord) + .18*energy[root]
            if root == progression[bar%len(progression)]:
                fit += .95
            if bar+1 == cadence and root in (3,4):
                fit += .72
            def merit(prev):
                total = states[prev][0] + fit
                if prev is None:
                    return total + .35*(root == 0)
                if root == prev:
                    return total - .88
                history = states[prev][1]
                if len(history) >= 3 and history[-2] == root and history[-3] == prev:
                    total -= 1.18
                return total + (.37 if (root-prev)%7 in (3,5) else .18 if (root-prev)%7 == 1 else 0.)
            best = max(states, key=merit)
            new[root] = (merit(best), states[best][1]+[root])
        states = new
    return max(states.values())[1]


def compose_hook(bp: PersonaBlueprint, variant: str) -> HookScore:
    """Score the first chorus only. No synthesis, microphone or network access."""
    if variant.lower() not in ("ver_a", "ver_b", "a", "b"):
        raise ValueError("试听版本须为 A 或 B")
    lift = variant.lower().endswith("b")
    lines = next(([line for line in section.lines if PUNCTUATION.sub("", line.text)]
                  for section in bp.lyrics_structured if section.section_type == "Chorus"
                  and any(PUNCTUATION.sub("", line.text) for line in section.lines)), [])
    if not lines:
        raise ValueError("副歌缺少可用的歌词")
    keys = [PUNCTUATION.sub("", line.text) for line in lines]
    tones = {k: tone_profile(k).tones or [5]*len(k) for k in set(keys)}
    plan = bp.direction
    bpm = float(bp.persona_diagnosis.recommended_bpm)
    beat = 60/bpm
    key, mode = bp.persona_diagnosis.recommended_key.split()
    minor = mode.lower() == 'minor'
    scale = MINOR if minor else MAJOR
    guide = _humming(plan)
    seed = [n for n,_ in guide] or (plan and plan.motif) or [55,57,60,62,60]
    register = min(68, max(49, median(seed)))
    root = key_root(key.capitalize())
    tonic = root + 12*round((register-3-root)/12)

    def midi(i):
        return tonic + scale[i%7] + 12*(i//7)

    def degree(pitch):
        near = round((pitch-tonic)*7/12)
        return min(range(near-1, near+2), key=lambda i: abs(midi(i)-pitch))

    center = degree(register)
    head = [degree(i) for i in seed[:4]]
    pickup, prefix, rhythm = _rhythm(keys, tones, guide, beat, lift, plan and plan.swung)
    energy = plan.intensity if plan else .4
    gate = min(.96, .73+.19*(plan.legato if plan else .96))
    scored, notes, cues = {}, [], []
    pos = pickup
    previous = center
    for i, (line, text) in enumerate(zip(lines, keys)):
        if text not in scored:
            given = [degree(n) for n, _ in prefix[text]]
            if lift:
                given = [p+int(p >= center) for p in given]
            ending = text == keys[-1]
            role = -1 if ending else min(i, len(_ARCS)-2)
            scored[text] = _melody(tones[text], head, given, role, ending, lift, energy, center, previous)
        pitches = scored[text]
        start = round(pos*beat, 5)
        for j, (p, length) in enumerate(zip(pitches, rhythm[text], strict=True)):
            last = j == len(pitches)-1
            onset = pos*beat
            held = length*beat
            if last:
                held -= min(.42*held, .20+.12*beat)
            else:
                held *= gate
            level = .56 + .14*energy + .08*lift + .025*(p-center)
            level += .065*(j == 0) + .035*(length >= 1) - .07*last
            notes.append(Note(midi(p), round(onset, 5), round(onset+held, 5),
                              round(max(.32, min(.96, level)), 3), line.line_id))
            pos += length
        previous = pitches[-1]
        cues.append(dict(line_id=line.line_id, start_sec=start, end_sec=notes[-1].end_sec))
    progression = (plan and plan.progression) or [0,4,5,3]
    chords = _harmony(notes, bpm, degree, minor, progression)
    return HookScore(notes, cues, chords, bpm)
