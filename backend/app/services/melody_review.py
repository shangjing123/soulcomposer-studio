"""Read a local phrase before creation. No speech analysis or generated music."""
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
from pydantic import Field, TypeAdapter, model_validator

from app.schemas.blueprint import HummedNote, MelodyReading, Model
from app.schemas.requests import HummingMetadata
from .melody_phrasing import connect_phrase


def read_phrase(meta: HummingMetadata | None, spans) -> MelodyReading | None:
    if meta is None:
        return None
    step = meta.duration_sec / max(1, len(meta.pitch_contour_hz))
    notes = []
    for start, stop in spans:
        # Composition may transpose the whole phrase into a playable register.
        # Audition the recorded register here, including the original pickup.
        hz = np.median([v for v in meta.pitch_contour_hz[start:stop] if v and 55 <= v <= 1250])
        midi = round(69 + 12*np.log2(hz/440))
        notes.append(HummedNote(midi=midi, start_sec=round(start*step, 4), end_sec=round(stop*step, 4)))
    bpm = meta.bpm if meta.tempo_confidence >= .75 else None
    if not notes:
        return MelodyReading(notes=[], quality="insufficient", pauses=0, pitch_range="", motion="", bpm=bpm)
    pitches = [n.midi for n in notes]
    coverage = sum(n.end_sec - n.start_sec for n in notes) / meta.duration_sec
    sufficient = (len(pitches) >= 6 and len(set(pitches)) >= 3 and coverage >= .27
                  and np.median(np.abs(np.diff(pitches))) <= 8)
    pauses = sum(b.start_sec - a.end_sec >= .2999 for a,b in zip(notes,notes[1:]))
    third = max(1,len(pitches)//3)
    head, middle, tail = (np.median(row) for row in
                          (pitches[:third], pitches[third:-third], pitches[-third:]))
    motion = ("先升后落" if middle >= max(head,tail)+2 else
              "先降后扬" if middle <= min(head,tail)-2 else
              "后段上扬" if tail >= head+2 else "后段下行" if tail <= head-2 else "首尾接近")
    def name(pitch):
        return "C C♯ D D♯ E F F♯ G G♯ A A♯ B".split()[pitch%12]+str(pitch//12-1)
    attacks = set(meta.attack_frames)
    repeats = {i for i, (start, _) in enumerate(spans) if start in attacks}
    return MelodyReading(quality="clear" if sufficient else "limited", notes=notes,
                         phrase=connect_phrase(notes, repeats=repeats), pauses=pauses,
                         pitch_range=f"{name(min(pitches))}–{name(max(pitches))}", motion=motion, bpm=bpm)


class IndexedPhrase(Model):
    """Server-supplied note index only. The operator must verify rights before importing."""
    id: str = Field(min_length=1, max_length=120)
    allowed_for_matching: Literal[True]
    midi: list[Annotated[int, Field(strict=True, ge=0, le=127)]] = Field(min_length=8,max_length=1024)
    onsets_sec: list[Annotated[float, Field(ge=0,le=3600)]] = Field(min_length=8,max_length=1024)

    @model_validator(mode="after")
    def check(self):
        t = self.onsets_sec
        if len(t) != len(self.midi) or any(a >= b for a,b in zip(t,t[1:])):
            raise ValueError("Invalid note sequence")
        return self


_LIBRARY = TypeAdapter(Annotated[list[IndexedPhrase], Field(min_length=1, max_length=500)])


def compare_index(reading: MelodyReading | None, path: Path | None) -> str:
    """Conservative screening of contiguous phrases, independent of performer or selected genre.

    An alert is a cue to choose a fresh melody, never a finding about authorship.
    """
    if not path or reading is None:
        return "not_configured"
    try:
        if not path.is_file() or path.stat().st_size > 4_000_000:
            return "unavailable"
        rows = _LIBRARY.validate_json(path.read_bytes(), strict=True)
    except (ValueError, OSError):
        return "unavailable"
    if len(reading.notes) < 8:
        return "insufficient"

    def windows(pitches, starts):
        p = np.lib.stride_tricks.sliding_window_view(np.asarray(pitches), 8)
        gaps = np.lib.stride_tricks.sliding_window_view(np.diff(starts), 7)
        return p-p[:, :1], gaps/gaps.sum(axis=1, keepdims=True)

    query, rhythm = windows([n.midi for n in reading.notes], [n.start_sec for n in reading.notes])
    useful = np.ptp(query, axis=1) >= 3
    if not useful.any():
        return "insufficient"
    for row in rows:
        patterns, times = windows(row.midi, row.onsets_sec)
        # Score in small batches. Do not send the index or its identifiers to a client.
        for motif, gaps in zip(query[useful], rhythm[useful]):
            nearby = np.abs(patterns-motif).sum(axis=1) <= 1
            if nearby.any() and (np.abs(times[nearby]-gaps).sum(axis=1) <= .20).any():
                return "possible_match"
    return "no_match"
