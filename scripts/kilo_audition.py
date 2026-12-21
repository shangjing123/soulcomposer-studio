"""Offline owner-operated audition. Only the score render is submitted to Kilo."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import time

import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings
from app.services import kilo_lyria as api

BASE = ROOT/'.data/kilo-review/band'


def credential():
    key = Settings().kilo_api_key.get_secret_value().strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError("请在 backend/.env 中填写有效的 KILO_API_KEY。")
    return key


def render(side):
    os.umask(0o077)
    BASE.mkdir(parents=True,exist_ok=True)
    if side == 'edit':
        original = json.loads((BASE/'B.part.json').read_bytes())
        body = api.edit(original, start=26)
    else:
        body = api.arrangement((BASE/'guide.wav').read_bytes(),side)
    digest = hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
    part_path = BASE/f'{side}.part.json'
    receipt = BASE/f'{side}.json'
    if part_path.exists():
        if not receipt.exists() or json.loads(receipt.read_text())['request'] != digest:
            raise RuntimeError('existing version protected')
        print(side,'cached')
        return
    key = credential()
    started = time.monotonic()
    flag = BASE/f'{side}.pending'
    with flag.open('x') as f:
        f.write(digest)
    status,reply = api.request(body,key)
    print(side,'status',status,round(time.monotonic()-started,2),'s',flush=True)
    if status!=200:
        msg = json.dumps(reply,ensure_ascii=False).replace(key,'***')
        msg = re.sub(r'[A-Za-z0-9_.~+/=-]{27,}','***',msg)
        print('gateway',msg[:380],flush=True)
        if 400<=status<500: flag.unlink()
        return 1
    if 'candidates' not in reply:
        msg = json.dumps(reply,ensure_ascii=False).replace(key,'***')
        print('stream summary',re.sub(r'[A-Za-z0-9_.~+/=-]{27,}','***',msg)[:450],flush=True)
    part,data=api.read_reply(reply)
    part_path.write_text(json.dumps(part))
    (BASE/f'{side}.audio').write_bytes(data)
    report = {'request':digest,'audio':hashlib.sha256(data).hexdigest(),
              'signed':bool(part.get('thoughtSignature')),'type':part['inlineData']['mimeType'],
              'duration_call':round(time.monotonic()-started,2)}
    receipt.write_text(json.dumps(report))
    flag.unlink()
    info = sf.info(io.BytesIO(data))
    print(side,report['type'],info.samplerate,info.channels,info.duration,'signed',report['signed'])
    return 0


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('version',choices=['A','B','edit'])
    options=parser.parse_args()
    try:
        sys.exit(render(options.version))
    except Exception as exc:
        sys.exit('stopped: '+type(exc).__name__)
