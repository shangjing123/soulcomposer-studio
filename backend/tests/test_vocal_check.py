"""Text-only checks independent of inference models and microphone access."""
import pytest

from app.services.vocal_check import grade, prepare_lines, coverage, ending_score


def test_breath_marks_preserve_lyrics():
    lines = ["一盏灯还亮着", "你曾说好不会忘记我", "等雨停了，再回家", "Love is on the radio"]
    result = prepare_lines(lines).splitlines()
    assert result == [lines[0], "你曾说好，不会忘记我", lines[2], lines[3]]
    assert prepare_lines(result).splitlines() == result


def test_breath_marks_keep_fixed_phrases():
    lines = ["这漫长的夜里我还是没有等到你", "我把所有的时间留给最后一次告别"]
    result = prepare_lines(lines).splitlines()
    assert [s.replace("，","") for s in result] == lines
    assert all("，" in line for line in result)
    assert not any(s in result[0] for s in ("没，有", "等，到", "我，还是"))
    assert "时，间" not in result[1] and "告，别" not in result[1]


LINES = ["海风吹过那扇窗", "你没关上灯", "我却不敢进门", "门外只剩一场雨"]


def test_perfect_and_homophones():
    g = grade(LINES, "海風吹過那扇窗 你梅關上燈，我卻步敢進門，門外只剩一場雨")
    assert g.acceptable and g.score == pytest.approx(1)
    assert g.coverage == g.ending_score == 1 and g.line_scores == (1.,)*4
    assert not g.missing_negations and not g.missing_keywords


def test_negation_missed_despite_high_total_coverage():
    text = "".join(LINES)
    g = grade(LINES, text.replace("不敢","敢"))
    assert g.coverage > .90 and g.missing_negations == ("不",)
    assert not g.acceptable and g.score < .85
    assert grade(LINES, text.replace("不敢","不太敢")).acceptable
    assert not grade(LINES, text.replace("没关","已关")).acceptable


def test_lexical_bie_is_not_a_negation():
    g = grade(["就在那天告别", "谁都别回头"], "就在那天告 谁都回头")
    assert g.missing_negations == ("别",)


def test_sung_final_and_initial_confusions():
    lines = ["深夜的路灯","别再等我"]
    g = grade(lines, "森夜的路登 边再等我")
    assert g.acceptable and .65 < g.score < 1
    assert grade(lines, "深夜的路灯 再等我").missing_negations == ("别",)


def test_refrain_heard_once_cannot_fill_two_lines():
    lines = ["天快亮了","雨要停了","天快亮了","我想回家"]
    g = grade(lines,"天快亮了 雨要停了 我想回家")
    assert g.matched_lines == 3 and not g.acceptable
    assert g.line_scores[2] == 0
    assert grade(lines, "".join(lines)).acceptable


def test_swapping_repeated_words_cannot_hide_missing_line():
    text = "海风吹过那扇窗"*3 + LINES[-1]
    g = grade(LINES, text)
    assert not g.acceptable and g.matched_lines < 4


def test_missing_content_marked_and_tail_not_borrowed():
    text = "".join(LINES)
    missing = grade(LINES, text.replace("关上灯","关上"))
    assert "灯" in missing.missing_keywords
    assert missing.score < grade(LINES, text).score
    g = grade(LINES, text[:-1]+" 字幕：雨")
    assert g.ending_score < .35 and "雨" in g.missing_keywords and not g.acceptable


def test_extra_asr_noise_and_repeated_last_word_are_tolerated():
    assert grade(LINES,"啊 "+ " ".join(LINES)+" 雨啊 字幕：制作组").acceptable
    assert not grade(LINES, "Zither Harp 字幕：音乐制作").acceptable
    assert not grade([], "").acceptable
    assert not grade([""], "啊").acceptable
    assert not grade(LINES,"").acceptable
    assert grade(["see you again"], "See you again.").acceptable
    assert ending_score("", "") == coverage("","") == 0


def test_distinct_lines_substituted_by_refrain():
    lines = ["我不再等你","我不再爱你","我不再想你","还会再见面"]
    repeated = "我不再等你 " * 3 + lines[-1]
    g = grade(lines, repeated)
    assert g.coverage >= .85
    assert not g.acceptable and g.score < .70
    assert {"爱","想"} <= set(g.missing_keywords)
    assert grade([lines[0]]*3+[lines[-1]], repeated).acceptable


def test_cadence_ignores_metadata_but_not_unrelated_singing():
    lyrics = "".join(LINES)
    assert grade(LINES, "詞:某某 曲:某某 "+lyrics+" 字幕：谢谢观看").acceptable
    assert grade(LINES, lyrics+" 走过很远很远的路").ending_score < .35
    assert ending_score("关上灯\n等到天亮", "等到天亮") > .9
    assert ending_score("关上灯\n等到天亮", "等到天") < .35
