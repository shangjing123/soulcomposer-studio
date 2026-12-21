import math
import re
import tempfile
import zipfile
from dataclasses import dataclass, fields
from pathlib import Path
import numpy as np
import soundfile as sf
from PIL import Image
from .audio_dsp import audio_metrics

RELEASE_NAMES = (
    "01_正式母带_Master_44.1kHz_24bit.wav",
    "02_纯伴奏分轨_Instrumental.wav",
    "03_动态滚动歌词_Lyrics.lrc",
    "04_专辑高清封面_3000x3000_无文字版.jpg",
    "05_网易云音乐人原创过审填报指南.md",
    "06_网易云置顶乐评与制作手记.md",
)


class ReleaseValidationError(ValueError):
    pass


@dataclass(frozen=True)
class BundleFiles:
    master: Path
    instrumental: Path
    lyrics: Path
    cover: Path
    guide: Path
    notes: Path

    def paths(self) -> list[Path]:
        return [getattr(self, item.name) for item in fields(self)]


def validate_lrc(path: Path, duration_sec: float) -> None:
    text = path.read_text(encoding="utf-8")
    nonempty = [line for line in text.splitlines() if line.strip()]
    header_lines = nonempty[:2]
    headers = [re.fullmatch(r"\[(ti|ar):([^\]\r\n]+)\]", line) for line in header_lines]
    if len(headers) != 2 or not all(headers) or {m[1] for m in headers} != {"ti", "ar"} or not all(m[2].strip() for m in headers):
        raise ReleaseValidationError("LRC 开头必须包含非空的 [ti:] 和 [ar:] 头部标签")
    previous, count = -1, 0
    for line in nonempty[2:]:
        match = re.fullmatch(r"\[(\d{2,3}):([0-5]\d)\.(\d{3})\](.+)", line)
        if not match or not match[4].strip():
            raise ReleaseValidationError("LRC 必须使用 [mm:ss.mmm] 毫秒时间戳")
        minute, second, millisecond = map(int, match.groups()[:3])
        stamp = minute * 60000 + second * 1000 + millisecond
        if stamp <= previous or stamp > duration_sec * 1000:
            raise ReleaseValidationError("LRC 时间戳必须严格递增且不超过音频时长")
        previous, count = stamp, count + 1
    if not count: raise ReleaseValidationError("LRC 没有歌词行")


def validate_bundle(files: BundleFiles) -> dict:
    try:
        for path in files.paths():
            if not path.is_file() or path.stat().st_size == 0:
                raise ReleaseValidationError("六件套缺少文件或存在空文件")
        infos = [sf.info(path) for path in [files.master, files.instrumental]]
        for info, path in zip(infos, [files.master, files.instrumental]):
            if (info.samplerate, info.subtype, info.channels, info.format) != (44100, "PCM_24", 2, "WAV"):
                raise ReleaseValidationError("母带和伴奏必须为 44100 Hz / PCM_24 / 立体声 WAV")
            y, _ = sf.read(path, dtype="float32", always_2d=True)
            if info.frames < 44100 or not np.all(np.isfinite(y)) or np.max(np.abs(y)) < 1e-8:
                raise ReleaseValidationError("音频为空、静音或包含非法采样")
        if abs(infos[0].frames - infos[1].frames) >= 2205:
            raise ReleaseValidationError("母带与伴奏时长差必须小于 50ms")
        metrics = audio_metrics(files.master)
        if not math.isfinite(metrics["integrated_lufs"]) or abs(metrics["integrated_lufs"] + 14) > .2:
            raise ReleaseValidationError("母带响度必须为 -14 LUFS（容差 0.2 LU）")
        if metrics["true_peak_dbtp"] > -1:
            raise ReleaseValidationError("母带真峰值不能超过 -1 dBTP")
        with Image.open(files.cover) as cover:
            if cover.size != (3000, 3000) or cover.mode != "RGB" or cover.format != "JPEG":
                raise ReleaseValidationError("封面必须为 3000×3000 RGB JPEG")
            # JPEG verify() checks headers but does not detect all truncated pixel streams.
            cover.load()
        validate_lrc(files.lyrics, infos[0].duration)
        for path in [files.guide, files.notes]: path.read_text(encoding="utf-8")
        return metrics
    except ReleaseValidationError:
        raise
    except (ValueError, RuntimeError, OSError, UnicodeError) as exc:
        raise ReleaseValidationError(f"发行素材无法读取：{type(exc).__name__}") from exc


def safe_title(title: str) -> str:
    value = re.sub(r"[\\/<>:\"|?*\x00-\x1f]", "_", title).replace("..", "_").strip(". ")[:80]
    return value or "未命名单曲"


def build_bundle(files: BundleFiles, title: str, output: Path) -> Path:
    validate_bundle(files)  # Must happen before creating even a temporary ZIP.
    output.parent.mkdir(parents=True, exist_ok=True)
    prefix = f"《{safe_title(title)}》_网易云发行大礼包"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
            for source, name in zip(files.paths(), RELEASE_NAMES): archive.write(source, f"{prefix}/{name}")
        temporary.replace(output)
    finally:
        if temporary and temporary.exists(): temporary.unlink()
    return output


