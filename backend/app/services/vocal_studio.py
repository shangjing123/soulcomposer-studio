"""Private, explicitly requested sung songs. No original microphone data leaves this host."""
from hashlib import sha256
from io import BytesIO
import re
import json
import os
from time import time
from threading import Lock
from typing import Literal

from fastapi import HTTPException
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from app.schemas.requests import MelodyPlayback
from . import kilo_lyria, stem_separator, vocal_cues
from .audio_dsp import master_audio, write_pcm24, SAMPLE_RATE as SR
from .melody_playback import melody_wav
from .vocal_style import performance, RAP
from .reference_research import Profile
from .preview_audio import _encode
from .providers import ProviderUnavailable
from .vocal_lyrics import Lyrics, validate_lyrics, VocalOrigin, vocal_direction


class VocalRequest(VocalOrigin):
    lyrics: Lyrics
    take: Literal['A','B']
    instrument: Literal['acoustic','electric','piano'] = 'acoustic'


def phrase_audio(req, reading):
    """One instrumental gesture on the original clock, without repitching or looping."""
    performance=MelodyPlayback(instrument=req.instrument,notes=reading.phrase or reading.notes,
                               duration_sec=req.reference.humming_metadata.duration_sec)
    data,rate=sf.read(BytesIO(melody_wav(performance)),dtype='float32')
    left=max(0,round((performance.notes[0].start_sec-.10)*rate))
    right=min(len(data),round((performance.notes[-1].end_sec+.48)*rate))
    left=min(left,max(0,right-3*rate))
    mono=resample_poly(data[left:max(right,left+3*rate)].mean(axis=1),80,147)
    buf=BytesIO()
    sf.write(buf,mono,24000,format='WAV',subtype='PCM_16')
    return buf.getvalue()


def composition(req: VocalRequest, ref):
    """No score, BPM, time-locked arrangement, or lyrics derived from a recording."""
    import base64
    song=req.lyrics
    text=song.song_text()
    style=ref.style
    parts=[]
    use_phrase = req.take == 'A' and req.reference.humming_metadata is not None
    if use_phrase:
        wav=phrase_audio(req,ref.analysis)
        parts.append(dict(type='input_audio',input_audio=dict(format='wav',data=base64.b64encode(wav).decode())))
    target='两分半至三分半' if len(text)>250 else '约两分钟'
    if song.order:
        line_count=sum(len(lines) for _,lines in song.arrangement())
        target='约三至四分钟' if line_count>=25 else target
    profile=getattr(ref,"profile",None)
    direction=performance(req,profile)
    if profile and profile.craft:
        profile.check_complete()
        production=profile.music_prompt
    elif profile:
        production="【P1 词曲与制作】"+profile.music_prompt
    elif req.research_id=="direct":
        production="【P1 词曲与制作】跟随歌词的语气和自然停顿，给乐器留出回答的空隙。"
    else:
        production=("【P1 词曲与制作】"+style.delivery+"。"+
                    style.arrangement.replace("循着哼唱的重音","留出自然的呼吸").rstrip("。")+"。")
    if use_phrase:
        seed=("所附原创器乐短句只作灵感。让副歌呼应它的旋律轮廓和重音，时值与和声自由发展。")
        if direction["genre"] in RAP:
            seed+="将短句转成说唱律动和副歌动机，不把每个字钉在音符上。"
    elif req.take=='A':
        seed=("从歌词的自然语气和呼吸写旋律。以核心唱句的重音为起点，发展出连贯、易跟唱的副歌，"
              "让长音与停顿顺着语义展开。")
    elif req.reference.humming_metadata is None:
        seed="围绕所选方向独立作曲，先设计有辨识度的节奏和旋律动机，让人声与乐器彼此接话，副歌拉开层次。"
    else:
        seed="依据下方歌词独立谱曲，自由构思原创的主歌和副歌动机。"
    if song.order:
        production+=("\n以定稿歌词的实际段落和顺序为准。制作参考中未出现于词稿的段落请忽略，不增加段落或重复。"
                     "按语义连唱，允许一字多音与停顿。相同唱句的变化跟随当下语境。")
    prompt=(direction["prefix"]+"\n"+f"创作一首{target}的完整普通话歌曲。{seed}\n"+
            production+"\n短前奏，自然收尾。按段落顺序只唱给定的词，仅在歌词实际重复处重唱，不增字、不漏句。"
            "制作说明和标签不唱。\n\nLyrics:\n"+text)
    parts.append({'type':'text','text':prompt})
    return dict(model=kilo_lyria.MODEL,stream=True,modalities=['text','audio'],
                messages=[dict(role='user',content=parts)])


