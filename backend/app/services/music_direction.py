"""Local style neighbours, not song identification. No catalogue melodies or recordings."""
from dataclasses import dataclass
from math import isfinite, log2
import re

import numpy as np

from app.schemas.blueprint import MusicDirection, ReferenceOption, ReferenceOptions, StyleProfile
from app.schemas.requests import InspirationInput, ReferenceQuery
from .melody_review import compare_index, read_phrase
from .band import band_summary, STYLES_EN, key_root, transpose


@dataclass(frozen=True)
class Style:
    instrument: str
    description: str
    prompt: str
    bpm: int
    intensity: float


STYLES = {
    "流行抒情": Style("piano", "钢琴分解和弦与弦乐长音", "Mandopop ballad, felt piano and sustained strings", 68, .28),
    "城市民谣": Style("folk", "木吉他指弹与低音提琴", "urban acoustic folk, fingerpicked guitar and upright bass", 78, .37),
    "原声吉他": Style("nylon", "尼龙弦轮指与交替低音", "nylon guitar, alternating bass and arpeggios", 84, .22),
    "独立流行": Style("pop", "电钢琴切分与轻快底鼓", "indie pop, syncopated keys and a soft kick", 101, .63),
    "复古港风": Style("retro", "复古电钢琴与弦乐铺底", "retro Cantopop, electric piano and warm strings", 82, .44),
    "微醺爵士": Style("jazz", "摇摆八分音符与七和弦", "jazz ballad, swung eighths, seventh chords and brushed drums", 88, .32),
    "温柔摇滚": Style("rock", "清音电吉他与渐强鼓组", "gentle rock, clean electric guitar and building drums", 92, .68),
    "中文说唱": Style("pop","干脆的鼓采样，切分底鼓与短促贝斯","Mandarin boom bap hip-hop, chopped drums, deep bass and vinyl chops",90,.76),
    "旋律说唱": Style("pop","半拍律动，低频滑音与细碎踩镲","melodic rap, half-time trap groove, sliding 808s and rolling hi-hats",78,.63),
    "当代R&B": Style("jazz","电钢琴延伸和弦，留空的底鼓与弹性低音","contemporary R&B, extended Rhodes chords and pocket drums",76,.45),
    "灵魂乐": Style("jazz","风琴铺底，铜管短答与沉稳反拍","soul, Hammond organ, horn stabs and a deep backbeat",82,.66),
    "放克": Style("pop","十六分切音吉他与弹跳贝斯互锁","funk, muted sixteenth-note guitar and syncopated bass",108,.79),
    "电子舞曲": Style("pop","四拍底鼓、侧链合成器和渐强过门","dance pop, four-on-the-floor kick, sidechained synths and a drop",124,.89),
    "国风流行": Style("nylon","古筝点音与笛声回句，五声音阶里穿插现代鼓组","Chinese pop, pentatonic motifs, guzheng and dizi over modern drums",80,.43),
    "独立摇滚": Style("rock","粗粝的电吉他动机、活跃贝斯与真鼓强弱对比","indie rock, gritty guitar riffs, moving bass and live drums",116,.82),
    "流行朋克": Style("rock","闷音强力和弦、快速八分音符与开镲","pop punk, palm-muted power chords and driving eighth-note drums",158,.95),
    "雷鬼": Style("folk","反拍吉他短扫、低音切分和第三拍鼓点","roots reggae, offbeat skank guitar, deep bass and one-drop drums",76,.52),
    "拉丁流行": Style("nylon","尼龙吉他与手鼓围绕交错的拉丁节奏推进","Latin pop, nylon guitar and hand percussion with a syncopated clave",102,.72),
}

