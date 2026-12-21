"""Bounded signal diagnostics, deliberately conservative about inferred tempo/key."""
import io
import math
import numpy as np
import soundfile as sf
from scipy.signal import correlate, find_peaks, resample_poly
from app.schemas.requests import HummingMetadata


def _repeated_attacks(rms, pitch, duration):
    """Locate repeated syllables on the pitch track without editing the F0 samples."""
    # 16 ms RMS windows, 8 ms hops. A syllable can attack from a quiet
    # vowel without going silent. Look for a marked rise within 32 ms.
    level = np.convolve(rms, [.25, .5, .25], mode="same")
    rises, _ = find_peaks(level[4:] - level[:-4], distance=16,
                          height=max(.00012, np.percentile(level, 95)*.05))
    step = duration / len(pitch)
    candidates = []
    for start in rises:
        if level[start] > .60 * level[start+4]:
            continue
        # Smooth vibrato/tremolo spreads the rise across the whole 96 ms.
        low = level[max(0, start-4):start+1].min()
        high = level[start+4:start+9].max()
        if level[start+4] - level[start] < .68 * (high-low):
            continue
        i = round((start + 3) * .008 / step)
        # Compare the two vowel bodies, skipping the frame over the closure.
        left = [f for f in pitch[max(0, i-6):i-1] if f]
        right = [f for f in pitch[i:i+3] if f]
        if len(left) < 2 or len(right) < 2:
            continue
        hz = np.median(right)
        if abs(12*math.log2(hz/np.median(left))) < .85:
            candidates.append((i, hz))
    # A single tracking or microphone dropout can look like a new attack.
    # Require another nearby rearticulation at the same pitch.
    confirmed = set()
    for (a, first), (b, second) in zip(candidates, candidates[1:]):
        if .15 <= (b-a)*step <= .75 and abs(12*math.log2(first/second)) < .85:
            confirmed.update((a,b))
    return sorted(confirmed)


def analyze_humming(raw: bytes) -> tuple[HummingMetadata, np.ndarray, int]:
    if len(raw) > 20 * 1024**2:
        raise ValueError("音频不能超过 20MB")
    try:
        with sf.SoundFile(io.BytesIO(raw)) as f:
            if f.format not in {"WAV", "FLAC"}:
                raise ValueError("请通过浏览器转换为 WAV 后上传")
            if not 8000 <= f.samplerate <= 192000 or f.channels not in {1, 2}:
                raise ValueError("请使用 8–192kHz 的单声道或双声道音频")
            duration = len(f) / f.samplerate
            if not 8 <= duration <= 15:
                raise ValueError("请选择或录制 8–15 秒的哼唱")
            samples = f.read(dtype="float32", always_2d=True).mean(axis=1)
            rate = f.samplerate
    except (RuntimeError, OSError) as exc:
        raise ValueError("无法读取音频，请换用有效的 WAV 文件") from exc
    if not np.all(np.isfinite(samples)) or np.max(np.abs(samples)) < 1e-5:
        raise ValueError("音频是静音或包含无效采样，请靠近麦克风重新录制")
    samples -= samples.mean()
    frame_size = max(1, round(rate * .02))
    frames = samples[:len(samples)//frame_size*frame_size].reshape(-1, frame_size)
    ac_frames = frames - frames.mean(axis=1, keepdims=True)
    audible_frames = np.sqrt(np.mean(ac_frames**2, axis=1)) > 1e-4
    if np.count_nonzero(audible_frames) * .02 < .5:
        raise ValueError("音频接近静音，或有效声音不足半秒，请重新录制一段哼唱")
    divisor = math.gcd(rate, 44100)
    if rate != 44100: samples = resample_poly(samples, 44100 // divisor, rate // divisor).astype(np.float32)
    samples = np.clip(samples, -1, 1)
    signal = resample_poly(samples, 160, 441)
    frame_length = 1536
    pitch_gate = max(.00012, min(.003, float(np.std(signal))*.25))
    pitch = []
    for start in np.linspace(0, max(0, len(signal)-frame_length), round(len(signal)/800), dtype=int):
        frame = signal[start:start+frame_length].astype(np.float64)
        frame -= frame.mean()
        if np.sqrt(np.mean(frame**2)) < pitch_gate:
            pitch.append(None)
            continue
        frame *= np.hanning(len(frame))
        ac = correlate(frame, frame, mode="full", method="fft")[len(frame)-1:]
        ac /= max(ac[0], 1e-12)
        # find_peaks discards the endpoints. Include the entire supported
        # 55–1250 Hz range or a vibrato near 780 Hz alternates octaves.
        low, high = 11, 294
        peaks, _ = find_peaks(ac[low:high])
        candidates = peaks + low
        if not len(candidates) or ac[candidates].max() < .55:
            pitch.append(None)
            continue
        best = candidates[ac[candidates] >= max(.55, ac[candidates].max() * .9)][0]
        denominator = ac[best-1] - 2*ac[best] + ac[best+1]
        offset = .5*(ac[best-1]-ac[best+1])/denominator if abs(denominator) > 1e-10 else 0
        pitch.append(round(float(16000 / (best + offset)), 2))
    voiced = [f for f in pitch if f is not None]
    rms = np.array([np.sqrt(np.mean(signal[i:i+256]**2)) for i in range(0, len(signal)-256, 128)])
    bpm, confidence = None, 0.0
    if rms.std() / max(rms.mean(), 1e-8) > .06:
        onset = np.maximum(np.diff(rms), 0)
        peaks, _ = find_peaks(onset, distance=28, prominence=max(onset.max()*.3, .001))
        if len(peaks) >= 6:
            intervals = np.diff(peaks) * 128 / 16000
            period = float(np.median(intervals))
            confidence = float(np.mean(np.abs(intervals-period) < .06))
            estimate = 60 / period
            if confidence >= .75 and 40 <= estimate <= 200:
                bpm = round(estimate)
    peaks = [float(np.max(np.abs(chunk))) for chunk in np.array_split(samples, 64)]
    scale = max(peaks)
    note = "音高为信号估计，尚未判断调性。" if voiced else "未检测到稳定音高，可换一段更清晰的哼唱。"
    note += " 节奏为估计值，可供创作参考。" if bpm else "节奏不够稳定，暂不提供 BPM。"
    metadata = HummingMetadata(duration_sec=round(len(samples)/44100, 6), bpm=bpm, key=None,
        median_f0_hz=round(float(np.median(voiced)), 2) if voiced else None,
        attack_frames=_repeated_attacks(rms, pitch, len(samples)/44100),
        pitch_contour_hz=pitch, waveform_peaks=[round(p/scale, 4) for p in peaks],
        tempo_confidence=round(confidence, 3), analysis_note=note)
    return metadata, samples, 44100
