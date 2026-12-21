"""Allowlisted acoustic translations; raw artist input never reaches a media prompt."""

ARTIST_ACOUSTICS = {
    "陈奕迅": "Rounded mid-low register, conversational legato, restrained attacks, long soft releases and an expressive lift",
    "李宗盛": "Conversational narrative singing, spoken-word phrasing, restrained low register, clear Mandarin diction",
    "莫文蔚": "Warm alto female vocal, intimate breathy timbre, delicate sigh-like phrase endings",
    "赵雷": "Warm baritone male vocal, sincere storytelling, fingerstyle acoustic guitar",
    "宋冬野": "Warm baritone male vocal, sincere storytelling, steady acoustic folk groove",
    "房东的猫": "Soft clear youthful female vocal, light nylon-string guitar, nostalgic atmosphere",
    "陈粒": "Expressive dynamic female vocal, delicate verses and powerful chorus, indie folk-rock",
    "周杰伦": "Melodic R&B phrasing, syncopated rhythmic delivery, electric piano and acoustic guitar",
    "邓紫棋": "Bright resonant mezzo-soprano vocal, chest-mix chorus, piano and strings",
}

PERSONA_SYSTEM_PROMPT = """把用户的唱腔、曲风、文字和哼唱元数据转译为 PersonaBlueprint JSON。
music_generation_prompt 与 album_visual_prompt 必须为英文，禁止包含歌手或乐队姓名。
使用客观音域、发声、配器与节奏描述；不得进行真人声音克隆。
用户提供哼唱 BPM/调性时优先采用；保留短文中 2~3 个原始意象到副歌。
每句歌词标注 ending_tone_contour，生成 persona_diagnosis 和 netease_story_pack。
歌词声调标签不等于与实际旋律完全匹配，后续须由音素/旋律校验器验证。
仅输出合法 JSON，不输出 Markdown 围栏。"""

LYRIC_REWRITE_PROMPT = """提供三个同汉字数、同韵部、逐字声调轮廓匹配的替选句。
尤其保持句尾两个字声调。返回 text、tone_contour、rhyme_group、reason；
候选需经独立拼音/声调与旋律校验后才能用于替换，不能仅信任模型自评。"""