# Editorial targets for NEW arrangements, not measurements of the original works.
# span (semitones), typical jump, target pulse, energy, diatonic scale degrees, character
SHAPES = {
    "quiet": (4, 1.4, 74, .17, [0,2,3,4], "窄音域轻声叙述，句间留白", "quiet narrow phrases with space"),
    "story": (7, 2.0, 62, .32, [0,4,5,3], "中低区叙事，连贯长句与轻收尾", "restrained legato with a gentle release"),
    "sway": (8, 3.1, 93, .51, [3,4,2,5], "弹性短句，轻微切分", "lilting short phrases and syncopation"),
    "rise": (11, 3.6, 130, .79, [5,3,0,4], "有力上行，副歌鼓点推进", "anthemic rising lines with a driving pulse"),
    "drama": (15, 5.8, 100, .91, [5,2,3,4], "大幅跳进，强弱反差明显", "wide leaps and dramatic dynamic contrast"),
}
# Each artist has a default register, lead brightness and distinct original starting phrase.
# Editorial directions for new music. No source audio or lyrics.
BAND = "万能青年旅店"
BAND_WORKS = {
    "杀死那个石家庄人": ("story","平静叙事，尾段铜管渐强","restrained pulse and a late brass crescendo"),
    "秦皇岛": ("drama","长句留白，清音吉他与铜管层层推进","clean guitar swells and brass in the spaces between long phrases"),
    "大石碎胸口": ("rise","低音推进，鼓组与铜管交替重音","driving bass with alternating drum and brass accents"),
    "十万嬉皮": ("sway","松弛切分，短促管乐回应","lilting guitar syncopation with short horn answers"),
    "揪心的玩笑与漫长的白日梦": ("quiet","慢起长线，间奏拉开强弱","quiet opening, sustained lines and wide interlude dynamics"),
    "不万能的喜剧": ("story","短句铺陈，长音收束","dry acoustic phrasing and sustained chord releases"),
    "山雀": ("quiet","轻拨木弦，弱起留白","delicate fingerpicking with airy woodwind responses"),
    "采石": ("drama","低音反复，强弱交替","repeated low pulse and sharply contrasted ensemble dynamics"),
    "河北墨麒麟": ("rise","错落重拍，电吉他推进","staggered accents and a rising electric guitar texture"),
    "泥河": ("sway","流动低音，节奏层层叠入","flowing bass ostinato with layered percussion"),
    "郊眠寺": ("story","克制长句，尾声渐宽","spacious narrative phrasing and a widening instrumental ending"),
}
ARTISTS = {
    BAND: (54,.42,[0,2,0,-1,3,4,2,0],{k:v[0] for k,v in BAND_WORKS.items()}),
    "陈奕迅": (55,.34,[0,2,4,5,4,2,0,-1], {"十年":"story","好久不见":"quiet","浮夸":"drama","孤勇者":"rise"}),
    "李宗盛": (52,.26,[0,0,3,2,0,-2,0,2], {"山丘":"rise","鬼迷心窍":"story","爱的代价":"quiet"}),
    "莫文蔚": (60,.22,[4,2,0,2,5,4,2,0], {"慢慢喜欢你":"quiet","阴天":"sway","他不爱我":"story"}),
    "赵雷": (55,.57,[0,4,7,5,4,0,2,0], {"成都":"story","南方姑娘":"quiet","理想":"rise"}),
    "宋冬野": (50,.31,[0,3,5,3,0,2,-2,0], {"安和桥":"story","董小姐":"quiet","斑马，斑马":"sway"}),
    "房东的猫": (64,.46,[2,4,7,4,5,2,0,2], {"云烟成雨":"story","美好事物":"sway","秋酿":"quiet"}),
    "陈粒": (62,.68,[0,2,7,9,5,7,2,0], {"奇妙能力歌":"quiet","小半":"story","易燃易爆炸":"drama"}),
    "周杰伦": (57,.61,[0,4,2,7,4,5,2,0], {"晴天":"sway","安静":"quiet","稻香":"rise","一路向北":"story"}),
    "邓紫棋": (62,.85,[0,4,7,9,7,11,7,4], {"泡沫":"drama","光年之外":"rise","喜欢你":"story"}),
}
# Gate time relative to the beat, independent of the timbre reference.
LEGATO = {BAND:.93, "陈奕迅":.99, "李宗盛":.76, "莫文蔚":1.04, "赵雷":.85, "宋冬野":.93,
          "房东的猫":.95, "陈粒":.89, "周杰伦":.79, "邓紫棋":1.01}
DEFAULT = (57,.45,[0,2,4,7,5,2,4,0],{})
NOTES = "C C# D D# E F F# G G# A A# B".split()
MAJOR = (0,2,4,5,7,9,11)
MINOR = (0,2,3,5,7,8,10)

