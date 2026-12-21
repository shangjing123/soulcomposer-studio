import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from app.config import Settings
from app.schemas.requests import InspirationInput
from app.services.providers import get_providers, ProviderUnavailable


def source(text="桥那边灯火未眠，船在江心，回头听见你的声音，汽笛响了两声"):
    return InspirationInput(expression_artist="宋冬野", timbre_artist="陈奕迅", genre="温柔摇滚",
                            text_fragments=text, moods=["旧时光"],
                            band={"key":"C Major","bpm":92,"a":{"parts":["acoustic","piano"],"playing":"intimate"},
                                  "b":{"parts":["electric","bass","drums"],"playing":"live"}})


def local(tmp_path, src):
    settings = Settings(data_dir=tmp_path, local_music_engine="acestep", mock_mode=True)
    bp = get_providers(settings).llm.synthesize(src, "proj_"+"a"*32)
    music = get_providers(settings, {"mock_mode":True, "music_engine":"acestep","inspiration":src.model_dump()}).music
    return music, bp


def test_preserve_refrain_and_instruments(tmp_path):
    music, bp = local(tmp_path, source())
    a, b = [music.request(bp, version) for version in ("ver_a","ver_b")]
    assert a["lyrics"] == b["lyrics"] and a["lyrics"].startswith("[Chorus]\n")
    assert a["lyrics"].count("汽笛响了两声") == 2
    assert "回头听见你的声音" in a["lyrics"] and "还留在心间" not in a["lyrics"]
    assert a["vocal_language"] == "zh" and a["keyscale"] == "C major" and a["bpm"] == 92
    assert "acoustic guitar" in a["caption"] and "piano" in a["caption"] and "electric guitar" not in a["caption"]
    assert "electric guitar" in b["caption"] and "drum" in b["caption"] and "piano" not in b["caption"]
    for name in ("宋冬野","陈奕迅","斑马"):
        assert name not in str([a,b])


def test_explicit_lines_and_name_filter(tmp_path):
    lyric = "春天经过这里\n听见你在楼下\n我关了灯\n想听你再喊一遍"
    music, bp = local(tmp_path, source(lyric))
    assert music.request(bp, "ver_a")["lyrics"] == "[Chorus]\n"+lyric
    music, bp = local(tmp_path, source(lyric.replace("我关了灯","陈奕迅")))
    with pytest.raises(ProviderUnavailable):
        music.request(bp, "ver_a")


def test_old_projects_never_switch_engines():
    ace = Settings(mock_mode=True, local_music_engine="acestep")
    assert get_providers(ace, {"mock_mode":True}).music.__class__.__name__ == "MockMusicProvider"
    with pytest.raises(ProviderUnavailable):
        get_providers(Settings(mock_mode=True, local_music_engine="sample"), {"mock_mode":True, "music_engine":"acestep"})


def test_real_pipeline_receives_music_codes_and_rejects_silence(tmp_path, monkeypatch):
    music, bp = local(tmp_path, source())
    calls = []
    def invoke(tool, path, *args):
        calls.append(tool)
        data = json.loads(path.read_text())
        if tool=="ace-lm":
            data["audio_codes"] = ",".join(["1234"]*150)
            path.with_name("take0.json").write_text(json.dumps(data))
        else:
            assert data["audio_codes"].startswith("1234,")
            assert data["lyrics"].startswith("[Chorus]")
            sf.write(path.with_name("take00.wav"), np.zeros((48000*30,2)), 48000)
    monkeypatch.setattr(music, "_invoke", invoke)
    with pytest.raises(ProviderUnavailable, match="音频"):
        music._render_vocal_guide(tmp_path,"ver_b",92,blueprint=bp)
    assert calls==["ace-lm","ace-synth"]
    assert not list(tmp_path.glob("*.wav"))


