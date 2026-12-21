"""Shared A/B arrangement score, with original phrasing inside each lyric line."""
from dataclasses import replace
from itertools import groupby
from statistics import median

from app.schemas.blueprint import PersonaBlueprint
from app.schemas.requests import HummingMetadata
from .lyric_editor import PUNCTUATION
from .music_direction import phrase_segments
from .phrase_score import HookScore, compose_hook


def _restore(line, boundary, intervals, voiced):
    """Preserve score boundaries and tempo, while retaining local onset ratios."""
    count = len(intervals)
    origin = line[0].start_sec
    stop = line[count].start_sec if count < len(line) else boundary
    speed = (stop-origin)/sum(intervals)
    cursor = origin
    result = []
    for i, (length, sustain) in enumerate(zip(intervals, voiced)):
        span = length*speed
        # A very short tracking dropout is not a breath. Longer gaps remain
        # open even under legato articulation. Don't move any melody pitches.
        held = span*.94 if length-sustain < .12 else sustain*speed
        if i+1 == len(line):
            held = min(held, span-min(.34*span, .16))
        result.append(replace(line[i], start_sec=round(cursor,5),
                              end_sec=round(cursor+held,5)))
        cursor += span
    return result + line[count:]


def locked_score(bp: PersonaBlueprint, project: dict | None = None) -> HookScore:
    """Use the same pitched score for both arrangements. Read no audio or words from the mic."""
    score = compose_hook(bp, "ver_a")
    plan = bp.direction
    if not plan or not plan.from_humming or not project:
        return score
    metadata = (project.get("inspiration") or {}).get("humming_metadata")
    if not metadata:
        return score
    try:
        meta = HummingMetadata.model_validate(metadata)
    except (TypeError, ValueError):
        return score
    raw, intervals, spans = phrase_segments(meta)
    n = len(plan.motif)
    if n < 3 or min(24, len(raw)) != n or len(plan.beats) != n:
        return score
    # The blueprint may have been transposed. Compare intervals modulo the
    # constant shift, allowing for the existing scale correction.
    shifts = [a-b for a,b in zip(plan.motif, raw)]
    shift = median(shifts)
    if any(abs(delta-shift) > 1 for delta in shifts):
        return score
    dt = meta.duration_sec/len(meta.pitch_contour_hz)
    voiced = [(end-start)*dt for start,end in spans]
    text = {line.line_id: PUNCTUATION.sub("", line.text)
            for section in bp.lyrics_structured if section.section_type == "Chorus"
            for line in section.lines}
    templates = {}
    notes, cues = [], []
    for i, (line_id, group) in enumerate(groupby(score.notes, key=lambda x: x.line_id)):
        line = list(group)
        origin = line[0].start_sec
        key = text[line_id]
        if key in templates:
            line = [replace(note, start_sec=round(origin+on,5), end_sec=round(origin+off,5))
                    for note, (on, off) in zip(line, templates[key], strict=True)]
        elif len(notes) < n:
            start = len(notes)
            end = min(start+len(line), n)
            boundary = score.cues[i+1]["start_sec"] if i+1 < len(score.cues) else line[-1].end_sec
            line = _restore(line, boundary, intervals[start:end], voiced[start:end])
            templates[key] = [(note.start_sec-origin, note.end_sec-origin) for note in line]
        notes.extend(line)
        cues.append(dict(line_id=line_id, start_sec=origin, end_sec=line[-1].end_sec))
    return replace(score, notes=notes, cues=cues)
