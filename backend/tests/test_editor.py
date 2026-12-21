import pytest
from fastapi.testclient import TestClient


def test_tone_validation_checks_all_syllables_and_final_rhyme():
    from app.services.lyric_editor import tone_profile, validate_replacement
    profile = tone_profile('雨落在旧街的窗前')
    assert profile.tones == [3, 4, 4, 4, 1, 5, 1, 2]
    assert profile.char_count == 8 and profile.rhyme_final == 'ian'
    assert validate_replacement('雨落在旧街的窗前', '你落在旧街的窗前').valid
    assert not validate_replacement('雨落在旧街的窗前', '风落在旧街的窗前').valid
    assert not validate_replacement('雨落在旧街的窗前', '雨落在旧街的窗旁').valid
    assert not validate_replacement('雨落在旧街的窗前', '雨落在窗前').valid
    assert not tone_profile('凌晨2点').supported


def test_standard_mock_alternatives_are_distinct_and_conservative():
    from app.services.lyric_editor import alternatives_for, validate_replacement
    from app.services.llm_service import MockLLMProvider
    for text in ['雨落在旧街的窗前', '旧车站还留在心间', '把心事留给了明天', '旧吉他靠在门边']:
        choices = alternatives_for(MockLLMProvider(), text, [], '言前辙')
        assert len(choices) == 3
        assert len({c.text for c in choices}) == 3
        assert all(c.text != text and validate_replacement(text, c.text).valid for c in choices)
    assert alternatives_for(MockLLMProvider(), '凌晨2点', [], '言前辙') == []


def test_legacy_timeline_is_bounded_and_consistent():
    from app.services.lyric_editor import line_timeline
    sections=[{'section_id':'v','lines':[{'line_id':'a'},{'line_id':'b'}]}]
    timeline = line_timeline(sections, 100)
    assert timeline[0].start_time_sec == 5
    assert timeline[1].start_time_sec == 93
    assert timeline[0].end_time_sec == 93
    assert timeline[1].end_time_sec == 100


@pytest.fixture
def editor_client(tmp_path):
    from app.config import Settings
    from app.main import create_app
    from PIL import Image
    app=create_app(Settings(data_dir=tmp_path))
    with TestClient(app) as client:
        bp=client.post('/api/v1/inspiration/synthesize', data={'genre':'城市民谣','text_fragments':'旧车站'}).json()
        pid=bp['project_id']; directory=app.state.settings.media_dir/pid/'original'; directory.mkdir(parents=True)
        Image.new('RGB',(3000,3000),'#121110').save(directory/'cover.jpg')
        assets={'version_id':'ver_b','duration_sec':180,'full_mix_url':f'/media/{pid}/original/full.wav','guide_vocal_url':f'/media/{pid}/original/guide.wav','instrumental_url':f'/media/{pid}/original/inst.wav','cover_candidates':[f'/media/{pid}/original/cover.jpg']}
        app.state.store.update_project(pid, {'full_assets':assets,'bundle_download_url':'old.zip'})
        yield client,pid,app


def test_lyric_edit_persists_and_rejects_stale_or_unsafe_changes(editor_client):
    client,pid,app=editor_client
    project=client.get(f'/api/v1/projects/{pid}').json()
    assert project['editor_revision']==0
    assert project['timeline'][0]['start_time_sec']==9
    body={'project_id':pid,'line_id':'v1_1','expected_revision':0,'expected_text':'雨落在旧街的窗前'}
    response=client.post('/api/v1/studio/lyric-alternatives',json=body)
    assert response.status_code==200, response.text
    choices=response.json()['alternatives']; assert len(choices)==3
    bad=client.post('/api/v1/studio/replace-lyric',json={**body,'replacement_text':'风落在旧街的窗前'})
    assert bad.status_code==422
    saved=client.post('/api/v1/studio/replace-lyric',json={**body,'replacement_text':choices[0]['text']})
    assert saved.status_code==200,saved.text
    assert saved.json()['editor_revision']==1
    current=client.get(f'/api/v1/projects/{pid}').json()
    assert current['blueprint']['lyrics_structured'][1]['lines'][0]['text']==choices[0]['text']
    assert current['bundle_download_url'] is None
    assert client.post('/api/v1/studio/replace-lyric',json={**body,'replacement_text':choices[1]['text']}).status_code==409
    assert current['timeline']==project['timeline']


