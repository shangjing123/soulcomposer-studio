"""Only Google HTTP and (in the fast test suite) heavy model inference are replaced."""
import base64
from io import BytesIO
import json
from pathlib import Path
import time
import zipfile

from fastapi.testclient import TestClient
import httpx
import numpy as np
from PIL import Image
import pytest
import soundfile as sf

from app.main import create_app
from app.config import Settings


KEY = 'offline-fixture-not-a-real-key'
INPUT = {'expression_artist': '李宗盛', 'timbre_artist': '小明歌手',
         'text_fragments': '河边的老船票，门口的信箱。', 'genre': '城市民谣', 'request_id': '1' * 32}


def draft():
    return dict(titles=['船票', '留在河边', '回程'], persona='河岸旅人', summary='一封没有寄出的回信',
                tips=['靠近麦克风轻唱', '尾音放松'], bpm=76, key='D Minor', vocal_range='参考 D3–D4',
                imagery=['老船票', '信箱'], rhyme='轻声收尾', style='acoustic folk',
                instruments=['fingerstyle guitar', 'cello'], vocal='warm baritone',
                motif='D4 F4 G4 A4', cover='A river at dusk, empty mailbox by the shore',
                verse1=['雨落在旧街的窗前','你说离别也会回甘','微光落进了河湾','水边还有一只船'],
                chorus=['老船票还在身旁','信箱等在老地方','风把回程慢慢唱','我们在路上'],
                verse2=['沿着长街往回走','忘了最后一班船','我把心事写成歌','把它寄给从前'],
                comment='一张船票，等一封信。', notes='让木吉他带出河水的节奏。')


def reply(part):
    return httpx.Response(200, json={'status':'completed', 'steps':[
        {'type':'user_input','content':[{'type':'text','text':'do not parse me'}]},
        {'type':'model_output','content':[part]}]})


@pytest.fixture
def studio(tmp_path, monkeypatch):
    settings = Settings(_env_file=None, data_dir=tmp_path, mock_mode=False, gemini_api_key=KEY)
    calls = []

    def send(self, request, **kwargs):
        if request.url.host == 'testserver':
            return original(self, request, **kwargs)
        assert str(request.url) == 'https://generativelanguage.googleapis.com/v1beta/interactions'
        assert request.headers['x-goog-api-key'] == KEY
        assert request.headers['api-revision'] == '2026-05-20'
        body = json.loads(request.content)
        assert KEY not in request.content.decode()
        calls.append(body)
        return calls_handler[0](body)

    original = httpx.Client.send
    monkeypatch.setattr(httpx.Client, 'send', send)
    calls_handler = [lambda body: reply({'type':'text','text':json.dumps(draft())})]
    with TestClient(create_app(settings)) as client:
        yield client, calls, calls_handler, settings


def test_blueprint_replay_and_lyrics(studio):
    client, calls, handler, settings = studio
    assert KEY not in str(settings)
    health = client.get('/api/v1/health')
    assert KEY not in health.text and health.json()['capabilities']['real_providers']
    first = client.post('/api/v1/inspiration/synthesize', data=INPUT)
    assert first.status_code == 200, first.text
    bp = first.json()
    assert client.post('/api/v1/inspiration/synthesize', data=INPUT).json() == bp
    assert len(calls) == 1 and calls[0]['response_format']['mime_type'] == 'application/json'
    assert '老船票' in str(calls[0]['input'])
    assert bp['persona_diagnosis']['recommended_key'] == 'D Minor'
    assert bp['netease_story_pack']['pinned_comment'] == '一张船票，等一封信。'
    assert '小明歌手' not in bp['music_generation_prompt'] and '李宗盛' not in bp['music_generation_prompt']
    assert 'D4 F4 G4 A4' in bp['music_generation_prompt']
    lines = [line for s in bp['lyrics_structured'] for line in s['lines']]
    assert len(set(x['line_id'] for x in lines)) == len(lines)
    assert any('老船票' in x['text'] and x['is_user_imagery'] for x in lines)
    assert KEY not in client.get('/api/v1/projects/' + bp['project_id']).text


@pytest.mark.parametrize('status', [400, 403, 429, 503])
def test_http_errors_have_no_secrets_or_automatic_retries(studio,status):
    client, calls, handler, _ = studio
    handler[0] = lambda _: httpx.Response(status,json={'error':{'message':KEY}})
    r = client.post('/api/v1/inspiration/synthesize',data=INPUT)
    assert r.status_code == 503 and KEY not in r.text and 'Gemini' in r.text
    assert len(calls) == 1
    assert client.get('/api/v1/projects/proj_' + INPUT['request_id']).status_code == 404


