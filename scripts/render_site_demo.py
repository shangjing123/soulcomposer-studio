"""Rebuild the Pages A/B pair from a fixed score and CC0 instrument samples."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.schemas.requests import InspirationInput
from app.services.audio_dsp import master_audio, write_pcm24
from app.services.instrumental_hook import play_score
from app.services.llm_service import MockLLMProvider
from app.services.locked_score import locked_score
from app.services.preview_audio import save_preview


def main():
    assets = ROOT / "site" / "assets"
    assets.mkdir(exist_ok=True, parents=True)
    source = InspirationInput(
        genre="城市民谣", moods=["深夜", "雨天"], text_fragments="末班车，窗上的雨，你的侧脸",
        band=dict(key="G Major", bpm=80,
                  a=dict(parts=["acoustic"], playing="intimate"),
                  b=dict(parts=["electric", "piano", "bass", "drums"], playing="live")))
    bp = MockLLMProvider().synthesize(source, "proj_" + "0" * 32)
    score = locked_score(bp)
    peaks = {}
    with TemporaryDirectory(dir=assets) as temp:
        for side in ("a", "b"):
            bed, lead = play_score("ver_" + side, bp, locked=score)
            wav = write_pcm24(Path(temp) / f"hook_ver_{side}.wav", master_audio(bed + lead))
            save_preview(wav)
            peaks[side] = json.loads(wav.with_suffix(".preview.json").read_text())["peaks"]
            wav.with_suffix(".m4a").replace(assets / f"{side}.m4a")
    (assets / "peaks.js").write_text("const peaks = " + json.dumps(peaks) + ";\n")


if __name__ == "__main__":
    main()