# Original call and response phrases for prompts without a recorded melody.
# Pairs are zero-based scale degrees and beat lengths, with one bar per row.
PHRASES = {
    "story": (
        ((2,1.5),(4,.5),(2,1),(1,1)),
        ((-1,2.5),(1,.5),(4,1)),
        ((5,1.5),(2,.5),(2,1),(1,.5),(0,.5)),
        ((-2,1.5),(0,2.5))),
    "quiet": (
        ((2,2),(1,.5),(0,1.5)),
        ((-1,1.5),(1,.5),(2,2)),
        ((3,2.5),(2,.5),(0,1)),
        ((1,1),(-1,3))),
    "sway": (
        ((0,1.5),(3,1),(2,.5),(0,1)),
        ((-1,1),(1,.5),(4,1.5),(3,1)),
        ((2,.5),(4,1),(6,.5),(4,2)),
        ((2,1.5),(0,.5),(-2,2))),
    "rise": (
        ((-2,1),(0,.5),(2,.5),(5,2)),
        ((5,1.5),(3,.5),(2,1),(3,1)),
        ((4,1),(4,.5),(7,1.5),(6,1)),
        ((4,1.5),(1,2.5))),
    "drama": (
        ((-2,1.5),(0,.5),(5,2)),
        ((4,.5),(2,1),(6,.5),(4,2)),
        ((3,1),(5,.5),(7,2),(3,.5)),
        ((1,1.5),(-1,2.5))),
}


