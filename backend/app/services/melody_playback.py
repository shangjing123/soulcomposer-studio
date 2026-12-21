"""Render plain source examples or play a connected solo on the singer’s clock."""
from fractions import Fraction
from functools import lru_cache
from io import BytesIO

import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from pedalboard import HighpassFilter, HighShelfFilter, PeakFilter, Pedalboard, Reverb
from scipy.signal import resample_poly

from app.schemas.requests import MelodyPlayback
from .audio_dsp import SAMPLE_RATE as SR, true_peak_dbtp
from .room_player import BANK, ROOTS


@lru_cache(maxsize=60)
def _pluck(instrument: str, root: int, midi: int) -> np.ndarray:
    # Each file contains a recorded attack and sustain. Calibrate against the
    # measured fundamental so adjacent frets don't inherit the tuning of a string.
    audio, rate = sf.read(BANK/f"{instrument}-{root}.ogg", dtype="float32")
    body = audio[round(rate*.045):round(rate*.65)]
    expected = 440*2**((root-69)/12)
    spectrum = abs(np.fft.rfft(body * np.hanning(len(body)),rate*4))
    lo, hi = round(4*expected*.981), round(4*expected*1.019)
    hz = (lo + np.argmax(spectrum[lo:hi])) / 4
    ratio = Fraction(float(SR/rate * hz/(440*2**((midi-69)/12)))).limit_denominator(640)
    y = resample_poly(audio, ratio.numerator, ratio.denominator)

    # Lift the pick and upper strings on bass-heavy samples without turning
    # the already bright top of the instrument brittle on a phone speaker.
    brightness = np.linalg.norm(spectrum[6400:]) / max(np.linalg.norm(spectrum),1.e-6)
    shelf = float(np.interp(brightness,[.02,.12,.38,.70],[5.4,3.0,.1,-2.0]))
    y = Pedalboard([HighpassFilter(cutoff_frequency_hz=48),
                    PeakFilter(cutoff_frequency_hz=305,gain_db=-1.8,q=.8),
                    HighShelfFilter(cutoff_frequency_hz=1550,gain_db=shelf)])(y,SR)
    y[:36] *= np.linspace(0,1,36)
    # Keep the natural attack/decay ratio. Balance the start and body together.
    weight = .66*y[:int(.13*SR)].std() + .34*y[:int(.5*SR)].std()
    return y * (.15/max(.035, weight))


