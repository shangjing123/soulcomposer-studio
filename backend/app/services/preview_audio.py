"""Optional mobile derivatives. Only the WAV is used for music production."""
import json
import logging
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import av
import numpy as np
import soundfile as sf

_RATE = 44100
_FRAMES = 30 * _RATE
_BARS = 76
_TIME_BASE = Fraction(1, _RATE)
_LOG = logging.getLogger("uvicorn.error")


def _encode(source: sf.SoundFile, target: Path, frames: int = _FRAMES) -> list[int]:
    heights = []
    with av.open(str(target), "w", format="mp4", options={"movflags": "+faststart"}) as output:
        stream = output.add_stream("aac", rate=_RATE)
        stream.cctx.layout = "stereo"
        stream.cctx.bit_rate = 192000
        for i in range(_BARS):
            start = i * frames // _BARS
            count = (i + 1) * frames // _BARS - start
            block = source.read(count, dtype="float32")
            if len(block) != count or not np.isfinite(block).all():
                raise ValueError("Incomplete PCM")
            heights.append(float(np.max(np.abs(block))))
            frame = av.AudioFrame.from_ndarray(block.T.copy(), format="fltp", layout="stereo")
            frame.sample_rate = _RATE
            frame.time_base = _TIME_BASE
            frame.pts = start
            for packet in stream.encode(frame):
                output.mux(packet)
        for packet in stream.encode(None):
            output.mux(packet)
    scale = max(heights) or 1
    return [round(98 * h / scale) for h in heights]


def save_preview(path: Path) -> None:
    """Publish the readiness marker last. A codec failure must never lose a take."""
    if path.name not in ("hook_ver_a.wav", "hook_ver_b.wav") or path.is_symlink():
        return
    marker = path.with_suffix(".preview.json")
    try:
        marker.unlink(missing_ok=True)
        with sf.SoundFile(path) as source, TemporaryDirectory(dir=path.parent) as temp:
            if (source.format, source.samplerate, source.channels, source.frames) != ("WAV", _RATE, 2, _FRAMES):
                return
            audio = Path(temp) / "preview.m4a"
            peaks = _encode(source, audio)
            with av.open(str(audio)) as media:
                stream = media.streams.audio[0]
                if stream.duration * stream.time_base != 30 or media.duration != 30 * av.time_base:
                    raise ValueError("AAC duration mismatch")
            metadata = Path(temp) / "preview.json"
            metadata.write_text(json.dumps({"m4a": True, "peaks": peaks}), encoding="utf-8")
            audio.replace(path.with_suffix(".m4a"))
            metadata.replace(marker)
    except Exception as exc:
        _LOG.warning("Mobile preview unavailable (%s), keeping WAV", type(exc).__name__)
