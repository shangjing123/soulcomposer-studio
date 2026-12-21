"""Editable song sections for vocal demos, independent of the local note grid."""
from dataclasses import dataclass
import logging
import re
from typing import Annotated, Literal
import unicodedata

from fastapi import HTTPException
from pydantic import Field, StringConstraints, ValidationError, model_validator

from app.schemas.blueprint import Model, MelodyReading, StyleProfile
from .music_direction import ARTISTS, STYLES
from .reference_research import Profile, ResearchQuery
from .providers import ProviderUnavailable
from .songwriting import Origin, _understand
from .vocal_style import performance, RAP


class VocalOrigin(Origin):
    # Empty preserves older requests. "direct" uses only the available inputs.
    research_id: str = Field(default="",pattern="^(?:|direct|[a-f0-9]{64})$")


@dataclass(frozen=True)
class VocalDirection:
    analysis: MelodyReading | None
    style: StyleProfile
    profile: Profile | None


def vocal_direction(req: VocalOrigin, settings, profile: Profile | None):
    has_melody = req.reference.humming_metadata is not None
    if not req.research_id and has_melody:
        return _understand(req,settings)
    if req.research_id and req.research_id != "direct":
        artist=req.reference.expression_artist or req.reference.timbre_artist
        if not profile or profile.id!=req.research_id or not artist:
            raise HTTPException(409,"请重新确认参考资料。")
        q=ResearchQuery(artist=artist,work=req.focus)
        if (q.artist,q.work)!=(profile.artist,profile.work):
            raise HTTPException(409,"参考作品已经更换。")
    # The local comparison still checks the user's melody. Catalog neighbours
    # must not participate in the new song's writing or arrangement.
    ref=_understand(req.model_copy(update={"focus":""}),settings) if has_melody else None
    genre=STYLES.get(req.reference.genre)
    arrangement=genre.description if genre else "为人声留出空间"
    writing="用用户自己的生活细节，自然分句"
    delivery="自然连贯地演唱"
    if profile and profile.craft:
        writing=profile.writing_prompt
        arrangement=profile.music_prompt
        delivery=profile.craft.delivery
    elif profile:
        writing=profile.writing_prompt
        arrangement+="。"+profile.music_prompt
    style=StyleProfile(writing=writing,arrangement=arrangement,delivery=delivery,
                       references=int(bool(profile and profile.work)),
                       color=ref.style.color if ref else "自然音色")
    return VocalDirection(analysis=ref.analysis if ref else None,style=style,profile=profile)


class DraftInput(VocalOrigin):
    mode: Literal["story", "original"]
    story: str = Field(default="", max_length=3400)


Line = Annotated[str, StringConstraints(min_length=1, max_length=60)]
_HAN = re.compile(r"[\u3400-\u9fff]")
_MARKUP = re.compile(r"[\[\]【】<>\x00-\x1f\x7f-\x9f\u2028\u2029]")


def _check_line(line: str):
    if len(line) > 60 or _MARKUP.search(line) or not _HAN.search(line):
        raise ValueError("每行歌词请写 1–60 字，至少含一个汉字，段落标记另起一行。")


_LABELS = {"verse": "主歌一", "pre_chorus": "预副歌", "chorus": "副歌",
           "verse2": "主歌二", "bridge": "桥段", "final_chorus": "最后副歌", "outro": "尾声"}
_TAGS = {"verse": "Verse 1", "pre_chorus": "Pre-Chorus", "chorus": "Chorus",
         "verse2": "Verse 2", "bridge": "Bridge", "final_chorus": "Final Chorus", "outro": "Outro"}


Part = Literal["verse", "pre_chorus", "chorus", "verse2", "bridge", "final_chorus", "outro"]


