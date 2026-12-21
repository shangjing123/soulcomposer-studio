import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app
from app.schemas.requests import InspirationInput
from app.services.llm_service import MockLLMProvider
from app.services.music_provider import synthesize_tracks


def band(key="C Major", a=None, b=None):
    return {"key":key, "bpm":76,
        "a":{"parts":a or ["acoustic"], "playing":"intimate"},
        "b":{"parts":b or ["electric","bass","drums"], "playing":"live"}}


def plan(**kwargs):
    src = InspirationInput(genre="温柔摇滚", expression_artist="陈奕迅", reference_title="十年", band=band(**kwargs))
    return MockLLMProvider().synthesize(src, "proj_"+"3"*32)


def test_key_and_parts_reach_blueprint_and_real_audio():
    c, d = plan(),plan(key="D Major")
    assert c.persona_diagnosis.recommended_key == "C Major" and c.persona_diagnosis.recommended_bpm == 76
    assert c.direction.band.a.parts == ['acoustic']
    assert set(n%12 for n in c.direction.motif) <= {0,2,4,5,7,9,11}
    assert all((b-a)%12==2 for a,b in zip(c.direction.motif,d.direction.motif))
    beds = []
    for bp in [c,plan(a=['electric']),plan(a=['acoustic','drums']),plan(a=['acoustic','bass']),plan(a=['piano'])]:
        bed,guide = synthesize_tracks(6,'ver_a',76,bp)
        assert np.isfinite(bed).all() and np.std(guide)>.003
        beds.append(bed)
    for other in beds[1:]:
        assert np.mean(abs(other-beds[0]))>.001
    # The other version's controls cannot affect A.
    assert np.array_equal(beds[0],synthesize_tracks(6,'ver_a',76,plan(b=['piano']))[0])


def test_unaccompanied_story_prompt_has_four_bars_and_room_to_breathe():
    direction = plan().direction
    assert sum(direction.beats) == 16
    assert max(abs(i-j) for i,j in zip(direction.motif, direction.motif[1:])) >= 3
    assert len(direction.beats) == len(direction.motif)
    _, melody = synthesize_tracks(6, 'ver_a', 76, plan())
    assert np.max(abs(melody[:4410])) == 0
    assert np.max(abs(melody[22050:44100])) > .01


def test_user_melody_takes_priority_over_default_phrases():
    notes = [55,57,59,60,62,60,59,57]
    src = InspirationInput(
        genre="温柔摇滚", expression_artist="陈奕迅", reference_title="十年", band=band(),
        humming_metadata={"duration_sec":8, "key":"G Major", "bpm":60,
                          "pitch_contour_hz":[440*2**((note-69)/12) for note in notes for _ in range(10)]})
    bp = MockLLMProvider().synthesize(src, "proj_"+"3"*32)
    assert bp.direction.from_humming and bp.direction.motif == [n+5 for n in notes]
    assert bp.direction.beats == [1]*8
    assert bp.persona_diagnosis.recommended_bpm == 76
    for side in ("ver_a","ver_b"):
        _,lead = synthesize_tracks(3,side,76,bp)
        assert np.std(lead[:4410]) > .001


@pytest.mark.parametrize("settings",[band(key="D turn off lyrics"), band(a=['drums']),
    band(b=['electric','electric']), band(b=['singer']), {**band(),'bpm':400}])
def test_invalid_controls_are_rejected_before_any_provider_call(settings):
    with pytest.raises(ValidationError):
        InspirationInput(genre='温柔摇滚',expression_artist='陈奕迅',band=settings)