def test_hummed_a_releases_first_clear_performance_and_rejects_instrumental(tmp_path, monkeypatch):
    from app.services import vocal_check
    music, bp = local(tmp_path, source())
    bp.direction.from_humming = True
    lyrics = music.request(bp, "ver_a")["lyrics"]
    calls = []
    def render(request):
        calls.append(request)
        idx = len(calls)
        assert request["lyrics"]==lyrics and "audio_url" not in str(request)
        x = np.sin(2*np.pi*(idx*110)*np.arange(30*44100)/44100)
        return np.column_stack((x,x)).astype("float32")
    monkeypatch.setattr(music, "_render", render)
    monkeypatch.setattr(vocal_check,"transcribe",lambda x,path:[(0,20,lyrics)])
    from app.services import stem_separator, hum_fit
    split = []
    def separate(x):
        split.append(len(x))
        return x,x*0
    monkeypatch.setattr(stem_separator,"separate",separate)
    monkeypatch.setattr(hum_fit,"fit_humming",lambda v,b,d,t,*,key:(v+b,.28,.28))
    path=music._render_vocal_guide(tmp_path,"ver_a",92,blueprint=bp)
    assert len(calls)==1 and split==[16*44100]
    x,sr=sf.read(path)
    assert sr==44100 and len(x)==30*sr
    assert np.argmax(abs(np.fft.rfft(x[sr:sr*2,0])))==110
    monkeypatch.setattr(vocal_check,"transcribe",lambda x,path:[])
    with pytest.raises(ProviderUnavailable, match="未听清"):
        music._render_vocal_guide(tmp_path,"ver_b",92,blueprint=bp)
    assert len(calls)==2
    assert not (tmp_path/"vocal_guide_ver_b.wav").exists()


def test_first_chorus_window_matches_extension(tmp_path):
    from app.services.recording_state import windows
    music, bp = local(tmp_path, source())
    window = windows({"blueprint":bp.model_dump(), "music_engine":"acestep", "full_assets":{"duration_sec":150}})
    assert window["chorus_30s"]=={"start_sec":45,"duration_sec":30}


def test_local_health_and_saved_engine(tmp_path):
    from app.main import create_app
    from fastapi.testclient import TestClient
    with TestClient(create_app(Settings(data_dir=tmp_path, mock_mode=True, local_music_engine="acestep"))) as client:
        health = client.get("/api/v1/health").json()
        assert health["creation_mode"] == "acestep" and health["mock_mode"]
        reply = client.post("/api/v1/inspiration/synthesize",data={"genre":"城市民谣","text_fragments":"去年的信，折成了船"})
        pid = reply.json()["project_id"]
        project = client.get("/api/v1/projects/"+pid).json()
        assert project["music_engine"]=="acestep"
        assert not project["hook_versions"]


def test_local_singing_filter():
    from app.services.vocal_check import coverage
    target = "开了门我才发现 门外站着的还是我"
    assert coverage(target, "詞曲演奏") == 0
    assert coverage(target, "Zither Harp") == 0
    assert coverage(target, "開了門我才發現 門外站著的還是我") >= .8
    assert coverage(target, "开了门") < .4


def test_music_model_early_stop_preserves_pitch(tmp_path):
    from app.services.acestep import read_render
    # 146 codes instead of 150 played by the music model in one real run.
    path=tmp_path/"short.wav"
    x=.1*np.sin(2*np.pi*330*np.arange(146*9600)/48000)
    sf.write(path,np.column_stack((x,x)),48000)
    result=read_render(path,30)
    assert result.shape==(30*44100,2)
    assert abs(np.argmax(abs(np.fft.rfft(result[44100:88200,0])))-330)<=1
    sf.write(path,result[:44100],48000)
    with pytest.raises(ProviderUnavailable):
        read_render(path,30)


def test_screen_missing_last_word_and_dead_air():
    from app.services.vocal_check import ending_score, active_seconds
    line = "有人替我把门关上\n我还在门口等"
    assert ending_score(line,"我还在门口")<.35
    assert ending_score(line,"我還在門口等")>.9
    x=np.random.default_rng(12).normal(size=(3000,2))
    x[-960:]=0
    assert active_seconds(x)<23


