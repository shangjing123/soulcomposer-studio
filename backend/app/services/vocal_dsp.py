"""Offline recording DSP for an isolated monophonic voice and a prepared stereo bed."""
import math
import re
from pathlib import Path

import noisereduce
import numpy as np
import soundfile as sf
from pedalboard import Compressor, HighpassFilter, PeakFilter, Pedalboard, Reverb, time_stretch
from scipy.ndimage import maximum_filter1d, minimum_filter1d
from scipy.signal import correlate, find_peaks, resample_poly

from .audio_dsp import SAMPLE_RATE as SR, audio_metrics, master_audio, write_pcm24

MAX_SONG_SEC = 210  # Same maximum as the full-song provider.
MAX_CAPTURE_SEC = MAX_SONG_SEC + 5 + 1  # latency control plus recorder stop jitter
MAX_DECODED_SAMPLES = MAX_CAPTURE_SEC * 96000 * 2  # e.g. 96 kHz stereo or 192 kHz mono
DENOISE_FRACTION = .45
PRESETS = {
    "intimate_room": (.35, .6, .18, .85),
    "warm_plate": (.50, .70, .22, .85),
    "concert_hall": (.72, .52, .28, .82),
}
# Analysis centers are about 10 ms apart.
ANALYSIS_RATE = 11025
HOP = 110
FRAME = 512


def _distinct_paths(*paths: Path):
    for i, p in enumerate(paths):
        for q in paths[:i]:
            if p.resolve() == q.resolve() or (p.exists() and q.exists() and p.samefile(q)):
                raise ValueError("输入与输出音频必须使用独立文件")


