"""Write a local, singable verse and refrain from measured pitches and attacks."""

from statistics import median
from typing import Literal

from pydantic import Field

from app.schemas.blueprint import MelodyReading, Model, PerformedNote
from app.schemas.requests import MelodyPlayback
from .melody_playback import melody_wav
from .music_direction import MAJOR, MINOR, STYLES


class ScoreNote(PerformedNote):
    """Only composed notes can live beyond the 15-second microphone clock."""

    midi: int = Field(ge=42, le=78)
    start_sec: float = Field(ge=0, lt=50)
    end_sec: float = Field(gt=0, le=50)


class SongLine(Model):
    section: Literal["verse", "chorus"]
    chord: str
    start_sec: float = Field(ge=0, lt=50)
    end_sec: float = Field(gt=0, le=50)
    notes: list[ScoreNote] = Field(min_length=5, max_length=10)
    slots: list[float] = Field(min_length=5, max_length=9)
    pitches: list[int] = Field(min_length=5, max_length=9)


class SongPlan(Model):
    key: str
    bpm: int = Field(ge=60, le=124)
    meter: str
    groove: str
    progression: list[str] = Field(min_length=8, max_length=8)
    lines: list[SongLine] = Field(min_length=8, max_length=8)
    duration_sec: float = Field(ge=20, le=50)


class _ScorePlayback(MelodyPlayback):
    # Inherit the sampler's overlap, duration and pitch checks without changing
    # the public request type. Eight lines can have at most one ornament each.
    duration_sec: float = Field(ge=20, le=50)
    notes: list[ScoreNote] = Field(min_length=40, max_length=80)


def render_plan(plan: SongPlan, instrument: Literal["acoustic", "electric", "piano"]) -> bytes:
    score = _ScorePlayback(instrument=instrument, duration_sec=plan.duration_sec,
                           notes=[note for line in plan.lines for note in line.notes])
    return melody_wav(score)


_GROOVES = {
    "流行抒情": "连着唱，句尾拖长",
    "城市民谣": "顺着正拍，隔句弱起",
    "原声吉他": "长短交替，句尾留半拍",
    "独立流行": "短句切分，重音提前半拍",
    "复古港风": "弱拍起句，尾音舒展",
    "微醺爵士": "摇摆八分音符，后半拍稍晚",
    "温柔摇滚": "正拍起句，后半句推进",
}


def _tempo(reading, genre, moods, color):
    if reading.bpm and 40 <= reading.bpm <= 240:
        pulse = reading.bpm
        if pulse < 60:
            pulse *= 2
        elif pulse > 124:
            pulse /= 2
        return round(pulse)
    pulse = STYLES[genre].bpm
    pulse += sum({"深夜": -4, "雨天": -3, "释怀": 5, "漂泊": 3, "旧时光": -2}.get(m, 0) for m in moods)
    if "上行" in color or "明亮" in color or color in ("rise", "drama"):
        pulse += 4
    elif "轻声" in color or "温暖" in color or color == "quiet":
        pulse -= 3
    # Unknown pulse: the median sung syllable can be an eighth, quarter or
    # dotted quarter. Treat the genre tempo as a prior, excluding breaths.
    steps = [b.start_sec - a.start_sec for a, b in zip(reading.notes, reading.notes[1:])
             if b.start_sec > a.start_sec and b.start_sec - a.end_sec < .35]
    if steps:
        period = median(steps)
        measured = min((s / period for s in (15, 30, 60, 90, 120)), key=lambda x: abs(x - pulse))
        pulse += .32 * max(-20, min(20, measured - pulse))
    return max(60, min(124, round(pulse)))


def _key(notes, moods):
    """Rank all major/minor pairs by held tones, tonic endpoints and mood."""
    minor = "雨天" in moods or "深夜" in moods and "释怀" not in moods
    weight = [max(.15, min(1.5, n.end_sec - n.start_sec)) for n in notes]

    def score(pair):
        root, scale = pair
        profile = dict(zip(scale, (1., .27, .61, .36, .77, .32, .20)))
        fit = sum(w * profile.get((n.midi - root) % 12, -1.4) for w, n in zip(weight, notes))
        return (fit / sum(weight) + .20 * (notes[-1].midi % 12 == root)
                + .10 * (notes[0].midi % 12 == root) + .09 * (minor == (scale == MINOR)))

    return max(((i, scale) for i in range(12) for scale in (MAJOR, MINOR)), key=score)


def _register(notes):
    # Move the entire motif in octaves where possible. Keep any octave
    # outliers inside the same vocal range as the newly written material.
    center = median(n.midi for n in notes)
    shift = 12 * round((60 - center) / 12) if not 50 <= center <= 70 else 0
    center = min(69, round(center + shift))
    low, high = center - 8, center + 9
    pitches = []
    for note in notes:
        p = note.midi + shift
        previous = pitches[-1] if pitches else center
        if not low <= p <= high or abs(p - previous) > 9:
            p = min(range(low + (p - low) % 12, high + 1, 12), key=lambda x: abs(x - previous))
        pitches.append(p)
    return pitches, center


