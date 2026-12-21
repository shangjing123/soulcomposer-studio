"""Connected melodic audition is separate from the source and the reference search."""
from io import BytesIO

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas.requests import ReferenceQuery
from app.services.audio_dsp import true_peak_dbtp
from app.services.music_direction import reference_options

# A phrase sung in separated syllables with a re-detected G, two real breaths,
# a descending answer and one leap that has room for an approach note.
SCORE = [(55,.15,.35),(55,.45,.70),(59,.95,1.20),(57,1.35,1.55),(55,1.75,2.35),
         (59,2.95,3.25),(62,3.45,4.20),(60,4.45,4.75),(59,4.95,5.80),
         (57,6.50,6.90),(55,7.15,8.25)]


def analyse(score=SCORE):
    pitch = [None]*200
    for key,start,end in score:
        a,b = round(20*start),round(20*end)
        pitch[a:b] = [440*2**((key-69)/12)]*(b-a)
    query = ReferenceQuery(expression_artist="陈奕迅", genre="流行抒情",
                           humming_metadata=dict(duration_sec=10,pitch_contour_hz=pitch))
    return reference_options(query).analysis


def test_phrasing_ties_splits_and_writes_between_anchors_only():
    reading = analyse()
    assert [(n.midi,n.start_sec,n.end_sec) for n in reading.notes] == SCORE
    assert reading.pauses == 2
    phrase = reading.phrase
    anchors = [n for n in phrase if n.articulation != "passing"]
    assert [(n.midi,n.start_sec) for n in anchors] == [(m,s) for m,s,_ in SCORE if s != .45]
    assert [(n.midi,n.start_sec) for n in phrase if n.articulation=="attack"]==[(55,.15),(59,2.95),(57,6.5)]
    assert any(n.midi==57 and .6<n.start_sec<.86 and n.end_sec==.95 for n in phrase if n.articulation=="passing")
    for a,b in zip(phrase,phrase[1:]):
        if b.articulation=="attack":
            assert b.start_sec-a.end_sec > .28
        else:
            assert a.end_sec == b.start_sec
        assert a.end_sec-a.start_sec >= .1
    assert phrase[-1].end_sec == 8.25
    assert phrase == analyse().phrase


def test_does_not_fill_fast_notes_or_flatten_articulated_repeats():
    short = [(55,.2,.35),(59,.4,.55),(62,.6,.8),(60,.8,1.0),(60,1.2,1.65),
             (59,1.85,2.25),(55,3.05,3.60)]
    phrase = analyse(short).phrase
    assert [(n.midi,n.start_sec) for n in phrase]==[(m,s) for m,s,_ in short]
    assert phrase[4].articulation=="repeat" and phrase[-1].articulation=="attack"


@pytest.mark.parametrize("instrument", ["acoustic","piano","electric"])
def test_phrase_audio_has_continuous_syllables_and_real_breaths(tmp_path,instrument):
    read = analyse()
    with TestClient(create_app(Settings(data_dir=tmp_path, melody_review_only=True))) as c:
        def render(notes):
            r=c.post("/api/v1/inspiration/play-melody", json={
                "instrument":instrument,"duration_sec":10,"notes":[n.model_dump() for n in notes]})
            assert r.status_code == 200, r.content[:120]
            audio,rate=sf.read(BytesIO(r.content))
            assert audio.shape == (441000,2) and rate==44100
            assert np.isfinite(audio).all() and true_peak_dbtp(audio) < -1
            return audio.mean(axis=1)
        raw=render(read.notes)
        music=render(read.phrase)
    def level(a,start,end):
        return a[round(start*44100):round(end*44100)].std()
    assert level(music,0,.15) == 0
    for a,b in [(0.35,.45),(.70,.95),(1.20,1.35),(1.55,1.75),(3.25,3.45),
                (4.20,4.45),(4.75,4.95),(6.9,7.15)]:
        assert min(level(music,t,t+.03) for t in np.arange(a,b-.029,.02))>.009
    assert level(music,.83,.93) > 4*level(raw,.83,.93)
    for a,b in [(2.78,2.94),(6.26,6.49),(9.4,10)]:
        assert level(music,a,b)<.003
    assert not list((tmp_path/"media").iterdir())


def test_guitar_legato_shapes_the_pick_and_carries_the_body_into_the_next_note():
    from app.schemas.requests import MelodyPlayback
    from app.services.melody_playback import melody_wav

    def instrument(articulations):
        events = [dict(midi=m,start_sec=s,end_sec=e,articulation=kind)
                  for (m,s,e),kind in zip([(55,.15,.95),(57,.95,1.45),(59,1.45,2.15)],articulations)]
        score = MelodyPlayback(notes=events, instrument="acoustic", duration_sec=8)
        return sf.read(BytesIO(melody_wav(score)))[0].mean(axis=1)

    def relative_attack(y):
        return y[44100:round(1.09*44100)].std()/y[round(.81*44100):round(.95*44100)].std()

    plain = instrument(["plain"]*3)
    smooth = instrument(["attack","legato","legato"])
    assert relative_attack(smooth) < relative_attack(plain)*.72
    assert not np.array_equal(smooth,plain)
    assert smooth[round(2.20*44100):round(2.36*44100)].std() > .006


def test_regular_separated_syllables_are_one_line_and_long_silence_is_not():
    notes = [(48,.1,.45),(50,.8,1.15),(52,1.5,1.85),(55,2.2,2.55),(53,2.9,3.25),
             (50,4.1,4.45),(48,4.8,5.15)]
    reading = analyse(notes)
    assert reading.pauses==6
    assert [n.start_sec for n in reading.phrase if n.articulation=="attack"]==[.1,4.1]
    assert all(n.end_sec==m.start_sec for n,m in zip(reading.phrase,reading.phrase[1:])
               if m.articulation!="attack")
    assert not any(3.25<n.start_sec<4.1 for n in reading.phrase)