def test_edit_during_generation_and_foreign_cover_are_rejected(editor_client):
    client,pid,app=editor_client
    cover=app.state.store.get_project(pid)['full_assets']['cover_candidates'][0]
    body={'project_id':pid,'expected_revision':0,'selected_cover_url':cover}
    assert client.post('/api/v1/studio/select-cover',json={**body,'selected_cover_url':'/media/other/cover.jpg'}).status_code==422
    app.state.store.create_task(pid,'expand',{})
    assert client.post('/api/v1/studio/select-cover',json=body).status_code==409


def test_cover_redraw_is_versioned_and_preserves_existing_work(editor_client):
    import time
    from PIL import Image
    from app.services.jobs import owned_media
    client,pid,app=editor_client
    original=app.state.store.get_project(pid)
    response=client.post('/api/v1/studio/redraw-cover',json={'project_id':pid,'expected_revision':0,'theme':'blue-rain'})
    assert response.status_code==202,response.text
    task_id=response.json()['task_id']
    deadline=time.monotonic()+30
    while time.monotonic()<deadline:
        task=client.get('/api/v1/tasks/'+task_id).json()
        if task['status'] in ['COMPLETED','FAILED']: break
        time.sleep(.05)
    assert task['status']=='COMPLETED',task
    project=client.get('/api/v1/projects/'+pid).json()
    assert project['editor_revision']==1
    assert project['blueprint']==original['blueprint']
    assert project['full_assets']['instrumental_url']==original['full_assets']['instrumental_url']
    assert len(project['full_assets']['cover_candidates'])==2
    assert project['selected_cover_url']==original['full_assets']['cover_candidates'][0]
    with Image.open(owned_media(project['full_assets']['cover_candidates'][-1],pid,app.state.settings)) as cover:
        assert cover.size==(3000,3000) and cover.mode=='RGB' and cover.format=='JPEG'
    assert client.post('/api/v1/studio/redraw-cover',json={'project_id':pid,'expected_revision':0,'theme':'amber-night'}).status_code==409
    url=project['full_assets']['cover_candidates'][-1]
    saved=client.post('/api/v1/studio/select-cover',json={'project_id':pid,'expected_revision':1,'selected_cover_url':url})
    assert saved.status_code==200
    assert client.get('/api/v1/projects/'+pid).json()['selected_cover_url']==url


def test_bundle_cannot_publish_after_concurrent_lyric_edit(editor_client):
    client,pid,app=editor_client
    assets=app.state.store.get_project(pid)['full_assets']
    response=client.post('/api/v1/studio/replace-lyric',json={'project_id':pid,'line_id':'v1_1','expected_revision':0,'expected_text':'雨落在旧街的窗前','replacement_text':'你落在旧街的窗前'})
    assert response.status_code==200
    assert app.state.store.publish_bundle(pid,assets,'stale.zip',expected_revision=0) is False
    assert app.state.store.get_project(pid)['bundle_download_url'] is None


@pytest.mark.parametrize('separator', ['\n', '\r', '\u2028', '\u2029', '\x85'])
def test_line_boundaries_cannot_be_saved_or_invalidate_release(editor_client, separator):
    client,pid,app=editor_client
    original=app.state.store.get_project(pid)
    text='雨落在旧街的窗前'
    result=client.post('/api/v1/studio/replace-lyric',json={'project_id':pid,'line_id':'v1_1','expected_revision':0,'expected_text':text,'replacement_text':text[:2]+separator+text[2:]})
    assert result.status_code==422
    assert app.state.store.get_project(pid)==original


def test_unknown_final_is_not_a_certified_rhyme():
    from app.services.lyric_editor import tone_profile, validate_replacement
    assert not tone_profile('嗯').supported
    assert not tone_profile('呣').supported
    assert not validate_replacement('嗯','呣').valid
