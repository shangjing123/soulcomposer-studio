"""Public API integration over real WAVs, temporary SQLite state and local jobs."""
import base64
import io
import json
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.main import create_app
from app.services.release_bundler import RELEASE_NAMES

API = '/api/v1'
DURATION = 34


def wav(seconds, rate=8000, freq=220, fmt='WAV'):
    output = io.BytesIO()
    sf.write(output, .18*np.sin(2*np.pi*freq*np.arange(int(seconds*rate))/rate), rate, format=fmt)
    return output.getvalue()


@pytest.fixture
def song(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, mock_full_duration_sec=3))
    with TestClient(app) as c:
        bp = c.post(API+'/inspiration/synthesize', data={'genre':'folk','text_fragments':'旧车站'}).json()
        pid = bp['project_id']
        path = app.state.settings.media_dir / pid / 'original'
        path.mkdir(parents=True)
        native = .15*np.sin(2*np.pi*196*np.arange(44100*DURATION)/44100)
        sf.write(path/'inst.wav', np.column_stack([native,native]), 44100, subtype='PCM_24')
        for name, color in [('a.jpg','#aaffcc'),('b.jpg','#ff0000')]:
            Image.new('RGB',(3000,3000),color).save(path/name)
        url = f'/media/{pid}/original/'
        assets = dict(version_id='ver_a', full_mix_url=url+'inst.wav', guide_vocal_url=url+'inst.wav',
                      instrumental_url=url+'inst.wav',duration_sec=DURATION, cover_candidates=[url+'a.jpg',url+'b.jpg'])
        bp['persona_diagnosis']['recommended_key']='G major'
        bp['lyrics_structured'][-2]['lines'][0]['text'] = '<img onerror="lyric">'
        app.state.store.update_project(pid, dict(blueprint=bp, full_assets=assets, selected_title='</title><script>x()</script>',
                                              selected_cover_url=url+'a.jpg', bundle_download_url='old.zip'))
        yield c,pid,app


def detail(song):
    c,pid,_=song
    r=c.get(f'{API}/projects/{pid}')
    assert r.status_code==200, r.text
    return r.json()


def mix(song, raw, **fields):
    c,pid,_=song
    return c.post(API+'/studio/mix-vocal', data=dict({'project_id':pid,'expected_revision':0,'version_id':'ver_a','request_id':str(uuid4())}, **fields),
                  files={'raw_vocal_audio':('name.unrelated',raw,'application/octet-stream')})


def prepare(song, semitones, revision):
    c,pid,_=song
    return c.post(API+'/studio/prepare-recording',json={'project_id':pid,'expected_revision':revision,'pitch_semitones':semitones})


def result(song, response, status='COMPLETED'):
    assert response.status_code==202,response.text
    c,_,_=song
    for _ in range(500):
        state=c.get(API+'/tasks/'+response.json()['task_id']).json()
        if state['status'] in ('COMPLETED','FAILED'):
            assert state['status']==status,state
            return state['result']
        time.sleep(.05)
    pytest.fail('job did not finish')


