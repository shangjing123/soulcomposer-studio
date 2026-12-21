"""The guide instrument stays sample-aligned after the cloud arrangement is returned."""
import numpy as np
import pytest

from app.services import arrangement_mix as mix
from app.services.audio_dsp import SAMPLE_RATE as SR
from app.services.providers import ProviderUnavailable


def tone(hz, gain=.1):
    mono = np.sin(np.arange(30*SR)*2*np.pi*hz/SR).astype("float32") * gain
    return np.column_stack((mono, mono))


def test_mix_keeps_timing_register_stereo_and_headroom_without_mutating_input(monkeypatch):
    def unexpected(_):
        raise AssertionError("Reject a single sustained tone before separation")

    monkeypatch.setattr(mix.stem_separator, "separate", unexpected)
    with pytest.raises(ProviderUnavailable, match="单一长音"):
        mix.finalize_arrangement(tone(300), tone(440))
    monkeypatch.setattr(mix.stem_separator, "separate", lambda x: (x*0., x))
    src = tone(300, .86)+tone(200)
    lead = tone(440, .003)
    lead[:2*SR] = 0
    bed, solo = mix.finalize_arrangement(src, lead)
    assert np.array_equal(src, tone(300, .86)+tone(200))
    assert np.max(abs(lead)) < .004
    for track in (bed, solo):
        assert track.dtype == np.float32 and track.shape == (SR*30, 2)
        assert np.isfinite(track).all()
    assert np.max(abs(bed+solo)) <= .98
    assert np.max(abs(solo[:2*SR])) == 0.
    assert np.allclose(solo, lead*(solo.std()/lead.std()), atol=1e-6)
    assert 1.01 < solo.std()/bed.std() < 1.75


def test_ducking_relaxes_in_the_rests_retaining_width_bass_and_dynamics(monkeypatch):
    def instrumental(samples):
        return .025*samples, .975*samples

    monkeypatch.setattr(mix.stem_separator, "separate", instrumental)
    src = tone(330) + tone(65) + tone(1000)*np.array([[.4,-.4]], dtype=np.float32)
    src[15*SR:] *= 1.6
    guide = tone(493)
    guide[6*SR:11*SR] = 0.
    bed, solo = mix.finalize_arrangement(src, guide)
    def level(t, hz, side=False):
        window = bed[t*SR:(t+1)*SR]
        channel = window[:,0]-window[:,1] if side else window.mean(axis=1)
        return abs(np.fft.rfft(channel)[hz])
    assert .45 < level(3,330)/level(8,330) < .94
    assert level(3,65)/level(8,65) == pytest.approx(1., abs=.03)
    assert level(3,1000,True)/level(8,1000,True) == pytest.approx(1., abs=.01)
    assert level(19,330)/level(3,330) > 1.27
    assert solo[7*SR:10*SR].std() == 0


def test_an_obvious_sung_phrase_is_rejected_even_near_the_end(monkeypatch):
    src = tone(170)+tone(395)
    def vocals(samples):
        voice = np.zeros_like(samples)
        voice[26*SR:28*SR] = .75*samples[26*SR:28*SR]
        return voice, samples-voice
    monkeypatch.setattr(mix.stem_separator, "separate", vocals)
    with pytest.raises(ProviderUnavailable, match="人声"):
        mix.finalize_arrangement(src, tone(220))


def test_a_single_leakage_transient_is_not_classed_as_singing(monkeypatch):
    def short_leak(samples):
        leak = np.zeros_like(samples)
        leak[SR:SR+SR//5] = samples[SR:SR+SR//5]
        return leak, samples-leak
    monkeypatch.setattr(mix.stem_separator, "separate", short_leak)
    bed, _ = mix.finalize_arrangement(tone(171)+tone(395), tone(220))
    assert bed.std() > .001


def test_invalid_tracks_never_enter_separation(monkeypatch):
    def unexpected(_):
        raise AssertionError("Validate both tracks before loading the model")
    monkeypatch.setattr(mix.stem_separator, "separate", unexpected)
    src = tone(171)+tone(395)
    invalid = np.zeros_like(src)
    for bad in (invalid, src[:-1], src[:,0], invalid+.2):
        with pytest.raises(ProviderUnavailable):
            mix.finalize_arrangement(src, bad)
        with pytest.raises(ProviderUnavailable):
            mix.finalize_arrangement(bad, src)
    invalid[:] = src
    invalid[-1,0] = np.nan
    with pytest.raises(ProviderUnavailable):
        mix.finalize_arrangement(invalid, src)


def test_pcm_leak_is_cancelled_but_the_generated_arrangement_survives(monkeypatch):
    monkeypatch.setattr(mix.stem_separator, "separate", lambda x: (x*0., x))
    src = tone(170) + tone(398)
    melody = tone(440)
    bed, lead = mix.finalize_arrangement(src+melody*.7, melody)
    spec = abs(np.fft.rfft(bed[SR:2*SR,0]))
    assert spec[440] < .001*spec[398]
    assert np.argmax(abs(np.fft.rfft(lead[SR:2*SR,0]))) == 440
    with pytest.raises(ProviderUnavailable, match="独立伴奏"):
        mix.finalize_arrangement(melody, melody)


def test_single_sample_or_dc_with_an_impulse_is_not_a_complete_arrangement(monkeypatch):
    def unexpected(_):
        raise AssertionError("No valid music")
    monkeypatch.setattr(mix.stem_separator, "separate", unexpected)
    x = np.zeros((30*SR,2), dtype=np.float32)
    x[0,0] = 1
    with pytest.raises(ProviderUnavailable):
        mix.finalize_arrangement(x, tone(440))


def test_tone_shortcut_excludes_harmonics_and_pitch_changes():
    x = tone(245)
    assert mix._single_tone(np.floor(x*32768)/32768)
    assert not mix._single_tone(x+.02*tone(490))
    x[20*SR:] = tone(242)[20*SR:]
    assert not mix._single_tone(x)
