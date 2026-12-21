"""Local Hybrid Demucs inference. No cloud voice uploads or second song generation."""
from functools import lru_cache
from threading import Lock

import numpy as np

from .audio_dsp import SAMPLE_RATE as SR
from .providers import ProviderUnavailable

_inference = Lock()
_loading = Lock()


def load_model():
    # lru_cache alone permits two cold concurrent misses for the two takes.
    with _loading:
        return _load_model()


@lru_cache(maxsize=1)
def _load_model():
    try:
        from torchaudio.pipelines import HDEMUCS_HIGH_MUSDB_PLUS as bundle
        model = bundle.get_model()
        if bundle.sample_rate != SR or 'vocals' not in model.sources:
            raise ValueError
        return model
    except Exception:
        raise ProviderUnavailable('本地分轨模型未就绪，请先运行 scripts/gemini_setup.py --prepare') from None


def separate(mix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Blend overlapping windows before forming the complementary bed."""
    model = load_model()
    import torch
    size, overlap = SR * 5, SR // 2
    n = len(mix)
    ramp = np.linspace(0, 1, overlap, dtype=np.float32)[:,None]
    mean, scale = float(mix.mean()), float(mix.std())
    if scale < 1e-6:
        raise ProviderUnavailable('歌曲没有足够的有效音频用于分轨')
    vocals = np.zeros_like(mix)
    with _inference, torch.inference_mode():
        for start in range(0, n, size-overlap):
            end = min(start+size, n)
            block = (mix[start:end] - mean) / scale
            if len(block) < size:
                block = np.pad(block, ((0,size-len(block)),(0,0)))
            x = torch.from_numpy(block.T.copy())[None]
            prediction = model(x)[0, model.sources.index('vocals'), :, :end-start].numpy().T.copy()
            prediction *= scale
            if start:
                prediction[:overlap] *= ramp
                vocals[start:start+overlap] *= 1-ramp
            vocals[start:end] += prediction
            if end == n:
                break
    return vocals, mix - vocals


def save_tracks(directory, mix, *, score=None):
    from .audio_dsp import write_pcm24
    vocal,bed = separate(mix)
    if score is not None:
        start, backing, melody, blend = score
        part = slice(start, start+len(melody))
        # Match both clean stems to the mastered segment using a single gain.
        # Reject a stale score, e.g. a preview from a different sampler release.
        source = backing+melody
        scale = float(np.mean(source*mix[part]) / max(1e-10, np.mean(source**2)))
        residual = float(np.std(mix[part]-scale*source))
        if scale <= 0 or residual > .35*float(mix[part].std()):
            raise ProviderUnavailable("所选副歌与当前乐谱不匹配，请重新编曲后再展开。")
        vocal[part] += blend*(scale*melody-vocal[part])
        bed[part] += blend*(scale*backing-bed[part])
    if any(track.shape != mix.shape or not np.isfinite(track).all() or track.std() < 1e-5
           for track in (vocal,bed)):
        raise ProviderUnavailable('未能分离出有效的导唱与伴奏，请检查歌曲后重试')
    gain = .999 / max(.999,float(np.abs(vocal).max()),float(np.abs(bed).max()))
    return {'full_mix':write_pcm24(directory/'full_mix.wav',mix),
            'guide_vocal':write_pcm24(directory/'guide_vocal.wav',vocal*gain),
            'instrumental':write_pcm24(directory/'instrumental.wav',bed*gain)}
