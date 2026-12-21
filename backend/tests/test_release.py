import shutil
import zipfile

import numpy as np
import pytest
import soundfile as sf
from PIL import Image


@pytest.fixture(scope="module")
def source_assets(tmp_path_factory):
    from app.services.music_provider import MockMusicProvider
    from app.services.cover_art_service import MockCoverProvider
    root = tmp_path_factory.mktemp("reference")
    tracks = MockMusicProvider().generate_full(root, "ver_a", 72, 3.0)
    cover = MockCoverProvider().generate(root)[0]
    return tracks, cover


@pytest.fixture
def bundle_files(tmp_path, source_assets):
    from app.services.release_bundler import BundleFiles
    tracks, cover = source_assets
    for source, name in [(tracks["full_mix"], "master.wav"), (tracks["instrumental"], "inst.wav"), (cover, "cover.jpg")]:
        shutil.copyfile(source, tmp_path / name)
    (tmp_path / "lyrics.lrc").write_text("[ti:末班车]\n[ar:林深]\n[00:00.125]雨落在窗前\n[00:02.500]等一封来信\n", encoding="utf-8")
    (tmp_path / "guide.md").write_text("# 填报准备\n本包为模拟演示。", encoding="utf-8")
    (tmp_path / "notes.md").write_text("# 制作手记\n一段真实生活碎片。", encoding="utf-8")
    return BundleFiles(master=tmp_path / "master.wav", instrumental=tmp_path / "inst.wav",
                       lyrics=tmp_path / "lyrics.lrc", cover=tmp_path / "cover.jpg",
                       guide=tmp_path / "guide.md", notes=tmp_path / "notes.md")


def test_six_file_zip_and_unicode_content(bundle_files, tmp_path):
    from app.services.release_bundler import build_bundle, RELEASE_NAMES
    out = build_bundle(bundle_files, "末班车", tmp_path / "release.zip")
    with zipfile.ZipFile(out) as archive:
        names = archive.namelist()
        assert len(names) == 6
        assert {n.split("/", 1)[1] for n in names} == set(RELEASE_NAMES)
        assert all(n.startswith("《末班车》_网易云发行大礼包/") for n in names)
        assert all(len(archive.read(n)) > 0 for n in names)
        assert archive.testzip() is None
        assert "00:00.125" in archive.read(names[2]).decode("utf-8")


@pytest.mark.parametrize("bad_kind", ["missing", "rate", "depth", "mono", "duration", "silent", "loud", "size", "mode"])
def test_invalid_media_blocks_zip(bundle_files, tmp_path, bad_kind):
    from app.services.release_bundler import build_bundle, ReleaseValidationError
    if bad_kind == "missing":
        bundle_files.notes.unlink()
    elif bad_kind in ["rate", "depth", "mono", "duration", "silent", "loud"]:
        y, sr = sf.read(bundle_files.instrumental)
        path = bundle_files.instrumental
        if bad_kind == "rate": sr = 48000
        if bad_kind == "mono": y = y[:, 0]
        if bad_kind == "duration": y = np.pad(y, ((0, 2205), (0, 0)))
        if bad_kind == "silent": y = np.zeros_like(y)
        if bad_kind == "loud":
            y, sr = sf.read(bundle_files.master)
            y = np.clip(y * 3, -0.99, 0.99)
            path = bundle_files.master
        sf.write(path, y, sr, subtype="PCM_16" if bad_kind == "depth" else "PCM_24")
    elif bad_kind == "size": Image.new("RGB", (2999, 3000)).save(bundle_files.cover)
    elif bad_kind == "mode": Image.new("L", (3000, 3000)).save(bundle_files.cover)
    target = tmp_path / "invalid.zip"
    with pytest.raises(ReleaseValidationError):
        build_bundle(bundle_files, "末班车", target)
    assert not target.exists()


@pytest.mark.parametrize("lyrics", [
    "[00:00.100]缺少头部", "[ti:x]\n[ar:y]\n[00:04.000]超时",
    "[ti:x]\n[ar:y]\n[00:02.000]先\n[00:01.000]后",
    "[ti:x]\n[ar:y]\n[00:01.000]先\n[00:01.000]重复",
    "[ti:x]\n[ar:y]\n[00:61.000]非法秒数", "[ti:x]\n[ar:y]\n没有时间戳",
    "[ti:]\n[ar:y]\n[00:00.000]空标题",
])
def test_invalid_lrc_blocks_zip(bundle_files, tmp_path, lyrics):
    from app.services.release_bundler import build_bundle, ReleaseValidationError
    bundle_files.lyrics.write_text(lyrics, encoding="utf-8")
    with pytest.raises(ReleaseValidationError):
        build_bundle(bundle_files, "末班车", tmp_path / "invalid.zip")


def test_zip_title_cannot_traverse_paths(bundle_files, tmp_path):
    from app.services.release_bundler import build_bundle
    with zipfile.ZipFile(build_bundle(bundle_files, "../../坏标题\\测试", tmp_path / "safe.zip")) as z:
        assert all(".." not in n and "\\" not in n and len(n.split("/")) == 2 for n in z.namelist())


def test_truncated_jpeg_cannot_be_packaged(bundle_files, tmp_path):
    from app.services.release_bundler import build_bundle, ReleaseValidationError
    bundle_files.cover.write_bytes(bundle_files.cover.read_bytes()[:-500])
    with pytest.raises(ReleaseValidationError):
        build_bundle(bundle_files, "末班车", tmp_path / "invalid.zip")


@pytest.mark.parametrize("lyrics", [
    "[ti: ]\n[ar:  ]\n[00:00.500]   ",
    "[00:00.500]雨夜\n[ti:标题]\n[ar:作者]",
    "[ti:标题]\n[ar:作者]\n[00:00.500]   ",
])
def test_lrc_headers_and_words_must_be_meaningful(bundle_files, tmp_path, lyrics):
    from app.services.release_bundler import build_bundle, ReleaseValidationError
    bundle_files.lyrics.write_text(lyrics, encoding="utf-8")
    with pytest.raises(ReleaseValidationError):
        build_bundle(bundle_files, "末班车", tmp_path / "invalid.zip")
