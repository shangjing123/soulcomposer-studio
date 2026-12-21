"""Compare a generated guide vocal with a hummed phrase and refine stable vowels.

This is for isolated AI stems only. It never moves syllables in time and should
not be used on a customer's recorded performance.
"""
import numpy as np
from pedalboard import time_stretch
from scipy.ndimage import maximum_filter1d, minimum_filter1d, uniform_filter1d

from .audio_dsp import SAMPLE_RATE as SR
from .vocal_dsp import HOP, _pitch_track, _scale

_FRAME = 4 * HOP
_MAX_OPENING = 16 * SR
_PULL = .35


def _guide(direction, bpm):
    if not getattr(direction, "from_humming", False) or not 40 <= bpm <= 240:
        return None
    notes = np.asarray(direction.motif, dtype=float).copy()
    beats = np.asarray(direction.beats, dtype=float)
    if (notes.shape != beats.shape or len(notes) < 3 or not np.isfinite(notes+beats).all()
            or np.any((beats <= 0) | (beats > 16)) or np.any((notes < 24) | (notes > 96))):
        return None
    # An isolated tracking error returns to its old register immediately.
    # Keep genuine large intervals when the singer stays in a new register.
    for i in range(1, len(notes)-1):
        prev, cur, nxt = notes[i-1:i+2]
        jump = cur - (prev+nxt)/2
        if abs(prev-nxt) <= 5 and abs(jump) >= 10:
            notes[i] -= 12*round(jump/12)
        elif beats[i] <= .5 and abs(prev-nxt) <= 1 and abs(cur-prev) > 4:
            notes[i] = prev
    if np.ptp(notes) < 2:
        return None
    return notes, np.cumsum(beats)*60/bpm


def _similarity(actual, target):
    # Evaluate against the same fixed target before and after processing.
    # Lost voicing counts as a miss. Keep the metric sensitive to both the
    # direction of the line and the pitch distance over time.
    valid = np.isfinite(actual)
    distance = np.clip(np.where(valid, actual-target, 4.), -4., 4.)
    near = np.mean(1 - np.abs(distance)/4)
    a = np.where(valid, actual, target)
    a = np.clip(a-np.median(a), -6, 6)
    b = np.clip(target-np.median(target), -6, 6)
    norm = np.linalg.norm(a)*np.linalg.norm(b)
    corr = np.dot(a,b)/norm if norm > 1e-6 else 0.
    return float(np.clip(.65*near + .35*max(0.,corr)*valid.mean(),0,1))


def _align(midi, times, notes, ends):
    # HummingAnalysis includes breathing gaps in the inter-onset lengths.
    # Skip unvoiced frames when scoring but keep their time in the alignment.
    best = None
    for stretch in (1., .9, 1.1, .8, 1.2):
        idx = np.searchsorted(ends*stretch, times, side="right")
        valid = np.isfinite(midi) & (idx < len(notes))
        if valid.sum() < 40 or len(np.unique(idx[valid])) < 3:
            continue
        heard = midi[valid]
        target = notes[idx[valid]]
        offset = round(float(np.median(heard-target)))
        expected = target + offset
        score = _similarity(heard,expected)
        merit = score - abs(stretch-1)*.15
        if best is None or merit > best[0]:
            best = merit, score, valid, expected
    return best


def _supported(bed, note, amount):
    # A larger pull towards a different pitch class needs evidence in the
    # accompaniment at this exact time. Avoid guessing a chord from the brief.
    if abs(amount) < .48:
        return True
    mono = bed.mean(axis=1)
    if len(mono) < SR//5 or mono.std() < 1e-5:
        return False
    n = 32768
    window = mono[:n] * np.hanning(min(n,len(mono)))
    spectrum = np.abs(np.fft.rfft(window,n=n))
    freq = np.fft.rfftfreq(n,1/SR)
    tonal = (freq>=65) & (freq<=900)
    peaks = tonal & (spectrum > np.roll(spectrum,1)) & (spectrum > np.roll(spectrum,-1))
    peaks &= spectrum > np.max(spectrum[tonal])*.17
    pitches = 69 + 12*np.log2(freq[peaks]/440)
    return bool(np.any(np.abs((pitches-note+6)%12-6) < .32))


