import hashlib
import json

import av
import numpy as np
import pytest
import soundfile as sf

from app.services.preview_audio import save_preview


@pytest.mark.parametrize("name", ["hook_ver_a.wav", "hook_ver_b.wav"])
def test_mobile_preview_has_exact_timeline_and_stereo_peaks(tmp_path, name):
    source = tmp_path / name
    # The first half is softer and only in the right channel.
    tone = .5 * np.sin(2 * np.pi * np.arange(44100) * 440 / 44100)
    with sf.SoundFile(source, "w", 44100, 2, subtype="PCM_24") as audio:
        for i in range(30):
            audio.write(np.column_stack((tone * (i >= 15), tone * .5)))
    with source.open("rb") as wav:
        before = hashlib.file_digest(wav, "sha256").digest()
    save_preview(source)
    with source.open("rb") as wav:
        assert hashlib.file_digest(wav, "sha256").digest() == before
    manifest = json.loads(source.with_suffix(".preview.json").read_text())
    assert manifest["m4a"] is True
    assert manifest["peaks"] == [49] * 38 + [98] * 38
    preview = source.with_suffix(".m4a")
    assert set(tmp_path.iterdir()) == {source, preview, source.with_suffix(".preview.json")}
    assert preview.stat().st_size < source.stat().st_size / 5
    header = preview.read_bytes()
    assert 0 < header.index(b"moov") < header.index(b"mdat")
    with av.open(str(preview)) as media:
        stream = media.streams.audio[0]
        assert stream.codec_context.name == "aac"
        assert stream.cctx.channels == 2
        assert stream.duration * stream.time_base == 30
        assert media.duration == 30 * av.time_base
        assert next(media.decode(stream)).pts == 0


@pytest.mark.parametrize("name", ["audition.wav", "preaudition.wav", "audition_1.wav", "Audition.wav", "audition.wav.wav"])
def test_retired_vocal_auditions_are_not_encoded(tmp_path, name):
    source = tmp_path / name
    sf.write(source, np.zeros((1323000, 2), dtype="int16"), 44100, subtype="PCM_24")
    save_preview(source)
    assert list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize("name", ["hook_ver_b.wav", "master.wav"])
def test_invalid_or_unrelated_audio_stays_wav(tmp_path, name):
    source = tmp_path / name
    source.write_bytes(b"not a valid file")
    save_preview(source)
    assert list(tmp_path.iterdir()) == [source]


def test_encoder_failure_invalidates_stale_manifest(tmp_path, monkeypatch):
    source = tmp_path / "hook_ver_b.wav"
    sf.write(source, np.zeros((1323000, 2), dtype="int16"), 44100, subtype="PCM_24")
    source.with_suffix(".preview.json").write_text("{}")

    def fail(*args, **kwargs):
        raise OSError("no encoder")

    monkeypatch.setattr(av, "open", fail)
    save_preview(source)
    assert list(tmp_path.iterdir()) == [source]


def test_mp4_container_supports_mobile_byte_ranges(tmp_path):
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient
    config=Settings(mock_mode=True, data_dir=tmp_path)
    with TestClient(create_app(config)) as client:
        (config.media_dir/"hook_ver_b.m4a").write_bytes(b"0123456789")
        response=client.get("/media/hook_ver_b.m4a",headers={"Range":"bytes=0-1"})
        assert response.status_code==206 and response.content == b"01"
        assert response.headers["content-type"]=="audio/mp4"
