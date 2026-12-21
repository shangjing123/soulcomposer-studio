"""Offline regressions for artist/genre/recording -> recommendation -> actual notes."""
import io
import numpy as np
import pytest
import soundfile as sf

from app.schemas.requests import InspirationInput
from app.services.humming_analysis import analyze_humming
from app.services.llm_service import MockLLMProvider
from app.services.music_provider import MockMusicProvider


def take(notes=(55,57,59,60,62,60,59,57,55,57), bpm=62, fmt="WAV"):
    t = np.arange(round(44100*60/bpm))/44100
    wave = np.concatenate([.2*np.sin(2*np.pi*440*2**((m-69)/12)*t) *
                          (1-np.exp(-65*t))*np.minimum(1,12*(t[-1]-t)) for m in notes])
    f = io.BytesIO()
    sf.write(f, wave, 44100, format=fmt)
    return f.getvalue()


def blueprint(artist="陈奕迅", genre="温柔摇滚", raw=None, **extra):
    hum = analyze_humming(raw)[0] if raw else None
    src = InspirationInput(expression_artist=artist, genre=genre, humming_metadata=hum, **extra)
    return MockLLMProvider().synthesize(src,"proj_"+"1"*32)


def test_same_tempo_different_artist_genre_and_contour_are_audibly_different(tmp_path):
    raw = take()
    provider = MockMusicProvider()
    clips = []
    for bp in (blueprint(raw=raw), blueprint(artist="赵雷",raw=raw),
               blueprint(genre="微醺爵士",raw=raw), blueprint(raw=take([55,57,59,57,55,57,62,60,59,57]))):
        file = provider.generate_hook(tmp_path, 'ver_a', 62, blueprint=bp)
        wav, sr = sf.read(file, frames=44100*10)
        assert sr == 44100 and sf.info(file).subtype == 'PCM_24'
        assert sf.info(file).duration == 30
        clips.append(wav)
    for other in clips[1:]:
        assert np.mean(np.abs(other-clips[0])) > .01


def test_reference_ranks_within_artist_and_transposition_preserves_match():
    song = blueprint(raw=take())
    assert song.direction.reference_title == "十年"
    assert song.direction.genre == "温柔摇滚"
    assert song.direction.source == "humming"
    assert song.direction.motif[0] < song.direction.motif[4]
    higher = blueprint(raw=take([60,62,64,65,67,65,64,62,60,62]))
    assert higher.direction.reference_title == "十年"
    assert higher.direction.motif[0] - song.direction.motif[0] == 5
    assert blueprint(raw=take([52,59,63,68,71,67,71,69,62,57])).direction.reference_title != '十年'
    assert blueprint(artist='赵雷',raw=take()).direction.reference_title not in ('十年','浮夸','孤勇者','好久不见')
    assert blueprint(artist='未知歌手',raw=take()).direction.reference_title is None
    assert blueprint(raw=take([60]*10)).direction.reference_title is None
    assert blueprint().direction.reference_title is None
    assert '十年' not in song.music_generation_prompt and '陈奕迅' not in song.music_generation_prompt


def test_manual_choice_is_checked_and_changes_music_design():
    bp = blueprint(raw=take(),reference_title="孤勇者")
    assert bp.direction.source == "manual" and bp.direction.reference_title == "孤勇者"
    assert bp.direction.progression != blueprint(raw=take()).direction.progression
    with pytest.raises(ValueError):
        blueprint(artist='赵雷',reference_title="十年")


def test_fallback_decode_rejects_junk_and_does_not_persist_raw_media(tmp_path):
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient
    with TestClient(create_app(Settings(data_dir=tmp_path, mock_mode=True))) as c:
        def upload(body):
            return c.post('/api/v1/inspiration/decode-audio',files={'audio':('voice.caf',body,'audio/x-caf')})
        assert upload(b'not audio').status_code == 400
        r = upload(take(fmt="CAF"))
        assert r.status_code == 200 and r.content[:4] == b'RIFF'
        info = sf.info(io.BytesIO(r.content))
        assert info.channels == 1 and info.samplerate == 44100 and 8 <= info.duration <= 15
        assert not list((tmp_path/'media').iterdir())


def test_artist_expression_still_matters_with_same_timbre_and_hum():
    from app.services.music_provider import synthesize_tracks
    raw = take()
    a = blueprint(raw=raw, timbre_artist="莫文蔚")
    b = blueprint(raw=raw, artist="赵雷", timbre_artist="莫文蔚")
    first = synthesize_tracks(6, 'ver_a', 62, a)[1]
    second = synthesize_tracks(6, 'ver_a', 62, b)[1]
    assert np.mean(np.abs(first - second)) > .004


def test_actual_guide_follows_the_first_notes_and_keeps_both_versions_distinct():
    from app.services.music_provider import synthesize_tracks
    bp = blueprint(raw=take())
    bed, guide = synthesize_tracks(12, 'ver_a', 62, bp)
    richer, variation = synthesize_tracks(12, 'ver_b', 62, bp)
    assert not np.allclose(bed,richer) and not np.allclose(guide,variation)
    for i, expected in enumerate([55,57,59,60,62,60,59,57]):
        start = round((i+.2)*44100*60/62)
        y = guide[start:start+22050,0]
        peak = np.argmax(abs(np.fft.rfft(y*np.hanning(len(y)))))*2
        assert 69+12*np.log2(peak/440) == pytest.approx(expected, abs=.22)