class Lyrics(Model):
    title: str = Field(min_length=1, max_length=50)
    verse: list[Line] = Field(min_length=1, max_length=20)
    chorus: list[Line] = Field(min_length=1, max_length=20)
    bridge: list[Line] = Field(default_factory=list, max_length=20)

    pre_chorus: list[Line] = Field(default_factory=list, max_length=20)
    verse2: list[Line] = Field(default_factory=list, max_length=20)
    final_chorus: list[Line] = Field(default_factory=list, max_length=20)

    outro: list[Line] = Field(default_factory=list, max_length=20)
    order: list[Part] = Field(default_factory=list, max_length=16)

    def lines(self):
        return [line for key in _LABELS for line in getattr(self, key)]

    def arrangement(self):
        # Only old sheets and plain, unlabelled original lyrics need an inferred repeat.
        if self.order:
            return [(k, getattr(self, k)) for k in self.order]
        return [(k, getattr(self, k)) for k in ("verse", "chorus", "bridge", "chorus") if getattr(self, k)]

    def song_text(self):
        def tag(k):
            return "Verse" if k == "verse" and not self.verse2 else _TAGS[k]
        return "\n\n".join(f"[{tag(k)}]\n" + "\n".join(lines) for k, lines in self.arrangement())

    def manuscript(self):
        # Persist authored sections once. Preserve old serializations for
        # previously billed versions and requests from still-open pages.
        if not self.order:
            return "\n\n".join("\n".join(group) for group in (self.verse, self.chorus, self.bridge) if group)
        parts, seen = [], set()
        for k, lines in self.arrangement():
            label = _LABELS[k]
            if k in seen:
                parts.append(f"【{label}再现】")
            else:
                parts.append(f"【{label}】\n" + "\n".join(lines))
                seen.add(k)
        return "\n\n".join(parts)

    def stored(self):
        return self.model_dump(exclude={k for k in ("pre_chorus", "verse2", "final_chorus", "outro", "order")
                                        if not getattr(self, k)})

    @model_validator(mode="after")
    def check_sections(self):
        if _MARKUP.search(self.title):
            raise ValueError("请把歌名写在一行里。")
        filled = {k for k in _LABELS if getattr(self, k)}
        if self.order:
            if set(self.order) != filled:
                raise ValueError("演唱顺序与歌词段落不一致。")
            if sum(len(getattr(self, k)) for k in self.order) > 64:
                raise ValueError("含重复部分最多 64 行。")
        elif filled - {"verse", "chorus", "bridge"}:
            raise ValueError("请保留词稿中的段落顺序。")
        lines = self.lines()
        if not 4 <= len(lines) <= 48:
            raise ValueError("歌词合计请写 4–48 行。")
        for line in lines:
            _check_line(line)
        return self


_ALIASES = {"万青", "萬能青年旅店", "陳奕迅", "Eason Chan", "Eason",
            "趙雷", "房東的貓", "陳粒", "周杰倫", "鄧紫棋"}
_WORKS = frozenset(title for profile in ARTISTS.values() for title in profile[3])
_MOODS = {"深夜", "遗憾", "思念", "治愈", "温暖", "释然", "雨天", "释怀", "漂泊", "旧时光", "孤独", "松弛", "明亮"}


def _redact(text: str, req: Origin, profile: Profile | None = None) -> str:
    """Keep ordinary phrases like 十年 intact even if they also happen to be song titles."""
    names = _ALIASES | ARTISTS.keys() | {req.reference.expression_artist, req.reference.timbre_artist}
    if profile:
        for credit in profile.credits.model_dump().values():
            names.update(re.split(r"[,、&/]",credit))
    text = unicodedata.normalize("NFKC", text)
    for name in sorted(names, key=len, reverse=True):
        compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", name))
        if len(compact) >= 2:
            pattern = r"[\s·.\u200b]*".join(map(re.escape, compact))
            text = re.sub(pattern, "某人", text, flags=re.I)
    return re.sub(r"《([^》]+)》", lambda m: "一首歌" if m[1].strip() in _WORKS or m[1].strip()==req.focus else m[0], text)


def _guard(text: str, req: Origin, profile: Profile | None = None):
    if _redact(text, req, profile) != unicodedata.normalize("NFKC", text):
        raise HTTPException(422, "请把歌手名、参考作品的创作者署名或引用的作品名换成自己的表达。")


def validate_lyrics(lyrics: Lyrics, req: Origin, profile: Profile | None = None) -> None:
    """Also guard edits made after the initial draft, immediately before generation."""
    _guard("\n".join([lyrics.title, *lyrics.lines()]), req, profile)


_SECTION = re.compile(r"[【\[]\s*(.*?)\s*[】\]]")
_LABEL_KEYS = {label.lower(): k for table in (_LABELS, _TAGS) for k, label in table.items()}
_LABEL_KEYS.update({"主歌": "verse", "verse": "verse", "过门": "bridge", "過門": "bridge",
                    "主歌1": "verse", "主歌2": "verse2", "尾副歌": "final_chorus", "第二段主歌": "verse2"})


