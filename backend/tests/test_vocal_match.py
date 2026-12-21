import pytest

from app.schemas.requests import HummingMetadata, InspirationInput
from app.services.llm_service import MockLLMProvider
from app.services.vocal_match import apply_vocal_match


def song(contour=None, *, expression="陈奕迅", timbre="莫文蔚", **meta):
    src = InspirationInput(
        genre="城市民谣", expression_artist=expression, timbre_artist=timbre,
        text_fragments="我在路口\n你看灯光，照着旧车站\n再慢一点\n听风转弯",
        humming_metadata=None if contour is None else HummingMetadata(
            duration_sec=10, pitch_contour_hz=contour, audio_url="/private/never-read.wav", **meta),
    )
    bp = MockLLMProvider().synthesize(src, "proj_" + "1" * 32)
    chorus = next(section for section in bp.lyrics_structured if section.section_type == "Chorus")
    chorus.lines = [chorus.lines[0].model_copy(update={"text": text})
                    for text in src.text_fragments.splitlines()]
    return bp, src


def test_local_hints_use_observed_notes_and_written_words_only():
    bp, src = song([55] + [220] * 89 + [None] * 20 + [329.63] * 89 + [1010],
                   median_f0_hz=880, bpm=88, tempo_confidence=.97)
    original = bp.model_dump(exclude={"persona_diagnosis"})
    metadata = src.model_dump()
    persona = bp.persona_diagnosis
    previous = persona.vocal_coaching_tips.copy()
    apply_vocal_match(bp, src)
    assert "A3–E4" in persona.vocal_range_hint and "上行" in persona.vocal_range_hint
    assert "88" in persona.vocal_range_hint
    notes = "".join(persona.vocal_coaching_tips)
    assert "第 2 句" in notes and "9 字" in notes and "灯光" in notes
    assert "连" in notes and "暖" in notes and "%" not in notes
    assert all(tip in persona.vocal_coaching_tips for tip in previous)
    assert bp.model_dump(exclude={"persona_diagnosis"}) == original
    assert src.model_dump() == metadata
    snapshot = bp.model_dump()
    apply_vocal_match(bp, src)
    assert bp.model_dump() == snapshot


def test_pitch_position_expression_and_timbre_are_independent():
    def coach(f0=220, **artists):
        bp, src = song([f0] * 160, **artists)
        apply_vocal_match(bp, src)
        return bp.persona_diagnosis

    base = coach()
    assert "A3 附近" in base.vocal_range_hint
    assert coach(expression="李宗盛").vocal_coaching_tips != base.vocal_coaching_tips
    assert coach(timbre="邓紫棋").vocal_coaching_tips != base.vocal_coaching_tips
    assert coach(440).vocal_coaching_tips != coach(110).vocal_coaching_tips
    assert "陌生" not in str(coach(expression="陌生", timbre="陌生").vocal_coaching_tips)


def test_no_recording_leaves_original_diagnosis_intact():
    bp, src = song()
    before = bp.model_dump()
    apply_vocal_match(bp, src)
    assert bp.model_dump() == before


@pytest.mark.parametrize("samples", [[], [None]*180+[220], [0, -1, None, float("inf"), float("nan")]*40])
def test_do_not_infer_a_range_from_sparse_noise_or_median_alone(samples):
    bp, src = song(samples, median_f0_hz=440)
    apply_vocal_match(bp, src)
    assert "A4" not in bp.persona_diagnosis.vocal_range_hint
    assert "不足" in bp.persona_diagnosis.vocal_range_hint


def test_edits_refresh_the_syllable_count_without_inventing_tempo():
    bp, src = song([None]*30 + [329.63]*70 + [220]*70 + [None]*30, bpm=123, tempo_confidence=.15)
    apply_vocal_match(bp, src)
    assert "下行" in bp.persona_diagnosis.vocal_range_hint
    assert "123" not in bp.persona_diagnosis.vocal_range_hint
    chorus = next(section for section in bp.lyrics_structured if section.section_type == "Chorus")
    chorus.lines[1].text = "慢点"
    apply_vocal_match(bp, src)
    tips = "".join(bp.persona_diagnosis.vocal_coaching_tips)
    assert "9 字" not in tips and "4 字" in tips


def test_keep_existing_performance_tips_even_if_they_start_like_our_advice():
    bp, src = song([220]*160)
    tips = ["唱法上，轻声起，重音落在第二拍。", "填词时，把最想说的话放在尾句。"]
    bp.persona_diagnosis.vocal_coaching_tips = tips.copy()
    apply_vocal_match(bp, src)
    apply_vocal_match(bp, src)
    assert bp.persona_diagnosis.vocal_coaching_tips[-2:] == tips


def test_internal_gaps_change_the_breath_cue_but_leading_silence_does_not():
    bp, src = song([None]*30 + [220]*160 + [None]*10)
    apply_vocal_match(bp, src)
    assert "稍停换气" not in "".join(bp.persona_diagnosis.vocal_coaching_tips)
    src.humming_metadata.pitch_contour_hz = [220]*80 + [None]*40 + [220]*80
    apply_vocal_match(bp, src)
    assert "稍停换气" in "".join(bp.persona_diagnosis.vocal_coaching_tips)
