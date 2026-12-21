from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_serializer


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LyricLine(Model):
    line_id: str
    text: str
    singing_tip: str
    ending_tone_contour: Literal["rising", "falling", "level"]
    is_user_imagery: bool
    start_time_sec: float | None = Field(default=None, ge=0)
    end_time_sec: float | None = Field(default=None, ge=0)


class LyricSection(Model):
    section_id: str
    section_type: Literal["Intro", "Verse", "PreChorus", "Chorus", "Bridge", "Outro"]
    section_label: str
    bars: int = Field(ge=1)
    arrangement_note: str
    lines: list[LyricLine]


class NeteaseStoryPack(Model):
    pinned_comment: str
    liner_notes: str


class PersonaDiagnosis(Model):
    persona_tag: str
    style_summary: str
    vocal_coaching_tips: list[str]
    recommended_bpm: float = Field(ge=40, le=240)
    recommended_key: str
    vocal_range_hint: str


class ReferenceOption(Model):
    title: str
    character: str


class HummedNote(Model):
    midi: int = Field(ge=0, le=127)
    start_sec: float = Field(ge=0, lt=15)
    end_sec: float = Field(gt=0, le=15)


class PerformedNote(HummedNote):
    articulation: Literal["plain", "attack", "legato", "passing", "repeat"] = "plain"


class MelodyReading(Model):
    quality: Literal["clear", "limited", "insufficient"]
    notes: list[HummedNote]
    phrase: list[PerformedNote] = Field(default_factory=list)
    pauses: int
    pitch_range: str
    motion: str
    bpm: float | None


class StyleProfile(Model):
    delivery: str
    color: str
    arrangement: str
    writing: str
    references: int


class ReferenceOptions(Model):
    artist: str
    options: list[ReferenceOption]
    suggested: str | None
    reason: str
    analysis: MelodyReading | None = None
    style: StyleProfile | None = None
    comparison: Literal["not_configured","insufficient","no_match","possible_match","unavailable"] = "not_configured"


class PerformanceSettings(Model):
    fret_noise: StrictBool
    breathing: StrictBool
    human_timing: StrictBool
    space: Literal["dry", "tavern", "street"]
    arc: Literal["restrained", "build", "lift"]


class BandTake(Model):
    parts: list[Literal["acoustic", "electric", "piano", "bass", "drums"]] = Field(min_length=1,max_length=5)
    playing: Literal["intimate", "live"]
    performance: PerformanceSettings | None = None

    @model_serializer(mode="wrap")
    def preserve_saved_takes(self, serialize):
        # Older synthesis request IDs are bound to the exact serialized input.
        result = serialize(self)
        if self.performance is None:
            result.pop("performance", None)
        return result

    @field_validator("parts")
    @classmethod
    def check_parts(cls, parts):
        if len(set(parts)) != len(parts) or not set(parts).intersection({"acoustic","electric","piano"}):
            raise ValueError("每版至少选一件吉他或钢琴演奏主旋律，乐器不能重复。")
        return parts


class BandSettings(Model):
    key: str | None = Field(default=None, pattern=r"^[A-G][#b]? (Major|Minor)$")
    bpm: int | None = Field(default=None,ge=40,le=200,strict=True)
    a: BandTake
    b: BandTake


class MusicDirection(Model):
    band: BandSettings | None = None
    genre: str
    arrangement: str
    reference_title: str | None
    character: str
    source: Literal["manual", "humming", "preferences"]
    reason: str
    motif: list[int]
    beats: list[float]
    progression: list[int]
    instrument: str
    legato: float = Field(default=.96, ge=.6, le=1.12)
    brightness: float
    intensity: float
    swung: bool
    from_humming: bool


class PersonaBlueprint(Model):
    direction: MusicDirection | None = None
    project_id: str
    song_title_candidates: list[str] = Field(min_length=3, max_length=3)
    persona_diagnosis: PersonaDiagnosis
    anchored_imagery: list[str]
    rhyme_scheme_note: str
    music_generation_prompt: str
    album_visual_prompt: str
    netease_story_pack: NeteaseStoryPack
    lyrics_structured: list[LyricSection]


class HookLyricCue(Model):
    line_id: str
    start_sec: float = Field(ge=0, lt=30)
    end_sec: float = Field(gt=0, le=30)
    onsets_sec: list[float] = Field(default_factory=list)


class HookDemoVersion(Model):
    version_id: Literal["ver_a", "ver_b"]
    label: str
    hook_audio_url: str
    duration_sec: float
    # Absent in historical takes, including sung previews.
    instrumental: bool = False
    arrangement_source: Literal["lyria-4", "ace-step", "sample"] | None = None
    lyric_cues: list[HookLyricCue] = Field(default_factory=list)
    chords: list[str] = Field(default_factory=list)


class FullTrackAssets(Model):
    version_id: Literal["ver_a", "ver_b"]
    full_mix_url: str
    guide_vocal_url: str
    instrumental_url: str
    duration_sec: float
    cover_candidates: list[str]


class TaskReceipt(Model):
    task_id: str


class TaskState(Model):
    task_id: str
    project_id: str
    kind: Literal["hooks", "expand", "covers", "prepare_recording", "mix_vocal"]
    status: Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]
    progress: int = Field(ge=0, le=100)
    result: dict | None = None
    error: str | None = None


class ExportResult(Model):
    bundle_download_url: str
    file_size_mb: float
    checklist_verified: bool


class DemoPreview(Model):
    available: bool
    audio_url: str | None = None
    cover_url: str | None = None
    bundle_url: str | None = None