@pytest.mark.parametrize('field,value', [('key','random'), ('chorus',['李 宗 盛在这里']*4),
                                        ('cover','Portrait of 小明歌手'),('imagery',['从未出现过']),
                                        ('motif','copy singer'),('titles',['名字']*3)])
def test_invalid_or_unsafe_drafts_never_reach_music(studio,field,value):
    client, calls, handler, _ = studio
    handler[0] = lambda _: reply({'type':'text','text':json.dumps({**draft(),field:value})})
    r = client.post('/api/v1/inspiration/synthesize',data=INPUT)
    assert r.status_code == 503 and len(calls) == 1 and KEY not in r.text


def wait(client, receipt):
    assert receipt.status_code == 202, receipt.text
    for _ in range(1200):
        task = client.get('/api/v1/tasks/' + receipt.json()['task_id']).json()
        if task['status'] in ('COMPLETED','FAILED'):
            return task
        time.sleep(.05)
    pytest.fail('task did not finish')


def audio(seconds, freq):
    t = np.arange(round(seconds * 24000)) / 24000
    signal = .17*np.sin(2*np.pi*freq*t) + .04*np.sin(2*np.pi*1.5*freq*t)
    data = BytesIO()
    sf.write(data, np.column_stack([signal, signal*.8]),24000,format='WAV')
    return reply(dict(type='audio',mime_type='audio/wav',data=base64.b64encode(data.getvalue()).decode()))


def test_paid_pipeline_reuses_audio_after_cover_failure_and_exports_real_sources(studio, monkeypatch):
    client, calls, handler, settings = studio
    from app.services import stem_separator
    monkeypatch.setattr(stem_separator, 'load_model', lambda: object())
    monkeypatch.setattr(stem_separator, 'separate', lambda y: (y*0,y) if len(y)==44100*30 else (y*.4,y*.6))
    bp = client.post('/api/v1/inspiration/synthesize',data=INPUT).json()
    pid = bp['project_id']
    image = BytesIO()
    Image.linear_gradient('L').resize((1024,1024)).save(image,'PNG')

    def media(body):
        assert '小明歌手' not in body['input'] and '李宗盛' not in body['input']
        if body['model']=='lyria-4':
            assert body['store'] is False
            description, ref = body['input']
            assert description['type']=='text' and 'No voices' in description['text']
            assert not any(s in description['text'] for s in ('李宗盛','小明歌手','老船票','雨落在旧街'))
            assert ref['type']=='audio' and ref['mime_type']=='audio/wav'
            info=sf.info(BytesIO(base64.b64decode(ref['data'])))
            assert (info.channels,info.samplerate,info.duration)==(1,24000,30)
            return audio(30,220 if 'intimate pocket' in description['text'] else 261)
        if body['model']=='lyria-3.5':
            assert '雨落在旧街' in body['input'] and '老船票' in body['input']
            assert 'instrumental chorus' in body['input'] and 'Chorus motif:' not in body['input']
            return audio(150.25,440)
        if body['model']=='gemini-3.1-flash-lite-image':
            if sum(x['model']==body['model'] for x in calls)==1:
                return httpx.Response(429,json={'error':KEY})
            assert 'no text' in body['input'].lower()
            return reply(dict(type='image', mime_type='image/png',data=base64.b64encode(image.getvalue()).decode()))
        return reply(dict(type='text',text=json.dumps({'choices':['雪落在旧街的窗前','不合格','雨落在旧街的窗前']})))

    handler[0] = media
    hooks=wait(client,client.post('/api/v1/studio/generate-hook-demos',json={'project_id':pid}))
    assert hooks['status']=='COMPLETED', hooks
    versions=hooks['result']['hook_versions']
    assert len(versions)==2 and len(calls)==3
    assert all(v['instrumental'] and v['arrangement_source']=='lyria-4' for v in versions)
    assert all(versions[0][k]==versions[1][k] for k in ('lyric_cues','chords'))
    for v in versions:
        assert sf.info(BytesIO(client.get(v['hook_audio_url']).content)).duration == 30
    expand=dict(project_id=pid, selected_version_id='ver_b',selected_title='回程')
    failed=wait(client,client.post('/api/v1/studio/expand-full-song',json=expand))
    assert failed['status']=='FAILED' and 'Gemini' in failed['error'] and KEY not in failed['error']
    assert client.get('/api/v1/projects/'+pid).json()['full_assets'] is None
    done=wait(client,client.post('/api/v1/studio/expand-full-song',json=expand))
    assert done['status']=='COMPLETED',done
    assert sum(x['model']=='lyria-3.5' for x in calls)==1
    assert sum(x['model']=='gemini-3.1-flash-lite-image' for x in calls)==2
    p=client.get('/api/v1/projects/'+pid).json()
    a=p['full_assets']
    assert a['duration_sec']==150.25 and p['mock_mode'] is False
    assert p['recording_window']['full_song']['duration_sec']==150.25
    assert len(a['cover_candidates'])==3
    covers=[client.get(url).content for url in a['cover_candidates']]
    assert len(set(covers))==3 and all(Image.open(BytesIO(c)).size==(3000,3000) for c in covers)
    for key in ('guide_vocal_url','instrumental_url','full_mix_url'):
        info=sf.info(BytesIO(client.get(a[key]).content))
        assert (info.frames,info.channels,info.subtype)==(6626025,2,'PCM_24')
    line=bp['lyrics_structured'][1]['lines'][0]
    alts=client.post('/api/v1/studio/lyric-alternatives',json=dict(project_id=pid,expected_revision=p['editor_revision'],
        line_id=line['line_id'],expected_text=line['text']))
    assert [x['text'] for x in alts.json()['alternatives']]==['雪落在旧街的窗前']
    r=client.post('/api/v1/release/export-bundle',json=dict(project_id=pid,artist_name='小夜',
        final_song_title='回程', composer_credit='Lyria', lyricist_name='小夜', selected_cover_url=p['selected_cover_url'],
        use_human_vocal_master=False))
    assert r.status_code==200,r.text
    z=zipfile.ZipFile(BytesIO(client.get(r.json()['bundle_download_url']).content))
    assert len(z.namelist())==6 and z.testzip() is None
    assert all('Gemini' in z.read(path).decode() and 'Lyria' in z.read(path).decode() for path in z.namelist()[-2:])
    settings.mock_mode=True
    before=len(calls)
    r=client.post('/api/v1/studio/generate-hook-demos',json={'project_id':pid})
    assert r.status_code in [409,503] and len(calls)==before