def test_recheck_off_center_consonants_before_regenerating(tmp_path, monkeypatch):
    from app.services import vocal_check, stem_separator
    lyric = "春天经过这里\n听见你在楼下\n我没关灯\n想听你再喊一遍"
    music,bp=local(tmp_path, source(lyric))
    calls=[]
    attempts=[]
    def render(req):
        calls.append(req)
        t=np.arange(30*44100)/44100
        return np.repeat(np.sin(t*220*2*np.pi)[:,None],2,axis=1)
    def transcribe(x,path):
        attempts.append(x.std())
        return [(0,20,lyric if x.std()<.5 else lyric.replace("没",""))]
    monkeypatch.setattr(music,"_render",render)
    monkeypatch.setattr(vocal_check,"transcribe",transcribe)
    monkeypatch.setattr(stem_separator,"separate",lambda x:(x*.5,x*.5))
    assert music._render_vocal_guide(tmp_path,"ver_b",92,blueprint=bp).exists()
    assert len(attempts)==2 and len(calls)==1


def test_guide_runs_alongside_original_lm_codes_and_stays_out_of_full_song(tmp_path, monkeypatch):
    import os
    from app.services import hum_condition
    music,bp=local(tmp_path,source())
    music.settings.ace_guide_synth = Path(os.sys.executable)
    music.source["humming_metadata"] = {"audio_url":"/media/do-not-pass.wav"}
    def write(path,meta,direction,bpm):
        assert direction == bp.direction
        path.write_bytes(b"synthetic pitch")
        return True
    monkeypatch.setattr(hum_condition, "write_guide", write)
    def invoke(tool, path, *args, **kwargs):
        payload=json.loads(path.read_text())
        assert "do-not-pass" not in path.read_text()
        if tool=="ace-lm":
            path.with_name("take0.json").write_text(json.dumps({"audio_codes":"412,3,72"}))
        else:
            assert payload["audio_codes"]=="412,3,72" and payload["task_type"]=="cover"
            assert Path(args[args.index("--src-audio")+1]).read_bytes()==b"synthetic pitch"
            assert kwargs["guide_strength"]==.35
            raise ProviderUnavailable("reached synth")
    monkeypatch.setattr(music,"_invoke",invoke)
    with pytest.raises(ProviderUnavailable,match="reached synth"):
        music._render(music.request(bp,"ver_a"), guide=(bp.direction,92,.35))


def test_recognizable_first_pass_does_not_bypass_word_check(tmp_path, monkeypatch):
    from app.services import stem_separator, vocal_check
    from app.services.acestep import RejectedTake
    lyric = "春天经过这里\n听见你在楼下\n我没关灯\n想听你再喊一遍"
    music, bp = local(tmp_path, source(lyric))
    samples = np.sin(2*np.pi*220*np.arange(30*44100)/44100)
    clip = np.column_stack((samples,samples)).astype("float32")
    monkeypatch.setattr(music,"_render",lambda request:clip)
    monkeypatch.setattr(stem_separator,"separate",lambda x:(x,x*0))
    monkeypatch.setattr(vocal_check,"transcribe",lambda *args:[(0,20,lyric.replace("没",""))])
    for _ in range(2):
        with pytest.raises(RejectedTake):
            music._render_vocal_guide(tmp_path,"ver_b",92,blueprint=bp)
    assert not (tmp_path/"audition.wav").exists()
    assert not (tmp_path/"vocal_guide_ver_b.wav").exists()


def test_clear_second_opinion_can_skip_an_expensive_separation(tmp_path,monkeypatch):
    from app.services import stem_separator, vocal_check
    lyric = "春天经过这里\n听见你在楼下\n我没关灯\n想听你再喊一遍"
    music, bp = local(tmp_path, source(lyric))
    music.settings.ace_models_dir=tmp_path/"models"
    music.settings.ace_check_zh=True
    (tmp_path/"paraformer").mkdir()
    for name in ("model.int8.onnx","tokens.txt"):
        (tmp_path/"paraformer"/name).touch()
    samples=np.sin(2*np.pi*220*np.arange(30*44100)/44100)
    monkeypatch.setattr(music,"_render",lambda _:np.column_stack((samples,samples)).astype("float32"))
    monkeypatch.setattr(vocal_check,"transcribe",lambda *args:[(0,20,lyric.replace("没",""))])
    monkeypatch.setattr(vocal_check,"second_opinion",lambda *args:lyric)
    monkeypatch.setattr(stem_separator,"separate",lambda _:pytest.fail("unnecessary separation"))
    assert music._render_vocal_guide(tmp_path,"ver_b",92,blueprint=bp).exists()


