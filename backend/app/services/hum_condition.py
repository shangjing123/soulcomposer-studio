"""Optional, local input for the paired ACE-Step melody experiment.

Only pitch samples and timing are used. The two consecutive signals have the
same synthetic vowel and breathing envelope. The second is a flat reference
whose latent features are subtracted from those of the moving pitch.
"""
from pathlib import Path
import re

import numpy as np
import soundfile as sf
from scipy.ndimage import gaussian_filter1d

from app.schemas.blueprint import MusicDirection
from app.schemas.requests import HummingMetadata
from .band import key_root
from .music_direction import phrase

_SR = 48000
_KEY = re.compile(r"[A-G][#b]? (?:Major|Minor)", re.I)


def _shift(meta: HummingMetadata, direction: MusicDirection) -> float:
    """Transpose by a constant amount so slides survive a change of key."""
    target = direction.band.key if direction.band else None
    if target and meta.key and _KEY.fullmatch(meta.key) and _KEY.fullmatch(target):
        src = key_root(meta.key.split()[0].capitalize())
        dst = key_root(target.split()[0].capitalize())
        return (dst - src + 6) % 12 - 6
    # The recorder often leaves key unset. Compare the original note estimates
    # with the score after the user's transposition and scale quantization.
    if target:
        original, _ = phrase(meta)
        n = min(len(original), len(direction.motif))
        if n >= 3:
            delta = np.median(np.asarray(direction.motif[:n]) - original[:n])
            return (round(float(delta)) + 6) % 12 - 6
    return 0.


def _vowel(midi: np.ndarray, gate: np.ndarray) -> np.ndarray:
    frequency = 440 * np.exp2((midi-69)/12)
    phase = np.cumsum(frequency) * (2*np.pi/_SR)
    wave = np.zeros(len(phase))
    for harmonic in range(1, 23):
        hz = frequency*harmonic
        # Smooth, fixed resonances. No formants or words from the recording.
        envelope = (.28 + np.exp(-.5*((hz-410)/135)**2)
                    + .8*np.exp(-.5*((hz-1160)/200)**2)
                    + .45*np.exp(-.5*((hz-2530)/220)**2))
        if harmonic >= 19:
            envelope *= np.clip((_SR/2-hz)/3000, 0, 1)
        wave += envelope/harmonic**.96 * np.sin(harmonic*phase + .23*harmonic**2)
    return wave*gate


def write_guide(path: Path, metadata: dict, direction: MusicDirection, bpm: float) -> bool:
    """Write a temporary two-part 48 kHz WAV or return False for unusable data."""
    if not metadata or not getattr(direction, "from_humming", False):
        return False
    try:
        meta = HummingMetadata.model_validate(metadata)
        tempo = float(bpm)
    except (ValueError, TypeError):
        return False
    if not 40 <= tempo <= 240 or len(meta.pitch_contour_hz) < 16:
        return False
    hz = np.asarray(meta.pitch_contour_hz, dtype=float)
    hz[~np.isfinite(hz) | (hz < 65) | (hz > 800)] = np.nan
    notes = 69 + 12*np.log2(hz/440)
    dt = meta.duration_sec/len(notes)
    # Suppress isolated detector spikes. Keep real sustained register changes.
    for i in range(1, len(notes)-1):
        left, peak, right = notes[i-1:i+2]
        if abs(left-right) < 3 and abs(peak-left) > 6:
            notes[i] = (left+right)/2
    valid = np.isfinite(notes)
    for start, end in np.flatnonzero(np.diff(np.r_[False, valid, False])).reshape(-1, 2):
        if (end-start)*dt < .11:
            valid[start:end] = False
    if valid.sum()*dt < 1.2 or np.ptp(np.percentile(notes[valid], [5, 95])) < 1.5:
        return False

    # Leave the performance in its own time except for a reliable explicit
    # tempo override. Never quantize the sampled contour onto a note grid.
    if direction.band and direction.band.bpm and meta.bpm and meta.tempo_confidence >= .6:
        dt *= float(np.clip(meta.bpm/tempo, .85, 1.15))
    stamps = (np.arange(len(notes))-np.flatnonzero(valid)[0])*dt + .055
    end = min(stamps[valid][-1], 15.)
    # Each half is an exact multiple of one 5 Hz semantic frame.
    length = int(np.ceil((end+.5)*5))*(_SR//5)
    t = np.arange(length)/_SR
    pitch = notes[valid] + _shift(meta, direction)
    melody = np.interp(t, stamps[valid], pitch)
    envelope = gaussian_filter1d(valid.astype(float), max(.4, .022/dt))
    gate = np.interp(t, stamps, envelope)
    gate *= np.clip(t/.04, 0, 1) * np.clip((end-t)/.08, 0, 1)
    flat = np.full_like(melody, np.median(pitch))
    signal = np.concatenate((_vowel(melody, gate), _vowel(flat, gate)))
    peak = float(np.max(np.abs(signal)))
    if not np.isfinite(peak) or peak < 1e-6:
        return False
    sf.write(path, .65*signal/peak, _SR, format="WAV", subtype="PCM_24")
    return True
