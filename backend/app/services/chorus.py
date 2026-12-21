"""Local lyric layout and musical directions shared by both ACE-Step takes."""
import re

from app.prompts.persona_engine import ARTIST_ACOUSTICS
from app.schemas.blueprint import LyricLine
from .band import ARTICULATIONS, STYLES_EN
from .gemini_lyrics import guard_media
from .llm_service import MockLLMProvider
from .lyric_editor import tone_profile, written_chorus
from .music_direction import SHAPES, STYLES


# Short fallback drafts for people starting with sound, without written lyrics.
DRAFTS = {
    "旧时光": ("那年我们都没走远", "你说再坐一站", "车窗里两张笑脸", "一转眼就散了", "你说再坐一站", "我坐过了好多年"),
    "漂泊": ("我把故乡背在身上", "越走越轻", "行李只剩一把琴", "一根弦还没拧紧", "我把故乡背在身上", "一开口就有回音"),
    "释怀": ("把窗子打开吧", "让风吹进来", "你走时落下的花", "今年又开了", "把窗子打开吧", "我想看看海"),
    "雨天": ("雨落在你的伞上", "落在我左肩", "这条街走了多少遍", "偏偏今天最短", "雨落在你的伞上", "我多想它下慢一点"),
    "深夜": ("楼下最后一家店", "还亮着灯", "我绕过整条街", "又走回那扇门", "留一盏灯", "给还没到家的人"),
}


