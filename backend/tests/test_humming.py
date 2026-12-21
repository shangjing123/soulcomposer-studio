import io
import numpy as np
import pytest
import soundfile as sf


def wav_bytes(duration=10, frequency=220, pulsed=False, silent=False):
    sr = 44100
    t = np.arange(round(duration*sr)) / sr
    envelope = .5 + .5*np.exp(-np.mod(t, .5)*22) if pulsed else np.ones_like(t)
    y = .2 * np.sin(2*np.pi*frequency*t) * envelope
    if silent: y *= 0
    buf = io.BytesIO()
    sf.write(buf, y, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def test_humming_measures_real_frequency_without_inventing_tempo():
    from app.services.humming_analysis import analyze_humming
    metadata, samples, rate = analyze_humming(wav_bytes())
    assert metadata.duration_sec == 10
    assert metadata.median_f0_hz == pytest.approx(220, abs=4)
    assert metadata.bpm is None
    assert metadata.key is None
    assert len(metadata.waveform_peaks) == 64
    assert max(metadata.waveform_peaks) > 0
    assert len(metadata.pitch_contour_hz) > 10
    assert rate == 44100
    assert samples.ndim == 1


def test_periodic_humming_has_conservative_tempo_estimate():
    from app.services.humming_analysis import analyze_humming
    metadata, _, _ = analyze_humming(wav_bytes(pulsed=True))
    assert metadata.bpm == pytest.approx(120, abs=4)
    assert metadata.tempo_confidence >= .5


@pytest.mark.parametrize("raw", [wav_bytes(7), wav_bytes(16), wav_bytes(silent=True), b"broken audio"], ids=["too-short", "too-long", "silent", "broken"])
def test_invalid_humming_rejected(raw):
    from app.services.humming_analysis import analyze_humming
    with pytest.raises(ValueError): analyze_humming(raw)


def test_analysis_api_and_synthesis_use_same_metadata(tmp_path):
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient
    with TestClient(create_app(Settings(data_dir=tmp_path))) as c:
        raw = wav_bytes(pulsed=True)
        analyzed = c.post("/api/v1/inspiration/analyze-humming", files={"humming_audio": ("motif.wav", raw, "audio/wav")})
        assert analyzed.status_code == 200
        assert analyzed.json()["median_f0_hz"] == pytest.approx(220, abs=4)
        created = c.post("/api/v1/inspiration/synthesize", data={"genre": "城市民谣"}, files={"humming_audio": ("motif.wav", raw, "audio/wav")})
        assert created.status_code == 200
        bp = created.json()
        assert bp["persona_diagnosis"]["recommended_bpm"] == analyzed.json()["bpm"]
        project = c.get("/api/v1/projects/" + bp["project_id"]).json()
        assert project["inspiration"]["humming_metadata"]["median_f0_hz"] == analyzed.json()["median_f0_hz"]

@pytest.mark.parametrize('kind', ['dc', 'single-click'])
def test_nonmusical_silence_cannot_light_humming_category(kind):
    from app.services.humming_analysis import analyze_humming
    y = np.full(9*44100, .02) if kind == 'dc' else np.zeros(9*44100)
    if kind == 'single-click': y[1000] = .4
    buffer = io.BytesIO(); sf.write(buffer, y, 44100, format='WAV', subtype='PCM_24')
    with pytest.raises(ValueError, match='静音|有效声音'):
        analyze_humming(buffer.getvalue())


def test_quiet_unpitched_sound_is_valid_even_without_pitch_estimate():
    from app.services.humming_analysis import analyze_humming
    y = np.random.default_rng(42).normal(0, .0008, 9*44100)
    buffer = io.BytesIO(); sf.write(buffer, y, 44100, format='WAV', subtype='PCM_24')
    metadata, _, _ = analyze_humming(buffer.getvalue())
    assert metadata.duration_sec == 9
    assert metadata.median_f0_hz is None
