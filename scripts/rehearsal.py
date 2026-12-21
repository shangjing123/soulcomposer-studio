"""Play and sing an existing vocal-studio pair. No model clients. Local mastering only on explicit request."""
import argparse
import hashlib
import json
import os
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf
import uvicorn
from pedalboard import time_stretch
from starlette.applications import Starlette
from starlette.responses import FileResponse
from starlette.routing import Route

from mobile_https import ROOT, lan_address, trusted_identity

SR = 44100
FRAMES = SR * 30
OUT = ROOT / "output/rehearsal"
PRIVATE = ROOT / ".data/rehearsal"
SOFT = 0.20
MODES = ("guide", "soft", "bed")


def clip(path, start=0):
    data, sr = sf.read(path, start=start, frames=FRAMES, dtype="float32", always_2d=True)
    if sr != SR or data.shape != (FRAMES, 2) or not np.isfinite(data).all():
        raise ValueError("需要完整 30 秒 44.1 kHz 立体声音频")
    return data


def transpose(data, shift):
    if not shift:
        return data
    out = time_stretch(data.T.copy(), SR, pitch_shift_in_semitones=shift,
                       preserve_formants=False).T
    if out.shape != data.shape or not np.isfinite(out).all():
        raise ValueError("移调后时间线不一致")
    return out / max(1., float(np.max(np.abs(out))) / .98)


def prepare(pair_file):
    pair = json.loads(pair_file.read_text())
    songs = {}
    for side in ("A", "B"):
        song_id = pair["ids"][side]
        if not re.fullmatch("[a-f0-9]{64}", song_id):
            raise ValueError("未知曲目")
        src = ROOT / ".data/phone-studio/songs" / song_id
        info = json.loads((src / "ready.json").read_text())
        offset = round(info["offset"] * SR)
        guide = clip(src / "preview.wav")
        bed = clip(src / "bed.wav", offset)
        # Match the preview's edges without truncating any sung line.
        fade = np.linspace(0, 1, int(.12 * SR), dtype="float32")[:, None]
        bed[:len(fade)] *= fade
        bed[-len(fade):] *= fade[::-1]
        cues = [{"text": c["text"], "start": round(c["start"] - offset / SR, 3),
                 "end": round(c["end"] - offset / SR, 3)} for c in info["cues"]
                if c["section"] == "chorus" and offset / SR <= c["start"] < offset / SR + 30]
        if [c["text"] for c in cues] != pair["lyrics"]["chorus"] or cues[-1]["end"] > 30:
            raise ValueError("副歌窗口与歌词不匹配")
        fingerprint = hashlib.sha256(guide.tobytes() + bed.tobytes()).hexdigest()[:20]
        waves = np.array([np.sqrt((part ** 2).mean()) for part in np.array_split(guide, 96)])
        songs[side] = {"lines": cues, "id": fingerprint, "wave": (waves/waves.max()).round(3).tolist()}
        target = PRIVATE / fingerprint
        target.mkdir(parents=True, exist_ok=True)
        def render(shift):
            paths = [target / f"{shift}-{m}.wav" for m in MODES]
            if all(p.is_file() and sf.info(p).frames == FRAMES for p in paths):
                return
            a, b = transpose(guide, shift), transpose(bed, shift)
            for path, data in zip(paths, (a, SOFT * a + (1 - SOFT) * b, b)):
                tmp = path.with_suffix(".part.wav")
                sf.write(tmp, data, SR, subtype="PCM_24")
                tmp.replace(path)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(render, [0, *[n for n in range(-6, 7) if n]]))
        # Expose only the pre-existing full demonstration, never job metadata.
        (target / "full.m4a").write_bytes((src / "full.m4a").read_bytes())
        print(side, "ready", cues, flush=True)
    (OUT / "song.json").write_text(json.dumps({"title": pair["lyrics"]["title"], "songs": songs},
                                               ensure_ascii=False))


def serve(ip, port):
    host, cert, key = trusted_identity(ip, ROOT / ".data/lancert")
    song = json.loads((OUT / "song.json").read_text())
    name = PRIVATE / "linkid"
    if not name.exists():
        name.write_text(secrets.token_urlsafe(20))
    prefix = "/sing/" + name.read_text().strip() + "/"
    files = {prefix: ROOT / "frontend/src/rehearsal/index.html",
             prefix+"mark.svg": ROOT / "frontend/src/rehearsal/mark.svg",
             "/worklets/recording-pcm.js": ROOT / "frontend/public/worklets/recording-pcm.js"}
    for asset in ("studio.css", "studio.js", "song.json"):
        files[prefix + asset] = OUT / asset
    for entry in song["songs"].values():
        for f in ["full.m4a", *[f"{n}-{m}.wav" for n in range(-6, 7) for m in MODES]]:
            files[prefix + entry["id"] + "/" + f] = PRIVATE / entry["id"] / f

    def handler(path):
        if not path.is_file():
            raise FileNotFoundError(path.name)
        async def get(request):
            audio = path.suffix in (".wav", ".m4a")
            headers = {
                "Cache-Control": "private, max-age=86400" if audio else "no-store",
                "Permissions-Policy": "camera=(), microphone=(self)",
                "Content-Security-Policy": "default-src 'self'; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                "X-Robots-Tag": "noindex, nofollow"}
            return FileResponse(path, headers=headers, media_type={".m4a": "audio/mp4", ".wav": "audio/wav",
                                ".js": "text/javascript"}.get(path.suffix))
        return get

    from full_recording import full_routes
    routes = [Route(url, handler(file)) for url, file in files.items()]
    routes.extend(full_routes(prefix, song, PRIVATE, f'https://{host}:{port}'))
    app = Starlette(routes=routes)
    (OUT / ("url" if port==3448 else f"url-{port}")).write_text(f"https://{host}:{port}{prefix}")
    uvicorn.run(app, host=str(ip), port=port, ssl_certfile=str(cert), ssl_keyfile=str(key), access_log=False)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    flags = parser.add_mutually_exclusive_group(required=True)
    flags.add_argument("--prepare", type=Path)
    flags.add_argument("--serve", type=lan_address)
    parser.add_argument("--port", type=int, default=3448)
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    if args.prepare:
        prepare(args.prepare)
    else:
        serve(args.serve, args.port)
