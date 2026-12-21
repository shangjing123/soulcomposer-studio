"""The preview stage plays a written melody. It has no vocal or microphone input."""
from pathlib import Path

from app.schemas.blueprint import BandSettings, BandTake, MusicDirection, PersonaBlueprint
from .audio_dsp import master_audio, write_pcm24
from .phrase_score import compose_hook
from .room_player import render_band


# The user's per-take instrumentation always wins over genre defaults.
_PALETTES = {
    "piano": (["piano"], ["piano", "electric", "bass"]),
    "folk": (["acoustic", "bass"], ["acoustic", "piano", "bass", "drums"]),
    "nylon": (["acoustic"], ["acoustic", "bass"]),
    "pop": (["piano", "bass", "drums"], ["electric", "piano", "bass", "drums"]),
    "retro": (["piano", "bass"], ["electric", "piano", "bass", "drums"]),
    "jazz": (["piano", "bass", "drums"], ["electric", "bass", "drums"]),
    "rock": (["electric", "bass"], ["acoustic", "electric", "bass", "drums"]),
}


def _palette(instrument: str) -> BandSettings:
    a, b = _PALETTES.get(instrument, _PALETTES["folk"])
    return BandSettings(a=BandTake(parts=a, playing="intimate"),
                        b=BandTake(parts=b, playing="intimate" if instrument in ("piano", "jazz") else "live"))


def play_score(variant: str, blueprint: PersonaBlueprint, *, locked=None):
    score = locked or compose_hook(blueprint, variant)
    direction = blueprint.direction or MusicDirection(
        genre="城市民谣", arrangement="木吉他", reference_title=None, character="", source="preferences",
        reason="", motif=[], beats=[], progression=[], instrument="folk", brightness=.4, intensity=.4,
        swung=False, from_humming=False)
    plan = direction.model_copy(update={"progression": score.chords,
                                        "band": direction.band or _palette(direction.instrument)})
    return render_band(30, variant, score.bpm, blueprint.persona_diagnosis.recommended_key,
                       plan, score=score, locked=locked is not None)


def render_hook(directory: Path, variant: str, blueprint: PersonaBlueprint) -> Path:
    backing, melody = play_score(variant, blueprint)
    return write_pcm24(directory / f"hook_{variant}.wav", master_audio(backing + melody))
