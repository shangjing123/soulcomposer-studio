import base64
from io import BytesIO
import json
import time
from threading import Barrier
import soundfile as sf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.phone_arrangement import SongArranger
from app.services import vocal_studio as studio
from app.services.songwriting import _understand

ROUTE='/api/v1/inspiration/vocal-song'
AUTH={'X-Arrangement-Pass':'private-pass'}
PITCH=[440*2**((n-69)/12) if i<17 else None for n in [55,59,57,55,59,62,60,59,57,55] for i in range(20)]
BODY=dict(reference=dict(expression_artist='万能青年旅店',timbre_artist='赵雷',genre='温柔摇滚',moods=['深夜'],
           humming_metadata=dict(duration_sec=10,pitch_contour_hz=PITCH,waveform_peaks=[.75]*64)),
          focus='秦皇岛',instrument='acoustic',
          lyrics=dict(title='车铃',verse=['还没亮的天','雪落在车轮','你弯着腰','拨响一个清晨'],
                      chorus=['你说别等了','骑着风去远方','你说别等了','我偏在门外等到天亮'],bridge=['雨又落在肩膀','后来我学会了远行']))

def test_real_lyrics_and_unlocked_melody_are_the_only_conditions(tmp_path):
    bodies=[]
    for side in 'AB':
        req=studio.VocalRequest(**BODY,take=side)
        ref=_understand(req,Settings(data_dir=tmp_path))
        body=studio.composition(req,ref)
        assert body['model']=='google/lyria-4' and body['stream']
        parts=body['messages'][0]['content']
        text=parts[-1]['text']
        assert all(x in text for x in ['普通话','[Verse]','[Chorus]','[Bridge]','我偏在门外等到天亮','铜管'])
        assert not any(x in text for x in ['赵雷','秦皇岛','万能青年旅店','pitch_contour','BPM','timeline','No vocals'])
        if side=='A':
            assert len(parts)==2 and parts[0]['type']=='input_audio'
            info=sf.info(BytesIO(base64.b64decode(parts[0]['input_audio']['data'])))
            assert 3<=info.duration<=10.01 and info.channels==1
        else:
            assert len(parts)==1 and 'input_audio' not in str(body)
        bodies.append(body)
    assert bodies[0]!=bodies[1]

def test_new_private_song_routes_idempotent_independent_and_recoverable(tmp_path,monkeypatch):
    settings=Settings(data_dir=tmp_path,melody_review_only=True,songwriting_enabled=True)
    service=SongArranger(tmp_path/'tracks','private-pass',lambda:'test')
    calls=[]
    gate=Barrier(2,timeout=3)
    def render(req,ref,folder,update,credential):
        calls.append(req.take)
        if len(calls)<=2: gate.wait()
        for name in ('preview','full','bed'):
            (folder/(name+'.m4a')).write_bytes(name.encode())
        return dict(duration=156,offset=43,cues=[],approximate=True,peaks=[12,35])
    monkeypatch.setattr(studio,'render',render)
    with TestClient(create_app(settings,arranger=service)) as c:
        def submit(side='A',body=BODY):
            r=c.post(ROUTE,json=dict(body,take=side),headers=AUTH)
            assert r.status_code==200,r.text
            return r.json()['id']
        def wait(key):
            for _ in range(120):
                j=c.get(ROUTE,params={'id':key},headers=AUTH).json()
                if j['phase']=='ready':return j
                time.sleep(.03)
            raise AssertionError(j)
        assert c.post(ROUTE,json=dict(BODY,take='A')).status_code==403
        assert c.get(ROUTE,params={'id':'../foo'},headers=AUTH).status_code in (404,422)
        assert c.post(ROUTE,json=dict(BODY,take='X'),headers=AUTH).status_code==422
        a=submit()
        assert submit()==a
        b=submit('B')
        assert a!=b and wait(a)['duration']==156 and wait(b)['offset']==43
        assert sorted(calls)==['A','B'] and submit('B')==b
        assert c.get(ROUTE,params={'id':a,'audio':'full'}).status_code==403
        assert c.get(ROUTE,params={'id':a,'audio':'preview'},headers=AUTH).content==b'preview'
        assert c.get(ROUTE,params={'id':b,'audio':'bed'},headers=AUTH).content==b'bed'
        assert c.get(ROUTE,params={'id':b,'audio':'../pass'},headers=AUTH).status_code==422
        lyrics=dict(BODY['lyrics'],chorus=['那年春天','骑着风去远方'])
        assert submit('A',dict(BODY,lyrics=lyrics))!=a
        assert len(calls)<=3

def test_draft_route_preserves_original(tmp_path):
    service=SongArranger(tmp_path/'tracks','private-pass',lambda:None)
    settings=Settings(data_dir=tmp_path,melody_review_only=True,songwriting_enabled=True)
    path='/api/v1/inspiration/vocal-lyrics'
    body=dict(reference=BODY['reference'],focus=BODY['focus'],mode='original',
              story='\n'.join(BODY['lyrics']['verse']+BODY['lyrics']['chorus']))
    with TestClient(create_app(settings,arranger=service)) as c:
        assert c.post(path,json=body).status_code==403
        reply=c.post(path,json=body,headers=AUTH)
        assert reply.status_code==200,reply.text
        assert reply.json()['chorus']==BODY['lyrics']['chorus']


def test_restore_pending_pair_by_receipt_without_new_charge(tmp_path,monkeypatch):
    service=SongArranger(tmp_path/'tracks','private-pass',lambda:'test')
    settings=Settings(data_dir=tmp_path,melody_review_only=True,songwriting_enabled=True)
    calls=[]
    def render(req,ref,folder,update,credential):
        calls.append(req.take)
        return dict(duration=150,offset=34,cues=[],approximate=True,peaks=[])
    monkeypatch.setattr(studio,'render',render)
    with TestClient(create_app(settings,arranger=service)) as c:
        token='8'*64
        payload=dict(BODY,take='B')
        done=c.post(ROUTE,params={'receipt':token},json=payload,headers=AUTH)
        assert done.status_code==200
        found=c.get(ROUTE,params={'id':token},headers=AUTH)
        assert found.status_code==200 and done.json()['id']==found.json()['id']
        assert c.post(ROUTE,params={'receipt':token},json=dict(BODY,take='A'),headers=AUTH).status_code==409
        assert c.post(ROUTE,params={'receipt':'../x'},json=payload,headers=AUTH).status_code==422
        assert calls==['B']


def test_loss_after_sending_does_not_retry_paid_work(monkeypatch,tmp_path):
    def offline(body,token):
        calls.append(1)
        raise TimeoutError
    calls=[]
    monkeypatch.setattr(studio.kilo_lyria,'post_chat',offline)
    service=SongArranger(tmp_path/'tracks','private-pass',lambda:'test')
    settings=Settings(data_dir=tmp_path,melody_review_only=True,songwriting_enabled=True)
    with TestClient(create_app(settings,arranger=service)) as c:
        payload=dict(BODY,take='B')
        job=c.post(ROUTE,json=payload,headers=AUTH).json()
        for _ in range(80):
            job=c.get(ROUTE,params={'id':job['id']},headers=AUTH).json()
            if job['phase']=='failed':break
            time.sleep(.02)
        assert job['phase']=='failed'
        assert c.post(ROUTE,json=payload,headers=AUTH).status_code==409
        assert calls==[1]
