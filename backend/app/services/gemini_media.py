"""Time-locked Lyria 4 arrangements, Lyria full songs and Gemini cover art."""
from io import BytesIO
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from scipy.signal import resample_poly
import soundfile as sf

from . import stem_separator
from .band import performance
from .audio_dsp import master_audio, SAMPLE_RATE as SR
from .music_direction import note_name
from .phrase_score import compose_hook
from .gemini_lyrics import guard_media
from .mandarin import prepare_lines
from .providers import ProviderUnavailable

ARRANGEMENTS = {
    'ver_a': 'Intimate fingerpicked guitar, close dry voice, spacious pauses and a quiet pulse.',
    'ver_b': 'Warm sustained cello and piano, brushed drums, a rising chorus with open harmonies.',
}

# Only strip seed instructions written by music_direction.brief and GeminiLyrics.
# The selected instrumental score supersedes them when the song is expanded.
_DRAFT_SEED = re.compile(
    r" (?:Develop an original chorus from this contour \(beats\): [A-G0-9 #().-]+\. Vary the cadence\."
    r"|Chorus motif: [A-G0-9 #b]+\.)"
)


def decode_music(raw):
    with sf.SoundFile(BytesIO(raw)) as f:
        if (f.format not in ('MP3', 'WAV', 'WAVEX', 'FLAC') or f.channels not in (1,2)
                or not 16000 <= f.samplerate <= 96000 or f.frames > 211 * f.samplerate):
            raise ValueError
        rate = f.samplerate
        samples = f.read(dtype='float32', always_2d=True)
    if not np.isfinite(samples).all() or samples.std() < 1e-5:
        raise ValueError
    if samples.shape[1] == 1:
        samples = np.repeat(samples, 2, axis=1)
    if rate != SR:
        div = math.gcd(rate,SR)
        samples = resample_poly(samples, SR//div, rate//div, axis=0)
    if not 150*SR <= len(samples) <= 210*SR:
        raise ProviderUnavailable('Lyria 全曲超出 150–210 秒范围，未截断或拉长歌曲。重试会重新生成全曲。')
    return samples


def _selected_motif(client, variant):
    """Estimate the leading sung notes of the chosen clip as a hint, never as an exact continuation."""
    from .jobs import owned_media
    from .vocal_dsp import _pitch_track
    p = client.project
    url = next(item['hook_audio_url'] for item in p['hook_versions'] if item['version_id']==variant)
    clip, sr = sf.read(owned_media(url,p['project_id'],client.settings),dtype='float32',always_2d=True)
    if sr != SR or clip.shape != (30*SR,2):
        raise ProviderUnavailable('所选的副歌文件不完整，请重新生成试听')
    vocal,_ = stem_separator.separate(clip)
    _, frequencies = _pitch_track(vocal.mean(axis=1))
    notes = []
    for window in np.array_split(frequencies, 120):
        hz = window[np.isfinite(window)]
        if len(hz) >= 9:
            midi = round(69+12*math.log2(float(np.median(hz))/440))
            name = 'C C# D D# E F F# G G# A A# B'.split()[midi%12]+str(midi//12-1)
            if not notes or name != notes[-1]:
                notes.append(name)
    return ' '.join(notes[:24]) if len(notes) >= 4 else ''


class GeminiMusic:
    arrangement_source = "lyria-4"
    def __init__(self, client):
        self.client = client

    def _song(self, bp, variant):
        # Expansion is a separate paid request after the instrumental previews.
        project = self.client.project
        selected = next((v for v in project.get("hook_versions", []) if v["version_id"] == variant), None)
        if not selected:
            raise ProviderUnavailable("请先选择已经生成的副歌。")
        instrumental = selected.get("instrumental") is True
        stem_separator.load_model()
        direction = ARRANGEMENTS[variant]
        if bp.direction and bp.direction.band:
            band = bp.direction.band
            direction = performance(band.a if variant == "ver_a" else band.b, clip=False)
        elif bp.direction and instrumental:
            direction = ("Keep the chosen instrumentation sparse with an intimate lead."
                         if variant == "ver_a" else
                         "Keep the selected groove and melody, build up the backing at each chorus.")
        elif bp.direction:
            direction = ("Keep the chosen instrumentation sparse, close dry voice. Follow the phrase rhythm closely."
                         if variant == "ver_a" else
                         "Keep the chosen groove and opening contour, add bass, layered harmony and a new closing phrase.")
        brief = bp.music_generation_prompt
        if instrumental:
            # Replace the draft seed with the score that was actually heard, rests included.
            if selected.get("arrangement_source") == self.arrangement_source:
                from .locked_score import locked_score
                score = locked_score(bp, project)
            else:
                score = compose_hook(bp, variant)
            notes = " ".join(f"{note_name(n.midi)}@{n.start_sec:.2f}/{n.end_sec-n.start_sec:.2f}"
                             for n in score.notes)
            brief = _DRAFT_SEED.sub("", brief)
            direction += (" Follow the selected instrumental chorus melody for the vocal. "
                          "Each note is pitch@onset/duration in seconds relative to the chorus: " + notes + ".")
        else:
            # Prior releases stored a sung demo, not a deterministic score.
            notes = _selected_motif(self.client, variant)
            if notes:
                direction += ' Follow the selected chorus vocal contour, approximately: ' + notes + '.'
        length = '完整歌曲时长约 3 分钟，目标 180 秒。保留副歌的旋律主题和编配。'
        lyrics = '\n'.join('[' + s.section_type + ']\n' + prepare_lines([line.text for line in s.lines])
                           for s in bp.lyrics_structured)
        guard_media(brief+'\n'+lyrics, project['inspiration'])
        prompt = (f'用标准普通话演唱原创歌曲，使用自然的独唱人声。{length}严格按下方歌词唱，不增删或改写歌词。'
                  '字头清楚，韵母自然延长，收好鼻韵尾。以词组换气，不吞否定词，尾字唱完再落伴奏。'
                  f'\n{brief}\n{direction}\n\n歌词\n{lyrics}')
        body = {'model':'lyria-3.5', 'input':prompt, 'response_format':{'type':'audio','mime_type':'audio/wav'}}
        return self.client.media(body,'audio',decode_music)

    def generate_hook(self, directory: Path, variant: str, bpm: float, *, blueprint):
        from .cloud_arrangement import render_arranged
        return render_arranged(self.client, directory, blueprint, variant)

    def generate_full(self, directory: Path, variant: str, bpm: float, duration_sec: float, *, blueprint):
        mix = master_audio(self._song(blueprint,variant))
        return stem_separator.save_tracks(directory, mix)


def _image(raw):
    with Image.open(BytesIO(raw)) as image:
        if (image.format not in ('JPEG','PNG','WEBP') or min(image.size)<512
                or max(image.size)>4096 or abs(image.width/image.height-1) > .05):
            raise ValueError
        return ImageOps.fit(image.convert('RGB'), (3000,3000), Image.Resampling.LANCZOS)


class GeminiCover:
    def __init__(self,client):
        self.client=client

    def generate(self,directory: Path,*,prompt: str,theme: str='amber-night',redraw: bool=False):
        p = self.client.project
        guard_media(prompt,p['inspiration'])
        mood = {'amber-night':'Warm amber night', 'blue-rain':'Rainy blue dusk',
                'sepia-road':'Sepia memories of the road'}[theme]
        body = {'model':'gemini-3.1-flash-lite-image',
                'input':f'{prompt} {mood}. One edge-to-edge square scene. No text, writing, labels, letters, logos or watermarks.',
                'response_format':{'type':'image','mime_type':'image/png','aspect_ratio':'1:1','image_size':'1K'}}
        base = self.client.media(body,'image',_image,revision=p.get('editor_revision') if redraw else None)
        paths = []
        for i,colors in enumerate([None] if redraw else [None,('#0e2430','#ffdfad'),('#241518','#f9c78e')],1):
            picture = base
            if colors:
                toned = ImageOps.colorize(ImageOps.grayscale(base),*colors)
                picture = Image.blend(base,toned,.70)
            path = directory / f'cover_{i}.jpg'
            picture.save(path,'JPEG',quality=95,subsampling=0)
            paths.append(path)
        return paths
