"""Private local finishing. No model clients, external audio or paid jobs."""
import hashlib
import io
import json
import os
import re
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

import numpy as np
import soundfile as sf
from fastapi import HTTPException
from pedalboard import Compressor, HighpassFilter, PeakFilter, Pedalboard, Reverb

from .audio_dsp import SAMPLE_RATE as SR, audio_metrics, master_audio, write_pcm24
from .vocal_dsp import _correct, _denoise, _pitch_track

MAX_FRAMES=310*SR
ID=re.compile(r"[0-9a-f]{64}")


def _power(x):
    return float(np.sqrt(np.mean(x*x,dtype=np.float64)))


def _segment(path,start,size):
    with sf.SoundFile(path) as f:
        if f.samplerate!=SR or f.channels!=2 or start<0 or start+size>len(f):
            raise HTTPException(422,"录音超出歌曲范围，请重新载入。")
        f.seek(start)
        return f.read(size,dtype='float32')


def _guide(folder, start, bed):
    # For new songs use the separated guide. Existing songs still have
    # their full mix and backing; the stereo side estimates the gain change.
    path=folder/'guide.wav'
    if path.exists():
        with sf.SoundFile(path) as f:
            if f.samplerate==SR and len(f)>=start+len(bed):
                f.seek(start)
                return f.read(len(bed),dtype='float32',always_2d=True).mean(axis=1)
    full=_segment(folder/'full.wav',start,len(bed))
    side=bed[:,0]-bed[:,1]
    other=full[:,0]-full[:,1]
    gain=float(np.sum(side*other,dtype=np.float64)/max(1e-8,np.sum(side*side,dtype=np.float64)))
    return (full-bed*(gain if .1<gain<5 else 1)).mean(axis=1)


def _effects(x):
    chain=Pedalboard([HighpassFilter(cutoff_frequency_hz=85),
        Compressor(threshold_db=-18,ratio=3,attack_ms=10,release_ms=120),
        PeakFilter(cutoff_frequency_hz=3200,gain_db=2,q=1.2),
        Reverb(room_size=.35,damping=.6,wet_level=.18,dry_level=.85)])
    return chain(x,SR)