def test_recording_modes_share_and_release(song):
    c,pid,app=song
    p=detail(song)
    assert p['recording_backing']['pitch_semitones']==0
    assert p['recording_window']=={'chorus_30s':{'start_sec':4,'duration_sec':30},'full_song':{'start_sec':0,'duration_sec':34}}
    app.state.settings.mock_mode=False  # local DSP must run with no external providers
    shifted=result(song,prepare(song,2,0))['recording_backing']
    assert shifted['key'].lower()=='a major' and shifted['pitch_semitones']==2
    assert shifted['instrumental_url']!=shifted['source_instrumental_url']==p['full_assets']['instrumental_url']
    options=dict(pitch_semitones=2, calibration_offset_ms=17, calibration_source='manual')
    raw=wav(30)
    rid=str(uuid4())
    first=mix(song,raw,record_mode='chorus_30s',expected_revision=1,request_id=rid,**options)
    chorus=result(song,first)
    rec=chorus['chorus_recording']
    assert rec['processing']['key'].lower()=='a major'
    assert rec['start_sec']==4 and rec['duration_sec']==30 and rec['pitch_semitones']==2
    assert chorus['master_wav_url']==rec['master_url'] and chorus['processed_vocal_url']==rec['processed_vocal_url']
    assert c.get(rec['processed_vocal_url']).content!=c.get(rec['master_url']).content
    assert mix(song,raw,record_mode='chorus_30s',expected_revision=1,request_id=rid,**options).json()==first.json()
    assert mix(song,wav(30,freq=250),record_mode='chorus_30s',expected_revision=1,request_id=rid,**options).status_code==409
    d=detail(song)
    assert d['human_master_url'] is None and d['human_recording'] is None
    assert d['share_card_url']==chorus['share_card_payload']['share_card_url']
    html=c.get(d['share_card_url']).text
    assert '&lt;script&gt;x()&lt;/script&gt;' in html and '<script>x()</script>' not in html
    assert base64.b64encode(c.get(rec['master_url']).content).decode() in html
    assert base64.b64encode(c.get(p['selected_cover_url']).content).decode() in html
    assert 'timeupdate' in html and 'animation-play-state' in html and '快照' in html
    full=result(song,mix(song,wav(34),expected_revision=2,**options))['human_recording']
    d=detail(song)
    assert d['chorus_recording']==rec and d['human_master_url']==full['master_url']
    assert d['human_instrumental_url']==full['instrumental_url']
    assert c.get(full['instrumental_url']).content==c.get(shifted['instrumental_url']).content
    assert full['metrics']['integrated_lufs']==pytest.approx(-14,abs=.2)
    assert d['bundle_download_url'] is None
    cover=p['full_assets']['cover_candidates'][1]
    exp=dict(project_id=pid, expected_revision=3, final_song_title='测试歌名', artist_name='新人', lyricist_name='甲',
             composer_credit='Mock 编曲',selected_cover_url=p['selected_cover_url'],use_human_vocal_master=True)
    export=lambda **args:c.post(API+'/release/export-bundle',json={**exp,**args})
    assert export().status_code==409
    timing=[{'line_id':line['line_id'],'start_sec':round(i*.87+.123,3)} for i,line in enumerate(d['timeline'])]
    save=c.post(API+'/studio/lyric-timing',json=dict(project_id=pid,expected_revision=3,timings=timing,confirmed=True))
    assert save.status_code==200,save.text
    assert save.json()['timeline'][0]['start_time_sec']==.123 and save.json()['lyric_timing_source']=='manual'
    change=c.post(API+'/studio/select-cover',json=dict(project_id=pid,expected_revision=4,selected_cover_url=cover))
    assert change.status_code==200 and change.json()['human_recording']==full
    assert c.get(d['share_card_url']).text==html
    assert export(expected_revision=4,selected_cover_url=cover).status_code==409
    assert export(expected_revision=5).status_code==409
    r=export(expected_revision=5,selected_cover_url=cover)
    assert r.status_code==200,r.text
    with zipfile.ZipFile(io.BytesIO(c.get(r.json()['bundle_download_url']).content)) as z:
        assert [n.split('/')[-1] for n in z.namelist()]==list(RELEASE_NAMES)
        data=[z.read(n) for n in z.namelist()]
        assert data[0]==c.get(full['master_url']).content and data[1]==c.get(shifted['instrumental_url']).content
        assert data[3]==c.get(cover).content
        assert '[00:00.123]' in data[2].decode() and '[ti:测试歌名]' in data[2].decode()
        assert all(k in data[5].decode() for k in ['manual','17','LUFS','Mock','A major'])
    save=c.post(API+'/studio/lyric-timing',json=dict(project_id=pid,expected_revision=5,timings=timing,confirmed=False))
    assert save.json()['bundle_download_url'] is None and save.json()['human_recording']==full
    saved=c.post(API+'/studio/replace-lyric',json=dict(project_id=pid,expected_revision=6,line_id='v1_1',expected_text='雨落在旧街的窗前',replacement_text='你落在旧街的窗前'))
    assert saved.status_code==200,saved.text
    for key in ['human_master_url','human_instrumental_url','chorus_recording','human_recording','share_card_url']:
        assert saved.json()[key] is None
    assert saved.json()['lyric_timing_source']=='estimated' and not saved.json()['lyric_timing_confirmed']


@pytest.mark.parametrize('field,value,status',[('expected_revision',5,409),('version_id','ver_b',409),('pitch_semitones',1,409),
    ('pitch_semitones',7,422),('calibration_offset_ms',5001,422),('calibration_source','invented',422),('request_id','bad',422)])