def _receipt(req,ref,body,folder):
    """Keep the text actually dispatched beside its private song, never the credential or voice."""
    profile=getattr(ref,'profile',None)
    parts=body['messages'][0]['content']
    record=dict(created=int(time()),model=body['model'],take=req.take,
                artist=req.reference.expression_artist,work=req.focus,
                genre=req.reference.genre,moods=req.reference.moods,lead=performance(req,profile)["lead"],
                study=profile.model_dump() if profile else None,
                character_count=profile.character_count if profile else 0,
                instrumental_input=any(p['type']=='input_audio' for p in parts),
                prompt=next(p['text'] for p in parts if p['type']=='text'))
    tmp=folder/'request.tmp'
    with os.fdopen(os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),'w',encoding='utf8') as f:
        json.dump(record,f,ensure_ascii=False,indent=2)
    tmp.replace(folder/'request.json')


def _response(req,ref,folder,update,credential):
    raw=folder/'lyria.audio'
    if raw.exists():
        return raw
    body=composition(req,ref)
    # A dropped connection is not evidence that generation failed. Never retry it automatically.
    flag=folder/'submitted'
    token=credential()
    with flag.open('x') as f:
        f.write(req.take)
    try:
        _receipt(req,ref,body,folder)
    except Exception:
        flag.unlink(missing_ok=True)
        raise
    update('singing')
    status,reply=kilo_lyria.post_chat(body,token)
    if status!=200:
        if status in (400,401,402,403,404,413,422,429):
            flag.unlink(missing_ok=True)
        reasons={400:'模型没有接受这次素材，请检查歌词或换一段旋律。',
                 402:'音乐额度不足，请检查 Kilo 的可用余额。',429:'云端繁忙，稍后可单独重试这版。'}
        raise ProviderUnavailable(reasons.get(status,f'云端暂时无法完成这版演唱（{status}）。'))
    try:
        _,data=kilo_lyria.read_reply(reply)
    except kilo_lyria.GatewayError:
        raise ProviderUnavailable('云端没有返回可用音频，未自动重试。') from None
    tmp=folder/'lyria.tmp'
    tmp.write_bytes(data)
    tmp.replace(raw)
    flag.unlink(missing_ok=True)
    return raw


_mix_lock=Lock()


def _save(folder,name,samples):
    path=write_pcm24(folder/(name+'.wav'),samples)
    part=folder/(name+'.part.m4a')
    with sf.SoundFile(path) as f:
        peaks=_encode(f,part,len(samples))
    part.replace(folder/(name+'.m4a'))
    return peaks


def _bed_finish(bed):
    # Reduce brittle separation artefacts with a very quiet, decorrelated room floor.
    from scipy.signal import sosfilt, butter
    high=sosfilt(butter(2,9600,fs=SR,btype='highpass',output='sos'),bed,axis=0).astype('float32')
    bed=bed-.055*high
    rng=np.random.default_rng(57)
    bed+=rng.standard_normal(bed.shape,dtype='float32')*np.float32(bed.std()*.00008)
    return bed/max(1.,float(abs(bed).max())/.888)


def render(req,ref,folder,update,credential):
    raw=_response(req,ref,folder,update,credential)
    update('separating')
    with _mix_lock:
        import torch
        torch.set_num_threads(4)
        with sf.SoundFile(raw) as f:
            if f.channels!=2 or f.samplerate not in (44100,48000) or not 43<=f.frames/f.samplerate<=310:
                raise ProviderUnavailable('这次只收到片段，未作为完整歌曲展示。请保留另一版。')
            full=f.read(dtype='float32')
            if f.samplerate!=SR:
                full=resample_poly(full,147,160,axis=0)
        if not np.isfinite(full).all() or full.std()<1e-5:
            raise ProviderUnavailable('云端音频没有可用的演唱。')
        vocals,bed=stem_separator.separate(full)
        if vocals.std()<.035*full.std() or bed.std()<1e-5:
            raise ProviderUnavailable('这次没有分出清晰的演唱和伴奏，请先听另一版。')
        update('locating')
        l=req.lyrics
        timing=vocal_cues.locate(vocals,l.verse,l.chorus,l.bridge,sections=l.arrangement())
        # Reuse the already separated guide for pitch comparison only.
        sf.write(folder/'guide.wav',vocals.mean(axis=1) if vocals.ndim==2 else vocals,SR,subtype='PCM_24')
        del vocals
        # Keep the complete performance intact. Only the preview has boundary fades.
        segment,offset=vocal_cues.preview(full,bed,timing)
        bed=_bed_finish(bed)
        _save(folder,'bed',bed)
        del bed
        full=master_audio(full)
        _save(folder,'full',full)
        peaks=_save(folder,'preview',master_audio(segment))
        return {**timing,'duration':round(len(full)/SR,3),'offset':offset,'peaks':peaks}


