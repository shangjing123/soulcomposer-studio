"""Find rehearsal phrases from the separated song without uploading its vocals."""
from pathlib import Path
from difflib import SequenceMatcher
from functools import lru_cache

import numpy as np
from scipy.signal import resample_poly
from scipy.ndimage import uniform_filter1d

from .mandarin import _tokens
from .providers import ProviderUnavailable

_SR = 44100
_FPS = 50
_MODEL = Path(__file__).resolve().parents[3] / '.data' / 'ace' / 'paraformer'


def _phrases(audio):
    """Measure 20 ms envelopes. Join brief dips within syllables and keep long tails."""
    hop = _SR // _FPS
    frames = audio[:len(audio)//hop*hop].reshape(-1, hop)
    energy = np.sqrt(np.einsum('ij,ij->i', frames, frames)/hop)
    energy = uniform_filter1d(energy, 5)
    floor, peak = np.percentile(energy, (12, 90))
    threshold = min(.24*peak, max(.055*peak, 2.2*floor))
    voiced = np.flatnonzero(energy > max(threshold, .00025))
    islands = np.split(voiced, np.flatnonzero(np.diff(voiced) > .38*_FPS)+1)
    result = []
    for island in islands:
        if len(island) < .22*_FPS:
            continue
        start, end = int(island[0]), int(island[-1])+1
        # No timestamps in this local recognizer. Prefer a valley over an
        # arbitrary eight-second chop if one breath spans several lyric rows.
        while end-start > 9*_FPS:
            left, right = start+3*_FPS, min(end-2*_FPS, start+8*_FPS)
            distance = np.abs(np.arange(left, right)-start-5*_FPS)/_FPS
            split = left+int(np.argmin(energy[left:right]+.015*peak*distance))
            result.append((start/_FPS, split/_FPS))
            start = split
        result.append((start/_FPS, end/_FPS))
    return energy, result


def _decode(audio, intervals):
    """Local ASR supplies evidence only. Missing assets must never block playback."""
    if not all((_MODEL/name).is_file() for name in ('model.int8.onnx', 'tokens.txt')):
        return []
    try:
        import sherpa_onnx
        recognizer = sherpa_onnx.OfflineRecognizer.from_paraformer(
            paraformer=str(_MODEL/'model.int8.onnx'), tokens=str(_MODEL/'tokens.txt'),
            num_threads=1, provider='cpu')
        mono = resample_poly(audio, 160, 441).astype('float32', copy=False)
        result = []
        for start, end in intervals:
            clip = mono[max(0, round((start-.10)*16000)):round((end+.12)*16000)]
            stream = recognizer.create_stream()
            stream.accept_waveform(16000, .88*clip/max(.001, np.max(abs(clip))))
            recognizer.decode_stream(stream)
            result.append(stream.result.text)
        return result
    except (ImportError, OSError, RuntimeError, ValueError):
        return []


def _sounds(text):
    return tuple(sound for _, sound in _tokens(text))


def _match(rows, intervals, transcript, reprise):
    """Monotone alignment of whole phrases, allowing a breath within a sentence,
    two connected lines, or a skipped line. Do not force an absent reprise.
    """
    n, m = len(rows), len(intervals)
    written = [_sounds(line) for _, line in rows]
    heard = [_sounds(text) for text in transcript] if len(transcript) == m else [()] * m
    secs = sum(b-a for a, b in intervals) / n
    avg = sum(max(len(r), 1) for r in written) / n

    @lru_cache(maxsize=8192)
    def ratio(a, b):
        return SequenceMatcher(None, a, b, autojunk=False).ratio()

    # A one-to-one match is preferred unless the words or the length give
    # positive evidence that the singer joined lines or took an extra breath.
    score = [[-float('inf')]*(m+1) for _ in range(n+1)]
    path = [[None]*(m+1) for _ in range(n+1)]
    score[0][0] = 0.
    for i in range(n+1):
        for j in range(m+1):
            def offer(p, q, delta, confidence=0.):
                value = score[i][j]+delta
                if value > score[i+p][j+q]:
                    score[i+p][j+q] = value
                    path[i+p][j+q] = (i, j, confidence)

            if i < n:
                offer(1, 0, -1.25)
            if reprise and i == n-reprise:
                # A repeat is optional. Do not cut one rendition into two
                # when the voice detector finds only enough phrases for one.
                offer(reprise, 0, -.2)
            if j < m:
                offer(0, 1, -1.)
            for p, q in ((1,1), (1,2), (2,1), (1,3), (3,1)):
                if i+p > n or j+q > m:
                    continue
                start, end = intervals[j][0], intervals[j+q-1][1]
                if q > 1 and (end-start > 10 or any(
                        intervals[k][0]-intervals[k-1][1] > 1.5 for k in range(j+1, j+q))):
                    continue
                if p > 1 and (end-start < 1.25*p or rows[i][0] != rows[i+p-1][0]):
                    continue
                target = sum(written[i:i+p], ())
                text = sum(heard[j:j+q], ())
                match = ratio(target, text) if text else 0.
                if p > 1 and text:
                    # A single clearly recognized line must not pay for the
                    # missing neighbour (or for an absent final reprise).
                    hits = np.zeros(len(target), dtype=bool)
                    for block in SequenceMatcher(None, target, text, autojunk=False).get_matching_blocks():
                        hits[block.a:block.a+block.size] = True
                    ends = np.cumsum([0]+[len(w) for w in written[i:i+p]])
                    if any(hits[a:b].sum() < .25*(b-a) for a, b in zip(ends, ends[1:])):
                        continue
                length = secs*(.5*p+.5*len(target)/avg)
                mismatch = abs(end-start-length)/max(length, 1.)
                gain = (5*match-1.45)*p if text else 0.
                offer(p, q, gain-.35*min(2., mismatch)-.72*(p+q-2), match)
            if i < n and j+1 < m and heard[j] and heard[j+1]:
                # An immediate extra rendition of the same line needs its own take.
                match = min(ratio(written[i], heard[k]) for k in (j, j+1))
                if match >= .72:
                    offer(1, 2, 5*match-.95, -match)

    groups = []
    i, j = n, m
    while i or j:
        a, b, confidence = path[i][j]
        if a < i and b < j:
            if confidence < 0:
                groups.extend([(a, i, k, k+1, -confidence) for k in (j-1, b)])
            else:
                groups.append((a, i, b, j, confidence))
        i, j = a, b
    return groups[::-1]


def _windows(rows, groups, intervals, energy):
    windows = []
    for a, i, b, j, confidence in groups:
        start, end = intervals[b][0], intervals[j-1][1]
        lengths = [max(2, len(_sounds(line))) for _, line in rows[a:i]]
        edges = [start]
        for frac in np.cumsum(lengths)[:-1]/sum(lengths):
            center = round((start+(end-start)*frac)*_FPS)
            radius = min(28, round(.2*_FPS*(end-start)/len(lengths)))
            candidates = np.arange(max(round((edges[-1]+.55)*_FPS), center-radius),
                                   min(round((end-.55)*_FPS), center+radius+1))
            if len(candidates):
                weighted = energy[candidates]*(1+.02*abs(candidates-center))
                edges.append(float(candidates[weighted.argmin()])/_FPS)
            else:
                edges.append(edges[-1]+(end-edges[-1])/(len(lengths)-len(edges)+1))
        for (section, text), left, right in zip(rows[a:i], edges, edges[1:]+[end]):
            windows.append((section, text, left, right, confidence))
    return windows


def locate(vocals, verse: list[str], chorus: list[str], bridge: list[str] | None = None, *, sections=None) -> dict:
    """Return playback windows in seconds, with absolute times on the full song."""
    if vocals.ndim != 2 or len(vocals) < 30*_SR or not np.isfinite(vocals).all():
        raise ProviderUnavailable('没有读到可供跟唱的完整音频。')
    audio = vocals.mean(axis=1, dtype=np.float32)
    duration = len(audio)/_SR
    energy, intervals = _phrases(audio)
    sections = sections or [('verse', verse), ('chorus', chorus), ('bridge', bridge or []), ('chorus', chorus)]
    rows = [('chorus' if kind == 'final_chorus' else kind, line)
            for kind, lines in sections for line in lines if line.strip()]
    if not rows or sum(end-start for start, end in intervals) < 2:
        raise ProviderUnavailable('没有听清歌曲中的示范人声，暂时无法逐句练唱。')
    # A unique closing verse or outro is not an optional repeat.
    reprise = len(sections[-1][1]) if sections[-1] in sections[:-1] else 0
    groups = _match(rows, intervals, _decode(audio, intervals), reprise)
    windows = _windows(rows, groups, intervals, energy)
    cues = []
    for k, (section, text, start, end, _) in enumerate(windows):
        # Keep a little room for inhalation and release without crossing a neighbour.
        left = (windows[k-1][3]+start)/2 if k else 0.
        right = (end+windows[k+1][2])/2 if k+1 < len(windows) else duration
        cues.append(dict(text=text, section=section,
                         start=round(max(left, start-.45), 3),
                         end=round(min(right, end+.55), 3)))
    if not cues:
        raise ProviderUnavailable('暂时没有找到可跟唱的乐句。')
    choruses = [w for w in windows if w[0]=='chorus']
    focus = next((w for w in choruses if w[4] >= .48), (choruses or windows)[0])
    offset = max(0., min(duration-30., focus[2]-1.5))
    approximate = any(i-a != 1 or confidence < .7 for a, i, _, _, confidence in groups)
    # Timing for a joined line may be approximate even when its chorus is well recognized.
    verified = sum(w[4] >= .48 for w in choruses) >= max(1, len(choruses)/2)
    return dict(offset=round(offset, 3), cues=cues, approximate=approximate, unverified_chorus=not verified)


def _transition(full, bed, boundary):
    """Find a 200 ms vocal lull near a cue, returning its centre in samples."""
    hop = _SR // 100
    first = max(0, round(boundary*_SR)-55*hop)
    last = min(len(full), first+110*hop)
    frames = (last-first)//hop
    if frames < 20:
        return round(boundary*_SR)
    span = slice(first, first+frames*hop)
    voice = (full[span]-bed[span]).reshape(frames, -1)
    power = np.einsum('ij,ij->i', voice, voice)
    cost = np.convolve(power, np.ones(20)/20, mode='valid')
    centers = first+(np.arange(len(cost))+10)*hop
    # Equally quiet gaps should favour the one nearest the labelled breath.
    cost += (.03*np.max(power)+1e-12)*((centers/_SR-boundary)/.45)**2
    return int(centers[cost.argmin()])


def preview(full: np.ndarray, bed: np.ndarray, timing: dict) -> tuple[np.ndarray, float]:
    """Frame one refrain with the original instruments, keeping the master untouched.

    Both inputs share the unmastered gain and clock. An unreliable section map
    keeps the original excerpt rather than suppressing part of the performance.
    """
    size = 30*_SR
    if len(full) < size or full.shape != bed.shape:
        raise ProviderUnavailable('没有足够的同长度音轨用于截取副歌。')
    cues = timing.get('cues', [])
    offset = timing.get('offset', 0.)
    choruses = [k for k, row in enumerate(cues) if row['section'] == 'chorus']
    bounds = None
    if choruses and not timing.get("unverified_chorus",False):
        # Start with the chorus occurrence that locate() recognized, including
        # earlier words in the same refrain if the opening line was uncertain.
        first = min(choruses, key=lambda k: abs(cues[k]['start']-offset-1.5))
        while (first and cues[first-1]['section'] == 'chorus' and
               cues[first]['start']-cues[first-1]['end'] < 5):
            first -= 1
        left = cues[first]['start']
        last = first
        while last+1 < len(cues) and cues[last+1]['section'] == 'chorus':
            row = cues[last+1]
            if row['end']-left > 29.7 or row['start']-cues[last]['end'] >= 5:
                break
            last += 1
        right = cues[last]['end']
        if 16 <= right-left <= 29.7:
            # Spread spare time between pickup and release. Do not expose the
            # previous word just to fill a fixed 30-second presentation window.
            offset = left-.45*(30-(right-left))
            prev = cues[first-1]['end'] if first else left-.6
            after = cues[last+1]['start'] if last+1 < len(cues) else right+.6
            bounds = (left-min(.3, (left-prev)/2), right+min(.3, (after-right)/2))
    start = min(len(full)-size, max(0, round(offset*_SR)))
    clip = full[start:start+size].copy()
    if bounds:
        # Crossfade only the vocal difference. The bed keeps its phase and
        # gain throughout, including in the middle of the transition.
        half = _SR//10
        for entering, boundary in zip((True, False), bounds):
            edge = _transition(full, bed, boundary)-start
            a, b = (0, min(size, edge+half)) if entering else (max(0, edge-half), size)
            if b <= a:
                continue
            phase = np.clip((np.arange(a,b)-edge+half)/(2*half), 0, 1)
            mask = .5+.5*np.cos(np.pi*phase)
            if not entering:
                mask = 1-mask
            clip[a:b] += (bed[start+a:start+b]-clip[a:b])*mask[:, None]
    for edge, n in ((clip, _SR//10), (clip[::-1], _SR*3//4)):
        edge[:n] *= (.5-.5*np.cos(np.linspace(0, np.pi, n)))[:, None]
    return clip, start/_SR
