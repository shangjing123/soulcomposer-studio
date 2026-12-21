from typing import Literal
from pydantic import Field, FiniteFloat
from .blueprint import Model
from .editor import EditorRequest
from .requests import CalibrationSource, RecordMode, ReverbPreset


class MixVocalConflict(Model):
    detail: str
    code: Literal['unreserved_superseded_revision'] | None = None


class PrepareRecordingRequest(EditorRequest):
    pitch_semitones: int = Field(ge=-6, le=6, strict=True)


class TimingInput(Model):
    line_id: str = Field(min_length=1, max_length=100)
    start_sec: FiniteFloat = Field(ge=0)


class LyricTimingRequest(EditorRequest):
    timings: list[TimingInput]
    confirmed: bool
    track: Literal['guide', 'human'] | None = None


class SuggestTimingRequest(EditorRequest):
    track: Literal['guide', 'human']


class SuggestedTiming(Model):
    timings: list[TimingInput]


class RecordingBacking(Model):
    version_id: Literal['ver_a', 'ver_b']
    pitch_semitones: int
    key: str
    instrumental_url: str
    source_instrumental_url: str


class RecordingSpan(Model):
    start_sec: float
    duration_sec: float


class RecordingWindow(Model):
    full_song: RecordingSpan
    chorus_30s: RecordingSpan | None


class MasterMetrics(Model):
    sample_rate: int
    channels: int
    subtype: str
    frames: int
    duration_sec: float
    integrated_lufs: float
    true_peak_dbtp: float


class RecordingProcessing(Model):
    source: Literal['uploaded_recording']
    key: str
    mode: RecordMode
    start_sec: float
    duration_sec: float
    latency_offset_ms: int
    denoise: str
    prop_decrease: float
    pitch_method: str
    pitch_correction_status: Literal['bypassed', 'no_eligible_notes', 'applied']
    pitch_correction_strength: float
    corrected_regions: int
    voiced_fraction: float
    vocal_gain_db: float
    vocal_above_backing_db: float
    isolated_stem_trim_db: float
    effects: list[str]
    reverb_preset: ReverbPreset


class Recording(RecordingBacking, RecordingSpan):
    calibration_source: CalibrationSource
    calibration_offset_ms: int
    latency_offset_ms: int
    record_mode: RecordMode
    is_bluetooth_warning_bypassed: bool
    pitch_correction_strength: float
    reverb_preset: ReverbPreset
    master_url: str
    processed_vocal_url: str
    backing_url: str
    metrics: MasterMetrics
    processing: RecordingProcessing
