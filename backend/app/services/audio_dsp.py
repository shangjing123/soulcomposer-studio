"""Phase 1 reference mastering; recorded-vocal correction is a Phase 4 service."""
from pathlib import Path
import numpy as np
import pyloudnorm as pyln
import soundfile as sf
from scipy.signal import resample_poly

SAMPLE_RATE = 44100
TARGET_LUFS = -14.0
MAX_TRUE_PEAK_DBTP = -1.0


def true_peak_dbtp(samples: np.ndarray) -> float:
    """4× oversampled estimate with overlap. This is not a certified hardware meter."""
    peak = 0.0
    for start in range(0, len(samples), SAMPLE_RATE * 4):
        chunk = samples[max(0, start - 256):min(len(samples), start + SAMPLE_RATE * 4 + 256)]
        peak = max(peak, float(np.max(np.abs(resample_poly(chunk, 4, 1, axis=0)))))
    return float(20 * np.log10(max(peak, 1e-12)))


def master_audio(samples: np.ndarray) -> np.ndarray:
    data = np.asarray(samples, dtype=np.float64)
    if data.ndim != 2 or data.shape[1] != 2 or len(data) < SAMPLE_RATE:
        raise ValueError("母带输入必须为至少一秒的双声道音频")
    if not np.all(np.isfinite(data)) or np.max(np.abs(data)) < 1e-8:
        raise ValueError("不能对静音或非有限音频生成母带")
    data = data / max(float(np.max(np.abs(data))), 1e-8)
    meter = pyln.Meter(SAMPLE_RATE)
    for _ in range(12):
        loudness = meter.integrated_loudness(data)
        if not np.isfinite(loudness):
            raise ValueError("无法测量音频的集成响度")
        normalized = data * 10 ** ((TARGET_LUFS - loudness) / 20)
        if true_peak_dbtp(normalized) <= MAX_TRUE_PEAK_DBTP - 0.03:
            return normalized.astype(np.float32)
        # Gentle saturation lowers crest factor before re-measuring, rather than
        # reducing gain after normalization and falsely claiming -14 LUFS.
        data = np.tanh(data * 1.25)
    raise ValueError("无法同时满足响度和真峰值，请调整混音动态")


def write_pcm24(path: Path, samples: np.ndarray) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, samples, SAMPLE_RATE, format="WAV", subtype="PCM_24")
    return path


def audio_metrics(path: Path) -> dict:
    info = sf.info(path)
    samples, rate = sf.read(path, always_2d=True, dtype="float32")
    if rate != SAMPLE_RATE or not np.all(np.isfinite(samples)):
        raise ValueError("音频采样率错误或包含非有限采样值")
    return {
        "sample_rate": rate, "subtype": info.subtype, "channels": info.channels,
        "frames": info.frames, "duration_sec": info.duration,
        "integrated_lufs": float(pyln.Meter(rate).integrated_loudness(samples)),
        "true_peak_dbtp": true_peak_dbtp(samples),
    }