def _original(text):
    rows = [line.strip() for line in text.splitlines()]
    if not any(_SECTION.fullmatch(line) for line in rows):
        groups = [g.splitlines() for g in re.split(r"\n{2,}", "\n".join(rows).strip())]
        if len(groups) > 3:
            raise ValueError("三个以上的段落，请在每段前标出【主歌一】【副歌】【主歌二】等段名。")
        if len(groups) == 1:
            groups = [groups[0][:-4], groups[0][-4:]]
        return dict(verse=groups[0], chorus=groups[1], bridge=groups[2] if len(groups)>2 else [])

    # Keep the author's order, including chorus-first songs and intentional reprises.
    blocks = []
    for line in filter(None, rows):
        label = _SECTION.fullmatch(line)
        if label:
            name = label[1].lower()
            key = _LABEL_KEYS.get(name.removesuffix("再现"))
            if not key:
                raise ValueError("请检查段名，可用主歌一、预副歌、副歌、主歌二、桥段、最后副歌、尾声。")
            blocks.append((key, [], name.endswith("再现")))
        else:
            if not blocks:
                blocks.append(("verse", [], False))
            blocks[-1][1].append(line)
    parts, order = {}, []
    for key, lines, repeat in blocks:
        if repeat:
            if lines or key not in parts:
                raise ValueError("再现标记需放在原段落之后，标记下无需填词。")
        elif not lines:
            raise ValueError("请给每个段落填写歌词。")
        elif key in parts and lines != parts[key]:
            key = {"verse":"verse2", "chorus":"final_chorus"}.get(key, key)
            if key in parts and lines != parts[key]:
                raise ValueError("同一个段名下有不同的词，请换一个段名。")
        if not repeat:
            parts[key] = lines
        order.append(key)
    if "chorus" not in parts or ("verse" not in parts and set(parts) != {"chorus"}):
        raise ValueError("请分开写主歌和副歌，也可以只贴最想保留的几句副歌。")
    return {**parts, "order": order}


_FORM = """音乐交付格式只约束数据，不规定叙事。只返回一个 JSON 对象，title 是短歌名，order 是实际演唱顺序的字段名数组。
另把每段歌词放在同名字段的字符串数组中，一行一句。需要 verse（主歌）和 chorus（用于试听的核心唱段）。
按创作需要任选 verse2（第二段主歌）、pre_chorus（预副歌）、bridge（桥段）、final_chorus（改词的末次副歌）、outro（尾声）。
段落的先后由你决定。原词重唱时在 order 里再次使用同一字段名，歌词只写一次。未使用的段落字段填空数组 []，不要把这些段落列入 order。每个非空段落都必须出现在 order 中，重复演唱时保留重复的段名。
若用户给了原词副歌，chorus 逐字保留，每次再唱沿用 chorus。用自然汉语分行，留出气口，允许长短句、一字多音。
每行含汉字，不写制作说明、段落标签或舞台提示。每段至多八行，独立词句合计四至三十二行，含重复演唱至多五十二行。
不要在数据结构之外附加点评。"""


_LOG = logging.getLogger("uvicorn.error")


def _arrange_generated(raw, hook):
    """Normalize the model's notation only. User manuscripts never pass through this."""
    if not isinstance(raw, dict):
        raise ValueError("shape")
    fields = {}
    for part in _LABELS:
        rows = raw.get(part, [])
        if not isinstance(rows, list) or not all(isinstance(row, str) for row in rows):
            raise ValueError("shape")
        lines = []
        for row in rows:
            for text in row.splitlines():
                text = text.strip()
                label = _SECTION.fullmatch(text)
                if label and label[1].casefold() in _LABEL_KEYS:
                    continue
                if text:
                    lines.append(text)
        fields[part] = lines

    # A changed refrain alone still supplies the hook for the preview.
    aliases = {}
    if hook:
        fields["chorus"], fields["final_chorus"] = hook, []
        aliases["final_chorus"] = "chorus"
    for main, alternate in (("verse", "verse2"), ("chorus", "final_chorus")):
        if fields[alternate] and not fields[main]:
            fields[main], fields[alternate] = fields[alternate], []
            aliases[alternate] = main
    order = []
    sequence = raw.get("order", [])
    if not isinstance(sequence, list):
        raise ValueError("shape")
    for item in sequence:
        if not isinstance(item, str):
            raise ValueError("shape")
        name = item.strip().strip("【】[]").strip().casefold()
        key = _LABEL_KEYS.get(name, name)
        key = aliases.get(key, key)
        if key not in fields:
            raise ValueError("order")
        if fields[key]:
            order.append(key)
    # Preserve existing order and repetitions. Insert only orphaned non-empty sections.
    for key in _LABELS:
        if not fields[key] or key in order:
            continue
        if key == "verse":
            at = 0
        elif key == "pre_chorus" and "chorus" in order:
            at = order.index("chorus")
        elif key == "verse2" and "chorus" in order:
            at = max(order.index("chorus"), order.index("verse") if "verse" in order else 0) + 1
        else:
            after = list(_LABELS)[list(_LABELS).index(key)+1:]
            at = next((i for i, name in enumerate(order) if name in after), len(order))
        order.insert(at, key)
    return Lyrics.model_validate({"title":raw.get("title"), "order":order, **fields})