class VocalStudio:
    """Cloud requests run independently. Persist a completion record after all audio exists."""
    def __init__(self,arranger):
        self.owner=arranger
        self.root=arranger.root.parent/'songs'
        self.root.mkdir(mode=0o700,exist_ok=True)
        self.receipts=self.root/'receipts'
        self.receipts.mkdir(mode=0o700,exist_ok=True)
        self.jobs={}
        self.lock=Lock()

    def _saved(self,key):
        path=self.root/key/'ready.json'
        if path.is_file():
            return json.loads(path.read_text())
        return self.jobs.get(key)

    def _link(self,receipt,key):
        if receipt:
            path=self.receipts/receipt
            if path.exists() and path.read_text()!=key:
                raise HTTPException(409,'这次提交已经对应另一版。请回到手稿。')
            if not path.exists():
                path.write_text(key)

    def start(self,req,settings,receipt=None,profile=None,*,uid=None):
        validate_lyrics(req.lyrics,req,profile)
        ref=vocal_direction(req,settings,profile)
        data=req.model_dump()
        if uid is not None:
            data['owner']=uid
        if data.pop('research_id'):
            # Deduplicate identical effective requests, including the short control.
            data.pop("focus")
            data["reference"].pop("expression_artist")
            data["direction"]=ref.style.model_dump(exclude={"writing","references"})
        # Use a versioned, deterministic key. Changing only the title never costs a generation.
        data['lyrics']=req.lyrics.stored()
        data['lyrics'].pop('title')
        if req.take=='B' or req.reference.humming_metadata is None:
            data.pop('instrument')
        # Preserve old masters on disk. Only a newly confirmed production uses this version.
        direction=performance(req,profile)
        data['casting']=direction['prefix']
        # Retain the prior cache signature for default automatic vocals.
        data['voice']={field:"" for field in direction['lead']}
        key=sha256(('sung-2:' +json.dumps(data,sort_keys=True)).encode()).hexdigest()
        folder=self.root/key
        with self.lock:
            current=self._saved(key)
            if current and current['phase']!='failed':
                self._link(receipt,key)
                return current
            if (folder/'submitted').exists() and not (folder/'lyria.audio').exists():
                raise HTTPException(409,'上次请求已发出，结果未确认。为防重复扣费，已暂停这一版。')
            if sum(j['phase'] not in ('ready','failed') for j in self.jobs.values())>=2:
                raise HTTPException(429,'另有两版歌正在制作。等它们唱完再试。')
            self._link(receipt,key)
            folder.mkdir(mode=0o700,exist_ok=True)
            state=dict(id=key,take=req.take,phase='preparing')
            self.jobs[key]=state
            self.owner.pool.submit(self._run,key,req,ref,folder)
            return state

    def _run(self,key,req,ref,folder):
        def update(phase,**extra):
            with self.lock:
                self.jobs[key]=dict(id=key,take=req.take,phase=phase,**extra)
        try:
            data=render(req,ref,folder,update,self.owner.credential)
            ready=dict(id=key,take=req.take,title=req.lyrics.title,phase='ready',**data)
            tmp=folder/'ready.tmp'
            tmp.write_text(json.dumps(ready,ensure_ascii=False))
            tmp.replace(folder/'ready.json')
            update('ready',**data)
        except ProviderUnavailable as exc:
            update('failed',detail=str(exc))
        except Exception as exc:
            print('song generation failed',type(exc).__name__,flush=True)
            update('failed',detail='这版暂时没完成，已保留手稿和另一版。没有自动重复生成。')

    def with_request(self, job):
        """Private, authorized song view. Do not return gateway headers or audio attachments."""
        if job['phase']=='preparing':
            return job
        try:
            record=json.loads((self.root/job['id']/'request.json').read_bytes())
            fields=('artist','work','model','instrumental_input','character_count')
            summary={k:record[k] for k in fields if k in record}
            if record.get("study"):
                summary["notes"]=Profile.model_validate(record["study"]).production_notes
            return {**job,'request':summary}
        except (OSError,ValueError):
            return job

    def get(self,key):
        with self.lock:
            link=self.receipts/key
            if link.is_file():
                key=link.read_text()
                if not re.fullmatch('[0-9a-f]{64}',key):
                    raise HTTPException(404,'找不到这版歌曲。')
            job=self._saved(key)
            if job:
                return job
        raise HTTPException(404,'未找到这版示范，请回到词稿。')
