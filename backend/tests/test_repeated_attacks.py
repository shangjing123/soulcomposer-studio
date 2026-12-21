"""Same-pitch syllables must survive both pitch tracking and connected playback."""
from io import BytesIO

import numpy as np
import pytest
import soundfile as sf

from app.schemas.requests import MelodyPlayback, ReferenceQuery
from app.services.humming_analysis import analyze_humming
from app.services.melody_playback import melody_wav
from app.services.music_direction import reference_options


def hum(notes, dropout=0.):
    sr = 16000
    samples = np.zeros(8 * sr)
    for midi, start, stop in notes:
        t = np.arange(round((stop-start)*sr)) / sr
        hz = 440 * 2**((midi + .34*np.sin(2*np.pi*5*t) - 69)/12)
        phase = 2*np.pi*np.cumsum(hz)/sr
        envelope = np.minimum(1, np.minimum(t/.018, (t[-1]-t)/.036))
        voice = .25*np.sin(phase) + .11*np.sin(2*phase)
        i = round(start*sr)
        samples[i:i+len(t)] = envelope * voice
    samples[2*sr:2*sr+round(sr*dropout)] = 0
    data = BytesIO()
    sf.write(data, samples, sr, format="WAV")
    return data.getvalue()


def review(raw):
    metadata, _, _ = analyze_humming(raw)
    # Carry only the serialised analysis, just as the two HTTP endpoints do.
    query = ReferenceQuery(expression_artist="陈奕迅", genre="流行抒情",
                           humming_metadata=metadata.model_dump(mode="json"))
    return reference_options(query)


INTRO = [(55,.2,.9)]
ENDING = [(59,3.4,4.1), (62,4.6,5.5), (60,5.8,6.7), (59,7,7.8)]


@pytest.mark.parametrize("gap", [0., .035, .09, .13, .16])
def test_three_same_pitch_syllables_have_three_timed_attacks_in_both_scores(gap):
    run = [(57,1.7,2.1-gap), (57,2.1,2.5-gap), (57,2.5,2.9)]
    reading = review(hum(INTRO + run + ENDING)).analysis
    assert [n.midi for n in reading.notes] == [55,57,57,57,59,62,60,59]
    for score in (reading.notes, reading.phrase):
        assert [n.start_sec for n in score if n.midi == 57] == pytest.approx([1.7,2.1,2.5], abs=.055)
    assert [n.articulation for n in reading.phrase if n.midi == 57] == ["attack","repeat","repeat"]


@pytest.mark.parametrize("dropout", [0., .045, .075])
def test_vibrato_with_an_isolated_dropout_stays_one_note(dropout):
    reading = review(hum(INTRO + [(57,1.7,2.9)] + ENDING, dropout)).analysis
    for score in (reading.notes, reading.phrase):
        assert [n.midi for n in score if n.midi == 57] == [57]


@pytest.mark.parametrize("pitch, timing", [
    (57, [(.30,.61), (.65,.96), (1.,1.31)]),
    (48, [(.31,.66), (.78,1.13), (1.25,1.60)]),
])
def test_fast_single_pitch_run_is_auditionable_without_a_song_recommendation(pitch, timing):
    data = review(hum([(pitch,a,b) for a,b in timing]))
    assert [n.midi for n in data.analysis.notes] == [pitch]*3
    assert [n.articulation for n in data.analysis.phrase] == ["attack","repeat","repeat"]
    assert data.analysis.quality == "limited" and data.suggested is None


def test_rearticulation_does_not_require_a_silent_gap():
    sr = 16000
    t = np.arange(8*sr)/sr
    envelope = .5 + .5*np.exp(-np.mod(t, .5)*22)
    data = BytesIO()
    sf.write(data, .2*np.sin(2*np.pi*220*t)*envelope, sr, format="WAV")
    result = review(data.getvalue())
    assert [n.start_sec for n in result.analysis.phrase] == pytest.approx(np.arange(0,8,.5), abs=.055)
    assert result.suggested is None


def test_unbroken_monotone_does_not_invent_a_melody():
    data = review(hum([(57,0,8)]))
    assert not data.analysis.notes and not data.analysis.phrase and data.suggested is None


def test_strong_but_smooth_vibrato_does_not_retrigger_the_instrument():
    sr = 16000
    t = np.arange(8*sr)/sr
    vibrato = np.sin(2*np.pi*6*t)
    phase = 2*np.pi*np.cumsum(220*2**(.35*vibrato/12))/sr
    signal = (1+.5*vibrato) * (.25*np.sin(phase)+.11*np.sin(phase*2))
    data = BytesIO()
    sf.write(data, signal, sr, format="WAV")
    result = review(data.getvalue())
    assert not result.analysis.notes and not result.analysis.phrase


@pytest.mark.parametrize("pitches, title", [
    ([55,59,57,55,59,62,60,59,57,55], "十年"),
    ([50,54,57,54,59,62,57,61,59,62], "孤勇者"),
])
def test_original_piano_examples_keep_their_ten_notes(pitches, title):
    timing = [(.08,.85), (.89,1.24), (1.29,1.71), (1.74,2.86), (3.37,3.77),
              (3.80,4.94), (4.99,5.4), (5.45,6.36), (6.94,7.73), (7.80,9.93)]
    notes = [dict(midi=m, start_sec=a, end_sec=b) for m, (a,b) in zip(pitches,timing)]
    piano = melody_wav(MelodyPlayback(instrument="piano", duration_sec=10, notes=notes))
    data = review(piano)
    assert [n.midi for n in data.analysis.notes] == pitches
    assert data.suggested == title
