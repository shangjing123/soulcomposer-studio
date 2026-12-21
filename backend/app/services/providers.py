from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from app.config import Settings
from app.schemas.blueprint import PersonaBlueprint
from app.schemas.requests import InspirationInput


class ProviderUnavailable(RuntimeError):
    pass


class LLMProvider(Protocol):
    def synthesize(self, inspiration: InspirationInput, project_id: str) -> PersonaBlueprint: ...
    def lyric_alternatives(self, text: str, *, anchors: list[str], rhyme_note: str) -> list[str]: ...


class TimingProvider(Protocol):
    def suggest(self, path: Path, lines: list[dict], duration: float) -> list[dict]: ...


class MusicProvider(Protocol):
    def generate_hook(self, directory: Path, variant: str, bpm: float, *, blueprint: PersonaBlueprint) -> Path: ...
    def generate_full(self, directory: Path, variant: str, bpm: float, duration_sec: float, *, blueprint: PersonaBlueprint) -> dict[str, Path]: ...


class CoverProvider(Protocol):
    def generate(self, directory: Path, *, prompt: str, theme: str = 'amber-night', redraw: bool = False) -> list[Path]: ...


@dataclass(frozen=True)
class Providers:
    llm: LLMProvider
    music: MusicProvider
    cover: CoverProvider
    timing: TimingProvider | None = None


def get_providers(settings: Settings, project: dict | None = None) -> Providers:
    # Never mix source attribution or turn an old demo into a billable request.
    if project is not None and project.get("mock_mode", settings.mock_mode) != settings.mock_mode:
        raise ProviderUnavailable("作品和当前创作模式不同，请切回原模式，或从灵感室新建作品。")
    if not settings.mock_mode:
        if not settings.gemini_configured:
            raise ProviderUnavailable("真实创作尚未配置 Gemini API Key，请在后端设置 GEMINI_API_KEY。")
        from .gemini_client import GeminiClient
        from .gemini_lyrics import GeminiLyrics
        from .gemini_media import GeminiMusic, GeminiCover
        from .gemini_timing import GeminiTiming
        client = GeminiClient(settings, project)
        return Providers(GeminiLyrics(client), GeminiMusic(client), GeminiCover(client), GeminiTiming(client))
    from .llm_service import MockLLMProvider
    from .music_provider import MockMusicProvider
    from .cover_art_service import MockCoverProvider
    engine = settings.music_engine if project is None else project.get("music_engine")
    if engine == "acestep":
        if settings.local_music_engine != "acestep":
            raise ProviderUnavailable("这首作品需要本机 ACE-Step 模型。请用原创作服务打开。")
        from .chorus import LocalSongwriter
        from .acestep import AceMusic
        return Providers(LocalSongwriter(), AceMusic(settings, project), MockCoverProvider())
    return Providers(MockLLMProvider(), MockMusicProvider(), MockCoverProvider())
