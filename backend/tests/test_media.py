import numpy as np
import pytest
import soundfile as sf
from PIL import Image


def test_real_playable_distinct_audio_and_mastering(tmp_path):
    from app.services.music_provider import MockMusicProvider
    from app.services.audio_dsp import audio_metrics
    provider = MockMusicProvider()
    a = provider.generate_hook(tmp_path, "ver_a", 72)
    b = provider.generate_hook(tmp_path, "ver_b", 72)
    for path in [a, b]:
        info = sf.info(path)
        assert info.samplerate == 44100
        assert info.subtype == "PCM_24"
        assert info.channels == 2
        assert info.frames == 30 * 44100
        report = audio_metrics(path)
        assert report["integrated_lufs"] == pytest.approx(-14, abs=0.2)
        assert report["true_peak_dbtp"] <= -1.0
    assert a.read_bytes() != b.read_bytes()


def test_full_tracks_same_samples_and_clean_instrumental(tmp_path):
    from app.services.music_provider import MockMusicProvider
    result = MockMusicProvider().generate_full(tmp_path, "ver_a", 72, 3.0)
    arrays = {key: sf.read(path)[0] for key, path in result.items()}
    assert set(arrays) == {"full_mix", "guide_vocal", "instrumental"}
    assert {x.shape for x in arrays.values()} == {(132300, 2)}
    assert not np.array_equal(arrays["full_mix"], arrays["instrumental"])


def test_cover_has_real_jpeg_pixels_and_no_text_layer(tmp_path):
    from app.services.cover_art_service import MockCoverProvider
    covers = MockCoverProvider().generate(tmp_path)
    assert len(covers) == 3
    for path in covers:
        with Image.open(path) as im:
            assert im.size == (3000, 3000)
            assert im.mode == "RGB"
            assert im.format == "JPEG"
    assert len({p.read_bytes() for p in covers}) == 3


@pytest.mark.parametrize("samples", [np.zeros((44100, 2)), np.full((44100, 2), np.nan), np.full((44100, 2), np.inf)])
def test_mastering_rejects_silent_or_nonfinite_audio(samples):
    from app.services.audio_dsp import master_audio
    with pytest.raises(ValueError):
        master_audio(samples)