def _shift(vocal, start, stop, amount):
    left, right = max(0,start-SR//10), min(len(vocal),stop+SR//10)
    dry = vocal[start:stop]
    wet = time_stretch(vocal[left:right].T.copy(), SR, pitch_shift_in_semitones=amount,
                       preserve_formants=True).T[start-left:stop-left]
    if wet.shape != dry.shape or not np.isfinite(wet).all():
        return
    gain = dry.std()/max(float(wet.std()),1e-8)
    if not .75 <= gain <= 1.3:
        return
    blend = np.ones((len(dry),1),dtype=np.float32)
    ramp = np.sin(np.linspace(0,np.pi/2,SR//25))**2
    blend[:len(ramp),0] = ramp
    blend[-len(ramp):,0] = ramp[::-1]
    dry += blend*(wet*gain-dry)


def fit_humming(voice: np.ndarray, bed: np.ndarray, direction, bpm: float, *,
                key: str | None = None) -> tuple[np.ndarray, float, float]:
    """Return stereo mix and before/after similarities in [0,1] at 44.1 kHz."""
    if voice.ndim != 2 or voice.shape[1] != 2 or voice.shape != bed.shape:
        raise ValueError("需要等长的双声道人声和伴奏")
    dry = voice + bed
    guide = _guide(direction,bpm)
    if guide is None or len(voice)<SR:
        return dry, 0., 0.
    mono = voice[:_MAX_OPENING].mean(axis=1)
    if not np.isfinite(mono).all() or mono.std() < 1e-5:
        return dry, 0., 0.
    centers, hz = _pitch_track(mono)
    power = uniform_filter1d(mono.astype(float)**2, SR//25)[centers]
    hz[(power < power.max()*.004) | (hz < 73) | (hz > 880)] = np.nan
    pitched = np.isfinite(hz)
    starts = np.flatnonzero(np.convolve(pitched.astype(int), np.ones(7), mode="valid")==7)
    if not len(starts):
        return dry, 0., 0.
    midi = 69 + 12*np.log2(hz/440)
    midi[:starts[0]] = np.nan
    times = (centers-centers[starts[0]])/SR
    match = _align(midi,times,*guide)
    if match is None:
        return dry, 0., 0.
    _, before, valid, expected = match
    if before < .48 or before > .996:
        return dry, before, before
    target = np.full_like(midi, np.nan)
    target[valid] = expected
    key = key or getattr(getattr(direction,"band",None),"key",None)
    if not key:
        return dry, before, before
    scale = _scale(key)

    # Guard bands around consonants, transitions and expressive slides. Apply
    # one fixed correction to a sustained vowel, leaving its vibrato intact.
    spread = (maximum_filter1d(np.nan_to_num(midi,nan=150.),15)
              - minimum_filter1d(np.nan_to_num(midi,nan=-50.),15))
    stable = valid & (spread < .46)
    edges = np.flatnonzero(np.diff(np.r_[False,stable,False])).reshape(-1,2)
    result = voice[:len(mono)].copy()
    changed = False
    for a,b in edges:
        if b-a < 14 or np.ptp(midi[a:b]) > .6:
            continue
        note = np.median(target[a:b])
        center = float(np.median(midi[a:b]))
        if np.mean(target[a:b]==note)<.8 or note != scale[np.argmin(abs(scale-center))]:
            continue
        error = float(note - center)
        start, stop = centers[a], min(len(result),centers[b-1]+_FRAME)
        if not .25 <= abs(error) <= 1. or not _supported(bed[start:stop],note,error):
            continue
        _shift(result,start,stop,error*_PULL)
        changed = True
    if changed:
        _, rendered = _pitch_track(result.mean(axis=1))
        after = _similarity(69+12*np.log2(rendered[valid]/440),expected)
        if after > before + .001:
            dry[:len(result)] = result + bed[:len(result)]
            return dry, before, after
    return dry, before, before