def test_alignment_only_sends_current_voice_and_keeps_release_unconfirmed(studio):
    client, calls, handler, settings = studio
    bp=client.post('/api/v1/inspiration/synthesize',data=INPUT).json()
    pid=bp['project_id']
    store=client.app.state.store
    guide=settings.media_dir / pid / 'guide.wav'
    guide.parent.mkdir(parents=True)
    sf.write(guide,np.sin(2*np.pi*220*np.arange(44100*40)/44100)*.2,44100)
    url='/media/'+pid+'/guide.wav'
    assets=dict(version_id='ver_a',duration_sec=40,guide_vocal_url=url,full_mix_url=url,
                instrumental_url=url,cover_candidates=[])
    store.update_project(pid,dict(full_assets=assets,editor_revision=2))
    def suggest(revision=2):
        return client.post('/api/v1/studio/suggest-timing',json={'project_id':pid,'expected_revision':revision,'track':'guide'})
    assert suggest(1).status_code==409 and len(calls)==1
    def response(body):
        data=body['input'][1]
        assert data['type']=='audio'
        info=sf.info(BytesIO(base64.b64decode(data['data'])))
        assert (info.channels,info.samplerate,info.duration)==(1,16000,40)
        return reply(dict(type='text',text=json.dumps({'starts_ms':[123+i*2000 for i in range(16)]})))
    handler[0]=response
    sent=suggest()
    assert sent.status_code==200, sent.text
    assert sent.json()['timings'][0]==dict(line_id='v1_1',start_sec=.123)
    assert store.get_project(pid).get('lyric_timings') is None
    handler[0]=lambda _:reply(dict(type='text',text=json.dumps({'starts_ms':[200]*16})))
    assert suggest().status_code==503
    handler[0]=lambda _:reply(dict(type='text',text=json.dumps({'starts_ms':[0,100]})))
    assert suggest().status_code==503
    handler[0]=response
    no_human=client.post('/api/v1/studio/suggest-timing',json={'project_id':pid,'expected_revision':2,'track':'human'})
    assert no_human.status_code==409 and len(calls)==4
    store.update_project(pid,{'human_recording':{'processed_vocal_url':'/media/'+pid+'/absent.wav'}})
    assert suggest().status_code==200 and len(calls)==5