def test_approved_instrumental_score_survives_expansion_and_can_be_muted(tmp_path,monkeypatch):
    from app.services import stem_separator
    from app.services.instrumental_hook import play_score
    from app.services.phrase_score import compose_hook
    from app.services.lyric_editor import project_timeline
    from app.services.recording_state import windows
    music,bp = local(tmp_path,source("春天经过这里\n听见你在楼下\n我没关灯\n想听你再喊一遍"))
    sr = 44100
    clip_dir = music.settings.media_dir / bp.project_id / "preview"
    clip = music.generate_hook(clip_dir, "ver_b", 92, blueprint=bp)
    score = compose_hook(bp,"ver_b")
    version = dict(version_id="ver_b",hook_audio_url=f"/media/{bp.project_id}/preview/{clip.name}",
                   instrumental=True,lyric_cues=score.lyric_cues())
    music.project["hook_versions"]=[version]

    def render(request, *, source):
        assert source == clip and request["task_type"] == "repaint"
        # The model's context is intentionally different from the selected take.
        wave = (.08*np.sin(2*np.pi*180*np.arange(sr*request["duration"],dtype=np.float32)/sr))
        return np.column_stack((wave,wave))

    monkeypatch.setattr(music, "_render", render)
    monkeypatch.setattr(stem_separator, "separate", lambda mix: (np.zeros_like(mix),mix.copy()))
    tracks = music.generate_full(tmp_path, "ver_b", 92, 150, blueprint=bp)
    def center(key):
        return sf.read(tracks[key], start=46*sr, frames=28*sr, dtype="float32")[0][:,0]
    def correlation(key, reference):
        return np.corrcoef(center(key), reference[sr:-sr,0])[0,1]
    backing, melody = play_score("ver_b",bp)
    assert correlation("guide_vocal", melody) > .999
    assert correlation("instrumental", backing) > .999
    assert correlation("full_mix", sf.read(clip)[0]) > .95
    assert all(sf.info(path).duration == 150 for path in tracks.values())
    project = dict(blueprint=bp.model_dump(), hook_versions=[version], music_engine="acestep",
                   full_assets=dict(duration_sec=150, version_id="ver_b"))
    assert windows(project)["chorus_30s"] == {"start_sec":45,"duration_sec":30}
    rows = [row for row in project_timeline(project) if row.section_id=="sec_c1"]
    assert [row.start_time_sec for row in rows] == [round(45+cue["start_sec"],3) for cue in score.cues]


def test_instrumental_arranger_only_sees_reference_rhythm_and_keeps_stems(tmp_path, monkeypatch):
    from app.services import stem_separator
    settings = Settings(_env_file=None, data_dir=tmp_path, local_music_engine="acestep",
                        mock_mode=True, ace_instrumental=True)
    src = source()
    bp = get_providers(settings).llm.synthesize(src, "proj_"+"a"*32)
    project = {"mock_mode":True, "music_engine":"acestep","inspiration":src.model_dump()}
    music = get_providers(settings, project).music

    def render(request, *, source):
        assert request["lyrics"] == "[Instrumental]" and request["task_type"] == "cover-nofsq"
        assert not any(s in str(request) for s in ("宋冬野","陈奕迅","汽笛","humming.wav"))
        assert sf.info(source).duration==30 and sf.info(source).samplerate==48000
        t = np.arange(30*44100)*2*np.pi/44100
        return np.column_stack([np.sin(220*t),np.cos(165*t)]).astype("float32")*.17 + .03*np.sin(t[:,None]*330)

    monkeypatch.setattr(music, "_render", render)
    monkeypatch.setattr(stem_separator, "separate", lambda x:(x*0,x))
    assert music.arrangement_source == "ace-step"
    hook=music.generate_hook(tmp_path,"ver_a",92,blueprint=bp)
    for path in (hook, tmp_path/"backing_ver_a.wav", tmp_path/"melody_ver_a.wav"):
        info=sf.info(path)
        assert (info.frames, info.samplerate, info.channels, info.subtype)==(30*44100,44100,2,"PCM_24")