def render_release_text(directory: Path, request, blueprint, duration_sec: float, mock_mode: bool, *,
                        timeline=None, human=None, timing_source='estimated', confirmed=False, music_engine=None) -> tuple[Path, Path, Path]:
    """Mock timing is deterministic layout, not measured vocal/phoneme alignment."""
    directory.mkdir(parents=True, exist_ok=True)
    lines = [line for section in blueprint.lyrics_structured for line in section.lines]
    if not lines: raise ReleaseValidationError("没有可导出的歌词")
    lrc = [f"[ti:{request.final_song_title}]", f"[ar:{request.artist_name}]"]
    from .lyric_editor import line_timeline
    if timeline is None: timeline = line_timeline([section.model_dump() for section in blueprint.lyrics_structured], duration_sec)
    for i, line in enumerate(lines):
        ms = round(timeline[i].start_time_sec * 1000)
        minute, remainder = divmod(ms, 60000)
        second, milli = divmod(remainder, 1000)
        # The model's text is untrusted content, never a new LRC line/tag.
        text = re.sub(r"[\r\n\x00-\x1f]", " ", line.text).strip()
        lrc.append(f"[{minute:02}:{second:02}.{milli:03}]{text}")
    lyrics = directory / "lyrics.lrc"
    lyrics.write_text("\n".join(lrc) + "\n", encoding="utf-8")
    bed_source = 'Mock 合成伴奏' if mock_mode else 'Lyria 生成歌曲经本地 Hybrid Demucs 分离的伴奏'
    if music_engine == "acestep":
        bed_source = 'ACE-Step 生成歌曲经本地 Hybrid Demucs 分离的伴奏'
    if human:
        metrics, effects = human['metrics'], human['processing']
        provenance = (f"完整录唱使用本次上传的人声与{bed_source}。录唱调性 {human['key']}，移调 {human['pitch_semitones']:+d} 半音。"
                      f"\n\n版本 {human['version_id']}，原伴奏 {human['source_instrumental_url']}，录音监听伴奏 {human['backing_url']}。"
                      f"\n\n延迟来源 {human['calibration_source']}，登记偏移 {human['calibration_offset_ms']} ms，服务端实际对齐 {human['latency_offset_ms']} ms。"
                      f"\n\n处理包括 {effects['denoise']}、{' / '.join(effects['effects'])}。"
                      f"修音强度 {effects['pitch_correction_strength']}，状态 {effects['pitch_correction_status']}，混响 {effects['reverb_preset']}。"
                      f"\n\n输出实测 {metrics['integrated_lufs']:.2f} LUFS，四倍过采样估算真峰值 {metrics['true_peak_dbtp']:.2f} dBTP。")
    else:
        provenance = f"参考演示导出，使用{bed_source}及参考混音，未使用上传的人声。"
    if music_engine == "acestep":
        provenance += "\n\n词稿由本地规则整理，参考演唱与编曲由 ACE-Step 生成，封面为本机绘制。请核对实际唱词和分轨残留。"
    elif mock_mode:
        provenance += "\n\n封面使用当前选定的 Mock 生成图，伴奏亦来自 Mock 编曲。"
    else:
        provenance += ("\n\nGemini 辅助生成词稿、音乐方案和故事，Lyria 生成音乐和参考歌声。"
                       "封面来自 Gemini 生成图，经过本地尺寸处理，可能含调色。请试听分轨残留、核对歌词与实际演唱，检查画面有无文字。")
    timing = '逐句人工确认' if confirmed else '手动草稿，尚未确认' if timing_source=='manual' else '估算时间轴，未做真实人声对齐'
    provenance += f"\n\n歌词时间来源 {timing_source}（{timing}）。请核实词曲、录音及素材授权，工程校验不代表版权或平台审核结论。"
    guide = directory / "guide.md"
    guide.write_text(f"""# 《{request.final_song_title}》网易云音乐人原创过审填报指南

## 当前素材来源
{provenance}

## 文件与工程规格
- 正轨：{RELEASE_NAMES[0]}，44.1kHz / 24bit 立体声，目标 -14 LUFS。
- 伴奏：{RELEASE_NAMES[1]}，与正轨时长误差小于 50ms。
- 歌词：{RELEASE_NAMES[2]}，UTF-8，毫秒精度。正式发布前按实际演唱复核。
- 封面：{RELEASE_NAMES[3]}，3000×3000 RGB，交付前请查看图片确认无文字。

## 待核对的填报内容
- 歌名：{request.final_song_title}
- 表演者：{request.artist_name}
- 作词署名：{request.lyricist_name}
- 作曲／编曲说明：{request.composer_credit}

请前往 [网易云音乐人](https://musician.163.com/) 查看提交时的具体字段和要求。
按实际创作选择作品类别；真人演唱本身并不能证明词曲为原创。翻唱作品需核对相应授权。
如实填写 AI 参与环节、工具及素材授权，不隐瞒生成来源，不使用尚未核实的完整版权声明。
请保留创作草稿、录音原文件和授权凭证。本指南检查工程规格，不保证平台过审或代替版权判断。
""", encoding="utf-8")
    notes = directory / "notes.md"
    notes.write_text(f"""# 《{request.final_song_title}》网易云置顶乐评与制作手记

## 素材说明
{provenance}

## 置顶乐评草稿
{blueprint.netease_story_pack.pinned_comment}

## 单曲制作手记
{'录唱处理与素材来源见上方记录。' if human else blueprint.netease_story_pack.liner_notes}

音乐人格：{blueprint.persona_diagnosis.persona_tag}
工程参数：{blueprint.persona_diagnosis.recommended_bpm:g} BPM，{human['key'] if human else blueprint.persona_diagnosis.recommended_key}
署名：{request.artist_name}
请根据本人真实经历与实际制作过程核对后使用。
""", encoding="utf-8")
    return lyrics, guide, notes
