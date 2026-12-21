"""A phone can finish any saved take without paid calls or production credentials."""
import io
import json
from unittest.mock import Mock

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.phone_arrangement import SongArranger
from app.services.audio_dsp import audio_metrics, SAMPLE_RATE as SR

BASE='/api/v1/inspiration/vocal-'
SONG='a'*64
AUTH={'X-Arrangement-Pass':'local-only'}
LINE=BASE+'line?song='+SONG+'&index='

def tone(f,secs=1):
    t=np.arange(round(secs*SR))/SR
    return (.13*np.sin(2*np.pi*f*t)).astype('<f4')

@pytest.fixture
def local(tmp_path):
    deny=Mock(side_effect=AssertionError('external call'))
    app=create_app(Settings(data_dir=tmp_path,mock_mode=True,melody_review_only=True,songwriting_enabled=True),
                   arranger=SongArranger(tmp_path/'tracks','owner-only',deny))
    app.state.finish.ticket='local-only'
    for digit,side in [('a','A'),('b','B')]:
        path=tmp_path/'songs'/(digit*64)
        path.mkdir()
        bed=np.stack([tone(110,4)*.6,tone(165,4)*.6],axis=1)
        song=bed+tone(220,4)[:,None]
        sf.write(path/'full.wav',song,SR,subtype='PCM_24')
        sf.write(path/'bed.wav',bed,SR,subtype='PCM_24')
        job=dict(id=digit*64,phase='ready',take=side,title='街角',duration=4,offset=0,approximate=False,
                 cues=[dict(text='同一句',section='chorus',start=i+.5,end=i+1.5) for i in [0,2]])
        (path/'ready.json').write_text(json.dumps(job))
    with TestClient(app) as c:
        yield c
    deny.assert_not_called()

def upload(c,index=0,frequency=226):
    raw=tone(frequency)
    r=c.post(LINE+str(index)+'&start='+str(round((index*2+.5)*SR)),headers=AUTH,content=raw.tobytes())
    assert r.status_code==200,r.text
    return r.json()

def test_owner_and_limited_link_separate(local):
    assert local.get(BASE+'library').status_code==403
    assert local.get(BASE+'library',headers={'X-Arrangement-Pass':'owner-only'}).status_code==200
    songs=local.get(BASE+'library',headers=AUTH).json()
    assert {j['take'] for j in songs}=={'A','B'}
    assert all(j['title']=='街角' and 'request' not in j for j in songs)
    assert local.post(BASE+'research',headers=AUTH,json=dict(artist='歌手')).status_code==403
    assert local.post(LINE+'0&start=22050',content=tone(226).tobytes()).status_code==403
    assert local.post(LINE+'0&start=22050',headers=AUTH,content=bytes(SR*4)).status_code==422
    assert local.post(LINE+'0&start=22050',headers=AUTH,content=np.full(SR,np.nan,dtype='<f4').tobytes()).status_code==422
    assert local.post(LINE+'5&start=0',headers=AUTH,content=tone(226).tobytes()).status_code==422

def test_compare_and_master(local,tmp_path):
    first=upload(local)
    assert first['corrected'] and upload(local)==first
    second=upload(local,1,220)
    assert not second['corrected']
    def listen(tuned):
        url=BASE+'line?clip='+first['clip']+'&tuned='+str(tuned)
        assert local.get(url).status_code==403
        r=local.get(url,headers=AUTH)
        wave,rate=sf.read(io.BytesIO(r.content))
        assert wave.shape==(SR,2) and rate==SR
        return wave
    original,corrected=listen(False),listen(True)
    def pitch(w):
        spectrum=abs(np.fft.rfft(w.mean(axis=1)*np.hanning(SR)))
        return 205+np.argmax(spectrum[205:255])
    assert pitch(original)==226 and 220<pitch(corrected)<226
    assert abs(20*np.log10(original.std()/corrected.std()))<1
    def finish(items,song=SONG):
        return local.post(BASE+'master',headers=AUTH,json=dict(song=song,picks=items))
    picks=[dict(clip=first['clip'],tuned=True),dict(clip=second['clip'],tuned=False)]
    assert finish(picks[:1]).status_code==422
    assert finish(picks[::-1]).status_code==409
    assert finish(picks,'b'*64).status_code==409
    r=finish(picks)
    assert r.status_code==200
    target=tmp_path/'result.wav'
    target.write_bytes(r.content)
    info=sf.info(target)
    assert (info.samplerate,info.channels,info.frames,info.subtype)==(44100,2,SR*4,'PCM_24')
    metrics=audio_metrics(target)
    assert abs(metrics['integrated_lufs']+14)<.1 and metrics['true_peak_dbtp']<=-1
    assert finish(picks).content==r.content
    picks[0]['tuned']=False
    assert finish(picks).content!=r.content

def test_no_forcing_an_unrelated_melody(local):
    assert not upload(local,0,261)['corrected']

