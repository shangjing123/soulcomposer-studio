"""Same-origin recording of a saved vocal pair. No API keys or remote services."""
import asyncio
import io
import json
from pathlib import Path
import re
import secrets
import sys
import threading

import numpy as np
import soundfile as sf
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'backend'))
from app.services.rehearsal_master import check_leak, make_master, shifted_key
from app.services.vocal_dsp import prepare_recording_backing

SR = 44100
HEADERS = {'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff',
           'Referrer-Policy':'no-referrer', 'X-Robots-Tag':'noindex, nofollow'}
NAMES = {'master':'我的演唱母带','vocal':'处理后人声','bed':'同调伴奏','guide':'完整示范'}
lock = threading.Lock()
render_lock = threading.Lock()


def respond(data, status=200):
    return JSONResponse(data, status_code=status, headers=HEADERS)


def save_json(file, data):
    tmp = file.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False))
    tmp.replace(file)


def load_songs(song):
    # The two keys here are the measured scales of the existing instrumentals.
    # Keep this acceptance session pinned to this pair, never reuse for a new song.
    pair = json.loads((ROOT/'output/playwright/vocal-studio/pair.json').read_text())
    if song['title'] != '等雪停了再走' or song['title'] != pair['lyrics']['title']:
        raise ValueError('当前录唱服务仅对应《等雪停了再走》')
    tracks, sources = {}, {}
    for side,entry in song['songs'].items():
        sid = pair['ids'][side]
        if not re.fullmatch(r'[a-f0-9]{64}',sid):
            raise ValueError('曲目编号有误')
        folder = ROOT/'.data/phone-studio/songs'/sid
        meta = json.loads((folder/'ready.json').read_text())
        info = sf.info(folder/'bed.wav')
        if (info.frames!=sf.info(folder/'full.wav').frames or info.samplerate!=SR
                or info.channels!=2 or meta['take']!=side):
            raise ValueError('人声和伴奏时间线不一致')
        stamps = [dict(text=c['text'],section=c['section'],start=c['start'],end=c['end']) for c in meta['cues']]
        if (len(stamps)!=16 or any(abs(stamps[i+6]['start']-meta['offset']-c['start'])>.002 or
                                  c['text']!=stamps[i+6]['text'] for i,c in enumerate(entry['lines']))):
            raise ValueError('副歌和全曲歌词不一致')
        tracks[side] = dict(id=entry['id'],frames=info.frames,cues=stamps,offset=round(meta['offset']*SR),
                            key={'A':'G major','B':'D# major'}[side])
        sources[side]=folder
    return tracks, sources


def audio(source, cache, pitch, stem):
    original = source / ('bed.wav' if stem=='bed' else 'full.wav')
    if not pitch:
        return original
    cache.mkdir(exist_ok=True, parents=True)
    target=cache/f'{pitch}-{stem}.wav'
    with lock:
        if not target.is_file():
            temp=target.with_suffix('.partial.wav')
            prepare_recording_backing(original,temp,pitch)
            temp.replace(target)
    return target


def monitor(get, mode, left, frames):
    def read(name):
        return sf.read(get(name),start=left,frames=frames,dtype='float32')[0]
    if mode=='soft':
        data=.8*read('bed')+.2*read('guide')
    else:
        data=read(mode)
    buf=io.BytesIO()
    sf.write(buf,data,SR,format='WAV',subtype='PCM_16')
    return buf.getvalue()


def render(job, data, get, track, pitch, strength):
    status = job/'status.json'
    try:
        with render_lock:
            save_json(status,{'state':'mixing'})
            result=make_master(np.frombuffer(data,dtype='<f4'), get('bed'),job,track['cues'],
                               shifted_key(track['key'],pitch),strength)
            # Guide is used exclusively for a diagnostic after mastering.
            # This analysis cannot mix a demonstration vocal into the export.
            def mono(kind):
                return sf.read(get(kind),dtype='float32')[0].mean(axis=1)
            result['leaks']=check_leak(np.frombuffer(data,dtype='<f4'),mono('guide'),mono('bed'),track['cues'])
            save_json(status,{'state':'ready',**result})
    except Exception as exc:
        for path in job.glob('*.wav'):
            path.unlink(missing_ok=True)
        message=str(exc) if isinstance(exc,ValueError) and not str(exc).isascii() else '处理失败，原录音仍在手机上，请重试。'
        save_json(status,{'state':'error','message':message})