def test_individual_instrument_allowlists_in_gemini_prompts(monkeypatch):
    from app.services import stem_separator
    monkeypatch.setattr(stem_separator, 'load_model', lambda: object())
    from app.services.gemini_media import GeminiMusic
    class Local:
        project = {'inspiration':{'expression_artist':'陈奕迅'}, 'hook_versions':[{'version_id':v,'instrumental':True} for v in ('ver_a','ver_b')]}

        def media(self, body, kind, decoder):
            return body['input'].lower()
    music = GeminiMusic(Local())
    bp = plan()
    a,b = [music._song(bp, v) for v in ('ver_a','ver_b')]
    assert 'acoustic guitar' in a and 'drum' not in a and 'electric guitar' not in a
    assert 'electric guitar' in b and 'drum' in b and 'acoustic guitar' not in b
    for text in [a,b]:
        assert '76 bpm' in text and 'c major' in text and '陈奕迅' not in text and '十年' not in text


def test_band_roundtrip(tmp_path):
    with TestClient(create_app(Settings(mock_mode=True,data_dir=tmp_path))) as c:
        assert c.get('/api/v1/health').json()["capabilities"]["band_settings"]
        data = dict(genre="城市民谣",expression_artist="赵雷",band=json.dumps(band()))
        r = c.post('/api/v1/inspiration/synthesize',data=data)
        assert r.status_code==200
        p = c.get('/api/v1/projects/'+r.json()['project_id']).json()
        assert p["blueprint"]["direction"]["band"]==p["inspiration"]["band"]==band()
        assert c.post('/api/v1/inspiration/synthesize',data={**data,'band':'{}x'}).status_code==400


def test_band_full_uses_selected_take_and_preserves_resolution(tmp_path):
    import soundfile as sf
    from app.services.audio_dsp import audio_metrics
    from app.services.music_provider import MockMusicProvider

    bp = plan()
    stems = MockMusicProvider().generate_full(tmp_path, "ver_b", 76, 6, blueprint=bp)
    metrics = audio_metrics(stems["full_mix"])
    assert metrics["sample_rate"] == 44100 and metrics["subtype"] == "PCM_24"
    assert metrics["channels"] == 2 and metrics["frames"] == 6*44100
    assert abs(metrics["integrated_lufs"]+14) < .15 and metrics["true_peak_dbtp"] <= -1
    expected = synthesize_tracks(6,"ver_b",76,bp)[1]
    assert np.allclose(sf.read(stems["guide_vocal"])[0], expected, atol=2e-7)


def test_comparing_only_drums_keeps_the_lead_and_the_rest_of_the_score():
    bp = plan(b=["acoustic","drums"])
    bp.direction.band.b.playing = "intimate"
    a,b = (synthesize_tracks(5,v,76,bp) for v in ("ver_a","ver_b"))
    assert np.array_equal(a[1],b[1]) and not np.array_equal(a[0],b[0])
    bp.direction.band.b.parts = ["acoustic"]
    assert np.array_equal(a[0],synthesize_tracks(5,"ver_b",76,bp)[0])


def performed(**changes):
    settings = band(a=["acoustic","drums","bass"], b=["acoustic","drums","bass"])
    options = dict(fret_noise=False, breathing=False, human_timing=False, space="dry", arc="restrained")
    settings["a"]["performance"] = {**options, **changes}
    settings["b"] = {**settings["a"], "performance":options}
    src = InspirationInput(genre="温柔摇滚", expression_artist="陈奕迅", reference_title="十年", band=settings)
    return MockLLMProvider().synthesize(src, "proj_"+"f"*32)


@pytest.mark.parametrize("field,changes_stems", [
    ("fret_noise", [True,False]), ("breathing", [False,True]), ("human_timing", [True,True])])
def test_texture_options_change_only_the_intended_stems(field, changes_stems):
    bp = performed(**{field:True})
    a,b = (synthesize_tracks(8,v,76,bp) for v in ("ver_a","ver_b"))
    assert [not np.array_equal(x,y) for x,y in zip(a,b)] == changes_stems
    assert np.array_equal(b[0],synthesize_tracks(8,"ver_a",76,performed())[0])
    assert all(np.array_equal(x,y) for x,y in zip(a,synthesize_tracks(8,"ver_a",76,bp)))


