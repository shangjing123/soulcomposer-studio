import pytest

from app.schemas.requests import InspirationInput
from app.services.chorus import LocalSongwriter
from app.services.locked_score import locked_score
from app.services.phrase_score import compose_hook


def fixture():
    meta = dict(duration_sec=8, key="C Major", bpm=80,
                pitch_contour_hz=[None]*8+[220]*7+[None]*17+[247]*13+[262]*9+[294]*12+
                                 [None]*21+[330]*10+[294]*7+[262]*22+[247]*25+[None]*9)
    take = dict(parts=["piano"], playing="intimate")
    src = InspirationInput(genre="城市民谣", humming_metadata=meta,
        band=dict(key="D Major", bpm=101, a=take, b=take),
        text_fragments="春风吹过\n露水未干\n那天你走得很远\n春风吹过\n雨从未停过")
    return LocalSongwriter().synthesize(src,"demo"), {"inspiration":src.model_dump()}


def test_restores_asymmetric_onsets_and_breaths_without_changing_the_score():
    bp, project = fixture()
    base = compose_hook(bp, "ver_a")
    score = locked_score(bp, project)
    assert score.bpm == 101 and score.chords == base.chords
    assert [n.midi for n in score.notes] == [n.midi for n in base.notes]
    assert score.notes[0].midi == 59
    assert len(score.notes) == len(base.notes)
    assert score.notes[0].start_sec == 0
    a,b,c = score.notes[:3]
    assert (b.start_sec-a.start_sec)/(c.start_sec-b.start_sec) == pytest.approx(24/13, abs=.002)
    assert b.start_sec-a.end_sec > .5
    assert all(a.end_sec <= b.start_sec for a,b in zip(score.notes,score.notes[1:]))
    assert [c["start_sec"] for c in score.cues] == [c["start_sec"] for c in base.cues]
    for cue in score.cues:
        row = [n for n in score.notes if n.line_id==cue["line_id"]]
        assert (cue["start_sec"],cue["end_sec"]) == (row[0].start_sec,row[-1].end_sec)
    def pattern(i):
        cue = score.cues[i]
        return [t-cue["start_sec"] for n in score.notes if n.line_id==cue["line_id"]
                for t in (n.start_sec,n.end_sec)]
    assert pattern(0) == pytest.approx(pattern(3), abs=.00003)
    assert score.notes[-1] == base.notes[-1]


def test_missing_stale_or_unpitched_input_keeps_original_score():
    bp, project = fixture()
    base = compose_hook(bp,"ver_a")
    for bad in (None, {}, {"inspiration": None}, {"inspiration": {"humming_metadata": {"duration_sec":1}}}):
        assert locked_score(bp,bad) == base
    bp.direction.from_humming = False
    assert locked_score(bp,project) == compose_hook(bp,"ver_a")
    bp.direction.from_humming = True
    project["inspiration"]["humming_metadata"]["pitch_contour_hz"] = [None]*160
    assert locked_score(bp,project) == base