def prepare(raw,guide,bed):
    if not np.isfinite(raw).all() or np.max(np.abs(raw))>1.01 or _power(raw)<.0001:
        raise HTTPException(422,"这一句没有清晰的录音，请补录。")
    # A sustained note isn't room noise. Gate only when a quieter interval exists.
    size=SR//4
    slices=len(raw)//size
    quiet=slices>1 and np.min(np.mean(raw[:slices*size].reshape(-1,size)**2,axis=1))<_power(raw)**2*.04
    voice=_denoise(raw) if quiet else raw.copy()
    centers,pitch=_pitch_track(voice)
    valid=np.isfinite(pitch)
    if valid.sum()<10:
        raise HTTPException(422,"这句没有听清歌声，请单独补录。")
    _,reference=_pitch_track(guide)
    tuned,count=_correct(voice,centers,pitch,None,.35,guide=reference)
    normal=_effects(voice)
    adjusted=_effects(tuned) if count else normal.copy()
    active=np.repeat(valid,440)[:len(raw)]
    level=_power(normal[active])
    if level<1e-6 or not np.isfinite(adjusted).all():
        raise HTTPException(422,"这句音量过低，请靠近麦克风补录。")
    # Identical backing and matched vocal energy for an honest A/B.
    adjusted*=level/max(_power(adjusted[active]),1e-6)
    gain=np.clip(max(.04,_power(bed[active]))*10**(1.5/20)/level,.08,30.)
    pair=np.column_stack((normal,adjusted))*np.float32(gain)
    fade=min(round(.009*SR),len(pair)//2)
    ramp=np.sin(np.linspace(0,np.pi/2,fade))**2
    pair[:fade]*=ramp[:,None]
    pair[-fade:]*=ramp[::-1,None]
    return pair,count


class LocalFinish:
    def __init__(self,songs):
        self.songs=songs
        self.ticket=None
        self.archive=None
        self.lock=Lock()
        self.temp=TemporaryDirectory(prefix='soul-takes-',dir=songs.root.parent)
        self.root=Path(self.temp.name)

    def authorize(self,request):
        if self.archive:
            request.state.uid=self.archive.session(request)['id']
            return True
        value=request.headers.get('X-Arrangement-Pass','')
        if self.ticket and value.isascii() and secrets.compare_digest(value,self.ticket):
            return True
        self.songs.owner.authorize(request)
        return False

    def guard(self,request,key):
        if self.archive:self.archive.allow(request.state.uid,key)

    def song(self,key):
        if not ID.fullmatch(key):
            raise HTTPException(404,"未找到这版歌曲。")
        folder=self.songs.root/key
        try:
            job=json.loads((folder/'ready.json').read_bytes())
            frames=sf.info(folder/'bed.wav').frames
            if (job['id']!=key or job['phase']!='ready' or not job['cues'] or not 0<frames<=MAX_FRAMES
                    or not (folder/'full.wav').is_file()):
                raise ValueError
        except (OSError,KeyError,ValueError,RuntimeError):
            raise HTTPException(404,"当前歌曲未准备好。") from None
        return folder,job,frames

    def library(self):
        items=[]
        for path in sorted(self.songs.root.glob('*/ready.json'),key=lambda p:p.stat().st_mtime,reverse=True):
            try:
                folder,job,frames=self.song(path.parent.name)
            except HTTPException:
                continue
            first=next((c for c in job['cues'] if c['section']=='chorus'),job['cues'][0])
            items.append(dict(id=job['id'],title=job.get('title') or first['text'],take=job['take'],
                              duration=frames/SR,lines=len(job['cues']),created=int(path.stat().st_mtime)))
        return items

    def add(self,key,index,start,body):
        folder,job,frames=self.song(key)
        size=len(body)//4
        if (len(body)%4 or not SR//5<=size<=frames or not 0<=index<len(job['cues'])
                or start<0 or start+size>frames):
            raise HTTPException(422,"无效的录音长度或歌词位置。")
        line=job['cues'][index]
        if abs(start/SR-line['start'])>3.1 or abs((start+size)/SR-line['end'])>3.1:
            raise HTTPException(422,"录音与这句歌词的位置不一致。")
        ident=hashlib.sha256(f'{key}:{index}:{start}:'.encode()+body).hexdigest()
        target=self.root/(ident+'.npz')
        with self.lock:
            if not target.exists():
                bed=_segment(folder/'bed.wav',start,size)
                pair,count=prepare(np.frombuffer(body,dtype='<f4'),_guide(folder,start,bed),bed)
                tmp=self.root/(ident+'.part')
                with tmp.open('wb') as f:
                    np.savez(f,pair=pair,start=start,song=key,index=index,count=count)
                tmp.replace(target)
            with np.load(target,allow_pickle=False) as data:
                return dict(clip=ident,corrected=bool(data['count']))

    def _clip(self,ident):
        target=self.root/(ident+'.npz')
        if not ID.fullmatch(ident) or not target.is_file():
            raise HTTPException(409,"本机暂存已更新，请重新整理录音。")
        return np.load(target,allow_pickle=False)

    def listen(self,ident,tuned):
        with self._clip(ident) as data:
            pair=data['pair']
            bed=_segment(self.songs.root/str(data['song'])/'bed.wav',int(data['start']),len(pair))
        # One headroom factor for both choices, no loudness advantage.
        gain=.97/max(1.,float(np.max(np.abs(bed)))+float(np.max(np.abs(pair))))
        out=io.BytesIO()
        sf.write(out,(bed+pair[:,int(tuned),None])*gain,SR,format='WAV',subtype='PCM_16')
        return out.getvalue()

    def render(self,key,picks):
        folder,job,frames=self.song(key)
        if len(picks)!=len(job['cues']):
            raise HTTPException(422,"请先录齐每一句。")
        signature=json.dumps([(p.clip,p.tuned) for p in picks])
        dest=self.root/(hashlib.sha256((key+signature).encode()).hexdigest()+'.wav')
        with self.lock:
            if dest.is_file():
                return dest
            audio=_segment(folder/'bed.wav',0,frames)
            end=0
            for i,pick in enumerate(picks):
                with self._clip(pick.clip) as data:
                    start=int(data['start'])
                    if str(data['song'])!=key or int(data['index'])!=i or start<end:
                        raise HTTPException(409,"录音位置或版本已改变，请重新整理。")
                    voice=data['pair'][:,int(pick.tuned)]
                    end=start+len(voice)
                    audio[start:end]+=voice[:,None]
            tmp=dest.with_suffix('.part.wav')
            try:
                write_pcm24(tmp,master_audio(audio))
                m=audio_metrics(tmp)
                if (m['frames']!=frames or abs(m['integrated_lufs']+14)>.1 or m['true_peak_dbtp']>-1
                        or sf.info(tmp).subtype!='PCM_24'):
                    raise ValueError
                tmp.replace(dest)
            except ValueError:
                raise HTTPException(422,"成品响度校验未通过，请检查重录时的音量。") from None
            finally:
                tmp.unlink(missing_ok=True)
            return dest

