"""Pure state checks shared by reservation, worker publication and export."""
import re

from .project_store import ProjectBusy
from .lyric_editor import project_timeline, timing_review_is_current

CLEAR_TAKES = dict(human_master_url=None, human_instrumental_url=None, human_recording=None,
                   chorus_recording=None, share_card_url=None)
UNCONFIRMED_TIMING = dict(lyric_timing_confirmed=False, lyric_timing_reviewed_master_url=None)
RESET_TIMING = dict(lyric_timings=None, lyric_timing_source='estimated', guide_timing=None, **UNCONFIRMED_TIMING)


def shifted_key(key, semitones):
    match = re.fullmatch(r'([A-G])([#b♭♯]?)\s+(major|minor)', key.strip(), re.I)
    if not match:
        raise ValueError('作品调性必须为完整的大调或小调名称')
    letter, accidental, quality = match.groups()
    root = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)[letter.upper()]
    root += {'#':1,'♯':1,'b':-1,'♭':-1,'':0}[accidental.lower()]
    return ('C','C#','D','D#','E','F','F#','G','G#','A','A#','B')[(root+semitones)%12]+' '+quality.lower()


def backing_for(project, semitones=0, url=None):
    assets = project['full_assets']
    source = assets['instrumental_url']
    key = shifted_key(project['blueprint']['persona_diagnosis']['recommended_key'], semitones)
    return dict(pitch_semitones=semitones, version_id=assets['version_id'], key=key,
                instrumental_url=url or source, source_instrumental_url=source)


def current_backing(project):
    return project.get('recording_backing') or backing_for(project)


def windows(project):
    duration = project['full_assets']['duration_sec']
    chorus = {s['section_id'] for s in project['blueprint']['lyrics_structured'] if s['section_type']=='Chorus'}
    first = next((t.start_time_sec for t in project_timeline(project) if t.section_id in chorus), None)
    if (project.get("music_engine") == "acestep" and duration == 150 and not project.get("lyric_timings")
            and any(v.get("instrumental") and v["version_id"] == project["full_assets"].get("version_id")
                    for v in project.get("hook_versions", []))):
        first = 45.  # Include any instrumental pickup before the first written word.
    return dict(full_song=dict(start_sec=0., duration_sec=duration),
                chorus_30s=dict(start_sec=min(max(0.,first),duration-30),duration_sec=30.)
                if first is not None and duration>=30 else None)


def check_context(project, payload, kind):
    assets = project.get('full_assets')
    if not assets or project.get('editor_revision',0) != payload['expected_revision']:
        raise ProjectBusy('全曲尚未就绪或作品版本已变化，请重新载入')
    if (assets['version_id'],assets['instrumental_url']) != (payload['version_id'],payload['source_instrumental_url']):
        raise ProjectBusy('作品伴奏或版本已变化，请重新载入')
    selected = current_backing(project)
    if selected != payload['recording_backing']:
        raise ProjectBusy('录唱伴奏选择已变化，请重新载入')
    if kind=='mix_vocal':
        if (selected['pitch_semitones']!=payload['pitch_semitones']
            or selected['version_id']!=assets['version_id'] or selected['source_instrumental_url']!=assets['instrumental_url']
            or selected['key'] != shifted_key(project['blueprint']['persona_diagnosis']['recommended_key'],payload['pitch_semitones'])):
            raise ProjectBusy('录制所用伴奏或调性已变化，请重新载入并录制')
        window = windows(project)[payload['record_mode']]
        if not window or window != payload['window']:
            raise ProjectBusy('当前版本没有所选长度的录唱片段，或录唱位置已变化')


def current_human(project):
    human = project.get('human_recording')
    assets = project['full_assets']
    selected = current_backing(project)
    if (not human or human['record_mode']!='full_song' or human['start_sec']!=0 or human['duration_sec']!=assets['duration_sec']
        or human['master_url']!=project.get('human_master_url') or human['instrumental_url']!=project.get('human_instrumental_url')
        or human['backing_url']!=selected['instrumental_url'] or human['source_instrumental_url']!=assets['instrumental_url']
        or any(human[k]!=selected[k] for k in ('version_id','source_instrumental_url','pitch_semitones','key'))
        or human['version_id']!=assets['version_id']):
        raise ProjectBusy('尚无当前版本和调性的完整录唱母带')
    if not timing_review_is_current(project, human['master_url']):
        raise ProjectBusy('请先逐句确认当前歌词时间，再导出真人母带')
    return human
