"""Local coaching from sampled pitch and the written chorus. No audio or ASR."""
import re

import numpy as np

from app.schemas.blueprint import PersonaBlueprint
from app.schemas.requests import InspirationInput
from .mandarin import prepare_lines
from .music_direction import ARTISTS, artist_name, note_name


# Editorial choices for singing the draft, not measurements of any artist's voice.
_EXPRESSION = {
    "万能青年旅店":"主歌贴近说话，长句留气口，副歌再放开",
    "陈奕迅": "像说话一样连着唱，尾字轻收",
    "李宗盛": "先说后唱，动词稍重一点",
    "莫文蔚": "轻声起句，在尾字慢慢放气",
    "赵雷": "一句讲一件事，句尾留半拍",
    "宋冬野": "踩稳每句第一拍，尾字放松",
    "房东的猫": "轻轻起音，把相邻的字连起来",
    "陈粒": "开头收着唱，到最想说的词再放开",
    "周杰伦": "跟着鼓点分短句，重字稍晚一点进",
    "邓紫棋": "前半句轻唱，把力度留给上行的长音",
}
_WRITING = (
    "填词时，顺着停顿分短句。",
    "填词时，给长音留一个能拖开的字。",
    "填词时，先按旋律轻声念一遍，别把几个词挤在同一拍。",
)


def _color(name: str, center: float) -> str:
    if name not in ARTISTS:
        return ""
    register, brightness, *_ = ARTISTS[name]
    color = ("想唱得温暖些，尾音放软" if brightness < .4 else
             "想唱得明亮些，咬清字头" if brightness > .6 else "想唱得清透些，起音放轻")
    if center > register + 3:
        return f"比参考音区高。{color}"
    if center < register - 3:
        return f"比参考音区低。{color}"
    return f"和参考音区接近。{color}"


def _diction(bp: PersonaBlueprint, pause: bool) -> str:
    section = next((s for s in bp.lyrics_structured if s.section_type == "Chorus" and s.lines), None)
    if not section:
        return _WRITING[0] if pause else _WRITING[1]
    # Use the current draft, including manual edits. Never infer words from humming.
    rows = [(len(re.findall(r"[\u3400-\u9fff]", line.text)), i, line.text)
            for i, line in enumerate(section.lines, 1) if not re.search(r"[A-Za-z0-9]", line.text)]
    count, number, text = max(rows, key=lambda row: row[0], default=(0, 0, ""))
    if not count:
        return _WRITING[2]
    lead = f"副歌第 {number} 句有 {count} 字，"
    # An approximate budget in 4/4, not a word-to-note alignment.
    beats = 4 * section.bars / len(section.lines)
    dense = count >= 9 or count * bp.persona_diagnosis.recommended_bpm > 2.4 * 60 * beats
    if dense:
        parts = re.split(r"[，,。！？；、.!?;\s]+", prepare_lines([text]).strip("，,。！？；、.!?; "))
        if len(parts) > 1 and re.search(r"[\u3400-\u9fff]{2}$", parts[0]):
            action = "稍停换气" if pause else "轻收一下再接着唱"
            return lead + f"试在「{parts[0][-2:]}」后{action}。"
        return lead + "先按意思分两组，咬清每组的第一个字。"
    return lead + ("顺着哼唱的停顿换气，别拖过下一句。" if pause else "咬清字头，让最后一个字多停半拍。")


def apply_vocal_match(bp: PersonaBlueprint, inspiration: InspirationInput) -> None:
    """Enrich the diagnosis in place without changing the lyrics, key or generation prompts."""
    meta = inspiration.humming_metadata
    if meta is None:
        return
    persona = bp.persona_diagnosis
    hz = np.asarray(meta.pitch_contour_hz, dtype=float)
    indices = np.flatnonzero(np.isfinite(hz) & (hz >= 55) & (hz <= 1250))
    step = meta.duration_sec / max(len(hz), 1)
    if len(indices) < 6 or len(indices) * step < 1.2:
        persona.vocal_range_hint = "这段哼唱的有效音高不足，暂时无法估计音区。"
        return

    # Report the original register. Composition may have shifted the motif by octaves.
    notes = 69 + 12 * np.log2(hz[indices] / 440)
    low, center, high = np.percentile(notes, [10, 50, 90])
    lo, hi = note_name(round(low)), note_name(round(high))
    register = f"{lo} 附近" if lo == hi else f"{lo}–{hi}"
    third = len(notes) // 3
    change = np.median(notes[-third:]) - np.median(notes[:third])
    movement = "后段上行" if change >= 2 else "后段下行" if change <= -2 else "首尾音高接近"
    rhythm = f"，约每分钟 {meta.bpm:g} 拍" if meta.bpm and meta.tempo_confidence >= .75 else ""
    persona.vocal_range_hint = f"这段哼唱多在 {register}，{movement}{rhythm}。"

    # Only internal gaps count. Pitch tracking dropouts are cues, not measured breaths.
    pause = any((b - a - 1) * step >= .3 and all(x is None for x in meta.pitch_contour_hz[a+1:b])
                for a, b in zip(indices, indices[1:]))
    phrasing = _EXPRESSION.get(artist_name(inspiration)) if inspiration.expression_artist else None
    timbre = artist_name(inspiration.model_copy(update={"expression_artist": ""}))
    color = _color(timbre, center)
    tips = []
    if phrasing:
        tips.append(f"唱法上，{phrasing}。")
    if color:
        tips.append(f"这段哼唱{color}。")
    tips.append(_diction(bp, pause))
    # Replace our own earlier advice after an edit, preserving provider tips.
    previous = (tip for tip in persona.vocal_coaching_tips
                if tip not in _WRITING and tip.removeprefix("唱法上，").removesuffix("。") not in _EXPRESSION.values()
                and not re.match(r"^(这段哼唱[比和]参考音区|副歌第 \d+ 句有 \d+ 字，)", tip))
    persona.vocal_coaching_tips = list(dict.fromkeys([*tips, *previous]))
