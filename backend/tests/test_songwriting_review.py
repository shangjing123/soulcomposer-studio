from io import BytesIO

import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ROOT = "/api/v1/inspiration/"
STORY = "末班车开走了，我一个人坐在站台，手里的两杯豆浆还热着。"
MEMORY = "小时候外婆总坐在院子里剥橘子，放学回家，书包里就多了一瓣。"
LYRICS = ["窗前又落雨", "你留下那盏灯", "回家的路有多长", "别替我关上"]
NOTES = [55,59,57,55,59,62,60,59,57,55]
PITCH = [440*2**((n-69)/12) if i < (12 if j in (3,7) else 18) else None
         for j,n in enumerate(NOTES) for i in range(20)]
BASE = dict(expression_artist="陈奕迅", timbre_artist="赵雷", genre="流行抒情", moods=["深夜"],
            humming_metadata=dict(duration_sec=10, pitch_contour_hz=PITCH,
                                  waveform_peaks=[.75]*64,audio_url="/media/never-sent.wav"))
BODY = dict(reference=BASE,focus="十年",mode="story",story=STORY,engine="local")


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path,melody_review_only=True,songwriting_enabled=True))) as c:
        yield c
    assert not list((tmp_path/"media").iterdir())


def draft(c,**kwargs):
    r=c.post(ROOT+"write-song",json={**BODY,**kwargs})
    assert r.status_code==200,r.text[:300]
    return r.json()


def test_story_changes_lyrics_not_anchor_positions(client):
    a,b=draft(client),draft(client,story=MEMORY)
    assert a["engine"]=="local" and a["title"]!=b["title"]
    assert "豆浆" in str(a["lyrics"]) and "外婆" in str(b["lyrics"])
    assert len(a["lyrics"])==len(a["plan"]["lines"])==8
    for lyric,line in zip(a["lyrics"],a["plan"]["lines"]):
        assert len(lyric["tones"])==len(lyric["chars"])==len(lyric["slots"])==len(lyric["pitches"])
        assert lyric["slots"]==sorted(set(lyric["slots"]))
        assert line["start_sec"] <= lyric["slots"][0] < lyric["slots"][-1] < line["end_sec"]
        assert lyric["rhyme"] and all(0<=i<len(lyric["slots"]) for i in lyric["risks"]+lyric["held"])
    assert a["plan"]["lines"][4]["pitches"]==b["plan"]["lines"][4]["pitches"]
    assert "pitch_contour" not in str(a)
    r=client.post(ROOT+"play-song",json=dict(reference=BASE,focus="十年",development=a["development"],instrument="acoustic"))
    assert r.status_code==200 and r.headers["cache-control"]=="no-store"
    wav=sf.info(BytesIO(r.content))
    assert wav.samplerate==44100 and wav.subtype=="PCM_24"
    assert abs(wav.duration-a["plan"]["duration_sec"])<.001


def test_manual_lines_are_kept_and_retimed(client):
    rows=draft(client,mode="original",story="\n".join(LYRICS))["lyrics"]
    assert [r["text"] for r in rows[4:]]==LYRICS
    assert all(r["original"] and len(r["text"])==len(r["slots"]) for r in rows[4:])
    assert client.post(ROOT+"write-song",json={**BODY,"mode":"original","story":"只有一句"}).status_code==422


def test_change_line_obeys_tone_and_final(client):
    data=dict(original="末班车开走",replacement="夜班车开走",pitches=[60,62,59,61,63])
    r=client.post(ROOT+"check-line",json=data)
    assert r.status_code==200 and r.json()["tones"]==[4,1,1,1,3]
    for wrong in ("夜班车", "末班车开来", "月台车开走","末班车开往"):
        assert client.post(ROOT+"check-line",json={**data,"replacement":wrong}).status_code==422


def test_session_gate_and_output_validation(client):
    class Writer:
        prompts=[]
        def structured(self, prompt, schema):
            self.prompts.append(prompt)
            return schema(title="两杯豆浆",lines=["车窗的雨还很凉"]*8,development="lift")
    c=Writer()
    client.app.state.songwriter=c
    client.app.state.writer_pass="private"
    data={**BODY,"engine":"gemini","story":"陈奕迅《十年》"+STORY}
    assert client.post(ROOT+"write-song",json=data).status_code==403
    assert not c.prompts
    r=client.post(ROOT+"write-song",json=data,headers={"X-Studio-Pass":"private"})
    assert len(c.prompts)==1
    for forbidden in ("十年","赵雷","陈奕迅","never-sent","pitch_contour","waveform_peaks"):
        assert forbidden not in str(c.prompts)
    assert r.status_code==503  # Reject degenerate model text; never silently switch engines.
    assert client.post(ROOT+"synthesize",json={}).status_code==403
    assert client.post("/api/v1/studio/generate-hook-demos",json={}).status_code==403


def test_blocked_or_empty_analysis_never_sends_text(client,tmp_path):
    import json
    file=tmp_path/"index.json"
    file.write_text(json.dumps([dict(id="own",allowed_for_matching=True,midi=NOTES,onsets_sec=list(range(10)))]))
    client.app.state.settings.melody_index_path=file
    assert client.post(ROOT+"write-song",json=BODY).status_code==409
    assert client.post(ROOT+"write-song",json={**BODY,"reference":{}}).status_code==422


def test_default_review_stays_isolated(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path,melody_review_only=True))) as c:
        assert c.post(ROOT+"write-song",json=BODY).status_code==403


def test_model_drives_variation_and_alignment_without_recharging_for_edits(client):
    class Writer:
        calls=0
        def structured(self, prompt, schema):
            self.calls+=1
            assert "末班车" in prompt and "豆浆" in prompt
            return schema(title="还热着",development="lift",lines=[
                "末班车开走了","月台只剩我一个","手里两杯豆浆","还热着",
                "你说别再等我","我说我只是在等车","回头谁在喊我","师傅找我五角钱",
            ])
    c=Writer()
    client.app.state.songwriter=c
    client.app.state.writer_pass="test"
    headers={"X-Studio-Pass":"test"}
    assert client.get(ROOT+"writer-status").json()=={"gemini":False}
    assert client.get(ROOT+"writer-status",headers=headers).json()=={"gemini":True}
    response=client.post(ROOT+"write-song",headers=headers,json={**BODY,"engine":"gemini"})
    assert response.status_code==200,response.text[:150]
    song=response.json()
    assert song["development"]=="lift" and song["engine"]=="gemini"
    assert len(song["lyrics"][3]["slots"])==3
    assert len(song["lyrics"][5]["slots"])==8
    assert song["plan"]["lines"][4]["pitches"][:4]==NOTES[:4]
    first=song["lyrics"][0]
    alt=client.post(ROOT+"check-line",json=dict(original=first["text"],
                          pitches=first["pitches"],replacement="夜班车开走了"))
    assert alt.status_code==200
    assert c.calls==1