def test_upload_fields(song,field,value,status):
    assert mix(song,wav(34),**{field:value}).status_code==status
    assert detail(song)['active_task'] is None


@pytest.mark.parametrize('raw',[b'invalid',wav(1),wav(34,fmt='FLAC')],ids=['malformed','short','wrong_container'])
def test_rejected_upload_cleanup(song,raw):
    assert mix(song,raw).status_code==422
    assert not list(song[2].state.settings.data_dir.rglob('take_*.wav'))
    assert not detail(song)['active_task']


def test_chorus_upload_validates_positive_crop_before_reserving(song):
    c, _, app = song
    fields = dict(record_mode='chorus_30s', latency_offset_ms=5000)
    for seconds in (30, 34.749):
        rejected = mix(song, wav(seconds), **fields)
        assert rejected.status_code == 422, rejected.text
        assert '250' in rejected.json()['detail']
        assert detail(song)['active_task'] is None
        assert not list(app.state.settings.data_dir.rglob('take_*.wav'))
    for revision, seconds in enumerate((34.75, 35)):
        accepted = mix(song, wav(seconds), expected_revision=revision, **fields)
        recording = result(song, accepted)['chorus_recording']
        assert recording['duration_sec'] == 30
        stem, rate = sf.read(io.BytesIO(c.get(recording['processed_vocal_url']).content))
        assert rate == 44100 and stem.shape == (30 * rate, 2)
        if seconds == 35:
            assert np.std(stem[-rate // 5:, 0]) > .02


def test_timing_validation_and_atomicity(song):
    c,pid,_=song
    initial=detail(song)
    timing=[dict(line_id=t['line_id'],start_sec=i+1) for i,t in enumerate(initial['timeline'])]
    for bad in [timing[:-1],timing[::-1],[timing[0],*timing[:-1]],[{**timing[0],'start_sec':3},*timing[1:]],
                [*timing[:-1],{**timing[-1],'start_sec':35}],[{**timing[0],'start_sec':'NaN'},*timing[1:]]]:
        r=c.post(API+'/studio/lyric-timing',json=dict(project_id=pid,expected_revision=0,confirmed=True,timings=bad))
        assert r.status_code==422,r.text
    assert detail(song)==initial


def test_overflowing_timing_number_returns_validation_error(song):
    c, pid, _ = song
    before = detail(song)
    timings = [dict(line_id=t['line_id'], start_sec=i+1) for i, t in enumerate(before['timeline'])]
    timings[0]['start_sec'] = 'OVERFLOW'
    body = json.dumps(dict(project_id=pid, expected_revision=0, confirmed=True, timings=timings))
    with TestClient(song[2], raise_server_exceptions=False) as public:
        response = public.post(API+'/studio/lyric-timing', content=body.replace('"OVERFLOW"', '1e999'),
                               headers={'Content-Type': 'application/json'})
    assert response.status_code == 422, response.text
    assert response.json()['detail'][0]['loc'] == ['body', 'timings', 0, 'start_sec']
    assert detail(song) == before


def test_concurrent_reservation_and_expired_worker(song,monkeypatch):
    from app.services import vocal_dsp
    c,pid,app=song
    entered,release=Event(),Event()
    orig=vocal_dsp.mix_vocal_take
    def hold(*a,**kw):
        entered.set()
        assert release.wait(10)
        return orig(*a,**kw)
    monkeypatch.setattr(vocal_dsp,'mix_vocal_take',hold)
    raw=wav(30)
    opts=dict(record_mode='chorus_30s',request_id=str(uuid4()))
    with ThreadPoolExecutor(2) as pool:
        f=pool.submit(mix,song,raw,**opts)
        try:
            assert entered.wait(4)
            first=f.result()
            replay=mix(song,raw,**opts)
            assert first.json()==replay.json()
            assert mix(song,raw,**{**opts,'latency_offset_ms':2}).status_code==409
            assert prepare(song,1,0).status_code==409
            tid=first.json()['task_id']
            store=app.state.store
            task=store.get_task(tid)
            task['deadline_at']=time.time()-1
            store.put_task(tid,task)
            assert store.get_task(tid)['status']=='FAILED'
            replacement=store.create_task(pid,'covers',{'expected_revision':0})
        finally:
            release.set()
    app.state.runtime.pool.shutdown(wait=True)
    d=detail(song)
    assert d['active_task']==replacement and d['chorus_recording'] is None
    assert not (app.state.settings.media_dir/pid/tid).exists()


def test_oversize_upload_and_private_duplicate_cleanup(song,monkeypatch):
    import app.api.v1.recording as api
    _,_,app=song
    assert api.MAX_UPLOAD==64*1024*1024
    raw=wav(34)
    monkeypatch.setattr(api,'MAX_UPLOAD',len(raw)-1)
    assert mix(song,raw).status_code==413
    assert not list(app.state.settings.data_dir.rglob('take_*.wav'))
    monkeypatch.setattr(api,'MAX_UPLOAD',len(raw))
    monkeypatch.setattr(app.state.runtime,'dispatch',lambda tid:tid)
    request_id=str(uuid4())
    a=mix(song,raw,request_id=request_id)
    b=mix(song,raw,request_id=request_id)
    assert a.status_code==202 and a.json()==b.json()
    files=list(app.state.settings.data_dir.rglob('take_*.wav'))
    assert len(files)==1 and not files[0].is_relative_to(app.state.settings.media_dir)
    # A lost queue delivery should not keep an abandoned microphone capture.
    task=app.state.store.get_task(a.json()['task_id'])
    task['deadline_at']=time.time()-1
    app.state.store.put_task(task['task_id'],task)
    assert app.state.store.get_task(task['task_id'])['status']=='FAILED'
    assert not files[0].exists()


@pytest.mark.parametrize('kind',['hooks','expand'])
def test_regeneration_resets_recordings_and_timing(song,kind):
    c,pid,app=song
    store=app.state.store
    old=store.get_project(pid)
    store.update_project(pid,dict(human_master_url='old.wav',human_instrumental_url='old-bed.wav',chorus_recording={'old':True},
                                  human_recording={'old':True},share_card_url='old.html',lyric_timing_source='manual',
                                  lyric_timing_confirmed=True,lyric_timings=[{'line_id':'old','start_sec':.1}],
                                  hook_versions=[dict(version_id='ver_a',label='A',hook_audio_url='old.wav',duration_sec=30)]))
    if kind=='hooks':
        result(song,c.post(API+'/studio/generate-hook-demos',json={'project_id':pid}))
    else:
        result(song,c.post(API+'/studio/expand-full-song',json={'project_id':pid,'selected_version_id':'ver_a','selected_title':'新编曲'}))
    p=store.get_project(pid)
    assert p.get('human_master_url') is None
    assert all(p.get(k) is None for k in ['human_instrumental_url','human_recording','chorus_recording','share_card_url','bundle_download_url','lyric_timings'])
    assert not p['lyric_timing_confirmed'] and p['lyric_timing_source']=='estimated'
    assert p['editor_revision']==old.get('editor_revision',0)+1
    if kind=='hooks':
        assert p['full_assets'] is None and p.get('recording_backing') is None
    else:
        assert p['recording_backing']['source_instrumental_url']==p['full_assets']['instrumental_url']
        assert detail(song)['recording_window']['chorus_30s'] is None


@pytest.mark.parametrize('mutation',['revision','version','source','pitch'])
def test_changed_context_cannot_publish(song,monkeypatch,mutation):
    from app.services import vocal_dsp
    _,pid,app=song
    store=app.state.store
    original=vocal_dsp.mix_vocal_take
    def mutate_after_dsp(*args,**kw):
        out=original(*args,**kw)
        p=store.get_project(pid)
        if mutation=='revision': changes={'editor_revision':7}
        elif mutation=='pitch':
            changes={'recording_backing':{**detail(song)['recording_backing'],'pitch_semitones':2}}
        else:
            changes={'full_assets':{**p['full_assets'],('version_id' if mutation=='version' else 'instrumental_url'):
                    ('ver_b' if mutation=='version' else '/media/foreign/source.wav')}}
        store.update_project(pid,changes)
        return out
    monkeypatch.setattr(vocal_dsp,'mix_vocal_take',mutate_after_dsp)
    response=mix(song,wav(30),record_mode='chorus_30s')
    assert result(song,response,'FAILED') is None
    assert not (app.state.settings.media_dir/pid/response.json()['task_id']).exists()
    assert store.get_project(pid).get('chorus_recording') is None


def test_reject_foreign_bed_and_decoded_sample_budget(song,monkeypatch):
    from app.services import vocal_dsp
    _,pid,app=song
    assert vocal_dsp.MAX_DECODED_SAMPLES == 41472000
    monkeypatch.setattr(vocal_dsp,'MAX_DECODED_SAMPLES',200000)
    assert mix(song,wav(34)).status_code==422
    p=app.state.store.get_project(pid)
    app.state.store.update_project(pid,{'full_assets':{**p['full_assets'],'instrumental_url':'/media/foreign/source.wav'}})
    assert prepare(song,0,0).status_code==422
    assert mix(song,wav(34)).status_code==422
    assert not list(app.state.settings.data_dir.rglob('take_*.wav'))


def test_timing_that_collides_at_millisecond_resolution_is_rejected(song):
    c,pid,_=song
    rows=[dict(line_id=t['line_id'],start_sec=i+.1) for i,t in enumerate(detail(song)['timeline'])]
    rows[1]['start_sec']=.1001
    r=c.post(API+'/studio/lyric-timing',json=dict(project_id=pid,expected_revision=0,confirmed=True,timings=rows))
    assert r.status_code==422
    rows[1]['start_sec']=1.1
    rows[-1]['start_sec']=1e308
    assert c.post(API+'/studio/lyric-timing',json=dict(project_id=pid,expected_revision=0,confirmed=True,timings=rows)).status_code==422


def test_native_prepare_reuses_original_and_repeated_pitch_change_is_ready(song):
    c,pid,app=song
    a=result(song,prepare(song,0,0))['recording_backing']
    original=c.get(a['instrumental_url']).content
    b=result(song,prepare(song,-2,1))['recording_backing']
    again=result(song,prepare(song,-2,2))['recording_backing']
    assert again==b and b['key']=='F major'
    reset=result(song,prepare(song,0,3))['recording_backing']
    assert reset==a and original==c.get(a['instrumental_url']).content
    assert app.state.store.get_project(pid)['recording_backing']==a


def test_stale_prepare_cannot_replace_new_selection(song,monkeypatch):
    from app.services import vocal_dsp
    _,pid,app=song
    original=vocal_dsp.prepare_recording_backing
    def concurrent_switch(*args):
        output=original(*args)
        old=detail(song)['recording_backing']
        app.state.store.update_project(pid,{'recording_backing':{**old,'pitch_semitones':-1,'key':'F# major'}})
        return output
    monkeypatch.setattr(vocal_dsp,'prepare_recording_backing',concurrent_switch)
    r=prepare(song,3,0)
    result(song,r,'FAILED')
    assert detail(song)['recording_backing']['pitch_semitones']==-1
    assert not (app.state.settings.media_dir/pid/r.json()['task_id']).exists()


def test_card_rejects_invalid_snapshot_cover(song):
    _,pid,app=song
    p=detail(song)
    (app.state.settings.media_dir/pid/'original/a.jpg').write_bytes(b'broken cover')
    r=mix(song,wav(30),record_mode='chorus_30s')
    result(song,r,'FAILED')
    assert detail(song)['editor_revision']==p['editor_revision']
    assert detail(song)['share_card_url'] is None
    assert not (app.state.settings.media_dir/pid/r.json()['task_id']).exists()


def test_release_races_do_not_publish_stale_zips(song,monkeypatch):
    from app.api.v1 import release
    from app.services.audio_dsp import master_audio
    c,pid,app=song
    p=detail(song)
    # Use an actual mastered reference fixture for this race.
    file=app.state.settings.media_dir/pid/'original/inst.wav'
    signal,_=sf.read(file)
    sf.write(file,master_audio(signal),44100,subtype='PCM_24')
    real=release.build_bundle
    def during(*args):
        out=real(*args)
        app.state.store.edit_project(pid,0,lambda project: project.update(selected_cover_url=p['full_assets']['cover_candidates'][1]))
        return out
    monkeypatch.setattr(release,'build_bundle',during)
    b=dict(project_id=pid,final_song_title='末班车',artist_name='甲',lyricist_name='乙',composer_credit='演示',
           selected_cover_url=p['selected_cover_url'],use_human_vocal_master=False)
    assert c.post(API+'/release/export-bundle',json=b).status_code==409
    assert detail(song)['bundle_download_url'] is None
    assert not list(app.state.settings.media_dir.rglob('*.zip'))


def test_silent_capture_fails_without_publishing_any_assets(song):
    c,pid,app=song
    raw=io.BytesIO()
    sf.write(raw,np.zeros(8000*34),8000,format='WAV')
    r=mix(song,raw.getvalue())
    result(song,r,'FAILED')
    d=detail(song)
    assert d['human_recording'] is None and d['editor_revision']==0 and d['bundle_download_url']=='old.zip'
    assert '静音' in c.get(API+'/tasks/'+r.json()['task_id']).json()['error']
    assert not (app.state.settings.media_dir/pid/r.json()['task_id']).exists()


def confirm_current_timings(song):
    c, pid, _ = song
    p = detail(song)
    stamps = [{'line_id': t['line_id'], 'start_sec': .123 + i} for i, t in enumerate(p['timeline'])]
    r = c.post(API+'/studio/lyric-timing', json=dict(project_id=pid, expected_revision=p['editor_revision'],
                                                     confirmed=True, timings=stamps))
    assert r.status_code == 200, r.text
    assert r.json()['lyric_timing_confirmed'] is True
    return r.json()


def export_current_human(song):
    c, pid, _ = song
    p = detail(song)
    return c.post(API+'/release/export-bundle', json=dict(project_id=pid, final_song_title='雨夜', artist_name='甲',
                  lyricist_name='乙', composer_credit='Mock', expected_revision=p['editor_revision'],
                  selected_cover_url=p['selected_cover_url'], use_human_vocal_master=True))


@pytest.mark.parametrize('human', [False, True], ids=['reference_review', 'human_review'])
def test_preparing_key_keeps_review_only_when_reviewed_audio_survives(song, human):
    if human:
        result(song, mix(song, wav(DURATION)))
    before = confirm_current_timings(song)
    result(song, prepare(song, 1, before['editor_revision']))
    after = detail(song)
    assert after['full_assets']['full_mix_url'] == before['full_assets']['full_mix_url']
    assert after['timeline'] == before['timeline']
    assert after['human_master_url'] is None
    assert after['lyric_timing_confirmed'] is not human


@pytest.mark.parametrize('existing_full', [False, True], ids=['before_first_full', 'replaces_reviewed_full'])
def test_new_full_take_requires_fresh_timing_review(song, existing_full):
    if existing_full:
        result(song, mix(song, wav(DURATION)))
    before = confirm_current_timings(song)
    if existing_full:
        assert export_current_human(song).status_code == 200
    # Independent second performance with a two-second silent lead.
    voice = .18*np.sin(2*np.pi*246*np.arange(8000*DURATION)/8000)
    voice[:2*8000] = 0
    raw = io.BytesIO()
    sf.write(raw, voice, 8000, format='WAV')
    result(song, mix(song, raw.getvalue(), expected_revision=before['editor_revision']))
    after = detail(song)
    assert after['human_master_url'] != before['human_master_url']
    assert after['timeline'] == before['timeline'] and after['lyric_timing_source'] == 'manual'
    assert export_current_human(song).status_code == 409
    assert after['lyric_timing_confirmed'] is False
    confirm_current_timings(song)
    assert export_current_human(song).status_code == 200


def test_chorus_card_labels_inherited_timing_and_preserves_full_review(song):
    c, _, _ = song
    result(song, mix(song, wav(DURATION)))
    before = confirm_current_timings(song)
    chorus = result(song, mix(song, wav(30, freq=260), record_mode='chorus_30s', expected_revision=before['editor_revision']))
    html = c.get(chorus['share_card_url']).text
    assert '项目手动时间' in html and '尚未按本次副歌录唱校对' in html
    assert '已人工确认' not in html
    after = detail(song)
    assert after['human_master_url'] == before['human_master_url'] and after['lyric_timing_confirmed'] is True
    assert export_current_human(song).status_code == 200


def test_guide_and_human_timings_do_not_override_each_other(song):
    c,pid,app=song
    result(song,mix(song,wav(DURATION)))
    p=confirm_current_timings(song)
    assert p['guide_timeline'][0]['start_time_sec'] != .123 and not p['guide_timing_confirmed']
    stamps=[dict(line_id=t['line_id'],start_sec=.789+i) for i,t in enumerate(p['timeline'])]
    saved=c.post(API+'/studio/lyric-timing',json=dict(project_id=pid,expected_revision=p['editor_revision'],
                 track='guide',confirmed=True,timings=stamps))
    assert saved.status_code==200,saved.text
    data=saved.json()
    assert data['guide_timeline'][0]['start_time_sec']==.789 and data['guide_timing_confirmed']
    assert data['timeline'][0]['start_time_sec']==.123 and data['lyric_timing_confirmed']
    assert export_current_human(song).status_code==200
    from app.services.audio_dsp import master_audio
    file=app.state.settings.media_dir/pid/'original/inst.wav'
    signal,_=sf.read(file)
    sf.write(file,master_audio(signal),44100,subtype='PCM_24')
    ref=c.post(API+'/release/export-bundle',json=dict(project_id=pid,final_song_title='雨夜',
        artist_name='甲',lyricist_name='乙',composer_credit='Mock',selected_cover_url=p['selected_cover_url'],
        use_human_vocal_master=False))
    assert ref.status_code==200,ref.text
    with zipfile.ZipFile(io.BytesIO(c.get(ref.json()['bundle_download_url']).content)) as archive:
        lrc=archive.read(archive.namelist()[2]).decode()
        assert '[00:00.789]' in lrc and '[00:00.123]' not in lrc


def test_legacy_confirmation_without_performance_binding_requires_review(song):
    _, pid, app = song
    result(song, mix(song, wav(DURATION)))
    before = confirm_current_timings(song)
    # Same shape as projects persisted before confirmation tracked its reviewed master.
    p = app.state.store.get_project(pid)
    p.pop('lyric_timing_reviewed_master_url', None)
    app.state.store.put_project(pid, p)
    assert export_current_human(song).status_code == 409
    assert detail(song)['lyric_timing_confirmed'] is False and detail(song)['timeline'] == before['timeline']

def test_unreserved_superseded_proof_requires_older_revision_and_absent_uuid(song):
    c, pid, app = song
    raw = wav(DURATION)
    accepted_id = str(uuid4())
    accepted = mix(song, raw, request_id=accepted_id)
    result(song, accepted)
    old_revision = 0
    assert detail(song)['editor_revision'] > old_revision
    # Replay is resolved first, including after actual DSP advanced the revision.
    replay = mix(song, raw, request_id=accepted_id, expected_revision=old_revision)
    assert replay.status_code == 202 and replay.json() == accepted.json()
    collision = mix(song, wav(DURATION, freq=300), request_id=accepted_id)
    assert collision.status_code == 409 and 'code' not in collision.json()
    unknown_id = str(uuid4())
    stale = mix(song, raw, request_id=unknown_id, expected_revision=old_revision)
    assert stale.status_code == 409 and stale.json().get('code') == 'unreserved_superseded_revision'
    with app.state.store.connection() as db:
        assert db.execute('SELECT 1 FROM recording_requests WHERE id=?', (unknown_id,)).fetchone() is None
    future = mix(song, raw, expected_revision=detail(song)['editor_revision'] + 1)
    assert future.status_code == 409 and 'code' not in future.json()
    wrong_pitch = mix(song, raw, expected_revision=detail(song)['editor_revision'], pitch_semitones=1)
    assert wrong_pitch.status_code == 409 and 'code' not in wrong_pitch.json()


def test_unreserved_superseded_proof_excludes_transient_project_and_queue_conflicts(song):
    c, pid, app = song
    raw = wav(DURATION)
    cover = detail(song)['full_assets']['cover_candidates'][1]
    changed = c.post(f'{API}/studio/select-cover', json=dict(project_id=pid, expected_revision=0, selected_cover_url=cover))
    assert changed.status_code == 200 and changed.json()['editor_revision'] == 1
    store = app.state.store
    task = store.create_task(pid, 'covers', {'expected_revision':1})
    busy = mix(song, raw, expected_revision=0)
    assert busy.status_code == 409 and 'code' not in busy.json()
    assert store.claim_task(task)
    store.finish_task(task, status='FAILED', error='fixture')
    for i in range(8):
        store.put_task(f'task_fixture_{i}', dict(kind='covers', status='PENDING', deadline_at=time.time()+120, project_id=pid))
    full = mix(song, raw, expected_revision=0)
    assert full.status_code == 409 and '队列' in full.json()['detail'] and 'code' not in full.json()
