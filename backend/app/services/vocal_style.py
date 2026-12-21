"""Shared lead and groove direction. Age labels describe a performance, never a biography."""
from typing import Literal
from app.schemas.blueprint import Model
from .music_direction import STYLES


class Lead(Model):
    gender: Literal["","男声","女声","中性声"] = ""
    age: Literal["","童声","约18岁","青年","成熟","年长"] = ""
    register: Literal["","低音","中低音","中音","中高音","高音"] = ""
    texture: Literal["","清亮","温厚","气声","微沙","通透","颗粒"] = ""


# These defaults fill only fields missing from the reference analysis.
CAST = {
    "陈奕迅": ("男声","成熟","中低音","温厚"),
    "李宗盛": ("男声","年长","中低音","微沙"),
    "莫文蔚": ("女声","成熟","中低音","气声"),
    "赵雷": ("男声","青年","中低音","微沙"),
    "宋冬野": ("男声","成熟","低音","颗粒"),
    "房东的猫": ("女声","青年","中高音","清亮"),
    "陈粒": ("女声","青年","中音","颗粒"),
    "周杰伦": ("男声","青年","中音","气声"),
    "邓紫棋": ("女声","青年","中高音","通透"),
    "万能青年旅店": ("男声","成熟","中音","微沙"),
}
ALIASES={"陳奕迅":"陈奕迅","eason":"陈奕迅","eason chan":"陈奕迅","万青":"万能青年旅店",
         "萬能青年旅店":"万能青年旅店","鄧紫棋":"邓紫棋","周杰倫":"周杰伦","趙雷":"赵雷","房東的貓":"房东的猫"}
AGE = {"童声":"童声，轻巧明净，短换气、直音为主，不用成人厚重胸腔或强力颤音",
       "约18岁":"约18岁，少年感，起音轻快、尾字干净",
       "青年":"青年，约20至30岁，声音灵活有弹性",
       "成熟":"成熟，约30至45岁，口吻沉稳有层次",
       "年长":"年长，约50岁以上，说话感从容，留出换气"}
TONE = {"清亮":"清亮，字头清晰、共鸣靠前","温厚":"温厚，音芯圆润、气息绵长","气声":"气声，近讲、轻起音，实词唱实",
        "微沙":"微沙，收句带轻微摩擦感","通透":"通透，打开母音，换区平滑","颗粒":"颗粒，重音短促有棱角"}
PHRASES = {
    "流行抒情":"主歌贴近说话、重音迟半步，副歌拉开长音，让核心词跨拍回落",
    "城市民谣":"主歌口语长短句跟着拨弦呼吸，副歌只在关键词抬高，尾字松开",
    "原声吉他":"听指尖换弦再进句，句尾留出一轮拨弦，副歌保持不插电独唱的亲近感",
    "独立流行":"短句弱起，辅音和切分对齐，副歌转成轻盈跳进的短钩子",
    "复古港风":"主歌连音叙事，副歌用宽阔弧线和克制滑音，长音末端才放慢颤音",
    "微醺爵士":"主歌在摇摆律动中稍拖后拍，切分短句，尾音微滑，与钢琴交替应答",
    "温柔摇滚":"主歌收住力气贴着清音吉他，副歌在军鼓后打开元音，以持续长音推向高点",
    "中文说唱":"主歌以普通话节奏说唱为主，字头踩底鼓，韵脚贴军鼓，双押与空拍交替；副歌用短促口号式说唱，保留动机重音，避免通篇拉长抒情",
    "旋律说唱":"主歌有音高的半说半唱，三连音和停顿交替、韵脚落拍，副歌转为清晰连唱的旋律钩子",
    "当代R&B":"主歌在鼓后轻起，切分连音；副歌用真假声衔接，只在重读韵母做短转音",
    "灵魂乐":"主歌带说话重音，副歌以饱满元音延展，尾句用短转音回应铜管",
    "放克":"人声如节奏乐器，辅音切入十六分反拍，短促收尾；副歌留空让贝斯接话",
    "电子舞曲":"主歌短句对齐底鼓，抬升段逐渐缩短停顿，副歌唱出明快钩子，再让合成器回答",
    "国风流行":"字头清楚，依字行腔，句末以倚音轻收，副歌将五声旋律舒展开，同笛声对答",
    "独立摇滚":"主歌近讲，句尾少修饰；副歌在人声重音处推开吉他墙，保持自然棱角",
    "流行朋克":"主歌短促抢拍，靠辅音推进，副歌用直接上行的齐节奏短句，尾字干脆切断",
    "雷鬼":"主歌落在反拍后的空隙，字句松紧错开，副歌短句留给低音回声",
    "拉丁流行":"主歌弱起跨过小节线，句间让出手鼓切分，副歌用明快的上行旋律回应吉他",
}
MOODS={"深夜","遗憾","思念","治愈","温暖","释然","雨天","释怀","漂泊","旧时光","孤独","松弛","明亮"}
RAP={"中文说唱","旋律说唱"}


def casting(artist, inferred=None):
    artist=ALIASES.get(artist.strip().casefold(),artist.strip())
    base=CAST.get(artist,("中性声","青年","中音","通透"))
    fields=dict(zip(Lead.model_fields,base))
    if inferred:
        fields.update({key:v for key,v in inferred.model_dump().items() if v})
    if fields["age"] in ("童声","约18岁"):
        if not inferred or not inferred.texture:
            fields["texture"]="清亮"
        if fields["age"]=="童声" and (not inferred or not inferred.register):
            fields["register"]="中高音"
    return Lead(**fields)


def performance(req,profile):
    ref=req.reference
    source=ref.timbre_artist or ref.expression_artist
    inferred=None
    if profile and (profile.timbre or profile.artist)==source:
        inferred=profile.lead
    v=casting(source,inferred) if source else Lead()
    genre=ref.genre if ref.genre in STYLES else ""
    phrasing=PHRASES.get(genre,"依据歌词语气选择律动，保留自然换气与强弱层次")
    mood="、".join(dict.fromkeys(m for m in ref.moods if m in MOODS))
    beat=STYLES[genre].description if genre else "由参考与本次素材决定配器"
    voice=(f"{v.gender}独唱。听感年龄为{AGE[v.age]}。主唱以{v.register}区为中心，音色{TONE[v.texture]}。"
           if source else "根据歌词、情绪和音乐气质自由选择合适的原创声线与音区。")
    prefix=(f"【P0 主唱 · 最高优先】{voice}"
            "全曲保持同一位原创主唱，普通话清晰自然。器乐音高不决定主唱声部，必要时移调或换八度。\n"
            f"【P0 曲风与唱法】{genre or '自由曲风'}。{phrasing}。{beat}。"
            + (f"情绪为{mood}。" if mood else "")
            + "若下文有冲突，保留此处的主唱和律动，将词曲建议适配到这一唱法。")
    return dict(prefix=prefix, lead=v.model_dump(), phrasing=phrasing, genre=genre)
