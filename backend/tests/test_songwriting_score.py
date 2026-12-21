from io import BytesIO

import numpy as np
import pytest
import soundfile as sf
from pydantic import ValidationError

from app.schemas.blueprint import HummedNote, MelodyReading, PerformedNote
from app.schemas.requests import MelodyPlayback
from app.services.songwriting_score import SongPlan, plan_score, render_plan


def reading(pitches=(55, 59, 57, 55, 59, 62, 60, 59, 57, 55), bpm=None, step=.65):
    notes = [
        HummedNote(midi=p, start_sec=round(i * step, 4), end_sec=round((i + .88) * step, 4))
        for i, p in enumerate(pitches)
    ]
    return MelodyReading(notes=notes, quality="clear" if len(notes) >= 6 else "limited",
                         bpm=bpm, pauses=0, motion="", pitch_range="")


def check_score(plan):
    assert SongPlan.model_validate_json(plan.model_dump_json()) == plan
    assert 20 <= plan.duration_sec <= 50
    assert [line.section for line in plan.lines] == ["verse"] * 4 + ["chorus"] * 4
    assert [line.chord for line in plan.lines] == plan.progression
    assert len(set(plan.progression)) >= 3
    assert len({tuple(line.pitches) for line in plan.lines}) >= 6
    cursor = 0.
    for line in plan.lines:
        assert cursor <= line.start_sec == line.notes[0].start_sec
        assert line.notes[-1].end_sec == line.end_sec < plan.duration_sec
        assert 5 <= len(line.slots) == len(line.pitches) <= 9
        assert line.notes[0].articulation == "attack"
        anchors = [n for n in line.notes if n.articulation != "passing"]
        assert list(zip(line.slots, line.pitches)) == [(n.start_sec, n.midi) for n in anchors]
        assert min(np.diff(line.slots)) >= .16
        for note in line.notes:
            assert isinstance(note, PerformedNote)
            assert 42 <= note.midi <= 78
            assert note.end_sec - note.start_sec >= .09
        for a, b in zip(line.notes, line.notes[1:]):
            assert a.end_sec == b.start_sec
            if a.midi == b.midi:
                assert b.articulation == "repeat"
        cursor = line.end_sec + .1


def test_hummed_hook_retains_its_onsets_and_returns_after_a_contrasting_line():
    source = reading(bpm=92)
    source.notes[1].start_sec = .87
    source.notes[0].end_sec = .83
    original = source.model_dump()
    plan = plan_score(source, "城市民谣", [])
    assert source.model_dump() == original
    assert plan == plan_score(source, "城市民谣", [])
    check_score(plan)
    call, response, repeat, ending = plan.lines[4:]
    assert plan.key == "G 大调" and plan.bpm == 92
    assert call.pitches[:5] == [55, 59, 57, 55, 59]
    assert call.slots[1] - call.slots[0] > call.slots[2] - call.slots[1]
    assert repeat.pitches == call.pitches != response.pitches
    assert np.diff(repeat.slots) == pytest.approx(np.diff(call.slots), abs=.0002)
    assert ending.pitches[-1] % 12 == 7 and ending.chord == "G"
    assert any(n.articulation == "passing" for line in plan.lines for n in line.notes)


@pytest.mark.parametrize(("pitches", "step", "bpm"), [
    ([60, 60, 64], .9, 40),
    ([70, 67, 69, 71, 72, 74, 72, 69] * 12, .15, 240),
    ([34, 36, 34, 36, 39], .5, None),
    ([81, 80, 78, 82, 85, 83, 82], .42, None),
])
def test_limited_dense_and_out_of_register_phrases(pitches, step, bpm):
    plan = plan_score(reading(pitches, bpm, step), "流行抒情", ["深夜"])
    check_score(plan)
    call = plan.lines[4]
    size = min(5, len(pitches))
    assert np.array_equal(np.diff(call.pitches[:size]), np.diff(pitches[:size]))
    if pitches[0] == pitches[1]:
        assert call.notes[1].articulation == "repeat"


