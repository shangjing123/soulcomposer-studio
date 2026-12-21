"""Solo note playback stays local and independent of the generator and microphone audio."""
from io import BytesIO

import numpy as np
import pyloudnorm as pyln
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.audio_dsp import true_peak_dbtp

API = "/api/v1/inspiration/play-melody"
SEQUENCE = [55, 57, 59, 60, 62, 60, 59, 57, 55, 57]
NOTES = [dict(midi=pitch, start_sec=i+.04, end_sec=i+(.60 if i in (3,7) else .94))
         for i,pitch in enumerate(SEQUENCE)]


@pytest.fixture()
def client(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path, melody_review_only=True))) as c:
        yield c
    assert not list((tmp_path/"media").iterdir())


def play(client, instrument, notes=NOTES):
    response = client.post(API, json=dict(instrument=instrument, duration_sec=10, notes=notes))
    assert response.status_code == 200, response.content[:150]
    assert response.headers["content-type"] == "audio/wav" and response.headers["cache-control"] == "no-store"
    info = sf.info(BytesIO(response.content))
    assert (info.frames, info.samplerate, info.channels, info.subtype) == (441000, 44100, 2, "PCM_24")
    return sf.read(BytesIO(response.content))[0]


@pytest.mark.parametrize("instrument", ["acoustic","piano","electric"])
def test_real_note_onsets_gaps_and_original_register(client, instrument):
    data = play(client, instrument)
    sr = 44100
    assert np.isfinite(data).all() and true_peak_dbtp(data) < -0.99
    assert -17.5 <= pyln.Meter(sr).integrated_loudness(data) <= -13.8
    assert np.max(abs(data[:int(.04*sr)])) == 0
    for i,target in enumerate(SEQUENCE):
        attack = data[round((i+.04)*sr):round((i+.10)*sr),0]
        assert attack.std() > .02
        held = data[round((i+.10)*sr):round((i+.42)*sr),0]
        spectrum = abs(np.fft.rfft(held*np.hanning(len(held)),sr*4))
        hz = 440*2**((target-69)/12)
        local = int(hz*4)
        observed = (local-40+np.argmax(spectrum[local-40:local+41]))/4
        assert abs(12*np.log2(observed/hz)) < .23
        if instrument=="acoustic":
            # The old pair of sine waves had virtually no upper partials.
            assert np.linalg.norm(spectrum[int(4*hz*4):]) / np.linalg.norm(spectrum) > .025
    assert data[round(3.8*sr):round(4.03*sr)].std() < .0012
    assert data[round(7.8*sr):round(8.03*sr)].std() < .0012


def test_timbres_are_distinct_and_repeated_strokes_vary(client):
    notes = [dict(row,midi=57) for row in NOTES]
    guitar,piano,electric = [play(client,k,notes)[:,0] for k in ("acoustic","piano","electric")]
    assert max(abs(np.corrcoef(guitar,take)[0,1]) for take in (piano,electric)) < .65
    assert abs(np.corrcoef(guitar[:22050],guitar[44100:66150])[0,1]) < .99


@pytest.mark.parametrize("changes", [
    {"notes":[]},{"instrument":"synth"},{"duration_sec":18},{"notes":[dict(NOTES[0],end_sec=11)]},
    {"notes":NOTES[::-1]}, {"notes":[dict(NOTES[0],start_sec=1)]}, {"notes":[dict(NOTES[0],midi=1)]},
    {"audio_url":"secret.wav"}, {"notes":NOTES*50}
])
def test_reject_unbounded_or_non_musical_inputs(client,changes):
    assert client.post(API,json={**dict(instrument="acoustic",duration_sec=10,notes=NOTES),**changes}).status_code==422


@pytest.mark.parametrize("midi", [33, 87])
def test_long_held_note_survives_sample_end_without_another_attack(client, midi):
    y = play(client, "acoustic", [dict(start_sec=.1, end_sec=9.8, midi=midi)])
    assert np.isfinite(y).all() and np.max(abs(y)) < 1.
    frames = y[:, 0].reshape(-1, 4410).std(axis=1)
    assert frames[50] > .0001
    assert frames[40:].max() < frames[:10].max() * .5
    assert abs(y[-1]).max() < 1.e-5