def test_silent_demucs_output_is_not_replaced_by_instrument_leakage(monkeypatch):
    torch=pytest.importorskip('torch')
    from app.services import stem_separator
    class Silent:
        sources=['vocals']
        def __call__(self, x):
            return torch.zeros_like(x)[:,None]
    monkeypatch.setattr(stem_separator,'load_model',lambda:Silent())
    mix=np.random.default_rng(45).normal(0,.2,(44100,2)).astype('float32')
    vocal,bed=stem_separator.separate(mix)
    assert not vocal.any() and np.array_equal(bed,mix)


def test_real_project_does_not_rebill_completed_generation(studio):
    client,calls,_,_=studio
    bp=client.post('/api/v1/inspiration/synthesize',data=INPUT).json()
    pid=bp['project_id']
    client.app.state.store.update_project(pid,dict(hook_versions=[{'version_id':'ver_a'}],full_assets={'version_id':'ver_a'}))
    for path,body in [('generate-hook-demos',{}),('expand-full-song',dict(selected_version_id='ver_a',selected_title='回程'))]:
        assert client.post('/api/v1/studio/'+path,json={'project_id':pid,**body}).status_code==409
    assert len(calls)==1


def test_foreign_origin_cannot_start_billable_generation(studio):
    client,calls,_,_=studio
    result=client.post('/api/v1/inspiration/synthesize',data=INPUT,headers={'origin':'https://unrelated.example'})
    assert result.status_code==403 and not calls


def test_humming_controls_local_score_without_sending_recording_or_metadata_text(monkeypatch):
    from app.schemas.requests import InspirationInput, HummingMetadata
    from app.services.gemini_lyrics import GeminiLyrics
    from app.services.gemini_media import GeminiMusic
    from app.services import stem_separator
    monkeypatch.setattr(stem_separator, 'load_model', lambda: object())
    metadata = HummingMetadata(duration_sec=10, bpm=62, audio_url="/secret/input.wav", analysis_note="PRIVATE TRANSCRIPT",
        pitch_contour_hz=[440*2**((n-69)/12) for n in (55,57,59,60,62,60,59,57,55,57) for _ in range(20)])
    source = InspirationInput(expression_artist="陈奕迅",genre="温柔摇滚",text_fragments=INPUT["text_fragments"],
                              humming_metadata=metadata)
    class Local:
        project = {'inspiration':source.model_dump(), 'hook_versions':[
            {'version_id':v,'instrumental':True} for v in ('ver_a','ver_b')]}

        def structured(self, prompt, model, *, draft_id):
            assert "gentle rock" in prompt
            assert "PRIVATE" not in prompt and "/secret" not in prompt and "audio_url" not in prompt
            return model.model_validate(draft())

        def media(self, body, kind, decoder):
            return body['input']

    bp = GeminiLyrics(Local()).synthesize(source,"proj_"+"a"*32)
    assert bp.direction.reference_title == '十年'
    assert bp.direction.motif[:3] == [55,57,59]
    prompts = [GeminiMusic(Local())._song(bp, v) for v in ('ver_a','ver_b')]
    assert prompts[0] != prompts[1]
    for prompt in prompts:
        assert '陈奕迅' not in prompt and '十年' not in prompt
        assert 'gentle rock' in prompt and '62 BPM' in prompt and 'instrumental chorus' in prompt
        assert 'PRIVATE' not in prompt and '/secret' not in prompt
        assert 'Vary the cadence' not in prompt and 'new closing phrase' not in prompt


def test_rejected_text_draft_can_be_rechecked_without_another_charge(studio):
    client, calls, handler, settings = studio
    handler[0] = lambda _: reply({'type':'text','text':json.dumps({**draft(),'motif':'not a note'})})
    for _ in range(2):
        r = client.post('/api/v1/inspiration/synthesize', data=INPUT)
        assert r.status_code == 503
        assert '音名' in r.json()['detail']
    assert len(calls) == 1
    cached, = (settings.data_dir/'gemini-cache').rglob('draft-*.json')
    assert KEY not in cached.read_text()
    assert not list(settings.media_dir.rglob('draft-*.json'))
    assert (cached.stat().st_mode & 0o077) == 0


def test_structured_note_duration_annotations_are_normalized_before_validation(studio):
    client, calls, handler, _ = studio
    handler[0] = lambda _: reply({'type':'text','text':json.dumps({**draft(),'motif':'D4(1) F4(0.5) G4(1.5) A4(2)'})})
    r = client.post('/api/v1/inspiration/synthesize', data=INPUT)
    assert r.status_code == 200 and 'D4 F4 G4 A4' in r.json()['music_generation_prompt']
    assert len(calls) == 1


