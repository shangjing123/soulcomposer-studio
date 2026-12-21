"""No external calls. Exercise actual prompts, both arrangements and the public/private boundary."""
import json
from unittest.mock import Mock
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
from app.services.phone_arrangement import SongArranger
from app.services.reference_research import ResearchLibrary,ResearchQuery
from app.services.vocal_studio import VocalRequest,composition,vocal_direction
from app.services.vocal_lyrics import DraftInput,draft
from test_vocal_studio import BODY,AUTH
from test_reference_research import DATA,FULL_IDEAS,CRAFT


def material(genre, **extra):
    return dict(reference={**BODY['reference'],'expression_artist':'陈奕迅','timbre_artist':'','genre':genre},
                focus='十年',research_id='direct',**extra)


def test_priority_and_rap_both_takes(tmp_path):
    cfg=Settings(data_dir=tmp_path)
    writer=Mock()
    lead={'gender':'男声','age':'成熟','register':'中低音','texture':'温厚'}
    writer.research.return_value=dict(DATA,ideas=FULL_IDEAS,craft=CRAFT,lead=lead)
    p=ResearchLibrary(tmp_path,writer).lookup(ResearchQuery(artist='陈奕迅',work='十年',strength=100))
    assert writer.research.call_args.args[0].startswith('【P0')
    body=material('中文说唱')
    body['research_id']=p.id
    writer.compose.return_value=BODY['lyrics']
    draft(DraftInput(**body,story='雪落在没关门的车站',mode='story'),cfg,writer,p)
    material_sent=writer.compose.call_args.args[0]
    assert material_sent["曲风"]=="中文说唱" and "内韵" in material_sent["律动"]
    assert "中低音" not in str(material_sent) and "男声" not in str(material_sent)
    prefix=None
    for side in 'AB':
        req=VocalRequest(**body,lyrics=BODY['lyrics'],take=side)
        text=composition(req,vocal_direction(req,cfg,p))['messages'][0]['content'][-1]['text']
        if prefix is None:
            prefix=text.split("\n创作一首")[0]
            assert prefix.startswith('【P0') and '男声' in prefix and '中低音' in prefix and '说唱' in prefix
        assert text.startswith(prefix) and text.index('P0')<text.index('P1')<text.index('叙事视角')
        assert '陈奕迅' not in text and '十年' not in text and '韵脚' in text
        assert '用温厚的中低声区起唱' not in text


def test_only_server_decides_cast_and_public_views_omit_it(tmp_path):
    service=SongArranger(tmp_path/'tracks','private-pass',Mock(side_effect=AssertionError))
    cfg=Settings(data_dir=tmp_path,melody_review_only=True,songwriting_enabled=True)
    lead={'gender':'女声','age':'约18岁','register':'中高音','texture':'颗粒'}
    service.writer.research=Mock(return_value=dict(DATA,ideas=FULL_IDEAS,craft=CRAFT,lead=lead))
    with TestClient(create_app(cfg,arranger=service)) as c:
        base='/api/v1/inspiration/vocal-'
        user=material('旋律说唱')
        assert c.post(base+'direction',json=user,headers=AUTH).status_code in (403,404)
        assert c.post(base+'song',json=dict(user,voice=lead,lyrics=BODY['lyrics'],take='B'),headers=AUTH).status_code==422
        info=c.post(base+'research',json=dict(artist='陈奕迅',work='十年',strength=100),headers=AUTH).json()
        assert 'lead' not in info and 'craft' not in info and '约18岁' not in str(info)
        user['research_id']=info['id']
        profile=c.app.state.research.resolve('陈奕迅','十年',info['id'])
        req=VocalRequest(**user,lyrics=BODY['lyrics'],take='B')
        prompt=composition(req,vocal_direction(req,cfg,profile))['messages'][0]['content'][-1]['text']
        for value in lead.values():
            assert value in prompt.split('【P1')[0]
        songs=c.app.state.songs
        folder=songs.root/('a'*64)
        folder.mkdir()
        (folder/'request.json').write_text(json.dumps(dict(prompt=prompt,lead=lead,study=profile.model_dump())))
        visible=songs.with_request(dict(id=folder.name,phase='ready'))['request']
        assert visible['notes']==info['production_prompt']
        assert not {'prompt','lead','voice'} & visible.keys()
        assert '听感年龄' not in str(visible) and '约18岁' not in str(visible)
    service.credential.assert_not_called()


def test_age_and_timbre_precedence(tmp_path):
    from app.services.vocal_style import performance
    data=material('城市民谣')
    data['reference']['timbre_artist']='邓紫棋'
    req=VocalRequest(**data,lyrics=BODY['lyrics'],take='B')
    assert '女声' in performance(req,None)['prefix']
    from app.services.vocal_style import Lead,casting
    p=str(casting('陈奕迅',Lead(age='童声')))
    assert '童声' in p and '清亮' in p and '成熟' not in p


def test_all_styles_distinct():
    from app.services.vocal_style import performance,STYLES
    performances=set()
    for genre in STYLES:
        req=VocalRequest(**material(genre),lyrics=BODY['lyrics'],take='B')
        r=performance(req,None)
        assert genre in r['prefix']
        performances.add(r['phrasing'])
    assert len(performances)==len(STYLES)>=16
