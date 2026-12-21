from .blueprint import Model, PersonaBlueprint, HookDemoVersion, FullTrackAssets
from .requests import InspirationInput
from .editor import LineTiming, LineToneProfile
from pydantic import Field
from typing import Literal
from .recording import RecordingBacking, RecordingWindow, Recording


class ProjectDetail(Model):
    project_id: str
    inspiration: InspirationInput
    blueprint: PersonaBlueprint
    hook_versions: list[HookDemoVersion]
    full_assets: FullTrackAssets | None = None
    human_master_url: str | None = None
    human_instrumental_url: str | None = None
    human_recording: Recording | None = None
    chorus_recording: Recording | None = None
    recording_backing: RecordingBacking | None = None
    recording_window: RecordingWindow | None = None
    share_card_url: str | None = None
    lyric_timing_confirmed: bool = False
    lyric_timing_source: Literal['manual', 'estimated'] = 'estimated'
    guide_timeline: list[LineTiming] = Field(default_factory=list)
    guide_timing_confirmed: bool = False
    guide_timing_source: Literal['manual', 'estimated'] = 'estimated'
    active_task: str | None = None
    mock_mode: bool
    music_engine: Literal["sample", "acestep", "lyria"] | None = None
    selected_title: str | None = None
    bundle_download_url: str | None = None
    editor_revision: int = 0
    selected_cover_url: str | None = None
    timeline: list[LineTiming] = Field(default_factory=list)
    lyric_profiles: list[LineToneProfile] = Field(default_factory=list)
