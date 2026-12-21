"""Balance a generated backing with the original, local instrumental topline.

The Demucs estimate is used only for screening. Subtracting it from a clean
arrangement would also remove parts of the guitars and piano.
"""
import numpy as np
import pyloudnorm as pyln
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.signal import butter, sosfiltfilt

from . import stem_separator
from .audio_dsp import SAMPLE_RATE as SR
from .providers import ProviderUnavailable

_FRAMES = 30 * SR
_HOP = SR // 50


def _track(data, name):
    try:
        track = np.asarray(data, dtype=np.float32)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ProviderUnavailable(f"{name}的采样数据无效。") from exc
    if track.shape != (_FRAMES, 2) or not np.isfinite(track).all():
        raise ProviderUnavailable(f"{name}应为完整的 30 秒双声道音频。")
    # A corrupt response with a DC offset or a single pop can have a high
    # overall RMS. Require activity in several separate 250 ms windows.
    windows = track.reshape(120, -1, 2).std(axis=1, dtype=np.float64)
    if np.count_nonzero(windows.max(axis=1) > 1e-5) < 4:
        raise ProviderUnavailable(f"{name}没有可用的声音。")
    return track


def _single_tone(x):
    """A stationary sinusoid obeys x[n-k]+x[n+k] = 2 cos(kw) x[n]."""
    # Two coprime lags distinguish a pure tone from low-pitched singing. Allow
    # PCM16 quantization and resampling noise, discarding only the 2 ms edges.
    x = x[88:-88]
    for k in (17, 31):
        mid = x[k:-k]
        power = float(np.mean(mid*mid, dtype=np.float64))
        if power < 1e-12:
            return False
        adjacent = x[:-2*k]+x[2*k:]
        coeff = float(np.mean(mid*adjacent, dtype=np.float64))/power
        residual = adjacent-coeff*mid
        if np.mean(residual*residual, dtype=np.float64) > 4e-6*power:
            return False
    return True


def _check_instrumental(backing):
    if _single_tone(backing):
        raise ProviderUnavailable("只检测到单一长音，缺少独立伴奏。")
    try:
        vocals, _ = stem_separator.separate(backing)
    except ProviderUnavailable:
        raise
    except (ImportError, RuntimeError, OSError, ValueError) as exc:
        raise ProviderUnavailable("无法在本机完成伴奏人声检查。") from exc
    if vocals.shape != backing.shape or not np.isfinite(vocals).all():
        raise ProviderUnavailable("本机人声检查没有得到有效结果。")
    # Inspect the entire arrangement, including short phrases late in the take.
    # Reject sustained, audible vocals. Disregard leakage from isolated attacks
    # and unstable ratios in an otherwise silent tail.
    level = backing.reshape(120, -1).std(axis=1)
    voice = vocals.reshape(120, -1).std(axis=1)
    ratio = voice/np.maximum(level, .18*float(backing.std()))
    sustained = np.convolve((ratio > .33).astype(int), np.ones(6), mode="valid")
    if sustained.max() >= 5 or np.count_nonzero(ratio > .19) >= 16:
        raise ProviderUnavailable("模型伴奏中检测到明显人声，已停止混入本次器乐试听。")


def _remove_reference_copy(backing, lead):
    """Cancel a direct, time-locked reference leak only, never a similar tune."""
    xy = (backing*lead).reshape(120, -1).mean(axis=1)
    yy = (lead*lead).reshape(120, -1).mean(axis=1)
    xx = (backing*backing).reshape(120, -1).mean(axis=1)
    active = yy > .12*yy.mean()
    if np.count_nonzero(active) < 10:
        return backing
    correlation = xy/np.sqrt(np.maximum(xx*yy, 1e-30))
    signed = correlation[active]*np.sign(xy.sum())
    if np.percentile(signed, 20) < .18:
        return backing
    cleaned = backing - (xy.sum()/yy.sum())*lead
    if cleaned.std() < .04*backing.std():
        raise ProviderUnavailable("模型只返回了主旋律，缺少独立伴奏。")
    return cleaned


def _balance(track):
    # One gain per stem preserves dynamics and the original stereo image.
    level = pyln.Meter(SR).integrated_loudness(track)
    if not np.isfinite(level):
        raise ProviderUnavailable("音轨电平过低，无法衡量编曲响度。")
    return track*np.float32(10**((-23-level)/20))


def _make_space(bed, lead):
    """Briefly recess the centre midrange, leaving bass, width and rests alone."""
    middle = bed.mean(axis=1)
    band = butter(2, [165, 3600], fs=SR, btype="bandpass", output="sos")
    presence = sosfiltfilt(band, middle).astype(np.float32)
    solo_level = lead.reshape(-1, _HOP*2).std(axis=1)
    bed_level = presence.reshape(-1, _HOP).std(axis=1)
    activity = np.clip(solo_level/(.55*lead.std()), 0, 1)
    competing = bed_level / (bed_level+solo_level+1e-7)
    # At most 3.25 dB. Short look-ahead and a longer release avoid pumping
    # through repeated plucks. Both channels receive exactly the same change.
    db = activity*(1.25+2*competing)
    smooth = gaussian_filter1d(maximum_filter1d(db, size=9, origin=3), sigma=2)
    gain = np.interp(np.arange(_FRAMES), (np.arange(len(db))+.5)*_HOP, 1-10**(-smooth/20))
    return bed - (presence*gain.astype(np.float32))[:, None]


def finalize_arrangement(bed: np.ndarray, melody: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return an aligned 44.1 kHz stereo pair. Only the backing is untrusted.

    The second input must come directly from the local instrument player.
    The caller masters their sum and stores the matched stems.
    """
    backing = _track(bed, "模型伴奏")
    lead = _track(melody, "本地主旋律")
    _check_instrumental(backing)
    backing = _balance(_remove_reference_copy(backing, lead))
    # Reserve a small lead even when the backing is bass-heavy and therefore
    # barely affected by the presence dip.
    lead = _balance(lead)*np.float32(10**(.6/20))
    backing = _make_space(backing, lead)
    peak = max(float(np.abs(track).max()) for track in (backing, lead, backing+lead))
    if not np.isfinite(peak):
        raise ProviderUnavailable("编曲音频包含异常电平。")
    gain = np.float32(.92/max(.92, peak))
    return backing*gain, lead*gain
