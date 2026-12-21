"""Conservative dictionary-tone checks; not a claim of melody/phoneme alignment."""
import re
from functools import lru_cache
from pypinyin import lazy_pinyin, Style
from app.schemas.editor import ToneProfile, ToneValidation, LyricAlternative, LineTiming, LineToneProfile

NOTE = '逐字核对普通话词典声调、字数与末字韵母；多音字及变调需听唱确认，未做旋律级校验。'
PUNCTUATION = re.compile(r'[\s，。！？；、,.!?;：:“”‘’「」『』（）()—…·-]')
LINE_CONTROLS = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029]')


def written_chorus(text: str) -> list[str]:
    """The same explicit line-break contract as the studio's lyrics card."""
    clean = re.sub(r"[\[\]【】\x00-\x09\x0b-\x1f]", "", text)
    lines = [line.strip() for line in clean.splitlines() if line.strip()]
    if 4 <= len(lines) <= 6 and max(map(len, lines)) <= 18 and sum(map(len, lines)) <= 66:
        return lines
    return []


@lru_cache(maxsize=2048)
def tone_profile(text: str) -> ToneProfile:
    chars = PUNCTUATION.sub('', text)
    supported = not LINE_CONTROLS.search(text) and bool(chars) and bool(re.fullmatch(r'[\u3400-\u9fff]+', chars))
    syllables = lazy_pinyin(chars, style=Style.TONE3, neutral_tone_with_five=True) if supported else []
    supported = supported and all(re.fullmatch(r'[a-züv]+[1-5]', s) for s in syllables)
    tones = [int(s[-1]) for s in syllables] if supported else []
    finals = lazy_pinyin(chars, style=Style.FINALS, strict=True) if supported else []
    supported = supported and bool(finals) and bool(re.fullmatch(r'[a-züv]+', finals[-1]))
    ending = 'rising' if tones and tones[-1] == 2 else 'falling' if tones and tones[-1] in [3,4] else 'level'
    return ToneProfile(char_count=len(chars), tones=tones, syllables=syllables, rhyme_final=finals[-1] if finals else '',
        ending_tone_contour=ending, supported=bool(supported), note=NOTE if supported else '包含换行、控制字符或无法确定的读音/韵母，暂不能认证声调一致。请保留原句或改用单行汉字表达。')


def validate_replacement(original: str, replacement: str) -> ToneValidation:
    source, target = tone_profile(original), tone_profile(replacement)
    reason = ''
    if not source.supported or not target.supported: reason = '原句或替换句含无法认证的读音'
    elif source.char_count != target.char_count: reason = f'须保持原句 {source.char_count} 个汉字'
    elif source.tones != target.tones: reason = '逐字声调不一致，请保持原句的声调顺序'
    elif source.rhyme_final != target.rhyme_final: reason = '末字韵母不一致，请保留原句韵脚'
    return ToneValidation(valid=not reason, reason=reason or '字数、逐字声调和句尾韵母一致', profile=target)


def alternatives_for(provider, text: str, anchors: list[str], rhyme: str) -> list[LyricAlternative]:
    if not tone_profile(text).supported: return []
    choices = []
    seen = {text}
    for candidate in provider.lyric_alternatives(text, anchors=anchors, rhyme_note=rhyme):
        if not isinstance(candidate, str) or candidate in seen or len(candidate) > 300: continue
        checked = validate_replacement(text, candidate)
        if checked.valid:
            choices.append(LyricAlternative(text=candidate, profile=checked.profile, reason='保留字数、全部词典声调与韵脚，调整叙述意象。'))
            seen.add(candidate)
        if len(choices) == 3: break
    return choices


def line_timeline(sections: list[dict], duration: float) -> list[LineTiming]:
    lines = [(s['section_id'], line) for s in sections for line in s['lines']]
    if not lines or duration <= 0: return []
    starts = [round((.05 + .88*i/max(1,len(lines)-1))*duration, 3) for i in range(len(lines))]
    return [LineTiming(line_id=line['line_id'], section_id=sid, start_time_sec=starts[i],
        end_time_sec=starts[i+1] if i+1 < len(lines) else duration) for i,(sid,line) in enumerate(lines)]


def project_timeline(project):
    duration = (project.get('full_assets') or {}).get('duration_sec',0)
    timeline = line_timeline(project['blueprint']['lyrics_structured'], duration)
    saved = project.get('lyric_timings')
    if project.get("music_engine") == "acestep" and not saved and duration == 150:
        # The selected chorus is at 45–75 s. The surrounding sections are estimates.
        spans = {"sec_v1": (8,45), "sec_c1": (45,75), "sec_v2": (82,112), "sec_c2": (112,142)}
        for sid,(start,end) in spans.items():
            rows = [row for row in timeline if row.section_id==sid]
            for i,row in enumerate(rows):
                row.start_time_sec = round(start+(end-start)*i/len(rows),3)
                row.end_time_sec = round(start+(end-start)*(i+1)/len(rows),3)
        selected = project["full_assets"].get("version_id")
        take = next((v for v in project.get("hook_versions", []) if v["version_id"] == selected), {})
        if take.get("instrumental"):
            cues = {cue["line_id"]: cue for cue in take.get("lyric_cues", [])}
            for row in timeline:
                if row.section_id == "sec_c1" and row.line_id in cues:
                    row.start_time_sec = round(45 + cues[row.line_id]["start_sec"], 3)
                    row.end_time_sec = round(45 + cues[row.line_id]["end_sec"], 3)
    if saved:
        for i, row in enumerate(timeline):
            row.start_time_sec = saved[i]['start_sec']
            row.end_time_sec = saved[i+1]['start_sec'] if i+1 < len(saved) else duration
    return timeline


def timing_review_is_current(project, master_url):
    return bool(master_url and project.get('lyric_timings') and project.get('lyric_timing_confirmed')
                and project.get('lyric_timing_source') == 'manual'
                and project.get('lyric_timing_reviewed_master_url') == master_url)


def guide_view(project: dict) -> dict:
    """Never reuse a performance's saved timestamps on the original reference mix."""
    if not project.get('human_recording') and project.get('guide_timing') is None:
        return project
    timing = project.get('guide_timing') or dict(lyric_timings=None, lyric_timing_source='estimated',
                                                lyric_timing_confirmed=False, lyric_timing_reviewed_master_url=None)
    return {**project, **timing}


def project_detail(project: dict) -> dict:
    from app.schemas.project import ProjectDetail
    detail = {key: project[key] for key in ProjectDetail.model_fields if key in project}
    sections = project['blueprint']['lyrics_structured']
    detail['editor_revision'] = project.get('editor_revision', 0)
    detail['timeline'] = project_timeline(project)
    if project.get('full_assets'):
        from .recording_state import current_backing, windows
        review_target = project.get('human_master_url') or project['full_assets']['full_mix_url']
        detail['lyric_timing_confirmed'] = timing_review_is_current(project, review_target)
        guide = guide_view(project)
        detail['guide_timeline'] = project_timeline(guide)
        detail['guide_timing_confirmed'] = timing_review_is_current(guide, project['full_assets']['full_mix_url'])
        detail['guide_timing_source'] = guide.get('lyric_timing_source','estimated')
        detail['recording_backing'] = current_backing(project)
        detail['recording_window'] = windows(project)
    detail['lyric_profiles'] = [LineToneProfile(line_id=line['line_id'], profile=tone_profile(line['text'])) for s in sections for line in s['lines']]
    return detail