def full_routes(prefix, song, private, origin):
    tracks,sources=load_songs(song)
    work=private/'full'
    outputs=work/'masters'
    outputs.mkdir(parents=True,exist_ok=True)
    for folder in outputs.iterdir():
        if not folder.is_dir() or not re.fullmatch('[a-f0-9]{48}',folder.name):
            continue
        status=folder/'status.json'
        if status.is_file() and json.loads(status.read_text()).get('state') in ('queued','mixing'):
            save_json(status,{'state':'error','message':'制作服务已重启，请从手机草稿重新制作。'})
    sem=asyncio.Semaphore(2)

    def original(req):
        side, pitch=req.path_params['side'],int(req.path_params['key'])
        if side not in tracks or abs(pitch)>6:
            raise ValueError('未知版本或调性。')
        track=tracks[side]
        get=lambda stem: audio(sources[side],work/track['id'],pitch,stem)
        return track,pitch,get

    async def manifest(req):
        return respond(tracks)

    async def music(req):
        try:
            track,pitch,get=original(req)
            mode=req.path_params['mode']
            if mode not in ('bed','guide','soft'):
                return Response(status_code=404)
            q=req.query_params
            if 'file' in q and mode!='soft':
                file=await run_in_threadpool(get,mode)
                return FileResponse(file,media_type='audio/wav',headers=HEADERS,
                                    filename=f"{song['title']}-{req.path_params['side']}{pitch:+d}-{NAMES[mode]}.wav")
            left=int(q['at'])
            length=int(q['frames'])
            if not 0<=left<track['frames'] or not 1<=length<=track['frames']-left:
                return Response(status_code=400)
            async with sem:
                data=await run_in_threadpool(monitor,get,mode,left,length)
            return Response(data,media_type='audio/wav',headers={'Cache-Control':'private, max-age=7200'})
        except (KeyError,ValueError,OverflowError):
            return respond({'message':'请检查歌曲版本和试听范围。'},400)

    def same_device(req):
        return req.headers.get('origin')==origin and req.headers.get('x-soul-action')=='produce'

    async def create(req):
        if not same_device(req):
            return Response(status_code=403)
        try:
            track,pitch,get=original(req)
            strength=int(req.query_params['strength'])
            if not 0<=strength<=80 or req.headers.get('content-type')!='application/octet-stream':
                raise ValueError()
        except (KeyError,ValueError):
            return respond({'message':'请检查修音强度和音频格式。'},400)
        pcm=bytearray()
        limit=track['frames']*4
        async for chunk in req.stream():
            if len(pcm)+len(chunk)>limit:
                return respond({'message':'录音与伴奏长度不一致。'},413)
            pcm.extend(chunk)
        if len(pcm)!=limit:
            return respond({'message':'没有收到完整的录音，请重试。'},400)
        job=outputs/secrets.token_hex(24)
        job.mkdir(mode=0o700)
        save_json(job/'status.json',{'state':'queued'})
        return JSONResponse({'job':job.name},status_code=202,headers=HEADERS,
                            background=BackgroundTask(render,job,pcm,get,track,pitch,strength/100))

    async def result(req):
        token=req.path_params['token']
        if not re.fullmatch('[a-f0-9]{48}',token):
            return Response(status_code=404)
        folder=outputs/token
        state=folder/'status.json'
        if not state.is_file():
            return Response(status_code=404)
        data=json.loads(state.read_text())
        if 'name' not in req.path_params:
            return respond(data)
        kind=req.path_params['name']
        if kind not in ('bed','master','vocal') or data['state']!='ready':
            return Response(status_code=404)
        filename=f"{song['title']}-{NAMES[kind]}.wav" if 'save' in req.query_params else None
        return FileResponse(folder/(kind+'.wav'),media_type='audio/wav',headers=HEADERS,filename=filename)

    return [Route(prefix+'full.json',manifest),
            Route(prefix+'track/{side}/{key}/{mode}',music),
            Route(prefix+'produce/{side}/{key}',create,methods=['POST']),
            Route(prefix+'results/{token}',result),
            Route(prefix+'results/{token}/{name}.wav',result)]
