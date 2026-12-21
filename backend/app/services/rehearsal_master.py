"""Master a committed full-length mono take. Browser already applied device delay."""
from pathlib import Path
import numpy as np
import soundfile as sf

from .vocal_dsp import SR, mix_vocal_take

NOTES = "C C# D D# E F F# G G# A A# B".split()


def shifted_key(base: str, semitones: int) -> str:
    if type(semitones) is not int or not -6 <= semitones <= 6:
        raise ValueError("移调范围为上下六个半音")
    note, mode = base.split()
    return NOTES[(NOTES.index(note) + semitones) % 12] + ' ' + mode


def make_master(pcm: np.ndarray, bed: Path, output: Path, cues: list, key: str, strength: float) -> dict:
    info = sf.info(bed)
    if (info.samplerate != SR or info.channels != 2 or pcm.shape != (info.frames,)
            or not np.isfinite(pcm).all() or np.abs(pcm).max() > 4):
        raise ValueError('录音和伴奏长度或格式不一致，请重新打开草稿。')
    for idx, cue in enumerate(cues):
        region = pcm[round(cue["start"] * SR):round(cue["end"] * SR)]
        if not len(region) or np.std(region) < .0001:
            raise ValueError(f'第 {idx+1} 句没有收到声音，请补录这一句。')
    output.mkdir(parents=True, exist_ok=True)
    raw = output / 'raw.wav'
    try:
        sf.write(raw, pcm, SR, subtype="FLOAT")
        result = mix_vocal_take(raw, bed, output, key=key, mode='full_song', start_sec=0,
                                duration_sec=info.frames/SR, pitch_correction_strength=strength)
    finally:
        raw.unlink(missing_ok=True)
    metrics = result['metrics']
    if (abs(metrics['integrated_lufs']+14)>.1 or metrics['true_peak_dbtp'] > -1 or
            metrics['frames'] != len(pcm)):
        raise ValueError('母带电平或时长校验失败，请重试。')
    for slug, field in [('master','master_path'),('vocal','processed_vocal_path'),('bed','instrumental_path')]:
        path=Path(result[field])
        check=sf.info(path)
        if (check.frames, check.samplerate, check.channels, check.subtype)!=(len(pcm),SR,2,'PCM_24'):
            raise ValueError("成品分轨校验失败，请重试。")
        path.replace(output / f'{slug}.wav')
    return {'key':key, 'strength':strength, 'regions':result['processing']['corrected_regions'],
            'frames':info.frames,'lufs':metrics['integrated_lufs'], 'peak':metrics['true_peak_dbtp']}


def check_leak(dry, guide, bed, cues):
    """Flag waveform matches, never subtract the reference from the recording."""
    from scipy.signal import correlate, resample_poly
    warnings=[]
    for i,line in enumerate(cues):
        l,r=round(line['start']*SR),round(line['end']*SR)
        ref=guide[l:r]
        music=bed[l:r]
        scale=np.dot(music,ref)/max(1e-9,np.dot(music,music))
        voice=ref-music*scale
        if np.std(voice)<.006:
            continue
        # Compare transients over a small latency range. A singer on the same
        # note need not be leaking the guide, so ignore narrowband matching.
        x,y=np.diff(resample_poly(np.stack([dry[l:r],voice]),1,5,axis=1),axis=1)
        norm=np.linalg.norm(x)*np.linalg.norm(y)
        if norm<=1e-8:
            continue
        mid=len(x)-1
        margin=min(SR//12,mid//3)
        corr=abs(correlate(x,y,method='fft')[mid-margin:mid+margin])/norm
        if np.max(corr)>.25 and np.max(corr)>8*np.mean(corr):
            warnings.append(i+1)
    return warnings
