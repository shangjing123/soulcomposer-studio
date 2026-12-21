from io import BytesIO
from threading import Event
import time

from fastapi.testclient import TestClient
import soundfile as sf

from app.config import Settings
from app.main import create_app
from app.services.songwriting import ListenRequest,listen_plan
from app.services.phone_arrangement import SongArranger,make_guide

ROUTE='/api/v1/inspiration/arrangement'
AUTH={'X-Arrangement-Pass':'private-pass'}
NOTES=[55,59,57,55,59,62,60,59,57,55]
PITCH=[440*2**((n-69)/12) if i<17 else None for n in NOTES for i in range(20)]
BODY=dict(reference=dict(expression_artist='陈奕迅',timbre_artist='赵雷',genre='流行抒情',moods=['深夜'],
           humming_metadata=dict(duration_sec=10,pitch_contour_hz=PITCH,waveform_peaks=[.75]*64)),
          focus='十年',instrument='acoustic',development='echo')


def test_guide_only_contains_music(tmp_path):
    req=ListenRequest.model_validate(BODY)
    plan=listen_plan(req,Settings(data_dir=tmp_path))
    wav,rendered,instructions=make_guide(plan,req)
    assert 45<=sf.info(BytesIO(wav)).duration<54
    assert len(rendered)>=45*44100
    assert '陈奕迅' not in instructions and '十年' not in instructions and '赵雷' not in instructions
    assert str(plan.bpm) in instructions and 'no vocals' in instructions.lower()
    assert 'acoustic guitar' in instructions.lower()


def test_arrangement_is_private_and_idempotent(tmp_path):
    service=SongArranger(tmp_path/'tracks','private-pass',lambda:'test')
    calls=[]
    block=Event()
    def fake(plan,req,folder,update):
        calls.append(plan.key)
        block.wait(2)
        (folder/'chorus.m4a').write_bytes(b'private')
    service.process=fake
    app=create_app(Settings(data_dir=tmp_path,melody_review_only=True,songwriting_enabled=True),arranger=service)
    with TestClient(app) as c:
        assert c.post(ROUTE,json=BODY).status_code==403
        assert c.post(ROUTE,json={**BODY,'development':'bogus'},headers=AUTH).status_code==422
        first=c.post(ROUTE,json=BODY,headers=AUTH).json()
        assert first['id']==c.post(ROUTE,json=BODY,headers=AUTH).json()['id']
        assert c.get(ROUTE,params={'id':first['id']}).status_code==403
        block.set()
        for _ in range(100):
            state=c.get(ROUTE,params={'id':first['id']},headers=AUTH).json()
            if state['phase']=='ready': break
            time.sleep(.02)
        assert state['phase']=='ready'
        assert c.post(ROUTE,json=BODY,headers=AUTH).json()['phase']=='ready'
        assert c.get(ROUTE,params={'id':first['id'],'audio':1},headers=AUTH).content==b'private'
        assert len(calls)==1


def test_deepseek_is_not_a_local_fallback(monkeypatch,tmp_path):
    from app.services.kilo_text import DeepSeek
    from app.services.songwriting import SongRequest,write_song
    from app.services import kilo_lyria
    import json
    seen=[]
    def complete(body, token):
        seen.append(body)
        return 200,{'choices':[{'message':{'content':json.dumps(dict(title='街角',development='echo',
            lines=['雨落在门外','水声敲着窗','你递来一把伞','小声说','灯怎么又亮了','我早该回家','灯怎么又亮了','我还在等你']))}}]}
    monkeypatch.setattr(kilo_lyria,'post_chat',complete)
    req=SongRequest(reference=BODY['reference'],focus=BODY['focus'],mode='story',story='等雨停',engine='deepseek')
    song=write_song(req,Settings(data_dir=tmp_path),DeepSeek(lambda:'test'))
    assert song.engine=='deepseek' and song.title=='街角' and len(song.lyrics)==8
    assert seen[0]['model'].startswith('deepseek/')
    assert not any(key in str(seen) for key in ['陈奕迅','十年','pitch_contour_hz'])


def test_two_versions_and_window_are_separate(tmp_path):
    from app.services.phone_arrangement import ArrangeRequest,Change
    import pytest
    req=ArrangeRequest.model_validate(dict(BODY,take="B"))
    p=listen_plan(req,Settings(data_dir=tmp_path))
    assert 'contrasting' in make_guide(p,req)[2]
    with pytest.raises(ValueError):
        Change(base='../foo',action='edit',start=0,idea='鼓轻一点')
    with pytest.raises(ValueError):
        Change(base='a'*64,action='edit',start=-2,idea='鼓轻一点')


def test_band_reference_affects_prompts_without_names(tmp_path):
    from app.services.music_direction import reference_options
    from app.services.songwriting import _prompt
    req=ListenRequest.model_validate({**BODY,'reference':{**BODY['reference'],'expression_artist':'万青'},'focus':'秦皇岛'})
    profile=reference_options(req.reference,focus=req.focus)
    assert profile.artist=='万能青年旅店'
    assert {'秦皇岛','杀死那个石家庄人','山雀','采石','河北墨麒麟'}<={t.title for t in profile.options}
    assert '铜管' in profile.style.arrangement
    _,_,text=make_guide(listen_plan(req,Settings(data_dir=tmp_path)),req)
    assert 'brass' in text and '秦皇岛' not in text and '万能青年旅店' not in text