def test_octave_tracking_errors_do_not_spread_the_song_over_multiple_octaves():
    source = reading([33, 72, 55, 87, 60, 38, 67, 50])
    plan = plan_score(source, "温柔摇滚", ["释怀"])
    notes = [note.midi for line in plan.lines for note in line.notes]
    assert max(notes) - min(notes) <= 17
    assert [p % 12 for p in plan.lines[4].pitches[:5]] == [n.midi % 12 for n in source.notes[:5]]


def test_genre_mood_tempo_and_original_pitch_affect_the_score():
    melody = reading()
    folk = plan_score(melody, "城市民谣", ["深夜"])
    jazz = plan_score(melody, "微醺爵士", [])
    rock = plan_score(melody, "温柔摇滚", ["释怀"])
    assert folk.bpm < rock.bpm
    assert len({p.groove for p in (folk, jazz, rock)}) == 3
    assert any("7" in c for c in jazz.progression)
    assert folk.lines[0].pitches != rock.lines[0].pitches or folk.progression != rock.progression
    slow = plan_score(reading(bpm=68), "流行抒情", [])
    assert slow.bpm == 68 and slow.duration_sec <= 50
    minor = plan_score(reading([57, 60, 64, 62, 60, 59, 57]), "原声吉他", ["雨天"])
    assert minor.key == "A 小调" and minor.progression[-1] == "Am"


def test_development_changes_contour_without_disturbing_lyrics_or_hook():
    plans = [plan_score(reading(), "流行抒情", [], color="温暖", development=way)
             for way in ("echo", "lift", "answer")]
    assert len({tuple(p.lines[5].pitches) for p in plans}) == 3
    assert max(plans[1].lines[5].pitches) > max(plans[0].lines[5].pitches)
    for plan in plans:
        assert [row.slots for row in plan.lines] == [row.slots for row in plans[0].lines]
        assert plan.lines[4].pitches == plan.lines[6].pitches == plans[0].lines[4].pitches


def test_rising_motif_has_room_to_return_and_settle_by_step():
    source = reading([50, 54, 57, 54, 59, 62, 57, 61, 59, 62], bpm=68)
    source.notes[3].end_sec = source.notes[4].start_sec - .4
    for way in ("echo", "lift", "answer"):
        plan = plan_score(source, "流行抒情", [], development=way)
        call, response, repeat, ending = plan.lines[4:]
        assert repeat.pitches[:4] == call.pitches[:4] == [50, 54, 57, 54]
        assert abs(response.pitches[-1] - repeat.pitches[0]) <= 7
        assert 1 <= abs(ending.pitches[-1] - ending.pitches[-2]) <= 2
        assert ending.pitches[-1] % 12 == 2


def test_missing_notes_and_invalid_timelines_are_rejected():
    with pytest.raises(ValueError):
        plan_score(reading([]), "", [])
    plan = plan_score(reading(), "", [])
    with pytest.raises(ValidationError):
        MelodyPlayback(instrument="acoustic", duration_sec=plan.duration_sec, notes=plan.lines[0].notes)
    with pytest.raises(ValidationError):
        PerformedNote.model_validate(plan.lines[-1].notes[-1].model_dump())
    plan.lines[-1].notes[-1].start_sec = 0
    with pytest.raises(ValueError):
        render_plan(plan, "piano")


@pytest.mark.parametrize("part", ["acoustic", "electric", "piano"])
def test_single_connected_instrument_plays_the_whole_score(part):
    plan = plan_score(reading(bpm=120), "独立流行", ["释怀"])
    wav = render_plan(plan, part)
    info = sf.info(BytesIO(wav))
    assert (info.format, info.subtype, info.channels, info.samplerate) == ("WAV", "PCM_24", 2, 44100)
    assert info.frames == round(44100 * plan.duration_sec)
    audio, rate = sf.read(BytesIO(wav), dtype="float32")
    assert np.isfinite(audio).all() and np.abs(audio).max() < 1
    for row in plan.lines:
        assert audio[round(row.start_sec * rate):round(row.end_sec * rate)].std() > .008
