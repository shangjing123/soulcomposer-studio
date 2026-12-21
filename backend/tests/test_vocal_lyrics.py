import json
"""The phone studio keeps lyrics independent of the old per-note grid."""
from unittest.mock import Mock

from fastapi import HTTPException
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.services.providers import ProviderUnavailable
from app.services.vocal_lyrics import DraftInput, Lyrics, draft, validate_lyrics

NOTES = [55, 59, 57, 55, 59, 62, 60, 59, 57, 55]
REFERENCE = dict(
    expression_artist="万青", timbre_artist="赵雷", genre="温柔摇滚", moods=["深夜", "陈粒"],
    humming_metadata=dict(duration_sec=10, waveform_peaks=[.75] * 64, audio_url="/never-sent.wav",
                          pitch_contour_hz=[440 * 2 ** ((n - 69) / 12) if i < 17 else None
                                            for n in NOTES for i in range(20)]),
)
VERSE = ["十年了，我还留着票", "走吧", "再晚那趟车就得在山里过夜"]
CHORUS = ["等雪停", "我陪你走一程", "路灯坏了也好", "你看，月亮跟来了"]
BRIDGE = ["师傅多等我一会儿", "我还没说再见"]
SONG = dict(title="月亮跟来了", verse=VERSE, chorus=CHORUS, bridge=BRIDGE)


def original(text):
    return DraftInput(reference=REFERENCE, focus="秦皇岛", mode="original", story=text)


def test_story_uses_abstract_direction_and_keeps_concrete_detail(tmp_path):
    writer = Mock()
    writer.compose.return_value = SONG
    req = DraftInput(reference=REFERENCE, focus="秦皇岛", mode="story",
                     story="听万青的《秦皇岛》，隔了十年还是留着那张车票。")
    result = draft(req, Settings(data_dir=tmp_path), writer)
    assert {k: result[k] for k in SONG} == SONG
    assert result["order"] == ["verse", "chorus", "bridge"]
    writer.compose.assert_called_once()
    material, system, _ = writer.compose.call_args.args
    prompt = json.dumps(material, ensure_ascii=False)
    assert "那张车票" in prompt and "十年" in prompt and material["参考手法"]
    assert "铜管" not in prompt  # Instrumentation belongs to arrangement, not the narrator.
    assert "长短" in system and "副歌" in system
    assert "哼唱起伏" in prompt and "先升后落" in prompt
    for forbidden in ("万青", "秦皇岛", "赵雷", "陈粒", "pitch_contour", "never-sent", "BPM", "音高", "字位"):
        assert forbidden not in prompt


@pytest.mark.parametrize("text", [
    "\n".join(VERSE + CHORUS),
    "\n".join([*VERSE, "", *CHORUS]),
    "\n".join(["[主歌]", *VERSE, "[副歌]", *CHORUS]),
    "\n".join(["[Verse]", *VERSE, "[Chorus]", *CHORUS]),
])
def test_complete_lyrics_are_preserved_without_billing(tmp_path, text):
    writer = Mock()
    result = draft(original(text), Settings(data_dir=tmp_path), writer)
    assert result["verse"] == VERSE and result["chorus"] == CHORUS
    assert result["title"] and result["bridge"] == []
    writer.compose.assert_not_called()


def test_long_original_and_bridge_survive(tmp_path):
    verse = VERSE + ["远处的钟敲了十二下，我数到一半又忘了"] * 15
    text = "\n".join(["[主歌]", *verse, "[副歌]", *CHORUS, "[桥段]", *BRIDGE])
    result = draft(original(text), Settings(data_dir=tmp_path), None)
    assert result["verse"] == verse and result["bridge"] == BRIDGE
    assert result["chorus"] == CHORUS


def test_short_hook_is_preserved_even_if_writer_rephrases_it(tmp_path):
    writer = Mock()
    writer.compose.return_value = SONG
    lines = ["等雪停", "让我陪你，走过这一程", "你看", "月亮也跟来了"]
    result = draft(original("\n".join(lines)), Settings(data_dir=tmp_path), writer)
    assert result["chorus"] == lines
    assert result["verse"] == VERSE and result["bridge"] == BRIDGE
    assert writer.compose.call_args.args[0]["原词副歌"] == lines


def test_short_but_structured_lyrics_need_no_writer(tmp_path):
    result = draft(original("开门吧\n风太凉\n\n是我\n我回来了"), Settings(data_dir=tmp_path), None)
    assert result["verse"] == ["开门吧", "风太凉"] and result["chorus"] == ["是我", "我回来了"]


@pytest.mark.parametrize("line", ["陈奕迅和我", "邓紫棋唱了", "陈 奕 迅的唱法", "我听过《秦皇岛》"])
def test_edit_cannot_reintroduce_artist_or_reference_name(line):
    with pytest.raises(HTTPException) as err:
        validate_lyrics(Lyrics(**{**SONG, "bridge": [line]}), original("一场雪"))
    assert err.value.status_code == 422


@pytest.mark.parametrize("bad", ["不该\n换行", "[副歌]", "嗨" * 61, "!!!"])
def test_malformed_lines_are_rejected_before_arrangement(bad):
    with pytest.raises(ValidationError):
        Lyrics(**{**SONG, "bridge": [bad]})


@pytest.mark.parametrize("text", ["雪" * 61, "落雪\n" * 25, "陈奕迅在唱", "无声\n[Verse]\n散场"])
def test_invalid_original_never_spends(tmp_path, text):
    writer = Mock()
    with pytest.raises(HTTPException) as err:
        draft(original(text), Settings(data_dir=tmp_path), writer)
    assert err.value.status_code == 422
    writer.compose.assert_not_called()


def test_invalid_story_output_does_not_silently_switch_to_templates(tmp_path):
    writer = Mock()
    writer.compose.return_value = {"title": "空稿", "verse": ["夜"] * 5, "chorus": ["夜"] * 3}
    req = DraftInput(reference=REFERENCE, mode="story", story="散场的车站")
    with pytest.raises(ProviderUnavailable):
        draft(req, Settings(data_dir=tmp_path), writer)
    writer.compose.assert_called_once()