def _checked_sheet(raw, hook, req, profile, stage):
    try:
        song = _arrange_generated(raw, hook)
        if len(set(song.lines())) < 3:
            raise ValueError("repetition")
        validate_lyrics(song, req, profile)
        return song.model_dump()
    except ValidationError as exc:
        err = exc.errors(include_input=False, include_context=False, include_url=False)[0]
        field = err["loc"][0] if err["loc"] else "sheet"
        code = err["type"]
        if field in _LABELS:
            reason = f"「{_LABELS[field]}」缺少可唱的词句或超出单段限制。"
        elif field == "title":
            reason = "歌名格式不完整。"
        elif field == "order":
            reason = "演唱顺序过长或含有未知段名。"
        else:
            reason = err["msg"].removeprefix("Value error, ")
    except HTTPException:
        field, code, reason = "text", "reference", "词稿出现了歌手姓名、署名或参考作品名。"
    except ValueError as exc:
        field, code = "sheet", str(exc)
        reason = {"repetition":"词稿缺少不同的词句。", "order":"词稿出现无法识别的段名。"}.get(code, "词稿格式不完整。")
    _LOG.warning("lyric stage=%s field=%s code=%s reason=%s", stage, field, code, reason)
    raise ProviderUnavailable(reason + "原素材仍在，未提交作曲。") from None


def draft(req: DraftInput, settings, writer, profile: Profile | None = None, progress=lambda _: None, checkpoint=None) -> dict:
    ref = vocal_direction(req, settings, profile)
    if not req.story:
        if req.mode == "original":
            raise HTTPException(422, "请贴入想保留的原词。")
        source = req.reference
        if not (source.expression_artist or source.timbre_artist or source.genre in STYLES
                or any(m in _MOODS for m in source.moods) or ref.analysis):
            raise HTTPException(422, "写一个词或选一项灵感，就可以开始。")
    hook = []
    if req.mode == "original":
        _guard(req.story, req, profile)
        try:
            parts = _original(req.story)
            hook = parts["chorus"]
            for line in hook:
                _check_line(line)
            if not hook or len(hook) > 20:
                raise ValueError("副歌请写 1–20 行。")
            if parts.get("verse"):
                title = re.split(r"[，。！？、,!?]", hook[0])[0][:20] or hook[0][:20]
                return Lyrics(title=title, **parts).model_dump()
        except ValueError as exc:
            raise HTTPException(422, "请检查段落和行数，主歌与副歌必填，合计 4–48 行。"
                                if isinstance(exc, ValidationError) else str(exc)) from None

    direction = performance(req, profile)
    if hook:
        material = {"原词副歌": hook}
    elif req.story:
        material = {"故事": _redact(req.story, req, profile)}
    else:
        material = {"创作起点": "用户只提供了音乐灵感。根据它构思原创的具体场景和人物，故事作为虚构，不假设是用户的真实经历。"}
    # The artist analysis is a writing reference. Lead casting and production
    # instructions go to the composer, never into the narrator's biography.
    if profile:
        material["参考手法"] = profile.ideas.writing
        if profile.craft:
            material.update(措辞参考=profile.craft.language, 韵律参考=profile.craft.prosody)
    elif not req.research_id:
        material["参考手法"] = ref.style.writing
    material.update(曲风=direction["genre"] or "自由曲风",
                    情绪=[m for m in req.reference.moods if m in _MOODS],
                    分句参考=direction["phrasing"])
    if ref.analysis:
        material["哼唱起伏"] = ref.analysis.motion
    if req.reference.genre in RAP:
        material["律动"] = "主歌设计内韵和句中停连，副歌留出短句和空拍。"
    saved = checkpoint if checkpoint is not None else {}
    try:
        result = writer.compose(material, _FORM, progress, checkpoint=saved)
        return _checked_sheet(result, hook, req, profile, "review_check")
    except ProviderUnavailable as review_error:
        if "draft" not in saved:
            raise
        # The first draft was already paid for. Apply the same constraints and
        # reference checks before offering it. No second model request.
        try:
            first = _checked_sheet(saved["draft"], hook, req, profile, "draft_check")
        except ProviderUnavailable:
            raise review_error from None
        saved["from_draft"] = True
        return first
