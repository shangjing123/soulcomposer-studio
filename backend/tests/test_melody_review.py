"""Mode one, gate one. Entirely original scales and intervals, never commercial recordings."""
import io
import json

from fastapi.testclient import TestClient
import numpy as np
import pytest
import soundfile as sf

from app.config import Settings
from app.main import create_app
from app.schemas.requests import ReferenceQuery
from app.services.music_direction import reference_options

PATH = "/api/v1/inspiration/"
NOTES = [55,57,59,60,62,60,59,57,55,57]


def wav(notes=NOTES):
    # A harmonic voice with slight vibrato, a short pickup gap and two breaths.
    sr = 16000
    samples = np.zeros(10*sr)
    for i, key in enumerate(notes):
        t = np.arange(int(sr*(.57 if i in (3,7) else .91)))/sr
        frequency = 440 * 2**((key + .33*np.sin(2*np.pi*5*t)-69)/12)
        phase = 2*np.pi*np.cumsum(frequency)/sr
        onset = int(sr*(i+.04))
        samples[onset:onset+len(t)] = (.26*np.sin(phase)+.14*np.sin(2*phase))*np.minimum(1,t*70)
    f = io.BytesIO()
    sf.write(f, samples, sr, format="WAV")
    return {"humming_audio": ("hum.wav", f.getvalue(), "audio/wav")}


def lookup(client, notes=NOTES, **kwargs):
    voice = client.post(PATH+"analyze-humming", files=wav(notes))
    assert voice.status_code == 200
    info = client.post(PATH+"reference-options", json={"expression_artist":"陈奕迅","genre":"流行抒情",
                       "humming_metadata":voice.json(), **kwargs})
    assert info.status_code == 200
    return info.json()


def test_release_free_listening_keeps_rests_absolute_pitch_and_anonymous_features(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path, melody_review_only=True))) as c:
        data = lookup(c)
        assert "analysis" in data
        reading = data["analysis"]
        assert reading["quality"] == "clear"
        notes = reading["notes"]
        assert [n["midi"] for n in notes] == NOTES
        assert reading["pauses"] == 2
        assert notes[4]["start_sec"] - notes[3]["end_sec"] > .3
        assert all(a["start_sec"] < a["end_sec"] <= b["start_sec"] for a,b in zip(notes,notes[1:]))
        assert notes[-1]["end_sec"] <= 10
        assert data["comparison"] == "not_configured"
        assert data["suggested"] == "十年"
        assert data["style"]["references"] >= 2
        assert all(s not in str(data["style"]) for s in ("十年","陈奕迅","好久不见","浮夸"))
        high = lookup(c, [n+24 for n in NOTES])
        assert high["suggested"] == data["suggested"]
        assert [n["midi"] for n in high["analysis"]["notes"]] == [n+24 for n in NOTES]
        other = lookup(c, genre="温柔摇滚", expression_artist="赵雷", timbre_artist="莫文蔚")
        assert other["style"]["arrangement"] != data["style"]["arrangement"]
        assert other["style"]["delivery"] != data["style"]["delivery"]
        assert other["analysis"]["notes"] == notes
        assert c.get("/api/v1/health").json()["capabilities"]["melody_review_only"]
        assert c.post(PATH+"synthesize",files=wav(),data={"genre":"城市民谣"}).status_code == 403
        assert c.post("/api/v1/studio/generate-hook-demos",json={}).status_code == 403
        assert not list((tmp_path/"media").iterdir())


def test_does_not_guess_on_scant_pitch_or_unknown_singer(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as c:
        data = lookup(c, [57]*10)
        assert data.get("analysis",{}).get("quality") == "insufficient"
        assert not data["analysis"]["notes"] and data["suggested"] is None
        data = lookup(c, expression_artist="未收录的人")
        assert data["analysis"]["quality"] == "clear"
        assert not data["options"] and data["suggested"] is None
        assert data["style"]["references"] == 0
        bare = lookup(c, expression_artist="")
        assert bare["analysis"]["quality"] == "clear" and bare["suggested"] is None
    short = reference_options(ReferenceQuery(expression_artist="陈奕迅",humming_metadata={
        "duration_sec":10,"pitch_contour_hz":[220.]*10+[245.]*9+[280.]*9+[None]*172}))
    assert short.suggested is None and short.analysis.quality == "limited"


def test_index_match_independent_of_artist_transposition_tempo_and_offset(tmp_path):
    path = tmp_path/"licensed.json"
    path.write_text(json.dumps([dict(id="self-composed-fixture", allowed_for_matching=True,
        midi=[42,50]+[n-5 for n in NOTES]+[66], onsets_sec=[i*.6 for i in range(13)])]))
    with TestClient(create_app(Settings(data_dir=tmp_path, melody_index_path=path))) as c:
        for artist in ("陈奕迅","赵雷",""):
            data = lookup(c, expression_artist=artist)
            assert data.get("comparison") == "possible_match"
            assert not data["suggested"] and not data["options"]
            assert "fixture" not in str(data)
        assert lookup(c, [62,55,66,59,62,50,53,52,59,60])["comparison"] == "no_match"
        response = c.post(PATH+"synthesize", files=wav(),data={"genre":"城市民谣"})
        assert response.status_code == 409 and "旋律" in response.json()["detail"]
        assert not list((tmp_path/"media").iterdir())


@pytest.mark.parametrize("library", [None, [], [{"allowed_for_matching":False,"id":"x","midi":NOTES,
                                      "onsets_sec":list(range(10))}]])
def test_invalid_or_unauthorized_index_is_not_silently_treated_as_no_match(tmp_path,library):
    path = tmp_path/"bad.json"
    if library is not None:
        path.write_text(json.dumps(library))
    with TestClient(create_app(Settings(data_dir=tmp_path,melody_index_path=path))) as c:
        assert lookup(c).get("comparison") == "unavailable"
        assert c.post(PATH+"synthesize",files=wav(),data={"genre":"城市民谣"}).status_code == 503


def test_lan_review_will_not_proxy_a_general_studio(monkeypatch):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("preview", Path(__file__).parents[2]/"scripts/mobile_https.py")
    preview = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(preview)
    class Connection:
        status = 200
        def __init__(self, host, port, timeout):
            assert (host,port)==("127.0.0.1",13120)
        def request(self,*args): pass
        def getresponse(self): return self
        def read(self): return b'{"mock_mode":true}'
        def close(self): pass
    monkeypatch.setattr(preview.http.client, "HTTPConnection",Connection)
    with pytest.raises(SystemExit):
        preview.check_demo(melody=True)


def test_focus_and_mood_change_style_without_replacing_the_recording_or_the_auto_pick(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as c:
        raw = c.post(PATH+"analyze-humming", files=wav()).json()
        data = dict(humming_metadata=raw, expression_artist="陈奕迅", timbre_artist="莫文蔚")
        def request(focus="",moods=()):
            return c.post(PATH+"reference-options",params={"focus":focus},json={**data,"moods":moods})
        auto = request().json()
        selected = request("浮夸").json()
        assert selected["options"][0]["title"] == "浮夸"
        assert selected["suggested"] == auto["suggested"] == "十年"
        assert selected["style"]["writing"] != auto["style"]["writing"]
        assert selected["analysis"] == auto["analysis"]
        assert request(moods=["深夜"]).json()["style"]["arrangement"] != auto["style"]["arrangement"]
        assert request("成都").status_code == 400
