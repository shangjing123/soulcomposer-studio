"""Musical invariants for the unvoiced 30 s chorus score."""
import math

import pytest

from app.schemas.requests import InspirationInput
from app.services.chorus import LocalSongwriter
from app.services.phrase_score import compose_hook


WORDS = "我把春天留给你\n你把冬天带走\n这一年我们都没有回头\n我把春天留给你\n转身就是自由"


def blueprint(words=WORDS, bpm=80, key="C Major"):
    bp = LocalSongwriter().synthesize(InspirationInput(genre="城市民谣", text_fragments=words), "test")
    bp.persona_diagnosis.recommended_bpm = bpm
    bp.persona_diagnosis.recommended_key = key
    return bp


def pitches(score):
    return [note.midi for note in score.notes]


def phrase(score, i):
    return [n for n in score.notes if n.line_id == score.cues[i]['line_id']]


@pytest.mark.parametrize("bpm", [40, 62, 78.5, 96, 137, 200, 240])
@pytest.mark.parametrize("variant", ["ver_a", "ver_b"])
def test_cues_are_the_played_notes_and_refrain_returns_intact(bpm, variant):
    bp = blueprint(bpm=bpm)
    before = bp.model_dump()
    score = compose_hook(bp, variant)
    assert bp.model_dump() == before
    assert score == compose_hook(bp, variant)
    assert score.bpm == bpm
    assert len(score.chords) == math.ceil(bpm/8)
    assert len(set(score.chords)) >= 3
    assert all(0 <= root <= 6 for root in score.chords)
    assert score.chords[-1] == 0
    assert pitches(score)[-1] % 12 == 0
    assert len(score.cues) == 5
    assert len(score.notes) == sum(map(len, WORDS.splitlines()))
    assert 0 <= score.notes[0].start_sec < 1.1
    assert 26 < score.notes[-1].end_sec < 29.65
    assert all(a.end_sec <= b.start_sec for a,b in zip(score.notes, score.notes[1:]))
    assert all(n.end_sec-n.start_sec > .12 and 0 < n.velocity <= 1 for n in score.notes)
    assert all(abs(a.midi-b.midi) <= 7 for a,b in zip(score.notes, score.notes[1:]) if a.line_id==b.line_id)
    for i, cue in enumerate(score.cues):
        line = phrase(score,i)
        assert cue == dict(line_id=f"c1_{i+1}", start_sec=line[0].start_sec, end_sec=line[-1].end_sec)
        if i:
            assert cue["start_sec"]-score.cues[i-1]["end_sec"] >= .10
    first, repeat = phrase(score,0), phrase(score,3)
    assert [n.midi for n in first] == [n.midi for n in repeat]
    assert [n.end_sec - first[0].start_sec for n in first] == pytest.approx(
        [n.end_sec - repeat[0].start_sec for n in repeat], abs=.0011)
    assert len(set(pitches(score))) >= 5


def test_humming_keeps_the_actual_rhythm_and_sustained_leap_but_not_tracker_spikes():
    bp = blueprint()
    bp.direction.from_humming = True
    bp.direction.motif = [55, 57, 69, 71, 67, 79, 67, 65, 64, 62]
    bp.direction.beats = [1., .5, 1.5, .5, 1., .5, 2., .5, 1., 1.]
    a, b = (compose_hook(bp, v) for v in ("a", "b"))
    assert pitches(a)[:10] == [55, 57, 69, 71, 67, 67, 67, 65, 64, 62]
    starts = [n.start_sec for n in a.notes]
    assert [y-x for x,y in zip(starts[:9], starts[1:10])] == pytest.approx(
        [beat*.75 for beat in bp.direction.beats[:9]], abs=.001)
    assert pitches(a) != pitches(b)
    assert pitches(b)[2]-pitches(b)[1] >= 9
    assert pitches(b)[3] > pitches(b)[4] > pitches(b)[9]
    assert len(set(a.chords)) >= 3


def test_instrumental_phrases_follow_minor_key_and_lyric_lengths():
    bp = blueprint("借一阵风，等雨停\n向那片天空\n乘着暮色去流浪\n让月光陪我回家", key="Eb Minor")
    a = compose_hook(bp, "ver_a")
    b = compose_hook(bp, "ver_b")
    assert [len(phrase(a,i)) for i in range(4)] == [7,5,7,7]
    assert pitches(a) != pitches(b)
    for score in [a,b]:
        assert all((m-3)%12 in {0,2,3,5,7,8,10} for m in pitches(score))
        assert pitches(score)[-1]%12 == 3
        assert score.chords[-1] == 0


def test_guided_harmony_tracks_sustained_notes_and_excludes_empty_sections():
    bp = blueprint()
    bp.direction.from_humming = True
    bp.direction.beats = [1]*8
    result = []
    for opening in (60,62):
        bp.direction.motif = [opening]*4+[64,67,65,62]
        s = compose_hook(bp, 'ver_a')
        root = s.chords[0]
        assert (opening-60)//2 in {root, (root+2)%7, (root+4)%7}
        result.append(root)
    assert result[0] != result[1]
    bp.lyrics_structured = []
    with pytest.raises(ValueError, match='副歌'):
        compose_hook(bp, 'ver_a')


def test_call_response_and_different_mandarin_cadences():
    results = []
    for ending in ("山河", "山路"):
        bp = blueprint("窗前的那一朵花\n门前的那一扇窗\n山河向晚入梦里\n我独自翻过"+ending, key="G Major")
        bp.direction.motif = [55,57,59,60,59,57,55,54]
        score = compose_hook(bp, "ver_a")
        a, b = ([n.midi for n in phrase(score, i)] for i in (0, 1))
        assert a[:2] == b[:2] and a != b
        results.append(score.notes[-1].midi - score.notes[-2].midi)
    assert results[0] > 0 and results[1] < 0


@pytest.mark.parametrize('bpm', [46, 113, 221])
def test_short_repeated_lyrics_with_a_long_hum_have_no_truncated_or_empty_tail(bpm):
    bp = blueprint("向前走\n慢慢走\n向前走\n慢慢走", bpm=bpm)
    bp.direction.from_humming = True
    bp.direction.motif = [60, 62, 64, 62, 60, 59]*4
    bp.direction.beats = [.5, .5, 1.5, .5, .5, 1.]*4
    for variant in ("a", "b"):
        score = compose_hook(bp, variant)
        assert 27 < score.notes[-1].end_sec <= 29.5
        assert [n.midi for n in phrase(score, 1)] == [n.midi for n in phrase(score, 3)]
        assert score.notes[-1].midi % 12 == 0
