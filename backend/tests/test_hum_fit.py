from types import SimpleNamespace

import numpy as np
import pytest

from app.services.audio_dsp import SAMPLE_RATE as SR
from app.services.hum_fit import fit_humming


def source(notes, beats=None, key=None):
    return SimpleNamespace(motif=notes, beats=beats or [1]*len(notes), from_humming=True,
                           band=SimpleNamespace(key=key))


def phrase(notes, beats=None, bpm=100):
    blocks = []
    for note, length in zip(notes, beats or [1]*len(notes)):
        t = np.arange(round(SR*length*60/bpm))/SR
        phase = t * 2*np.pi*440*2**((note-69)/12)
        line = (.18*np.sin(phase)+.05*np.sin(phase*2))*np.minimum(1,t*50)*np.minimum(1,(t[-1]-t)*50)
        blocks.append(np.column_stack((line,.9*line)))
    return np.concatenate(blocks).astype("float32")


def test_matches_relative_intervals_and_rhythm_after_pickup():
    beats = [.5, 2, 1, .5, 1]
    voice = np.pad(phrase([55,57,59,57,55], beats), ((SR,100),(0,0)))
    bed = np.zeros_like(voice)
    _, right, _ = fit_humming(voice,bed,source([60,62,64,62,60], beats),100)
    _, reversed_shape, _ = fit_humming(voice,bed,source([60,58,56,58,60], beats),100)
    _, wrong_rhythm, _ = fit_humming(voice,bed,source([60,62,64,62,60],[2,.5,.5,1,1]),100)
    assert right > .93
    assert right > reversed_shape + .25
    assert right > wrong_rhythm + .15


def test_correct_only_sustained_pitch_and_keep_timing():
    voice = phrase([60,64.4,67,64,55.25,53])
    # A supporting E in the bed. First 4 notes comprise the requested phrase.
    bed = phrase([52]*6)*.4
    rng = np.random.default_rng(928)
    start = round(.6*SR)
    voice[start:start+1200] = rng.normal(0,.05,(1200,2))
    expected = voice + bed
    mix, before, after = fit_humming(voice,bed,source([60,64,67,64],key="C Major"),100)
    assert after > before and 0 <= before <= 1 and after <= 1
    assert mix.shape == expected.shape and np.isfinite(mix).all()
    assert np.array_equal(mix[:start+1200],expected[:start+1200])
    assert np.array_equal(mix[round(2.4*SR):],expected[round(2.4*SR):])
    assert np.array_equal(voice+bed,expected)


@pytest.mark.parametrize("notes", [[60,74,64,62,60],[60,62,64,62,60]])
def test_octave_glitch_or_matching_pitch_keeps_original(notes):
    voice = phrase([60,62,64,62,60])
    bed = np.zeros_like(voice)
    mix, before, after = fit_humming(voice,bed,source(notes),100)
    assert before == after and after > .93
    assert np.array_equal(mix,voice)


def test_no_forced_nondiatonic_or_unsupported_note():
    voice = phrase([60,64,67,64,60])
    bed = sum(phrase([n]*5) for n in (48,52,55))*.4
    for wrong in (63,65):
        mix,before,after = fit_humming(voice,bed,source([60,wrong,67,64,60],key="C Major"),100)
        assert np.array_equal(mix,voice+bed)
        assert after==before


def test_bypass_unvoiced_or_invalid_guides():
    voice = phrase([55,57,59,60])
    bed = np.zeros_like(voice)
    d = source([55,57,58,60])
    for vocal, guide, bpm in [(bed,d,90),(voice,None,90),(voice,d,0),(voice,source([55,55,55]),92),
                              (voice,source([55,65,62],[1,0,1]),100)]:
        mix, before, after = fit_humming(vocal,bed,guide,bpm)
        assert before==after==0
        assert np.array_equal(mix,vocal)


def test_sustained_high_register_is_not_an_octave_error():
    voice = phrase([48,59,61,60,52])
    mix, before, after = fit_humming(voice,np.zeros_like(voice),source([48,59,61,60,52]),100)
    assert before==after and after > .93
    assert np.array_equal(mix,voice)


def test_natural_pull_obeys_scale_range_and_strength(monkeypatch):
    from app.services import hum_fit
    amounts = []
    monkeypatch.setattr(hum_fit, "_shift", lambda vocal,a,b,amount: amounts.append(amount))
    bed = phrase([52]*4)*.25
    direction = source([60,64,67,64])
    for deviation in (.21,.4,1.04):
        voice = phrase([60,64+deviation,67,64])
        dry = voice+bed
        result,before,after = fit_humming(voice,bed,direction,100,key="C Major")
        assert after==before and np.array_equal(dry,result)
    assert amounts == pytest.approx([-.4*.35],abs=.01)