def chorus_lines(text, moods):
    """Keep line-broken lyrics verbatim. For prose, use a closing couplet as the refrain."""
    clean = re.sub(r"[\[\]【】\x00-\x09\x0b-\x1f]", "", text)
    lines = written_chorus(text)
    if lines:
        return lines
    phrases = [s.strip() for s in re.split(r"[，。！？；、\n,.!?;：]+", clean) if s.strip()]
    # A long sentence is a source of phrases, not a 30-second spoken paragraph.
    pieces = []
    for phrase in phrases:
        n = (len(phrase)+11)//12
        pieces.extend(phrase[i*len(phrase)//n:(i+1)*len(phrase)//n] for i in range(n))
    draft = next((DRAFTS[m] for m in moods if m in DRAFTS), DRAFTS["深夜"])
    if not pieces:
        return list(draft)
    if len(pieces) == 1:
        return [pieces[0], draft[0], draft[1], pieces[0], draft[-1]]
    lead, answer = pieces[-2:]
    if len(pieces) == 2:
        return [lead, answer, draft[2], draft[3], lead, answer]
    return [lead, answer, *pieces[:-2][:2], lead, answer]


class LocalSongwriter(MockLLMProvider):
    """Rule-based draft. Music is generated separately, from the actual lines below."""
    def synthesize(self, inspiration, project_id):
        bp = super().synthesize(inspiration, project_id)
        lines = chorus_lines(inspiration.text_fragments, inspiration.moods)
        anchors = list(dict.fromkeys(s for s in lines if s in inspiration.text_fragments))
        bp.anchored_imagery = anchors[:3]
        hook = max(dict.fromkeys(lines), key=lambda s: (lines.count(s), -abs(len(s)-5)))
        bp.song_title_candidates = list(dict.fromkeys([hook, lines[0], lines[-1], "回声", "再听一遍"]))[:3]
        for section in bp.lyrics_structured:
            if section.section_type != "Chorus":
                continue
            section.lines = [
                LyricLine(line_id=f"{section.section_id.removeprefix('sec_')}_{i+1}", text=line,
                          singing_tip="第二遍换口气，尾字放长" if line in lines[:i] else "照说话的语气唱，句末留白",
                          ending_tone_contour=tone_profile(line).ending_tone_contour, is_user_imagery=line in anchors)
                for i,line in enumerate(lines)
            ]
        bp.rhyme_scheme_note = "按自然语气分句，跟着乐器主旋律试唱，留意尾字落音。"
        bp.persona_diagnosis.vocal_range_hint = ("哼唱提供旋律走向，实际音域以试听为准。" if bp.direction.from_humming
                                                 else "请跟唱最高的一句，按舒适度选调。")
        bp.netease_story_pack.pinned_comment = f"写到「{hook}」的时候，我停了一下。后来，整首歌就从这里开始了。"
        bp.netease_story_pack.liner_notes = "本地整理词稿，副歌由乐器演奏主旋律，全曲扩展使用 ACE-Step，封面为本机绘制。发行前请核对实际唱词、署名及授权。"
        return bp


def arrangement(take):
    live = int(take.playing == "live")
    concise = {"acoustic":"strummed acoustic guitar", "electric":"clean electric guitar",
               "piano":"warm piano", "bass":"finger bass", "drums":"live drum kit"}
    parts = [concise[p] if live else ARTICULATIONS[p][0].split(",")[0] for p in take.parts]
    perf = take.performance
    if perf:
        parts.extend([
            {"dry":"close dry studio", "tavern":"small warm live room", "street":"open air"}[perf.space],
            {"restrained":"restrained dynamics", "build":"gradual crescendo", "lift":"dynamic lift halfway"}[perf.arc],
            "loose human groove" if perf.human_timing else "tight rhythm",
            "audible breaths" if perf.breathing else "sustained vowels",
        ])
        if {"acoustic","electric"}.intersection(take.parts):
            parts.append("soft fret slides" if perf.fret_noise else "clean chord changes")
    return ", ".join(parts)


def caption(bp, source, variant, *, clip):
    d = bp.direction
    singer = ARTIST_ACOUSTICS.get(source.get("timbre_artist"), "")
    expression = ARTIST_ACOUSTICS.get(source.get("expression_artist"), "")
    voice = singer.split(",")[0] or expression.split(",")[0] or "warm natural voice"
    if "register" in voice:
        voice += ", male baritone"
    delivery = expression.split(",")[0] if expression else ""
    if delivery == voice or "vocal" in delivery:
        delivery = expression.split(",")[1].strip() if "," in expression else ""
    mood = {"旧时光":"nostalgic", "雨天":"wistful", "深夜":"late night", "漂泊":"longing", "释怀":"hopeful"}
    colors = ", ".join(mood[m] for m in source.get("moods", []) if m in mood)
    take = (d.band.a if variant=="ver_a" else d.band.b) if d.band else None
    band = arrangement(take) if take else STYLES[d.genre].prompt
    shape = ("Conversational opening, a short answer, tender return of the hook"
             if variant=="ver_a" else
             "Soaring melodic hook, a breath before the high note, long final vowel")
    if d.from_humming and len(d.motif)>=4:
        n = len(d.motif)
        chunks = [d.motif[i*n//4:(i+1)*n//4] for i in range(4)]
        arc = [sum(chunk)/len(chunk) for chunk in chunks]
        motion = ["rises" if b-a>1 else "falls" if a-b>1 else "holds" for a,b in zip(arc,arc[1:])]
        shape += ". The vocal line " + ", then ".join(motion)
    cue = next(row[6] for row in SHAPES.values() if row[5]==d.character)
    intro = "chorus with lead vocal from the first beat" if clip else "song with contrasting verses and a recurring chorus"
    traits = ", ".join(filter(None,[voice,delivery,cue]))
    if clip:
        phrase = "lilting short phrases" if d.swung else "natural phrasing"
        if d.from_humming and len(d.motif)>=4:
            phrase = "melody " + ", ".join(motion)
        contrast = "intimate opening" if variant=="ver_a" else "soaring refrain"
        description = (f"Chinese {colors} {STYLES_EN[d.genre]}, expressive lead singing in Mandarin, "
                       f"clear diction, {voice}, {delivery or cue}, {contrast}, {phrase}. {band}.")
        guard_media(description, source)
        return description
    description = (f"{colors} {STYLES_EN[d.genre]} {intro}. Solo Mandarin singing, {traits}. "
                   f"{shape}. {band}.").strip()
    guard_media(description, source)
    return description
