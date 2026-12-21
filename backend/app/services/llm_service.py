import re
from .music_direction import compose, brief
from app.prompts.persona_engine import ARTIST_ACOUSTICS
from app.schemas.blueprint import PersonaBlueprint
from app.schemas.requests import InspirationInput


class MockLLMProvider:
    """Deterministic fixture generator, never presented as a real LLM."""

    def lyric_alternatives(self, text: str, *, anchors: list[str], rhyme_note: str) -> list[str]:
        # Phrase substitutions are re-checked by the editor; no random syllable salad.
        phrases = {
            '雨落': ['你落', '雪落', '我落'], '旧街': ['夜街', '暮街', '故街'],
            '有人': ['旅人', '友人', '远人'], '轻轻': ['低低', '偷偷', '深深'],
            '灯火': ['星火', '烟火', '风雨'], '心事': ['心愿', '心念', '思念'],
            '还留': ['仍留', '常留', '留存'], '说完': ['听完', '哼完', '听闻'],
            '旧吉他': ['木吉他', '电吉他', '这吉他'], '你说': ['我说', '你听', '你哼'],
            '风吹过': ['风穿过', '风飘过', '风经过'], '还有': ['留有', '仍有', '藏有'],
        }
        choices = []
        for phrase, replacements in phrases.items():
            if phrase in text:
                for replacement in replacements:
                    candidate = text.replace(phrase, replacement, 1)
                    if all(anchor not in text or anchor in candidate for anchor in anchors): choices.append(candidate)
        return choices

    def synthesize(self, inspiration: InspirationInput, project_id: str) -> PersonaBlueprint:
        fragments = [s.strip()[:10] for s in re.split(r"[，。！？；、\n,.!?;]+", inspiration.text_fragments) if s.strip()]
        imagery = list(dict.fromkeys(fragments))[:3]
        anchors = imagery or ["旧车站", "窗前的雨"]
        direction, bpm, key = compose(inspiration)
        traits = [ARTIST_ACOUSTICS.get(artist, "Intimate natural vocal timbre with clear Mandarin diction")
                  for artist in [inspiration.expression_artist, inspiration.timbre_artist] if artist]
        if direction.band:
            traits = [s.split(",")[0] for s in dict.fromkeys(traits)]
        sections = []
        content = [
            ("intro", "Intro", "前奏", []),
            ("v1", "Verse", "主歌 1", ["雨落在旧街的窗前", "有人把故事轻轻念", "我们在灯火里走远", "把心事留给了明天"]),
            ("c1", "Chorus", "副歌", [f"{word}还留在心间" for word in anchors] + ["把没说完的话唱一遍"]),
            ("bridge", "Bridge", "间奏", []),
            ("v2", "Verse", "主歌 2", ["旧吉他靠在门边", "你说离别也会回甘", "风吹过空空的站台", "还有一盏灯为你亮着"]),
            ("c2", "Chorus", "副歌", [f"{word}还留在心间" for word in anchors] + ["把没说完的话唱一遍"]),
            ("outro", "Outro", "尾奏", []),
        ]
        for sid, stype, label, lines in content:
            sections.append(dict(section_id=f"sec_{sid}", section_type=stype, section_label=label,
                                 bars=4 if not lines else 8, arrangement_note=direction.arrangement,
                                 lines=[dict(line_id=f"{sid}_{i+1}", text=line, singing_tip="贴近麦克风，像对老友轻声讲述",
                                             ending_tone_contour="level" if line.endswith("间") else "falling",
                                             is_user_imagery=any(w in line for w in imagery)) for i, line in enumerate(lines)]))
        # Key is allowlisted instead of copying arbitrary user/provider strings into prompts.
        safe_key = key if re.fullmatch(r"[A-G][#b]? (Major|Minor)", key) else "G Major"
        return PersonaBlueprint.model_validate(dict(
            project_id=project_id, direction=direction, song_title_candidates=[f"{anchors[0]}的回声", "把故事唱给夜晚", "灯还亮着"],
            persona_diagnosis=dict(persona_tag=direction.genre + " · " + ("旋律叙事" if direction.intensity < .55 else "律动叙事"),
                                   style_summary=f"{direction.character}。用{direction.arrangement}承托副歌。" ,
                                   vocal_coaching_tips=["主歌半说半唱，把重音落在动词上", "副歌保留自然尾音，不必刻意推高"],
                                   recommended_bpm=bpm, recommended_key=key, vocal_range_hint="旋律取自你的哼唱轮廓，尾句重新发展。" if direction.from_humming else "合成旋律示例，尚未测量本人音域。" ),
            anchored_imagery=imagery, rhyme_scheme_note="言前辙参考；演示歌词尚未做旋律级防倒字校验",
            music_generation_prompt=f"Original composition, {bpm:g} BPM, {safe_key}. {brief(direction)} " + ". ".join(traits) + ". Natural diction, no voice cloning.",
            album_visual_prompt="Square cinematic illustration of rain against a night window, a distant amber light, deep charcoal and muted teal. Analog grain. No text, no letters, no watermarks, no logos.",
            netease_story_pack=dict(pinned_comment=f"我把{ '、'.join(anchors) }写进了这首歌。那些当时没能说出口的话，终于有了一个轻轻落下的地方。",
                                    liner_notes=f"这首歌的起点是{ '、'.join(anchors) }。我希望用{direction.arrangement}，让日常的小事被听见。当前版本是声律工坊的合成参考演示，歌词来自规则模板，参考旋律并非真人录唱。正式制作时，需要替换为本人确认的词曲与录音，记录 AI 参与的环节、素材来源及授权。"),
            lyrics_structured=sections,
        ))