def test_same_band_keeps_distinct_musical_intentions_and_no_singer_names(monkeypatch):
    from app.services import stem_separator
    monkeypatch.setattr(stem_separator, 'load_model', lambda: object())
    from app.schemas.requests import InspirationInput
    from app.services.gemini_media import GeminiMusic
    from app.services.chorus import LocalSongwriter
    band = {"parts":["acoustic"], "playing":"live"}
    src = InspirationInput(expression_artist="陈奕迅", genre="城市民谣", band={"a":band,"b":band},
                           text_fragments="春天经过这里\n听见你在楼下\n我没关灯\n想听你再喊一遍")
    class Client:
        project={"inspiration":src.model_dump(), "hook_versions":[
            {"version_id":v, "instrumental":True} for v in ("ver_a","ver_b")]}

        def media(self, body, kind, decode):
            return body["input"]
    bp=LocalSongwriter().synthesize(src,"proj_"+"1"*32)
    a,b=[GeminiMusic(Client())._song(bp, version) for version in ("ver_a","ver_b")]
    assert a != b
    for description in (a,b):
        assert "陈奕迅" not in description
        assert "我没关灯" in description
        assert "字头" in description


def test_arranger_reports_zero_quota_without_sample_fallback_or_automatic_retry(studio, monkeypatch):
    from app.services import stem_separator
    monkeypatch.setattr(stem_separator, 'load_model', lambda: object())
    client, calls, handler, _ = studio
    assert client.get('/api/v1/health').json()['capabilities']['cloud_arrangement']
    pid = client.post('/api/v1/inspiration/synthesize', data=INPUT).json()['project_id']
    handler[0] = lambda _: httpx.Response(429, json={'error': 'free_tier limit: 0 ' + KEY})
    hooks = wait(client, client.post('/api/v1/studio/generate-hook-demos', json={'project_id':pid}))
    assert hooks['status']=='FAILED' and '免费层编曲额度为 0' in hooks['error']
    assert KEY not in hooks['error']
    assert [call['model'] for call in calls[1:]] == ['lyria-4','lyria-4']
    assert not client.get('/api/v1/projects/'+pid).json()['hook_versions']


def test_arranger_does_not_cache_rejected_vocals(studio, monkeypatch):
    from app.services import stem_separator
    monkeypatch.setattr(stem_separator, 'load_model', lambda: object())
    monkeypatch.setattr(stem_separator, 'separate', lambda x: (x, x*0))
    client, calls, handler, settings = studio
    pid = client.post('/api/v1/inspiration/synthesize', data=INPUT).json()['project_id']
    handler[0] = lambda _: audio(30, 261)
    hooks = wait(client, client.post('/api/v1/studio/generate-hook-demos', json={'project_id':pid}))
    assert hooks['status']=='FAILED' and '人声' in hooks['error']
    assert all(p.name.startswith('draft-') for p in (settings.data_dir/'gemini-cache'/pid).iterdir())


def test_gemini_motif_reaches_the_score_and_respects_manual_key():
    from app.schemas.requests import InspirationInput
    from app.services.gemini_lyrics import GeminiLyrics
    from app.services.phrase_score import compose_hook

    class Client:
        motif = "D4 F4 G4 A4"

        def structured(self, prompt, model, *, draft_id):
            return model.model_validate({**draft(), 'motif':self.motif})

    client = Client()
    src = InspirationInput(genre='城市民谣', text_fragments=INPUT['text_fragments'])
    def make():
        return GeminiLyrics(client).synthesize(src, 'proj_'+'f'*32)
    bp = make()
    assert bp.direction.motif == [62,65,67,69]
    assert len(bp.direction.motif)==len(bp.direction.beats)
    client.motif = "A3 G3 F3 D3"
    other = make()
    assert compose_hook(bp, 'ver_a').notes != compose_hook(other, 'ver_a').notes
    take = dict(parts=['piano'],playing='intimate')
    src = InspirationInput(genre='城市民谣',text_fragments=INPUT['text_fragments'],
                           band=dict(key="C Major", bpm=84, a=take, b=take))
    fixed = make()
    assert fixed.persona_diagnosis.recommended_key == "C Major"
    assert fixed.persona_diagnosis.recommended_bpm == 84
    assert fixed.direction.motif == [55,53,52,48]


