"""Last-resort mobile voice memo decoder. Never accept a URL or open a playlist."""
import io
import av
import numpy as np
import soundfile as sf


def _container(raw: bytes) -> str:
    if raw[4:8] == b'ftyp':
        return 'mov'
    if raw[:2] in (b'\xff\xf1', b'\xff\xf9'):
        return 'aac'
    for magic, fmt in ((b'caff','caf'), (b'#!AMR','amr'), (b'OggS','ogg'),
                       (b'\x1aE\xdf\xa3','matroska'), (b'fLaC','flac'),
                       (b'RIFF','wav'), (b'ID3','mp3'), (b'\xff\xfb','mp3')):
        if raw.startswith(magic):
            return fmt
    raise ValueError("未识别录音格式，请从系统录音机导出 M4A 或 WAV。")


def decode_mobile_audio(raw: bytes) -> bytes:
    fmt = _container(raw)
    frames = []
    count = 0
    limit = 15 * 44100
    try:
        with av.open(io.BytesIO(raw), format=fmt, options={'protocol_whitelist':'pipe'}) as media:
            if media.streams.video or len(media.streams.audio) != 1:
                raise ValueError("只支持纯音频，请从录音机导出 M4A 或 WAV 文件。")
            stream = media.streams.audio[0]
            ctx = stream.codec_context
            if not 1 <= ctx.channels <= 8 or not 8000 <= ctx.sample_rate <= 192000:
                raise ValueError("录音采样率或声道数异常，请导出为普通单声道录音。")
            convert = av.AudioResampler(format='s16', layout='mono', rate=44100)
            for frame in media.decode(stream):
                for part in convert.resample(frame):
                    frames.append(part.to_ndarray().ravel())
                    count += part.samples
                if count >= limit:
                    break
            if count < limit:
                frames.extend(f.to_ndarray().ravel() for f in convert.resample(None))
    except (av.FFmpegError, OSError, OverflowError) as exc:
        raise ValueError("录音解码失败，请改用 M4A 或 WAV 文件。") from exc
    if not frames:
        raise ValueError("没有读到声音，请检查录音。")
    out = io.BytesIO()
    sf.write(out, np.concatenate(frames)[:limit], 44100, format='WAV', subtype='PCM_16')
    return out.getvalue()