def _decode(path: Path, *, backing=False, start=0, frames=None):
    """Check headers before allocating audio, then check actual decoded samples."""
    try:
        with sf.SoundFile(path) as audio:
            rate = audio.samplerate
            if (not 8000 <= rate <= 192000 or audio.channels not in (1, 2) or
                    not 0 < audio.frames <= (MAX_SONG_SEC if backing else MAX_CAPTURE_SEC) * rate or
                    audio.frames * audio.channels > MAX_DECODED_SAMPLES):
                raise ValueError("音频的时长、采样率或声道数超出范围")
            if backing and (rate != SR or audio.channels != 2):
                raise ValueError("录音伴奏需要 44.1kHz 双声道音频")
            count = audio.frames if frames is None else frames
            if start < 0 or start + count > audio.frames:
                raise ValueError("录制时间窗口超出伴奏范围")
            audio.seek(start)
            data = audio.read(count, dtype="float32", always_2d=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError("无法读取录音或伴奏文件") from exc
    if len(data) != count or not np.isfinite(data).all() or np.max(np.abs(data)) > 4:
        raise ValueError("音频截断或包含无效的采样值")
    return data, rate


def prepare_recording_backing(instrumental_path: Path, output_path: Path, semitones: int) -> Path:
    """Transpose a 44.1 kHz stereo bed without changing its timeline."""
    if type(semitones) is not int or not -6 <= semitones <= 6:
        raise ValueError("伴奏移调必须是 -6 至 +6 的整数")
    _distinct_paths(instrumental_path, output_path)
    data, _ = _decode(instrumental_path, backing=True)
    if semitones:
        shifted = time_stretch(data.T.copy(), SR, pitch_shift_in_semitones=semitones, preserve_formants=False).T
        if shifted.shape != data.shape or not np.isfinite(shifted).all():
            raise ValueError("无法生成等长移调伴奏")
        # Transposition can create overshoots. Preserve stereo balance.
        data = shifted / max(1., float(np.max(np.abs(shifted))) / .99999)
    return write_pcm24(output_path, data)


def _scale(key):
    match = re.fullmatch(r"([A-Ga-g])([#b♯♭]?)\s+(major|minor)", key.strip(), re.I) if isinstance(key, str) else None
    if not match:
        raise ValueError("目标调性必须是完整的大调或自然小调名称")
    letter, accidental, quality = match.groups()
    root = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[letter.upper()]
    root += {"": 0, "#": 1, "♯": 1, "b": -1, "♭": -1}.get(accidental.lower(), 0)
    steps = (0, 2, 4, 5, 7, 9, 11) if quality.lower() == "major" else (0, 2, 3, 5, 7, 8, 10)
    return np.array([m for m in range(128) if (m-root) % 12 in steps])


def validate_capture_coverage(frames, rate, length, delay):
    # resample_poly rounds the converted frame count up. Only a positive
    # offset consumes captured material. A negative offset adds leading silence.
    converted_frames = (frames * SR + rate - 1) // rate
    if converted_frames - max(delay, 0) < length - SR // 4:
        raise ValueError("延迟裁剪后，录音比所选片段短超过 250 毫秒")


def _prepare_capture(path, length, offset):
    data, rate = _decode(path)
    mono = data.mean(axis=1)
    if rate != SR:
        g = math.gcd(SR, rate)
        mono = resample_poly(mono, SR//g, rate//g)
    delay = round(offset * SR / 1000)
    validate_capture_coverage(len(mono), SR, length, delay)
    aligned = np.zeros(length, dtype=np.float32)
    src, dst = max(delay, 0), max(-delay, 0)
    keep = min(len(mono)-src, length-dst)
    if keep < 1024:  # minimum analysis window of the spectral gate
        raise ValueError("延迟校正后没有足够的录音")
    recorded = mono[src:src+keep]
    if float(np.std(recorded)) < 1e-4:
        raise ValueError("录音是静音或没有可用的人声")
    # The stationary noise estimate must only see microphone samples.
    aligned[dst:dst+keep] = _denoise(recorded)
    return aligned


def _pitch_track(voice):
    """Normalized autocorrelation, parabolic lag interpolation and a periodicity gate."""
    down = resample_poly(voice, 1, 4)
    down = np.pad(down, FRAME//2)
    centers = np.arange(0, len(voice), 4*HOP)
    f0 = np.full(len(centers), np.nan)
    lags = np.arange(1, 160)  # approximately 70–1000 Hz after candidate selection
    for i in range(len(centers)):
        frame = down[i*HOP:i*HOP+FRAME].astype(np.float64)
        frame -= frame.mean()
        power = np.r_[0., np.cumsum(frame*frame)]
        if power[-1] / FRAME < 1e-8:
            continue
        ac = correlate(frame, frame, method="fft")[FRAME-1:]
        nsdf = 2*ac[lags] / np.maximum(power[-1]-power[lags]+power[-1-lags], 1e-18)
        peaks = find_peaks(nsdf, height=.8)[0]
        peaks = peaks[peaks >= 10]
        if len(peaks):
            k = peaks[nsdf[peaks] >= .93 * nsdf[peaks].max()][0]
            a, b, c = nsdf[k-1:k+2]
            delta = .5*(a-c)/(a-2*b+c) if abs(a-2*b+c) > 1e-12 else 0.
            f0[i] = ANALYSIS_RATE / (lags[k] + delta)
    return centers, f0


def _correct(voice, centers, f0, scale, strength, *, guide=None):
    """Shift sustained stable regions only. Crossfades protect region boundaries."""
    if not strength:
        return voice, 0
    midi = 69 + 12*np.log2(f0 / 440)
    # About 210 ms of consistently pitched material; excursions exceeding
    # 16 cents protect vibrato, glides, attacks and note transitions.
    spread = (maximum_filter1d(np.nan_to_num(midi, nan=150.), size=21) -
              minimum_filter1d(np.nan_to_num(midi, nan=-100.), size=21))
    if guide is None:
        nearest = scale[np.argmin(np.abs(scale[:, None] - midi), axis=0)]
    else:
        # A different key or an octave sung lower must not trigger a large shift.
        # Take a target only when the corresponding guide note is locally steady.
        from scipy.ndimage import median_filter
        pitches = 69 + 12*np.log2(guide / 440)
        low = minimum_filter1d(np.nan_to_num(pitches, nan=-100.),size=11)
        high = maximum_filter1d(np.nan_to_num(pitches, nan=150.),size=11)
        target = np.rint(median_filter(np.nan_to_num(pitches),size=11))
        nearest = np.where((high-low <= .85),target+12*np.rint((midi-target)/12),np.nan)
    errors = nearest - midi
    stable = np.isfinite(midi) & (spread <= .16) & (np.abs(errors) >= .25) & (np.abs(errors) <= 1.)
    edges = np.flatnonzero(np.diff(np.r_[False, stable, False]))
    corrected = voice.copy()
    count = 0
    for first, last in edges.reshape(-1, 2):
        region = midi[first:last]
        if last-first < 15 or np.ptp(region) > .18 or np.any(nearest[first:last] != nearest[first]):
            continue
        start, end = centers[first], min(len(voice), centers[last-1] + 4*HOP)
        amount = float(np.median(errors[first:last])) * strength
        # Provide pitch-shifter context beyond the splice, particularly for low F0.
        left, right = max(0, start - SR//10), min(len(voice), end + SR//10)
        wet = time_stretch(voice[left:right], SR, pitch_shift_in_semitones=amount)[0, start-left:end-left]
        blend = np.ones(len(wet), dtype=np.float32)
        taper = np.sin(np.linspace(0, np.pi/2, SR//25, dtype=np.float32))**2
        blend[:len(taper)] = taper
        blend[-len(taper):] = taper[::-1]
        corrected[start:end] += blend*(wet-voice[start:end])
        count += 1
    return corrected, count


def _denoise(voice):
    # Use the quietest 250 ms as a stationary noise profile. A conservative
    # attenuation cap limits damage when the singer leaves no room-tone gap.
    # Uploaded WAVs may already contain alignment padding. Trim the profile
    # search only; the signal sent through the gate keeps its exact timeline.
    recorded = np.trim_zeros(voice)
    if len(recorded) < 1024:
        return voice
    block = min(SR//4, len(recorded))
    chunks = recorded[:len(recorded)//block*block].reshape(-1, block)
    # Punch-ins can also introduce internal digital gaps. A room-tone
    # candidate must contain signal in each millisecond of the window.
    active = np.logical_or.reduceat(chunks != 0, np.arange(0, block, SR//1000), axis=1).all(axis=1)
    if not active.any():
        return voice
    energies = np.mean(chunks**2, axis=1)
    profile = chunks[np.argmin(np.where(active, energies, np.inf))]
    return noisereduce.reduce_noise(y=voice, y_noise=profile, sr=SR, stationary=True,
                                    prop_decrease=DENOISE_FRACTION, chunk_size=4*SR, padding=8192)


def mix_vocal_take(raw_path: Path, instrumental_path: Path, output_dir: Path, *,
                   key: str, mode: str, start_sec: float, duration_sec: float,
                   latency_offset_ms: int = 0, pitch_correction_strength: float = .35,
                   reverb_preset: str = "intimate_room") -> dict:
    """Mix a window of the already-transposed bed with the start of one microphone take."""
    if (mode not in ("chorus_30s", "full_song") or reverb_preset not in PRESETS or
            not 0 <= pitch_correction_strength <= .8 or type(latency_offset_ms) is not int or
            not -5000 <= latency_offset_ms <= 5000 or not 0 <= start_sec < MAX_SONG_SEC or
            not 1 <= duration_sec <= MAX_SONG_SEC):
        raise ValueError("无效的混音参数或录制时间范围")
    scale = _scale(key)
    master_path = output_dir / "01_正式母带_Master_44.1kHz_24bit.wav"
    bed_path = output_dir / "02_纯伴奏分轨_Instrumental.wav"
    stem_path = output_dir / "processed_vocal.wav"
    _distinct_paths(raw_path, instrumental_path, master_path, bed_path, stem_path)
    length = round(duration_sec*SR)
    bed, _ = _decode(instrumental_path, backing=True, start=round(start_sec*SR), frames=length)
    voice = _prepare_capture(raw_path, length, latency_offset_ms)
    centers, f0 = _pitch_track(voice)
    voiced = np.isfinite(f0)
    if voiced.sum()*4*HOP < .15*SR:
        raise ValueError("录音缺少可辨认的有声片段，请靠近麦克风重新录制")
    voice, count = _correct(voice, centers, f0, scale, pitch_correction_strength)
    room, damping, wet, dry = PRESETS[reverb_preset]
    board = Pedalboard([
        HighpassFilter(cutoff_frequency_hz=85),
        Compressor(threshold_db=-18, ratio=3, attack_ms=10, release_ms=120),
        PeakFilter(cutoff_frequency_hz=3200, gain_db=2, q=1.2),
        Reverb(room_size=room, damping=damping, wet_level=wet, dry_level=dry),
    ])
    effected = board(voice, SR)
    mask = np.repeat(voiced, 4*HOP)[:length]
    voice_rms = np.sqrt(np.mean(effected[mask]**2, dtype=np.float64))
    bed_rms = np.sqrt(np.mean(bed[mask]**2, dtype=np.float64))
    if not np.isfinite(voice_rms + bed_rms) or min(voice_rms, bed_rms) < 1e-6:
        raise ValueError("可用人声或对应伴奏的电平不足")
    gain = float(bed_rms / voice_rms * 10**(1.5/20))
    balanced = effected * gain
    mastered = master_audio(bed + balanced[:, None])
    # Keep headroom in the isolated stem if high crest factor would clip PCM.
    stem_gain = 1 / max(1., float(np.max(np.abs(balanced))) / .99999)
    write_pcm24(stem_path, np.column_stack([balanced, balanced]) * stem_gain)
    write_pcm24(master_path, mastered)
    write_pcm24(bed_path, bed)
    return {
        "master_path": str(master_path), "instrumental_path": str(bed_path),
        "processed_vocal_path": str(stem_path), "metrics": audio_metrics(master_path),
        "processing": {
            "source": "uploaded_recording", "key": key, "mode": mode, "start_sec": start_sec,
            "duration_sec": duration_sec, "latency_offset_ms": latency_offset_ms,
            "denoise": "noisereduce stationary spectral gate", "prop_decrease": DENOISE_FRACTION,
            "pitch_method": "monophonic autocorrelation; stable scale deviations only; crossfaded formant-preserving pedalboard.time_stretch",
            "pitch_correction_status": "bypassed" if not pitch_correction_strength else
                                      ("applied" if count else "no_eligible_notes"),
            "pitch_correction_strength": pitch_correction_strength, "corrected_regions": count,
            "voiced_fraction": float(voiced.mean()), "vocal_gain_db": 20*math.log10(gain),
            "vocal_above_backing_db": 1.5, "isolated_stem_trim_db": 20*math.log10(stem_gain),
            "effects": ["HighpassFilter", "Compressor", "PeakFilter", "Reverb"], "reverb_preset": reverb_preset,
        },
    }