def original_phrase(key, shape, register, seed):
    scale = MINOR if key.endswith("Minor") else MAJOR
    tonic = key_root(key.split()[0])
    tonic += 12*round((register-tonic)/12)
    phrase = [event for bar in PHRASES[shape] for event in bar]
    degrees, beats = map(list, zip(*phrase))
    # Retain the register and pickup contour of the chosen vocal profile.
    degrees[1] += max(-1, min(1, (seed[1]-seed[0]-2)//2))
    return [tonic+scale[i%7]+12*(i//7) for i in degrees], beats


def artist_name(src):
    name = src.expression_artist or src.timbre_artist
    return {"万青":BAND,"萬能青年旅店":BAND,"陳奕迅":"陈奕迅", "eason chan":"陈奕迅", "eason":"陈奕迅"}.get(name.casefold(), name)


def phrase_segments(meta):
    """Segment sampled F0 in semitones. Suppress short glitches, keep actual note lengths."""
    if not meta:
        return [], [], []
    contour = meta.pitch_contour_hz
    seconds = meta.duration_sec / max(1,len(contour))
    attacks = set(meta.attack_frames)
    groups = []
    for i, hz in enumerate(contour):
        if not hz or not isfinite(hz) or not 55 <= hz <= 1250:
            continue
        note = 69 + 12*log2(hz/440)
        if (groups and i not in attacks and i - groups[-1][1] <= 2
                and abs(note - np.median(groups[-1][2])) < .85):
            groups[-1][1] = i
            groups[-1][2].append(note)
        else:
            groups.append([i,i,[note]])
    stable = [g for g in groups if len(g[2])*seconds >= .12]
    if len(stable) < 3:
        return [], [], []
    notes = [round(float(np.median(g[2]))) for g in stable]
    # A short, rhythmic run is useful for audition even with no pitch range.
    # It still needs enough distinct pitches to qualify for recommendations.
    repeated = sum(g[0] in attacks for g in stable) >= 2
    if not repeated and (sum(len(g[2]) for g in stable)*seconds < 1.2 or max(notes)-min(notes) < 2):
        return [], [], []
    # Move out-of-range performances by whole octaves, preserving intervals.
    shift = 12 * round((58 - np.median(notes))/12) if not 46 <= np.median(notes) <= 72 else 0
    notes = [int(np.clip(n+shift,38,83)) for n in notes]
    lengths = [(b[0]-a[0])*seconds for a,b in zip(stable,stable[1:])]
    lengths.append(len(stable[-1][2])*seconds)
    # Keep detected note releases distinct from the following rests.
    spans = [(g[0], g[1]+1) for g in stable]
    return notes, lengths, spans


def phrase(meta):
    """The established motif and inter-onset lengths, including breath gaps."""
    notes, lengths, _ = phrase_segments(meta)
    return notes, lengths


def _style_profile(src, artist, neighbours, reading):
    from .vocal_match import _EXPRESSION, _color
    # Blend broad, editorial labels. They describe possible treatments of the
    # new work, not measurements or attribution of any composer's writing.
    energy = sum(SHAPES[shape][3]*weight for shape,weight in neighbours)
    span = sum(SHAPES[shape][0]*weight for shape,weight in neighbours)
    genre = STYLES.get(src.genre)
    color_artist = artist_name(src.model_copy(update={"expression_artist":""})) or artist
    color = ARTISTS.get(color_artist,DEFAULT)[1]
    texture = ("温暖，减轻字头" if color < .4 else "明亮，收住高音" if color > .6 else "清透，自然起音")
    pace = ("让乐器在停顿处回应" if energy < .45 else "把力度留给后半句" if energy < .67 else "用强弱对比托起高音")
    writing = ("从一个细节写起，短句之间留白" if span < 6 else
               "像对话一样铺陈，让末句回应开头" if span < 9 else "先收着讲，再用一句短问句转折")
    if not neighbours:
        pace, writing = "循着哼唱的重音", "按停顿分句，把实词放在长音上"
    if reading and reading.quality == "clear" and src.timbre_artist and color_artist in ARTISTS:
        center = float(np.median([n.midi for n in reading.notes]))
        texture = _color(color_artist, center).replace("参考音区", "预设音区")
    accents = {"深夜":"轻弹留白", "雨天":"收住低音", "漂泊":"保持行进感", "释怀":"逐步放开", "旧时光":"柔化起音"}
    accents = [accents[m] for m in src.moods if m in accents]
    if accents:
        pace += "，" + "、".join(accents)
    return StyleProfile(delivery=_EXPRESSION.get(artist,"按自然说话的语气起唱"),
                        color=texture if color_artist in ARTISTS else "保留自然音色",
                        arrangement=(genre.description+"，" if genre else "")+pace,
                        writing=writing, references=len(neighbours))


def reference_options(src: ReferenceQuery, *, index_path=None, focus="") -> ReferenceOptions:
    artist = artist_name(src)
    catalog = ARTISTS.get(artist,DEFAULT)[3]
    if focus and focus not in catalog:
        raise ValueError("参考作品与当前歌手不符，请重新选择。")
    meta = src.humming_metadata
    notes, lengths, spans = phrase_segments(meta)
    reading = read_phrase(meta, spans)
    comparison = compare_index(reading, index_path)
    neighbours = []
    suggested = None
    ranked = list(catalog)
    if comparison == "possible_match":
        reason = "这段与比对库中的旋律很接近，请换一段自己创作的旋律。"
        ranked = []
    elif not catalog:
        reason = "这位歌手尚未收录，将按曲风和可用的哼唱创作。" if artist else "选一位参考歌手，看看这段旋律适合哪种表达。"
    elif not notes:
        reason = "录一段有起伏的旋律自动匹配，也可以直接选曲。" if not meta else "音高变化不足，暂不自动选曲。可手选参考或重新哼唱。"
    elif reading.quality == "limited":
        reason = "稳定音符较少或跳动较大，先不推荐作品。试着连贯地哼两句。"
    else:
        span = float(np.percentile(notes,95)-np.percentile(notes,5))
        jump = float(np.median(np.abs(np.diff(notes))))
        third = max(1,len(notes)//3)
        lift = float(np.median(notes[-third:])-np.median(notes[:third]))
        tempo = reading.bpm
        def distance(title):
            shape = catalog[title]
            width, step, pulse, _, _, _, _ = SHAPES[shape]
            score = abs(span-width)/4 + abs(jump-step)/2
            if tempo:
                score += min(abs(log2(tempo/pulse)+octave) for octave in (-1,0,1)) * 1.6
            target_lift = {"quiet":-2, "story":0, "sway":1, "rise":6, "drama":4}[shape]
            score += .12 * abs(lift - target_lift)
            score += .17 * abs(np.median(lengths)-60/pulse)
            if src.genre in ("独立流行","温柔摇滚") and shape in ("rise","sway"):
                score -= .18
            if src.genre in ("流行抒情","复古港风","城市民谣") and shape in ("quiet","story"):
                score -= .18
            return score
        distances = {t:float(distance(t)) for t in catalog}
        ranked.sort(key=distances.get)
        best = distances[ranked[0]]
        confident = best <= 3.25 and (len(ranked)==1 or distances[ranked[1]] - best >= .12)
        if confident:
            suggested = ranked[0]
        shortlist = ranked[:3]
        weights = np.exp([best - distances[t] for t in shortlist])
        neighbours = [(catalog[t], float(w)) for t,w in zip(shortlist,weights/weights.sum())]
        rhythm = f"约 {tempo:g} BPM" if tempo else "节拍待确认"
        motion = "后段上扬" if lift > 2 else "后段下行" if lift < -2 else "首尾音区接近"
        reason = f"哼唱起伏约 {span:.0f} 个半音，{motion}，{rhythm}。"
        if not confident:
            reason += "没有足够接近的单一方向，可手选基调。"
    if focus and ranked:
        # Preserve the automatic pick and the measured notes. The manual reference
        # only changes the emphasis of the blended style profile.
        ranked = [focus, *(t for t in ranked if t != focus)]
        neighbours = [(catalog[t],w) for t,w in zip(ranked,(.70,.20,.10))]
    style=_style_profile(src,artist,neighbours,reading)
    if artist==BAND and ranked:
        tag=BAND_WORKS[focus or suggested or ranked[0]][1]
        style=style.model_copy(update={"arrangement":style.arrangement+"，"+tag,
                 "writing":"用普通人的工作、街道与日常物件推进叙事，少形容词，让结尾留有余味"})
    return ReferenceOptions(artist=artist, suggested=suggested, reason=reason, analysis=reading,
        comparison=comparison, style=style, options=[
        ReferenceOption(title=t, character=BAND_WORKS[t][1] if artist==BAND else SHAPES[catalog[t]][5]) for t in ranked])


def note_name(n):
    return NOTES[n%12] + str(n//12-1)


def suggest_key(notes, minor):
    scale = MINOR if minor else MAJOR
    def score(root):
        return (sum((n-root)%12 in scale for n in notes) + .3*(notes[0]%12 == root)
                + .5*(notes[-1]%12 == root) + .1*sum(n%12 == root for n in notes))
    root = max(range(12), key=score)
    return NOTES[root] + (" Minor" if minor else " Major")


def compose(src: InspirationInput):
    selection = reference_options(src)
    base, bright, seed, catalog = ARTISTS.get(selection.artist, DEFAULT)
    bright = ARTISTS.get(src.timbre_artist, (base,bright))[1]
    if src.reference_title and src.reference_title not in catalog:
        raise ValueError("参考作品与当前歌手不符，请重新选择。")
    title = src.reference_title or selection.suggested
    genre = src.genre if src.genre in STYLES else ("流行抒情" if selection.artist == "陈奕迅" else "城市民谣")
    style = STYLES[genre]
    shape = catalog[title] if title else ("quiet" if "深夜" in src.moods else "sway" if genre in ("微醺爵士","独立流行") else "story")
    _, _, pulse, energy, progression, character, _ = SHAPES[shape]
    meta = src.humming_metadata
    notes, durations = phrase(meta)
    bpm = (meta and meta.bpm) or (pulse if title else style.bpm)
    if not (meta and meta.bpm) and not title:
        bpm += -5 if "深夜" in src.moods else 4 if "释怀" in src.moods else 0
    minor = shape in ("drama","rise") or "雨天" in src.moods
    if not notes:
        notes = [base+i for i in seed]
        if title:
            notes[3] += {"quiet":-2,"story":0,"sway":2,"rise":4,"drama":7}[shape]
            notes[5] += {"quiet":0,"story":2,"sway":3,"rise":5,"drama":9}[shape]
    key = suggest_key(notes, minor)
    if meta and meta.key and re.fullmatch(r"[A-G][#b]? (Major|Minor)",meta.key):
        key = meta.key
    beats = [min(3,max(.5,round(t*bpm/30)/2)) for t in durations] or [1, .5, .5, 1, 1.5, .5, 1, 2]
    arrangement = style.description
    if src.band:
        arrangement = band_summary(src.band)
        bpm = src.band.bpm or bpm
        if not durations:
            notes, beats = original_phrase(key, shape, base, seed)
        if src.band.key:
            notes = transpose(notes, key, src.band.key)
            key = src.band.key
    intensity = .54*style.intensity + .46*energy
    intensity += sum({"雨天":-.06,"深夜":-.12,"旧时光":-.04,"漂泊":.05,"释怀":.09}.get(m,0) for m in src.moods)
    source = "manual" if src.reference_title else "humming" if title else "preferences"
    reason = selection.reason if not src.reference_title else "已按你指定的作品设置编曲方向。"
    d = MusicDirection(band=src.band, genre=genre, arrangement=arrangement, reference_title=title,
        character=character, source=source, reason=reason, instrument=style.instrument,
        legato=LEGATO.get(selection.artist,.96), brightness=bright, intensity=min(.98,max(.1,intensity)), swung=genre=="微醺爵士",
        motif=notes[:24], beats=beats[:24], progression=progression, from_humming=bool(durations))
    return d, bpm, key


def brief(direction, *, with_motif=True):
    style = STYLES[direction.genre]
    character = next(row[6] for row in SHAPES.values() if row[5] == direction.character)
    phrase_hint = " ".join(f"{note_name(n)}({b:g})" for n,b in zip(direction.motif,direction.beats))
    phrasing = "connected lines" if direction.legato >= .96 else "separate attacks with breath gaps"
    genre = STYLES_EN.get(direction.genre,style.prompt) if direction.band else style.prompt
    summary = f"{genre}. {character}, {phrasing}. Energy {direction.intensity:.2f}."
    if not with_motif:
        return summary
    return f"{summary} Develop an original chorus from this contour (beats): {phrase_hint}. Vary the cadence."
