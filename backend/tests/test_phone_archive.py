import json
import time
from unittest.mock import Mock
import pytest
import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient
from app.main import create_app
from app.config import Settings
from app.services.phone_arrangement import SongArranger
from app.services.phone_archive import Archive
from app.services import vocal_studio
from test_vocal_studio import BODY

BASE='/api/v1/inspiration/vocal-'
CLIENT={'X-Soul-Client':'studio'}
OWNER={**CLIENT,'X-Arrangement-Pass':'owner-code'}
CLOUD={**CLIENT,'X-Arrangement-Pass':'studio-code'}
def sign(c,name,headers=CLIENT,action='register',password='this-is-not-real-123'):
    return c.post(BASE+'account',headers=headers,json=dict(action=action,username=name,password=password))
def create(folder,key,take):
    folder=folder/'songs'/key
    folder.mkdir(exist_ok=True)
    samples=np.zeros((44100,2))
    for name in ['full','bed']:
        sf.write(folder/(name+'.wav'),samples,44100)
    (folder/'ready.json').write_text(json.dumps(dict(id=key,take=take,title="前一首歌",phase='ready',
        cues=[dict(start=0,end=1,text='同一段回忆',section='chorus')],duration=1,offset=0)))

@pytest.fixture
def setup(tmp_path):
    owner=SongArranger(tmp_path/'tracks','studio-code',Mock(side_effect=AssertionError('cloud')))
    app=create_app(Settings(data_dir=tmp_path,melody_review_only=True,songwriting_enabled=True),arranger=owner)
    app.state.finish.ticket='owner-code'
    create(tmp_path,'a'*64,'A')
    create(tmp_path,'b'*64,'B')
    app.state.finish.archive=Archive(tmp_path,app.state.finish)
    with TestClient(app,base_url="https://testserver") as c:
        yield c,app
    owner.credential.assert_not_called()

def test_login_claim_versions_drafts_and_isolation(setup):
    c,app=setup
    def library():return c.get(BASE+'library')
    assert library().status_code==401
    assert sign(c,'小路',OWNER).status_code==200
    rows=library().json()
    assert len(rows)==2 and rows[0]['generation']==rows[1]['generation']
    assert len({x['project'] for x in rows})==1
    edit=dict(generation=rows[0]['generation'],idea='换成冬天的车站',title='新标题',words='墙上的挂钟',artist='陈奕迅',work='十年',genre='民谣')
    assert c.post(BASE+'draft',json=edit,headers=CLIENT).status_code==200
    assert library().json()[0]['draft']['idea']==edit['idea']
    assert sign(c,'小路',action='logout').status_code==200
    assert sign(c,'另一位',OWNER).status_code==200
    assert library().json()==[]
    assert c.get(BASE+'song?id='+'a'*64,headers=OWNER).status_code==404
    assert c.post(BASE+'draft',json=edit,headers=CLIENT).status_code==404
    assert sign(c,'另一位',action='logout').status_code==200
    assert sign(c,'小路',action='login',password='not-the-right-password').status_code==401
    assert sign(c,'小路',action='login').status_code==200
    assert library().json()[0]['draft']['words']=='墙上的挂钟'

def test_creation_saved_under_signed_in_user(setup,monkeypatch):
    c,app=setup
    def fake(req,ref,folder,update,credential):
        for name in ('bed','full'):sf.write(folder/(name+'.wav'),np.zeros((44100,2)),44100)
        return dict(cues=[dict(start=0,end=1,section='verse',text='新歌')],duration=1)
    monkeypatch.setattr(vocal_studio,'render',fake)
    assert sign(c,'新客户').status_code==200
    for n in range(2):
        jobs=[]
        for side in 'AB':
            url=BASE+'song?project='+'f'*32+'&generation='+str(n)*32
            v=c.post(url,json={**BODY,"take":side,"lyrics":{**BODY["lyrics"],"title":'歌'+str(n),"verse":['夜里来信'+str(n)]}},headers=CLOUD)
            assert v.status_code==200,v.text
            jobs.append(v.json()['id'])
        # Each generation uses both slots. Wait for the background writes before the next pair.
        deadline=time.monotonic()+10
        while time.monotonic()<deadline and any(app.state.songs.get(key)['phase']!='ready' for key in jobs):
            time.sleep(.02)
        assert all(app.state.songs.get(key)['phase']=='ready' for key in jobs)
    app.state.arranger.pool.shutdown(wait=True)
    items=c.get(BASE+'library').json()
    assert len(items)==4
    assert all(i['artist']=='万能青年旅店' and i['work']=='秦皇岛' for i in items)
    assert len({r['project'] for r in items})==1
    assert len({r['generation'] for r in items})==2

