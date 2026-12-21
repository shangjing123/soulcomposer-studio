import pytest
from pydantic import ValidationError


def test_inspiration_counts_categories_not_individual_fields():
    from app.schemas.requests import InspirationInput
    with pytest.raises(ValidationError, match="至少"):
        InspirationInput(expression_artist="李宗盛", timbre_artist="莫文蔚")
    data = InspirationInput(expression_artist=" 李宗盛 ", genre="城市民谣")
    assert data.active_dimensions == 2
    assert data.expression_artist == "李宗盛"


@pytest.mark.parametrize("extra", [{"text_fragments": "  \n "}, {"moods": ["", " "]}])
def test_blank_categories_do_not_activate_creation(extra):
    from app.schemas.requests import InspirationInput
    with pytest.raises(ValidationError):
        InspirationInput(genre="城市民谣", **extra)


def test_mock_blueprint_preserves_imagery_and_removes_artist_names():
    from app.schemas.requests import InspirationInput
    from app.services.llm_service import MockLLMProvider
    data = InspirationInput(expression_artist="李宗盛", timbre_artist="莫文蔚",
                            text_fragments="凌晨两点，没寄出的信，绿皮火车")
    bp = MockLLMProvider().synthesize(data, "proj_" + "a" * 32)
    assert bp.project_id == "proj_" + "a" * 32
    assert len(bp.anchored_imagery) >= 2
    chorus = "".join(line.text for sec in bp.lyrics_structured if sec.section_type == "Chorus" for line in sec.lines)
    assert all(word in chorus for word in bp.anchored_imagery)
    assert len(bp.song_title_candidates) == 3
    assert len(bp.music_generation_prompt.split()) <= 180
    for name in ["李宗盛", "莫文蔚"]:
        assert name not in bp.music_generation_prompt + bp.album_visual_prompt
    assert "no text" in bp.album_visual_prompt.lower()


def test_real_mode_never_silently_returns_demo():
    from app.config import Settings
    from app.services.providers import get_providers, ProviderUnavailable
    with pytest.raises(ProviderUnavailable, match="真实"):
        get_providers(Settings(mock_mode=False))


def test_pitch_correction_bounds():
    from app.schemas.requests import MixVocalOptions
    assert MixVocalOptions().pitch_correction_strength == 0.35
    with pytest.raises(ValidationError):
        MixVocalOptions(pitch_correction_strength=0.81)


def test_four_categories_are_allowed():
    from app.schemas.requests import InspirationInput, HummingMetadata
    value = InspirationInput(expression_artist="test", genre="folk", text_fragments="雨夜",
                             humming_metadata=HummingMetadata(duration_sec=10, bpm=84, key="C Major"))
    assert value.active_dimensions == 4
    from app.services.llm_service import MockLLMProvider
    bp = MockLLMProvider().synthesize(value, "proj_" + "b" * 32)
    assert bp.persona_diagnosis.recommended_bpm == 84
    assert bp.persona_diagnosis.recommended_key == "C Major"


def test_recording_result_exposes_required_processing_and_calibration_fields():
    from app.schemas.recording import Recording
    schema = Recording.model_json_schema()
    assert {'record_mode','calibration_source','calibration_offset_ms','latency_offset_ms','reverb_preset'} <= set(schema['required'])
    processing = schema['properties']['processing']['$ref'].split('/')[-1]
    assert {'source','key','pitch_correction_status','pitch_correction_strength','voiced_fraction','effects'} <= set(schema['$defs'][processing]['required'])
