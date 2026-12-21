"""Local, approximate lyric coverage. No prompt or expected words are sent to ASR."""
import re
from difflib import SequenceMatcher

import numpy as np
from pypinyin import lazy_pinyin
from scipy.signal import resample_poly

from .providers import ProviderUnavailable
from .mandarin import VocalGrade, grade, prepare_lines


def syllables(text):
    # Traditional and simplified, or ASR homophones, can still sound the same.
    return lazy_pinyin(re.sub(r"[^\u3400-\u9fff]", "", text))


def coverage(lyrics, transcript):
    target = syllables(lyrics)
    heard = syllables(transcript)
    if not target:
        target = re.findall(r"[a-z]+", lyrics.lower())
        heard = re.findall(r"[a-z]+", transcript.lower())
    if not target:
        return 0.
    matches = SequenceMatcher(None, target, heard, autojunk=False).get_matching_blocks()
    if max(block.size for block in matches) < min(3,len(target)):
        return 0.
    return sum(block.size for block in matches)/len(target)


def ending_score(lyrics, transcript):
    """Score the last sung line separately. A missing final word can reverse its meaning."""
    return grade(lyrics.splitlines(), transcript).ending_score


def active_seconds(samples):
    """Count 250 ms windows with audible material relative to the clip loudness."""
    levels = samples.reshape(120,-1).std(axis=1)
    return np.count_nonzero(levels > np.std(samples)*.083)/4


def transcribe(samples, model_path):
    if not model_path.is_file():
        raise ProviderUnavailable("缺少本机演唱检查模型，请核对 ACE-Step 安装。")
    try:
        from pywhispercpp.model import Model
        model = Model(str(model_path.resolve()), language="zh", n_threads=4, print_progress=False,
                      print_realtime=False, print_timestamps=False, redirect_whispercpp_logs_to=None)
        mono = resample_poly(samples.mean(axis=1), 160, 441)
        return [(s.t0/100, s.t1/100, s.text) for s in model.transcribe(mono,no_context=True)]
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        raise ProviderUnavailable("本机演唱检查未完成，请检查语音识别依赖。") from exc


def contour_similarity(direction, samples):
    """Rank sung candidates by a coarse, transposition-invariant pitch trace."""
    from .vocal_dsp import _pitch_track
    from .stem_separator import separate

    vocal, _ = separate(samples)
    _, hz = _pitch_track(vocal.mean(axis=1))
    pitched = hz[np.isfinite(hz)]
    if len(pitched) < 40:
        return 0.
    # Compare a phrase as well as a full statement. Remove octave slips and
    # avoid rewarding a coincidental absolute key match.
    source = np.repeat(direction.motif, np.maximum(1,np.rint(np.array(direction.beats)*4).astype(int)))
    def trace(pitch):
        bins = np.array([np.median(part) for part in np.array_split(pitch, min(len(pitch),16))])
        bins = np.interp(np.linspace(0,1,16),np.linspace(0,1,len(bins)),bins)
        bins = np.clip(bins-np.median(bins),-5,5)
        return bins/max(np.linalg.norm(bins),.01)
    target = trace(source)
    melody = 12*np.log2(pitched)
    return max(float(trace(melody[:round(len(melody)*portion)]) @ target) for portion in (.5, .75, 1.))


def second_opinion(samples, folder):
    """Independent short-window decoding. Long mixed-music inputs truncate at a breath."""
    try:
        import sherpa_onnx
        recognizer = sherpa_onnx.OfflineRecognizer.from_paraformer(
            paraformer=str(folder/"model.int8.onnx"), tokens=str(folder/"tokens.txt"),
            num_threads=1, provider="cpu")
        mono = resample_poly(samples.mean(axis=1), 160, 441).astype("float32", copy=False)
        # Use the centre for this second opinion only. Suppress panned
        # instruments without modifying the performance delivered to listeners.
        from scipy.signal import stft, istft, sosfilt, butter
        side = resample_poly((samples[:,0]-samples[:,1])*.5, 160, 441)
        _, _, center = stft(mono,fs=16000,nperseg=1024,noverlap=768)
        _, _, ambience = stft(side,fs=16000,nperseg=1024,noverlap=768)
        mask = abs(center)**2 / (abs(center)**2 + 3*abs(ambience)**2 + 1e-9)
        _, focused = istft(center*mask,fs=16000,nperseg=1024,noverlap=768)
        filtered = sosfilt(butter(2,160,fs=16000,btype="highpass",output="sos"),focused)
        mono = np.asarray(filtered[:len(mono)]*.9 / max(1e-6,abs(filtered).max()),dtype=np.float32)
        window = 8*16000
        text = []
        for start in range(0,len(mono),window):
            stream = recognizer.create_stream()
            stream.accept_waveform(16000,mono[start:start+window])
            recognizer.decode_stream(stream)
            text.append(stream.result.text)
        return " ".join(text)
    except (ImportError, OSError, ValueError, RuntimeError):
        return ""