def _held(sample, frames):
    if len(sample) >= frames:
        return sample[:frames].copy()
    # A very long hum can outlast the recording. Crossfade only the quiet
    # sustain, never loop the pick transient or retrigger a new note.
    result = np.zeros(frames,dtype=np.float32)
    result[:len(sample)] = sample
    sustain = sample[len(sample)//2:round(len(sample)*.87)]
    overlap = min(round(SR*.07),len(sustain)//3)
    ramp = np.linspace(0,1,overlap,dtype=np.float32)
    pos = len(sample) - 2*overlap
    while pos < frames:
        size = min(len(sustain),frames-pos)
        result[pos:pos+min(size,overlap)] *= (1-ramp[:size])
        result[pos+overlap:pos+size] = 0
        segment = sustain[:size].copy()
        segment[:overlap] *= ramp[:size]
        result[pos:pos+size] += segment
        pos += len(sustain)-overlap
    start = len(sample)-2*overlap
    result[start:] *= np.exp(-np.arange(frames-start)/(SR*2.3))
    return result


def _phrase_levels(notes):
    """One dynamic contour per breath, with the crest near the melodic high point."""
    gain = np.ones(len(notes))
    starts = [0] + [i for i,n in enumerate(notes) if i and n.articulation=="attack"]
    for first,after in zip(starts,starts[1:]+[len(notes)]):
        group = notes[first:after]
        pitches = [n.midi for n in group]
        low, top = min(pitches), max(pitches)
        for i,n in enumerate(group,first):
            position = (n.start_sec-group[0].start_sec)/(group[-1].end_sec-group[0].start_sec)
            swell = .84+.15*np.sin(np.pi*position)
            lift = .93+.12*(n.midi-low)/max(1,top-low)
            touch = {"attack":1.12, "legato":1., "passing":.63, "repeat":.82, "plain":1.}[n.articulation]
            gain[i] = swell*lift*touch
    return gain


def _play_connected(sample, part, previous, note, following, remaining):
    """Make a single musical gesture. Let one string ring under the next attack."""
    kind = note.articulation
    length = note.end_sec-note.start_sec
    slur = kind in ("legato","passing")
    guitar = part != "piano"
    interval = note.midi-previous.midi if previous and slur else 0
    connected = (following and following.articulation not in ("attack", "plain")
                 and abs(following.start_sec-note.end_sec)<.0001)
    if connected:
        step = abs(following.midi-note.midi)
        # Damp adjacent strings sooner than thirds; don't accumulate dissonant tails.
        ring = (.14 if step<=2 else .26) + (.07 if not guitar else 0.)
        release = min(ring, .80*(following.end_sec-following.start_sec))
    elif following:
        release = min(.26,.50*max(0.,following.start_sec-note.end_sec))
    else:
        release = .50
    frames = min(remaining, round((length+release)*SR))
    # A hammer-on or pull-off sounds through an already vibrating string.
    # Move into its recorded body. Retain the hammer on a real piano attack.
    offset = round(SR*(.046 if slur and guitar else .012 if kind=="repeat" else 0.))
    y = _held(sample[offset:],frames)
    if guitar and 0<abs(interval)<=2 and (kind=="passing" or previous.articulation=="passing"):
        # Glide into selected stepwise ornaments. No pitch change on sustained landmarks.
        n = min(frames//3,round(.046*SR))
        ratio = 2**(-interval*(1-np.linspace(0,1,n))**2/12)
        pos = np.arange(n)
        index = np.cumsum(ratio)
        index += n-1-index[-1]
        y[:n] = np.interp(index,pos,y[:n])

    # Gently restrain pick spikes and support fast-decaying strings between syllables.
    attack = .038 if slur and guitar else .009 if slur else .003
    onset = min(frames//3,round(attack*SR))
    y[:onset] *= np.sin(np.linspace(0,np.pi/2,onset))**2
    body = sample[round(.34*SR):round(.56*SR)].std()
    support = float(np.clip(.105/max(.025,body),1.,1.85)) if guitar else 1.16
    y *= np.interp(np.arange(frames)/SR,[0,.085,.24,.55],[.72 if slur else .88,.80,1.,support])

    # Release from full sustain at the next onset instead of fading before it.
    fade = min(frames//2,round((release+.018 if connected else release+.12)*SR))
    y[-fade:] *= np.cos(np.linspace(0,np.pi/2,fade))**2
    return y


def melody_wav(request: MelodyPlayback) -> bytes:
    part, notes = request.instrument, request.notes
    frames = round(request.duration_sec*SR)
    dry = np.zeros(frames,dtype=np.float32)
    phrased = any(n.articulation!="plain" for n in notes)
    levels = _phrase_levels(notes) if phrased else None
    stroke = {}
    for i,note in enumerate(notes):
        # Alternate neighboring recordings for repeated pitches. All are
        # resampled to the same target, with no timing or pitch randomization.
        pitch = note.midi
        roots = sorted(ROOTS[part],key=lambda key: abs(key-pitch))
        alternate = len(roots)>1 and abs(roots[1]-pitch)<=2 and stroke.get(pitch)==roots[0]
        root = roots[int(alternate)]
        stroke[pitch] = root
        start, stop = round(note.start_sec*SR), round(note.end_sec*SR)
        following = notes[i+1] if i+1<len(notes) else None
        if note.articulation != "plain":
            sound = _play_connected(_pluck(part,root,pitch),part,notes[i-1] if i else None,
                                    note,following,frames-start)
            dry[start:start+len(sound)] += sound*levels[i]
            continue
        gap = (following.start_sec if following else request.duration_sec)-note.end_sec
        repeated = i>0 and notes[i-1].midi==pitch
        pickup = i==0 or note.start_sec-notes[i-1].end_sec>=.22
        length = note.end_sec-note.start_sec
        gain = (1.05 if pickup else .94) * (.85 if repeated else 1.)
        gain *= float(np.interp(length,[.12,.37,.85,1.4],[.77,.90,1,1.04]))
        if part=="electric":
            gain *= .92
        # Brief inter-string overlap on connected notes; damp before a breath.
        legato = following and gap < .12 and following.midi!=pitch
        release = min(.21 if part=="piano" else .165, .44*length) if legato else min(.065,gap*.38)
        end = min(frames,stop+round(release*SR))
        sound = _held(_pluck(part,root,pitch),end-start)
        fade = min(len(sound)//2,round(SR*(release+.075)))
        sound[-fade:] *= np.linspace(1,0,fade)**1.5
        dry[start:end] += sound*gain

    # Quiet early reflections give a small room while leaving the direct sound centered.
    stereo = np.stack((dry,dry))
    room = Reverb(room_size=.27 if phrased else .16, damping=.43,
                  wet_level=.068 if phrased else .032,dry_level=0,width=.90)(stereo,SR)
    stereo += room
    for ch,ms,level in [(0,11,.065),(1,17,.055),(1,29,.035),(0,37,.028)]:
        delay = round(SR*ms/1000)
        stereo[ch,delay:] += dry[:-delay]*level
    stereo[:,-512:] *= np.linspace(1,0,512)
    stereo = np.ascontiguousarray(stereo.T)
    # A/B here means a source comparison, not a release master. Preserve transients.
    level = pyln.Meter(SR).integrated_loudness(stereo)
    gain_db = min(-15.8-level,-1.15-true_peak_dbtp(stereo))
    stereo *= 10**(gain_db/20)
    buf = BytesIO()
    sf.write(buf,stereo,SR,format="WAV",subtype="PCM_24")
    return buf.getvalue()
