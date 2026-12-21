"""Small local sample player. Every event is a note, a pluck or one drum strike."""
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from app.schemas.blueprint import MusicDirection
from .audio_dsp import SAMPLE_RATE as SR
from .band import key_root
from .music_direction import MAJOR, MINOR
from .performance import apply_space, arc_level, fret_slide

BANK = Path(__file__).resolve().parents[1]/"samples"
TUNED = ("acoustic", "electric", "piano", "bass")
ROOTS = {part: sorted(int(f.stem.split("-")[-1]) for f in BANK.glob(part+"-*.ogg")) for part in TUNED}


@lru_cache(maxsize=88)
def _sample(part, note):
    center = min(ROOTS[part], key=lambda n: abs(n-note)) if part in ROOTS else note
    y, rate = sf.read(BANK/f"{part}-{center}.ogg", dtype="float32")
    ratio = Fraction(SR/rate * 2**((center-note)/12)).limit_denominator(256)
    wave = resample_poly(y,ratio.numerator,ratio.denominator)
    # Retain the transients of individual takes, balance only the initial loudness.
    level = np.sqrt(np.mean(wave[:SR//5]**2))
    return wave * (.14 / max(.04,level))


def render_band(seconds: float, variant: str, bpm: float, key: str, plan: MusicDirection, *, spans=(), score=None, locked=False):
    take = plan.band.a if variant=="ver_a" else plan.band.b
    live = take.playing=="live"
    parts = set(take.parts)
    settings = take.performance
    scrape_rng = np.random.default_rng(641)
    loose = settings is None or settings.human_timing
    beat = 60/bpm
    frames = round(seconds*SR)
    bed = np.zeros((frames,2),dtype=np.float32)
    guide = np.zeros_like(bed)
    root = 48+key_root(key.split()[0])
    scale = MINOR if key.endswith("Minor") else MAJOR
    phrase_energy = .76 + .44*plan.intensity
    # Separate clocks for each player. Changing one part leaves all other takes intact.
    players = {p:np.random.default_rng(211+i) for i,p in enumerate((*TUNED,"drums","lead"))}
    strikes = {}

    def degree(i):
        return root+scale[i%7]+12*(i//7)

    def nearest(n, chord):
        return min((degree(chord+k)+octave for k in (0,2,4) for octave in (-24,-12,0,12,24)),
                   key=lambda x:abs(x-n))

    def add(part,n,pos,duration,gain,pan=0.,*,lead=False):
        rng = players['lead' if lead else part if part in TUNED else 'drums']
        jitter = np.clip(rng.normal(0,.007 if live else .010),-.017,.017)
        if loose and settings:
            jitter += .009*np.sin(pos*np.pi/4) + (.007 if lead else 0.)
        time = pos*beat + (jitter if loose else 0.)
        start = max(0, round(time*SR))
        if start>=frames:
            return
        if score and part not in TUNED:
            # Leave room for a singer. Use ghost strokes between backbeats.
            gain *= {"snare": .52, "stick": .62, "kick": .74, "hat": .55,
                     "open": .55, "crash": .62}[part]
            if locked:
                # Supply the beat as a quiet guide. Loud sample hits get
                # copied too literally by a model conditioning on this stem.
                gain *= .23
            if part == "hat" and pos % 2 > .4:
                gain *= .6
            if part in ("snare", "stick") and pos % 4 < 2:
                gain *= .77
        if part not in TUNED:
            strikes[part] = 1+strikes.get(part,0)%2
            n = strikes[part]
        y = _sample(part,n)
        length = min(frames-start,len(y),round(duration*beat*SR))
        if length < 10:
            return
        amp = gain*float(rng.uniform(.89,1.06))
        wave = y[:length]*amp
        if score and lead and part == "electric":
            # Slight vibrato after the attack on held clean-guitar notes.
            if length > .46*SR:
                t = np.arange(length)/SR
                wobble = np.clip((t-.24)*3,0,1) * np.sin(2*np.pi*4.7*t)
                wave = np.interp(t*SR + 4*wobble, np.arange(length), wave).astype(np.float32)
        if part in ("acoustic", "electric"):
            # Roll off some pick attack on quiet strokes and repeated notes.
            softness = float(rng.uniform(.07,.19)) + (.18 if gain<.25 else .035)
            for delay in (1,3,5):
                wave[delay:] += softness*(wave[:-delay]-wave[delay:])
        end = min(length//3,round(SR*(.17 if lead else .095)))
        wave[-end:] *= np.linspace(1,0,end,dtype=np.float32)
        track = guide if lead else bed
        track[start:start+length,0] += (1-pan)*wave
        track[start:start+length,1] += (1+pan)*wave

    harmony_count = len(parts.intersection(("acoustic","electric","piano")))
    was_peak = False
    for bar in range(int(np.ceil(seconds/beat/4))):
        pos = bar*4
        chord = plan.progression[bar%len(plan.progression)]
        notes = [degree(chord+j) for j in (0,2,4,6)]
        low = notes[0]
        while low>40:
            low-=12
        while low<28:
            low+=12
        # Keep repeated fingerings within reach. Invert high chords into the same register.
        triad = sorted(n-12 if n>65 else n for n in notes[:3])
        if plan.swung:
            triad.append(notes[3] if notes[3]<72 else notes[3]-12)
        energy = phrase_energy*(.87, .93, 1., .97, 1.04, 1., 1.06, .9)[bar%8]
        level = arc_level(settings.arc,pos*beat,beat,spans) if settings else None
        if settings:
            energy *= .58+.62*level
            if settings.fret_noise and bar and parts.intersection(("acoustic","electric")):
                previous = plan.progression[(bar-1)%len(plan.progression)]
                if previous != chord:
                    fret_slide(bed,pos*beat,chord-previous,scrape_rng,"acoustic" in parts)
        elif pos*beat>=30 and bar%16<8:
            energy *= .72
        sparse = settings and level < .32
        peak = settings and level >= .76
        gain = energy/np.sqrt(harmony_count)
        if score:
            # Resolve common tones in the same octave. Avoid bright, doubled block
            # chords over a quiet opening or an exposed low piano melody.
            if harmony_count > 1 and "bass" in parts:
                triad = sorted(n + 12 if n < 53 else n for n in triad)
            # Give the last syllable a single resolving chord and a real decay.
            if pos*beat >= score.notes[-1].start_sec - beat*.24:
                for part in sorted(parts.intersection(("piano", "acoustic", "electric"))):
                    for i, n in enumerate([low+12, *triad]):
                        add(part,n,pos+.026*i/beat,4.5,.19*gain,.11*(i-1))
                if "bass" in parts:
                    add("bass",low,pos,3,.36*energy)
                if "drums" in parts:
                    add("kick",0,pos,.94,.33*energy)
                break
        upbeat = 2/3 if plan.swung else .5
        if 'acoustic' in parts:
            if not live or (score and sparse):
                order = (0,1,2,1,0,2,1,2) if bar%2==0 else (0,2,1,2,0,1,2,1)
                for j,i in enumerate(order):
                    if (j==7 and bar%2) or (sparse and j in (3,7)):
                        continue
                    n = triad[i] if j not in (0,4) else low+12
                    add("acoustic",n,pos+j//2+(upbeat if j%2 else 0),1.48,
                        (.32 if j in (0,4) else .21)*gain,-.27+.06*i)
            else:
                for j,at in enumerate((0,1,1.5,2.5,3,3.5)):
                    if (j==5 and bar%2==1) or (sparse and j in (2,5)):
                        continue
                    down = j in (0,1,4)
                    voicing = [low+12]+triad if down else triad[::-1]
                    for i,n in enumerate(dict.fromkeys(voicing)):
                        add("acoustic",n,pos+at+i*.014/beat,.84 if down else .52,
                            (.18 if down else .107)*gain,-.3)
        if 'electric' in parts:
            if score and harmony_count>1:
                # One answer after the downbeat leaves space for the acoustic.
                for j,at in enumerate((.5,1.5,2,3.5) if not sparse else (1.5,2.5)):
                    n = triad[(1,2,0,1)[j]]
                    add("electric",n,pos+at,1.75,.21*gain,.33)
            elif live:
                for j,at in enumerate((0,1.5,2,3.5)):
                    if (j==3 and bar%2) or (sparse and j==1):
                        continue
                    for i,n in enumerate(triad):
                        add("electric",n,pos+at+i*.016/beat,1.49 if j%2==0 else .67,
                            (.185 if j%2==0 else .115)*gain,.28)
                if bar%2:
                    add("electric",triad[1]+12,pos+3,1.18,.165*gain,.34)
            else:
                for j,i in enumerate((0,1,2,1,2)):
                    add("electric",triad[i]+(12 if j==4 else 0),pos+(0,.5,1.5,2.5,3)[j],1.88,.22*gain,.24)
        if "piano" in parts:
            if score and harmony_count>1:
                for i,n in enumerate(triad):
                    add("piano",n,pos+i*.027,3.42,.118*gain,.14*i)
            elif live or harmony_count>1:
                add("piano",low+12,pos,3.55,.21*gain,-.24)
                for at in ((0,1.5,3) if live else (0,2.5)):
                    for i,n in enumerate(triad):
                        add("piano",n,pos+at+i*.011,1.75,.14*gain,.09*i)
            else:
                add("piano",low+12,pos,3.55,.21*gain,-.24)
                for i,at in enumerate((0,.5,1,1.5,2.5,3,3.5)):
                    add("piano",triad[(0,1,2,1,0,2,1)[i]],pos+at,1.9,.239*gain,.03*i)
        if peak:
            # Only double a selected harmony instrument as the arrangement opens.
            color = next(p for p in ("electric","acoustic","piano") if p in parts)
            for j,n in enumerate(triad[-2:]):
                add(color,n+12,pos+2.5+j*.024/beat,1.42,.118*gain,.39)
        if 'bass' in parts:
            add("bass",low,pos,1.85,.405*energy,-.02)
            add("bass",low if bar%2==0 else low+notes[2]-notes[0],pos+2,1.48,.359*energy)
            if (live or peak) and bar%2 and not sparse:
                target = degree(plan.progression[(bar+1)%len(plan.progression)])
                add("bass",target-12*((target-28)//12),pos+3.5,.47,.235*energy)
        if 'drums' in parts:
            for offset in (0,2):
                add("kick",0,pos+offset,.94,(.47 if live else .29)*energy)
                add("snare" if live else "stick",0,pos+offset+1+(.012/beat if loose else 0),1.22,
                    (.195 if live else .143)*energy,-.06)
                if (live or peak) and not sparse and bar%2==1 and offset==2:
                    add("kick",0,pos+2.5,.67,.31*energy)
            for j in range(4):
                add("hat",0,pos+j,.43,.122*energy,.32)
                if (live or j%2 or peak) and not sparse:
                    add("open" if live and bar%4==3 and j==3 else "hat",0,pos+j+upbeat,.54,.083*energy,.32)
            if (live and not sparse and bar%4==0) or (peak and not was_peak):
                add("crash",0,pos,3.2,.123*energy,-.42)
            if (live or peak) and not sparse and bar%4==3:
                add("snare",0,pos+3.51,.5,.109*energy,-.08)
                add("snare",0,pos+3.77,.5,.136*energy,-.06)

        was_peak = peak

    # Preview lyrics are the score's phrasing grid. Play only instrument samples.
    lead = next(part for part in (("electric","acoustic","piano") if live else ("acoustic","piano","electric")) if part in parts)
    if score:
        preference = ("piano","acoustic","electric") if variant=="ver_a" else ("electric","acoustic","piano")
        lead = next(p for p in preference if p in parts)
        center = np.median([event.midi for event in score.notes])
        shift = 12*round((65-center)/12)
        original_register = (locked or variant=="ver_a") and plan.from_humming and 42 <= center <= 76
        if original_register:
            shift = 0
        bed *= .65 if original_register else .82
        for i, event in enumerate(score.notes):
            last = i+1 == len(score.notes)
            release = last or score.notes[i+1].line_id != event.line_id
            pos = event.start_sec/beat
            tail = .08 if release else .115
            if settings and settings.breathing and release:
                tail = .025
            gate = (event.end_sec-event.start_sec+tail)/beat
            if last:
                gate = (seconds-event.start_sec)/beat
            gain = (.52+.1*plan.brightness)*event.velocity
            if locked:
                # A held key rings beneath the next attack. Do not fill a
                # measured breath or re-trigger the same pitch at full force.
                if not release and score.notes[i+1].start_sec-event.end_sec < .15:
                    gate += (.17 if lead=="piano" else .08)/beat
                if i and event.midi == score.notes[i-1].midi:
                    gain *= .81
                if release:
                    gain *= .88
            if original_register and center < 56 and lead == "piano":
                # A very soft, upper-octave reinforcement on the piano for phone speakers.
                add(lead,event.midi+12,pos+.018,gate,.23*gain,-.08,lead=True)
            if not last and event.end_sec-event.start_sec > .85 and not release:
                gate += .12
            add(lead,event.midi+shift,pos,gate,gain,.02,lead=True)
        # A quiet, tempo-locked reflection behind held notes in the live room.
        if not settings or settings.space != "dry":
            delay = round(.75*beat*SR)
            guide[delay:] += .105*guide[:-delay,::-1]
    pos = 0.
    phrase = 0
    while score is None and pos*beat<seconds:
        for i,(note,length) in enumerate(zip(plan.motif,plan.beats,strict=True)):
            chord = plan.progression[int(pos//4)%len(plan.progression)]
            if i==len(plan.motif)-1 and (phrase or not plan.from_humming):
                note = nearest(note-1,chord)
            elif phrase%4 and i%3==1:
                note = nearest(note+(2 if phrase%2 else -2),chord)
            if not plan.from_humming and phrase%4==2 and i<3:
                note = nearest(note+3,chord)
            verse = not any(a<=pos*beat<b for a,b in spans) if settings and spans else int(pos//4)%16<8
            if pos*beat>=30 and verse and note>59:
                note -= 12
            # A small rest before an instrumental answer, and let chord tones
            # ring through the gaps. Never delay the start of a recorded phrase.
            rest = 0.
            if not plan.from_humming and length>=1:
                if i==0:
                    rest = .5 if phrase%2==0 else .25
                elif pos%16==8 and phrase%2:
                    rest = .25
            gate = (length-rest)*plan.legato
            if not plan.from_humming and length>=2:
                gate -= .44 if i==len(plan.motif)-1 else .28
            accent = 1.06 if pos%4==0 else .78 if length<=.5 else .92
            level = (.30+.09*plan.brightness)*accent*(.93,1.,1.03,.95)[phrase%4]
            if settings:
                level *= .78+.34*arc_level(settings.arc,pos*beat,beat,spans)
                if settings.breathing:
                    # Release the ends of a sung thought before the next attack.
                    if i==len(plan.motif)-1 or (i>0 and length>=2) or (pos+length)%8==0:
                        gate = max(.18,gate-min(.48/beat,.45*gate))
                        level *= .76
                    elif i==0:
                        level *= .91
            add(lead,note,pos+rest,gate+.065,level,.035,lead=True)
            pos+=length
        pos += .25 if plan.from_humming else (-pos)%2
        phrase+=1
    for track in (bed,guide):
        if settings:
            apply_space(track,settings.space)
        else:
            for seconds_delay,g in ((.021,.08),(.038,.066),(.073,.052),(.113,.038),(.19,.022)):
                offset = round(seconds_delay*SR)
                track[offset:] += g*track[:-offset,::-1]
        fade = min(frames//2,round(.55*SR))
        track[-fade:] *= np.linspace(1,0,fade,dtype=np.float32)[:,None]
    return bed,guide
