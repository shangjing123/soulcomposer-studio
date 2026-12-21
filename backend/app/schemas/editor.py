from typing import Literal
from pydantic import Field
from .blueprint import Model
from .requests import ProjectRequest


class ToneProfile(Model):
    char_count: int
    tones: list[int]
    syllables: list[str]
    rhyme_final: str
    ending_tone_contour: Literal['rising', 'falling', 'level']
    supported: bool
    note: str


class ToneValidation(Model):
    valid: bool
    reason: str
    profile: ToneProfile


class LyricAlternative(Model):
    text: str
    profile: ToneProfile
    reason: str


class LineToneProfile(Model):
    line_id: str
    profile: ToneProfile


class LineTiming(Model):
    line_id: str
    section_id: str
    start_time_sec: float
    end_time_sec: float


class EditorRequest(ProjectRequest):
    expected_revision: int = Field(ge=0)


class LyricRequest(EditorRequest):
    line_id: str = Field(min_length=1, max_length=100)
    expected_text: str = Field(min_length=1, max_length=300)


class ReplaceLyricRequest(LyricRequest):
    replacement_text: str = Field(min_length=1, max_length=300)


class LyricAlternativesResponse(Model):
    line_id: str
    editor_revision: int
    expected_text: str
    source_profile: ToneProfile
    alternatives: list[LyricAlternative]
    note: str


class SelectCoverRequest(EditorRequest):
    selected_cover_url: str = Field(max_length=500)


class RedrawCoverRequest(EditorRequest):
    theme: Literal['amber-night', 'blue-rain', 'sepia-road']