def _rhythm(row, count, head, beats, genre):
    """Two bars per line. Quantize cumulative attacks, reserving a held ending."""
    upbeat = row % 2 == 1 and row != 7 and genre != "温柔摇滚"
    pickup = .5 if upbeat else 0.
    end = beats - (2.5 if row == 7 else 2 if row % 2 else 1.5)
    if genre in ("独立流行", "复古港风"):
        weights = [1.5, 1, .5, .5, 1.5, 1, .5, 1]
    elif genre == "温柔摇滚":
        weights = [1, 1, 1, 1, .5, .5, .5, .5]
    else:
        weights = ([.5, 1, 1.5, .5, 1, .5, 1, 1] if upbeat else
                   [1, .5, .5, 1, 1.5, .5, 1, 1])
    weights = weights[:count - 1]
    intervals = [b.start_sec - a.start_sec for a, b in zip(head, head[1:])]
    if intervals and row in (0, 2, 4, 6):
        unit = max(.01, median(intervals))
        size = len(intervals) if row >= 4 else min(2, len(intervals))
        weights[:size] = [max(.5, min(2., t / unit)) for t in intervals[:size]]
    total = sum(weights)
    positions = [pickup]
    elapsed = 0.
    grid = 4 if row in (4, 6) and genre != "微醺爵士" else 2
    for i, weight in enumerate(weights, 1):
        elapsed += weight
        target = pickup + round(grid * (end - pickup) * elapsed / total) / grid
        latest = end - .5 * (len(weights) - i)
        positions.append(min(latest, max(positions[-1] + .5, target)))
    if genre == "微醺爵士":
        positions = [t + .13 if t % 1 else t for t in positions]
    return positions


def _perform(pitches, slots, end, scale):
    """One attack per syllable, including unisons. Add at most one light approach."""
    notes = []
    ornament = False
    for i, (pitch, start) in enumerate(zip(pitches, slots)):
        stop = slots[i + 1] if i + 1 < len(slots) else end
        touch = "attack" if i == 0 else "repeat" if pitch == pitches[i - 1] else "legato"
        note = ScoreNote(midi=pitch, start_sec=start, end_sec=stop, articulation=touch)
        notes.append(note)
        if ornament or i + 1 == len(slots) or stop - start < .55:
            continue
        target = pitches[i + 1]
        if 3 <= abs(pitch - target) <= 5:
            between = [p for p in scale if 1 <= abs(p - target) <= 2 and 1 <= abs(p - pitch) <= 3]
            if between:
                note.end_sec = round(stop - min(.21, .27 * (stop - start)), 4)
                notes.append(ScoreNote(midi=between[0], start_sec=note.end_sec, end_sec=stop,
                                       articulation="passing"))
                ornament = True
    return notes


def _chords(root, scale, head, genre, development):
    """Pick diatonic triads (sevenths for swing), fitting the refrain twice."""
    minor = scale == MINOR
    jazz = genre == "微醺爵士"
    if jazz:
        verse = [3, 6, 2, 5] if minor else [1, 4, 2, 5]
    elif genre in ("温柔摇滚", "独立流行"):
        verse = [5, 6, 0, 4] if minor else [5, 3, 0, 4]
    else:
        verse = [0, 6, 5, 4] if minor else [0, 4, 5, 3]
    response = {"echo": 5, "lift": 3, "answer": 6 if minor else 4}[development]
    tones = [{(root + scale[(i + j) % 7]) % 12 for j in range(0, 7 if jazz else 5, 2)}
             for i in range(7)]
    viable = [i for i in range(7) if i != (1 if minor else 6)]

    def fit(degree):
        return (sum(n.midi % 12 in tones[degree] for n in head)
                + (head[0].midi % 12 in tones[degree]) + (head[-1].midi % 12 in tones[degree]))

    first = max(viable, key=lambda i: fit(i) + .8 * (i == 0) - .5 * (i == response))
    repeat = max(viable, key=lambda i: fit(i) + .7 * (i == 4) - 2 * (i == first) - (i == response))
    degrees = [*verse, first, response, repeat, 0]
    flat = root in ((0, 2, 3, 5, 7, 10) if minor else (1, 3, 5, 8, 10))
    names = ("C Db D Eb E F Gb G Ab A Bb B" if flat else "C C# D D# E F F# G G# A A# B").split()
    quality = ("m", "dim", "", "m", "m", "", "") if minor else ("", "m", "m", "", "", "m", "dim")
    if jazz:
        quality = ("m7", "m7b5", "maj7", "m7", "m7", "maj7", "7") if minor else (
            "maj7", "m7", "m7", "maj7", "7", "m7", "m7b5")
    key = names[root] + (" 小调" if minor else " 大调")
    symbols = [names[(root + scale[i]) % 12] + quality[i] for i in degrees]
    return key, symbols, [tones[i] for i in degrees]