def test_new_hook_uses_selected_score_and_old_one_keeps_vocal_extraction(monkeypatch):
    from app.schemas.requests import InspirationInput
    from app.services import gemini_media, stem_separator
    from app.services.llm_service import MockLLMProvider
    from app.services.phrase_score import compose_hook
    from app.services.music_direction import note_name
    monkeypatch.setattr(stem_separator,'load_model',lambda:object())
    legacy = []

    def extract(client, variant):
        legacy.append(variant)
        return "legacy contour"

    monkeypatch.setattr(gemini_media,'_selected_motif',extract)
    src = InspirationInput(genre='城市民谣',text_fragments=INPUT['text_fragments'])
    bp = MockLLMProvider().synthesize(src,'proj_'+'b'*32)

    class Client:
        project = {'inspiration':src.model_dump(), 'hook_versions':[{'version_id':'ver_a'},
                   {'version_id':'ver_b','instrumental':True}]}

        def media(self, body, kind, decoder):
            assert body['model']=='lyria-3.5' and body['response_format']['mime_type']=='audio/wav'
            return body['input']

    music = gemini_media.GeminiMusic(Client())
    assert "legacy contour" in music._song(bp,'ver_a')
    prompt = music._song(bp,'ver_b')
    score = compose_hook(bp,'ver_b')
    assert all(note_name(n.midi)+'@' in prompt for n in score.notes)
    assert 'legacy contour' not in prompt and legacy==['ver_a']


def test_no_selected_version_cannot_start_a_full_song():
    from app.services.gemini_media import GeminiMusic
    from app.services.providers import ProviderUnavailable

    class Client:
        project = {'hook_versions':[{'version_id':'ver_a', 'instrumental':True}]}

    with pytest.raises(ProviderUnavailable, match='选择'):
        GeminiMusic(Client())._song(None, 'ver_b')


def test_manual_chorus_survives_text_model_rewrites(studio):
    client, calls, _, _ = studio
    manual = ["你我山前未相见", "山后别相逢", "明明说好山后别相逢", "我却在山后等", "山后别相逢", "我却在山后等"]
    r = client.post('/api/v1/inspiration/synthesize', data={**INPUT, 'text_fragments':'\n'.join(manual)})
    assert r.status_code == 200, r.text
    sections = r.json()['lyrics_structured']
    assert [[s['text'] for s in section['lines']] for section in sections
            if section['section_type']=='Chorus']==[manual,manual]
    assert '原样保留' in calls[0]['input']
    assert '老船票' not in r.json()['anchored_imagery']


def test_saved_chorus_cloud_export_is_read_only_and_reuses_valid_take(studio, monkeypatch, tmp_path):
    import runpy
    from app.services import stem_separator
    from app.services.gemini_client import GeminiClient
    from app.services.providers import ProviderUnavailable
    cli = runpy.run_path(str(Path(__file__).resolve().parents[2]/"scripts/arrange_saved_chorus.py"))
    client, calls, handler, settings = studio
    pid = client.post('/api/v1/inspiration/synthesize',data=INPUT).json()['project_id']
    original = client.app.state.store.get_project(pid)
    bp, context = cli['load_source'](settings.database_path, pid)
    assert set(context['inspiration']) == {'humming_metadata'}
    monkeypatch.setattr(stem_separator,'load_model',lambda:object())
    monkeypatch.setattr(stem_separator,'separate',lambda x:(x*0,x))

    def cloud(body):
        assert body['model']=='lyria-4'
        if 'relaxed backbeat' in body['input'][0]['text']:
            return httpx.Response(429, json={'error':'free_tier limit: 0'})
        return audio(30, 261)

    handler[0] = cloud
    engine = GeminiClient(settings,context)
    with pytest.raises(ProviderUnavailable, match='B 版.*429'):
        cli['render_pair'](engine,bp,tmp_path)
    assert (tmp_path/'hook_ver_a.wav').is_file()
    assert not (tmp_path/'hook_ver_b.wav').exists()
    handler[0] = lambda _: audio(30,330)
    cli['render_pair'](engine,bp,tmp_path)
    assert '老船票' in (tmp_path/'副歌.lrc').read_text()
    assert (tmp_path/'hook_ver_b.m4a').is_file()
    assert [b['model'] for b in calls[1:]]==['lyria-4']*3
    assert 'relaxed backbeat' in calls[-1]['input'][0]['text']
    assert client.app.state.store.get_project(pid) == original
