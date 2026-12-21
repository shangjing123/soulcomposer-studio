import re
from typing import Annotated, Literal
from pydantic import Field, field_validator, model_validator
from .blueprint import Model, LyricSection, BandSettings, PerformedNote

ProjectId = str


class HummingMetadata(Model):
    duration_sec: float = Field(ge=8, le=15)
    bpm: float | None = Field(default=None, ge=40, le=240)
    key: str | None = None
    audio_url: str | None = None
    median_f0_hz: float | None = Field(default=None, ge=40, le=1600)
    pitch_contour_hz: list[float | None] = Field(default_factory=list, max_length=512)
    attack_frames: list[Annotated[int, Field(ge=0, le=511)]] = Field(default_factory=list, max_length=128)
    waveform_peaks: list[float] = Field(default_factory=list)
    tempo_confidence: float = Field(default=0, ge=0, le=1)
    analysis_note: str = ""


class MelodyPlayback(Model):
    instrument: Literal["acoustic","electric","piano"]
    duration_sec: float = Field(ge=8, le=15)
    notes: list[PerformedNote] = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def check_score(self):
        cursor = 0.
        for note in self.notes:
            if (not 33 <= note.midi <= 87 or note.start_sec < cursor
                    or note.end_sec-note.start_sec < .06 or note.end_sec > self.duration_sec + .0001):
                raise ValueError("请重新分析哼唱的音高与时长。")
            cursor = note.end_sec
        return self


class ReferenceQuery(Model):
    expression_artist: str = Field(default="", max_length=80)
    timbre_artist: str = Field(default="", max_length=80)
    genre: str = Field(default="", max_length=100)
    moods: list[str] = Field(default_factory=list, max_length=12)
    humming_metadata: HummingMetadata | None = None

    @field_validator("moods")
    @classmethod
    def clean_moods(cls, value):
        if any(len(s) > 80 for s in value):
            raise ValueError("情绪标签不能超过 80 字")
        return list(dict.fromkeys(s.strip() for s in value if s.strip()))

class InspirationInput(ReferenceQuery):
    band: BandSettings | None = None
    text_fragments: str = Field(default="", max_length=5000)
    reference_title: str = Field(default="", max_length=80)

    @property
    def active_dimensions(self) -> int:
        return sum([bool(self.expression_artist or self.timbre_artist), bool(self.genre or self.moods),
                    bool(self.text_fragments), self.humming_metadata is not None])

    @model_validator(mode="after")
    def check_dimensions(self):
        if self.active_dimensions < 2:
            raise ValueError("至少点亮两项灵感：唱腔、曲风、文字、哼唱")
        return self


class ProjectRequest(Model):
    project_id: str = Field(pattern=r"^proj_[0-9a-f]{32}$")


class HookRequest(ProjectRequest):
    music_generation_prompt: str | None = Field(default=None, max_length=3000)
    chorus_lyrics: list[str] | None = Field(default=None, max_length=50)
    humming_audio_url: str | None = None


class ExpandRequest(ProjectRequest):
    selected_version_id: Literal["ver_a", "ver_b"]
    selected_title: str = Field(min_length=1, max_length=100)
    lyrics_structured: list[LyricSection] | None = None
    album_visual_prompt: str | None = Field(default=None, max_length=3000)


CalibrationSource = Literal["uncalibrated", "manual", "loopback"]
RecordMode = Literal["chorus_30s", "full_song"]
ReverbPreset = Literal["intimate_room", "warm_plate", "concert_hall"]


class MixVocalOptions(Model):
    pitch_semitones: int = Field(default=0, ge=-6, le=6)
    calibration_source: CalibrationSource = "uncalibrated"
    calibration_offset_ms: int = Field(default=0, ge=-5000, le=5000)
    record_mode: RecordMode = "full_song"
    latency_offset_ms: int = Field(default=0, ge=-5000, le=5000)
    is_bluetooth_warning_bypassed: bool = False
    pitch_correction_strength: float = Field(default=0.35, ge=0, le=0.8)
    reverb_preset: ReverbPreset = "intimate_room"


class ExportRequest(ProjectRequest):
    expected_revision: int | None = Field(default=None, ge=0)
    final_song_title: str = Field(min_length=1, max_length=100)
    artist_name: str = Field(min_length=1, max_length=80)
    lyricist_name: str = Field(min_length=1, max_length=80)
    composer_credit: str = Field(min_length=1, max_length=200)
    selected_cover_url: str
    use_human_vocal_master: bool = True

    @field_validator("final_song_title", "artist_name", "lyricist_name", "composer_credit")
    @classmethod
    def single_line_metadata(cls, value):
        if re.search(r"[\r\n\x00-\x1f\[\]]", value):
            raise ValueError("署名与歌名必须是单行文本，不能包含方括号或控制字符")
        return value
