"""Shared, allowlisted instrumentation and key controls for local rendering and Lyria."""
from app.schemas.blueprint import BandTake, BandSettings

NAMES = {"acoustic":"木吉他","electric":"电吉他","piano":"钢琴","bass":"贝斯","drums":"架子鼓"}
STYLES_EN = {"流行抒情":"Mandopop ballad", "城市民谣":"urban folk", "原声吉他":"unplugged folk",
             "独立流行":"indie pop", "复古港风":"retro Cantopop", "微醺爵士":"jazz ballad", "温柔摇滚":"gentle rock",
             "中文说唱":"Mandarin boom bap hip-hop", "旋律说唱":"melodic rap", "当代R&B":"contemporary R&B",
             "灵魂乐":"soul", "放克":"funk", "电子舞曲":"dance pop", "国风流行":"Chinese pentatonic pop",
             "独立摇滚":"indie rock", "流行朋克":"pop punk", "雷鬼":"roots reggae", "拉丁流行":"Latin pop"}
ARTICULATIONS = {
    "acoustic": ("fingerpicked steel-string acoustic guitar", "steel-string acoustic guitar with loose down and up strokes"),
    "electric": ("clean electric guitar, sparse arpeggios", "warm clean electric guitar, ringing chords and answering fills"),
    "piano": ("soft upright piano, broken chords", "upright piano with syncopated chord voicings"),
    "bass": ("soft sustained finger bass", "finger bass with short approach notes"),
    "drums": ("acoustic drum kit with cross stick and soft tight hi-hat", "live acoustic drum kit with a backbeat and restrained fills"),
}


def describe(take: BandTake):
    return "、".join(NAMES[part] for part in take.parts)


def band_summary(settings: BandSettings):
    return f"A · {describe(settings.a)}　 B · {describe(settings.b)}"


SPACES = {
    "dry": "Dry studio close mics, direct sound, no room tail",
    "tavern": "A small live tavern, warm early reflections and a short dark room reverb",
    "street": "Open-air street performance, sparse short wall reflections and no long tail",
}
ARCS = {
    "restrained": "Restrained storytelling, sparse playing and even intimate dynamics throughout",
    "build": "Build gradually with denser playing, fuller voicings and a slow crescendo",
    "lift": "Hold back at first, then lift sharply into strong accents and octave voicings",
}


def performance(take: BandTake, *, clip=True) -> str:
    live = int(take.playing == 'live')
    parts = ", ".join(ARTICULATIONS[p][live] for p in take.parts)
    p = take.performance
    if p:
        directions = [
            "Live ensemble articulation" if live else "Delicate intimate playing",
            "Only these instruments behind the solo vocal: "+parts,
            SPACES[p.space]+", no crowd, speech or sound effects",
            ARCS[p.arc],
            "Subtle human timing, slightly ahead and behind the beat" if p.human_timing else "Tight metronomic timing",
            "Leave breath gaps, releasing phrase ends early" if p.breathing else "Smooth sustained phrase endings",
        ]
        if p.arc=="lift":
            directions.append("Make the lift halfway into this excerpt" if clip else "Lift at each chorus, pull back in verses")
        if {"acoustic","electric"}.intersection(take.parts):
            directions.append("Quiet fret slides on chord changes" if p.fret_noise else "Clean silent chord changes")
        directions.append("Keep the supplied chorus, tempo and key. No electronic layers or pitch effects")
        return ". ".join(directions)+"."
    feel = "Band performance with a gradual dynamic lift" if live else "Intimate unplugged performance, space between phrases"
    return (f"{feel}. Only these instruments behind the solo vocal: {parts}. "
            "Human timing, varied attacks, small room ambience, natural breath. "
            "Keep the supplied chorus, tempo and key. No electronic layers or pitch effects.")


def key_root(name):
    return ("C D EF G A B".index(name[0]) + name.count('#') - name.count('b')) % 12


def transpose(notes, original, target):
    """Move the performance as a unit, then map chromatic notes to the requested scale."""
    original_root = key_root(original.split()[0])
    root = key_root(target.split()[0])
    shift = (root-original_root+6)%12-6
    scale = {0,2,4,5,7,9,11} if target.endswith("Major") else {0,2,3,5,7,8,10}
    def fit(n):
        n += shift
        if (n-root)%12 not in scale:
            n += -1 if target.endswith('Minor') else 1
        return n
    return [fit(n) for n in notes]