def test_spaces_have_different_tails_and_no_crossfeed_between_stems():
    from app.services.performance import apply_space
    def response(space):
        impulse = np.zeros((44100,2),dtype=np.float32)
        impulse[0,0] = 1.
        apply_space(impulse,space)
        return impulse
    dry, tavern, street = map(response, ["dry","tavern","street"])
    assert not dry[1:].any()
    assert np.linalg.norm(tavern[9000:]) > .001
    assert np.linalg.norm(street[2000:9000]) > .01 and not street[9000:].any()
    assert all(np.array_equal(track[0],dry[0]) for track in [tavern,street])


def test_dynamics_develop_through_the_hook_after_loudness_matching():
    def ratio(arc):
        bed,guide = synthesize_tracks(30,"ver_a",76,performed(arc=arc))
        mix = bed+guide
        return np.std(mix[16*44100:28*44100])/np.std(mix[:12*44100])
    soft, build, lift = map(ratio, ("restrained","build","lift"))
    assert build > 1.15*soft and lift > 1.12*build


def test_performance_prompts_validation_and_storage(tmp_path):
    from app.services.band import performance
    bp = performed(space="street",arc="lift",human_timing=True,fret_noise=True,breathing=True)
    a,b = map(performance,[bp.direction.band.a,bp.direction.band.b])
    assert all(word in a.lower() for word in ["open-air","lift","fret","breath","timing"])
    assert "dry" in b.lower() and "open-air" not in b.lower()
    for invalid in [dict(space="booth"),dict(arc="ignore"),dict(fret_noise="yes")]:
        with pytest.raises(ValidationError):
            performed(**invalid)
    with TestClient(create_app(Settings(mock_mode=True,data_dir=tmp_path))) as c:
        settings = bp.direction.band.model_dump()
        data = dict(genre="温柔摇滚",expression_artist="陈奕迅",band=json.dumps(settings))
        response = c.post('/api/v1/inspiration/synthesize',data=data)
        assert response.status_code == 200
        saved = c.get('/api/v1/projects/'+response.json()['project_id']).json()
        assert saved["blueprint"]["direction"]["band"] == saved["inspiration"]["band"] == settings


def test_performance_full_track_lifts_at_lyric_choruses_and_prompts_follow_selection(monkeypatch):
    from app.services import stem_separator
    monkeypatch.setattr(stem_separator, 'load_model', lambda: object())
    from app.services.performance import chorus_spans, arc_level
    from app.services.band import performance
    from app.services.gemini_media import GeminiMusic

    bp = performed(space="tavern",arc="lift")
    spans = chorus_spans(bp,180)
    assert len(spans)==2 and chorus_spans(bp,30)==()
    for start,end in spans:
        assert arc_level("lift",start,60/76,spans)>arc_level("lift",start-1,60/76,spans)
        assert arc_level("build",start-2,60/76,spans)>arc_level("build",start-8,60/76,spans)
    assert "at each chorus" in performance(bp.direction.band.a,clip=False)

    class Local:
        project = {'inspiration':{'expression_artist':'陈奕迅'}, 'hook_versions':[{'version_id':v,'instrumental':True} for v in ('ver_a','ver_b')]}
        def media(self,body,kind,decoder):
            return body["input"].lower()
    a,b = [GeminiMusic(Local())._song(bp,v) for v in ("ver_a","ver_b")]
    assert "tavern" in a and "at each chorus" in a and "tavern" not in b and "at each chorus" not in b
    assert "dry studio" in b and "dry studio" not in a
    assert all(name not in a+b for name in ("陈奕迅","十年"))


def test_performance_no_guitar_does_not_synthesize_or_prompt_string_noise():
    from app.services.band import performance
    bp = performed(fret_noise=True,space="street")
    for take in (bp.direction.band.a,bp.direction.band.b):
        take.parts = ["piano"]
        take.performance.space = "street"
    assert "fret" not in performance(bp.direction.band.a)
    assert np.array_equal(synthesize_tracks(7,"ver_a",76,bp)[0], synthesize_tracks(7,"ver_b",76,bp)[0])
