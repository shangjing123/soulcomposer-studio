"""Direct, time-locked instrumental arrangement. Never upload the recording or words."""
import base64
from io import BytesIO
import math
import re

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

from .audio_dsp import SAMPLE_RATE as SR, master_audio, write_pcm24
from .band import STYLES_EN, performance
from .instrumental_hook import play_score, _palette
from .locked_score import locked_score
from .providers import ProviderUnavailable

MODEL = "lyria-4"
FRAMES = 30 * SR


def arrange_request(bp, variant, guide, score):
    """An instrument-only performance is the sole audio input, shared across A and B."""
    plan = bp.direction
    key = bp.persona_diagnosis.recommended_key
    if not re.fullmatch(r"[A-G][b#]? (Major|Minor)", key):
        raise ProviderUnavailable("请使用有效调性重新编曲。")
    band = plan.band if plan and plan.band else _palette(plan.instrument if plan else "folk")
    take = band.a if variant == "ver_a" else band.b
    genre = STYLES_EN.get(plan.genre if plan else "", "acoustic folk")
    palette = performance(take).replace("behind the solo vocal", "in the backing track")
    character = ("Find an intimate pocket, moving inner voices, soft syncopation and warm inversions. "
                 "Let the first phrase breathe, then give the returning refrain more weight."
                 if variant == "ver_a" else
                 "Play with a relaxed backbeat, a flowing low register and a rising counterline between phrases. "
                 "Push into the refrain, then pull away to let the last chord ring.")
    bars = " | ".join(score.chord_names(key))
    text = (
        "Direct arrangement of this uploaded instrumental sketch. Keep its exact 30 second timeline, "
        "downbeat, phrase boundaries, pitches and harmony. Build an original live band arrangement around it. "
        "Return ONLY the new instrumental backing stem, with the guide melody muted. "
        "Leave the center open for the original melody which will be mixed back separately. "
        "No voices, singing, spoken words, vocal pads, choir or humming. No new lead tune. "
        f"Bittersweet {genre} chorus, {key}, 4/4, {score.bpm:g} BPM. Start on the first beat, no intro. "
        f"Chord roots and qualities, one per bar: {bars}. "
        f"{palette} {character} Listen and respond as an ensemble, no repeated stock loops. "
        "Resolve in the last two seconds, natural decay by 00:30. Strictly instrumental."
    )
    # Use only the synthesised musical reference. Do not read project audio URLs.
    ref = resample_poly(guide.mean(axis=1), 80, 147)
    ref *= .82 / max(1.e-6, float(np.max(np.abs(ref))))
    stream = BytesIO()
    sf.write(stream, ref, 24000, format="WAV", subtype="PCM_16")
    return {"model": MODEL, "input": [
        {"type": "text", "text": text},
        {"type": "audio", "mime_type": "audio/wav", "data": base64.b64encode(stream.getvalue()).decode("ascii")}],
        "response_format": {"type": "audio", "mime_type": "audio/wav"}}


def decode_arrangement(raw):
    with sf.SoundFile(BytesIO(raw)) as f:
        if (f.format not in ("WAV","WAVEX","FLAC","MP3") or f.channels != 2
                or not 24000 <= f.samplerate <= 96000 or abs(f.frames/f.samplerate-30) > .25):
            raise ProviderUnavailable("云端编曲未保持 30 秒时间线，已拦下这版。")
        rate = f.samplerate
        bed = f.read(dtype="float32", always_2d=True)
    if not np.isfinite(bed).all() or bed.std() < 1.e-5:
        raise ProviderUnavailable("云端未返回有效伴奏。")
    if rate != SR:
        factor = math.gcd(rate, SR)
        bed = resample_poly(bed, SR//factor, rate//factor, axis=0)
    return np.pad(bed[:FRAMES], ((0, max(0, FRAMES-len(bed))),(0,0)))


def save_arrangement(directory, variant, bed, melody):
    from .arrangement_mix import finalize_arrangement
    return _write_arrangement(directory, variant, *finalize_arrangement(bed, melody))


def _write_arrangement(directory, variant, backing, lead):
    # Retain pre-master stems for the singer. The selected arrangement must
    # survive expansion and partial retries without a second model call.
    write_pcm24(directory / f"backing_{variant}.wav", backing)
    write_pcm24(directory / f"melody_{variant}.wav", lead)
    return write_pcm24(directory / f"hook_{variant}.wav", master_audio(backing + lead))


def render_arranged(client, directory, bp, variant):
    from . import stem_separator
    # Check the voice screen before spending on cloud audio.
    stem_separator.load_model()
    score = locked_score(bp, client.project)
    _, guide = play_score(variant, bp, locked=score)
    body = arrange_request(bp, variant, guide, score)
    from .arrangement_mix import finalize_arrangement

    def validate(raw):
        # Do not cache a rejected vocal take, even if its WAV header is valid.
        return finalize_arrangement(decode_arrangement(raw), guide)

    stems = client.media(body, "audio", validate)
    return _write_arrangement(directory, variant, *stems)