# Contour targets in semitones around the singer's register. Each row is
# sampled at the actual lyric positions, then inflected by the sung intervals.
_ARCS = (
    (-3, -3, -1, 0, -2, -3, -1),
    (-2, 0, 1, -1, -2, -4, -3),
    (-3, -1, 0, 2, 1, 0, 2),
    (0, 1, 3, 2, 1, -1, 0),
    (0, 1, 3, 4, 3, 2, 1),
    (2, 3, 5, 3, 1, 0, 2),
    (0, 1, 3, 4, 3, 2, 1),
    (3, 2, 1, 0, -2, -1, -3),
)


def _melody(row, count, seed, head_size, center, scale, root, chord, development, previous):
    hook = row in (4, 6)
    source = seed[:head_size] if row % 2 == 0 or len(seed) == head_size else seed[head_size:]
    arc = _ARCS[row]
    if row == 5:
        if development == "lift":
            arc = (2, 4, 6, 8, 7, 5, 4)
        elif development == "answer":
            arc = (4, 2, 0, -1, -3, -2, -4)
    prefix = seed[:head_size] if hook else []
    # Minimize motion over a whole line. A greedy choice on the high point
    # can leave an octave leap back to the next occurrence of the hook.
    states = {prefix[-1] if prefix else previous: (0., prefix)}
    mid = median(source)
    for i in range(len(prefix), count):
        contour = source[i % len(source)] - mid
        target = center + arc[round(i * 6 / (count - 1))] + .58 * contour
        if development == "lift" and row in (2, 3):
            target += 2 * i / (count - 1)
        elif development == "answer" and row in (1, 3, 5):
            target -= contour
        last = i == count - 1
        choices = scale
        if row == 7 and last:
            choices = [p for p in scale if p % 12 == root]
        elif i == 0 or last:
            choices = [p for p in scale if p % 12 in chord]

        next_states = {}
        for pitch in choices:
            cost = abs(pitch - target)
            if last and row in (3, 5):
                cost += 3 * max(0, abs(pitch - seed[0]) - 6) ** 2
            paths = []
            for prev, (total, path) in states.items():
                jump = abs(pitch - prev)
                motion = 1.2 * max(0, jump - (4 if i else 6)) ** 2
                motion += .55 * (jump == 0) + 2 * (path[-2:] == [pitch, pitch])
                if row == 7 and last and jump not in (1, 2):
                    motion += 7
                paths.append((total + cost + motion, path + [pitch]))
            next_states[pitch] = min(paths)
        states = next_states
    return min(states.values())[1]


def plan_score(reading: MelodyReading, genre: str, moods: list[str], *, color: str = "",
               development: Literal["echo", "lift", "answer"] = "echo") -> SongPlan:
    """Keep the first sung gesture intact at both appearances of the refrain."""
    if not reading.notes:
        raise ValueError("还没有听清旋律，请连着哼几声再试。")
    genre = genre if genre in STYLES else "城市民谣"
    bpm = _tempo(reading, genre, moods, color)
    # Sixteen bars. Slow ballads use two groups of three quarter notes per line.
    beats = 6 if bpm < 78 else 8
    beat = 60 / bpm
    head = []
    for note in reading.notes[:7]:
        if len(head) >= 3 and note.start_sec - head[-1].end_sec >= .35:
            break
        head.append(note)
    seed, center = _register(reading.notes)
    root, mode = _key(reading.notes, moods)
    scale = [p for p in range(center - 8, center + 10) if (p - root) % 12 in mode]
    key, progression, chords = _chords(root, mode, head, genre, development)
    hook_size = max(6, len(head) + 1)
    counts = (6, 7, 6, 5, hook_size, 7, hook_size, 6)
    lines = []
    for row, count in enumerate(counts):
        offsets = _rhythm(row, count, head, beats, genre)
        slots = [round((row * beats + t) * beat, 4) for t in offsets]
        end = round(((row + 1) * beats - .5) * beat, 4)
        previous = lines[-1].pitches[-1] if lines else center
        pitches = (lines[4].pitches if row == 6 else
                   _melody(row, count, seed, len(head), center, scale, root, chords[row],
                           development, previous))
        lines.append(SongLine(section="verse" if row < 4 else "chorus", chord=progression[row],
                              start_sec=slots[0], end_sec=end, notes=_perform(pitches, slots, end, scale),
                              slots=slots, pitches=pitches))
    return SongPlan(key=key, bpm=bpm, meter=f"{beats // 2}/4", groove=_GROOVES[genre],
                    progression=progression, lines=lines, duration_sec=round(8 * beats * beat, 4))
