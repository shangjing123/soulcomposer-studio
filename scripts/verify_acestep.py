"""Verify the local Mac inference bundle and opt in on the next phone launch."""
import hashlib
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    "Qwen3-Embedding-0.6B-Q8_0.gguf": "972f23255e46adfe744a0eb9a0039f3c63988f65753b0968d776e8b27168c321",
    "acestep-5Hz-lm-1.7B-Q8_0.gguf": "726f99a82f050b32ebc5c5e36acaa9d7acd06bfe5e579a62b00e0d0d6d0b7ec6",
    "acestep-v15-turbo-Q8_0.gguf": "288f708a61cfc241013a98a62f98ba331f83fe34d0d3559acdd9b0f6a2f7cd6b",
    "vae-BF16.gguf": "0599862ac5d15cd308e1d2e368373aea6c02e25ebd1737ad4a4562a0901b0ef8",
}


def main():
    home = ROOT/".data"/"ace"
    for name, checksum in MODELS.items():
        with (home/"models"/name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
                raise SystemExit(f"校验失败，请重新下载 {name}")
        print(name, "OK")
    with (home/"whisper-small.bin").open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb":
            raise SystemExit("本机唱词检查模型校验失败。")
    import pywhispercpp.model
    for tool in ("ace-lm", "ace-synth"):
        # The pinned CLI prints usage and exits with 1 even for --help.
        result = subprocess.run([ROOT/".tools"/"ace"/"build"/tool, "--help"], capture_output=True)
        if result.returncode not in (0, 1) or b"--request" not in result.stdout + result.stderr:
            raise SystemExit(f"无法启动 {tool}")
    (home/"ready").write_text("ACE-Step 1.5 turbo Q8 / 1.7B Q8\n")
    print("模型与命令行工具已核对，重新启动手机试听后生效。")


if __name__ == "__main__":
    main()
