"""Exercise the actual API and download a six-file, full-duration demo release."""
import argparse
import json
import time
import zipfile
from pathlib import Path
import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "output/demo")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=args.base_url, timeout=180) as client:
        def result(response):
            response.raise_for_status()
            return response.json()

        def wait(response):
            task_id = result(response)["task_id"]
            deadline = time.monotonic() + 600
            previous = None
            while time.monotonic() < deadline:
                task = result(client.get(f"/api/v1/tasks/{task_id}"))
                state = (task["status"], task["progress"])
                if state != previous: print(f"{task_id}: {state[0]} {state[1]}%", flush=True)
                previous = state
                if task["status"] == "FAILED": raise RuntimeError(task["error"])
                if task["status"] == "COMPLETED": return task["result"]
                time.sleep(.5)
            raise TimeoutError("生成任务超时")

        if not result(client.get("/api/v1/health"))["mock_mode"]:
            raise RuntimeError("演示脚本只在 Mock 服务运行，避免意外计费。")
        bp = result(client.post("/api/v1/inspiration/synthesize", data={"expression_artist": "李宗盛", "timbre_artist": "莫文蔚", "genre": "城市民谣", "text_fragments": "凌晨两点，没寄出的信，绿皮火车"}))
        pid = bp["project_id"]
        print(f"Project: {pid}", flush=True)
        hooks = wait(client.post("/api/v1/studio/generate-hook-demos", json={"project_id": pid}))
        assets = wait(client.post("/api/v1/studio/expand-full-song", json={"project_id": pid, "selected_version_id": "ver_a", "selected_title": "夜晚的来信"}))
        exported = result(client.post("/api/v1/release/export-bundle", json={"project_id": pid, "final_song_title": "夜晚的来信", "artist_name": "演示创作者", "lyricist_name": "规则模板演示", "composer_credit": "声律工坊程序合成参考", "selected_cover_url": assets["cover_candidates"][0], "use_human_vocal_master": False}))
        response = client.get(exported["bundle_download_url"])
        response.raise_for_status()
        destination = args.output / "SoulComposer_Phase1_Demo.zip"
        destination.write_bytes(response.content)
        with zipfile.ZipFile(destination) as archive:
            if len(archive.namelist()) != 6 or archive.testzip() is not None: raise ValueError("ZIP 检验失败")
        (args.output / "api-evidence.json").write_text(json.dumps({"project_id": pid, "blueprint": bp, "hooks": hooks, "full_assets": assets, "export": exported}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Downloaded: {destination}\nDuration: {assets['duration_sec']} seconds\nSize: {exported['file_size_mb']} MB", flush=True)


if __name__ == "__main__": main()
