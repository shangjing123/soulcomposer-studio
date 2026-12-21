"""Private rehearsal: one score, one explicit cloud render, no audio from the mic."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import secrets
from threading import Lock
from typing import Literal
from pydantic import BaseModel, Field
from .music_direction import BAND, BAND_WORKS, SHAPES, ARTISTS, reference_options, STYLES as GENRES
from .kilo_text import DeepSeek

from fastapi import HTTPException
import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

from . import kilo_lyria
from .audio_dsp import master_audio, write_pcm24
from .preview_audio import _encode
from .providers import ProviderUnavailable
from .songwriting import ListenRequest
from .songwriting_score import SongPlan, render_plan

SR = 44100
FRAMES = SR * 30
STYLES = {
    '城市民谣': 'intimate urban folk, fingerpicked steel-string guitar, woody bass and soft brushes',
    '原声吉他': 'unplugged folk, alternating acoustic bass notes and open strings, side stick and upright bass',
    '流行抒情': 'a lyrical contemporary pop ballad, felt piano, gentle guitar arpeggios, rounded bass and soft live drums',
    '独立流行': 'indie pop with syncopated clean guitar, a moving melodic bass and a dry live kit',
    '复古港风': 'vintage Cantopop with warm electric piano, clean chorus guitar, electric bass and a real kit',
    '微醺爵士': 'late night small club jazz, brushed snare, walking upright bass and warm seventh chords',
    '温柔摇滚': 'an expressive folk rock band with clean electric guitar, fingered bass and a live drum backbeat',
}
MOODS = {'深夜':'late night','遗憾':'wistful','思念':'yearning','治愈':'comforting',
         '温暖':'warm','释然':'peaceful','雨天':'rainy afternoon','释怀':'reflective release','漂泊':'wandering','旧时光':'nostalgic','孤独':'lonely','松弛':'relaxed','明亮':'bright'}
INSTRUMENTS = {'acoustic':'acoustic guitar','piano':'piano','electric':'clean electric guitar'}


class ArrangeRequest(ListenRequest):
    take: Literal['A','B']='A'


class Change(BaseModel):
    base: str = Field(pattern='^[a-f0-9]{64}$')
    action: Literal['edit','extend']
    start: int = Field(ge=0,le=300,default=0)
    idea: str = Field(default='',max_length=150)


def make_guide(plan: SongPlan, req: ListenRequest):
    notes,rate = sf.read(BytesIO(render_plan(plan,req.instrument)),always_2d=True,dtype='float32')
    if rate != SR or not np.isfinite(notes).all() or notes.std()<1e-6:
        raise ValueError('Invalid score')
    # Prepend complete two-bar phrases to avoid the short-input continuation mode.
    lines = 0
    while len(notes)*(1+lines/8) < 45*SR:
        lines += 1
    lead = notes[:round(lines*len(notes)/8)].copy()
    if len(lead):
        lead[-2205:] *= np.linspace(1,0,2205)[:,None]
        notes = np.concatenate((lead,notes))
    ref = resample_poly(notes.mean(axis=1),80,147)
    buf = BytesIO()
    sf.write(buf,.78*ref/max(.001,np.max(abs(ref))),24000,format='WAV',subtype='PCM_16')
    style = STYLES.get(req.reference.genre,GENRES.get(req.reference.genre,GENRES['城市民谣']).prompt)
    mood = ', '.join(MOODS[m] for m in req.reference.moods if m in MOODS) or 'expressive'
    inst = INSTRUMENTS[req.instrument]
    ref = reference_options(req.reference,focus=req.focus)
    title = req.focus or ref.suggested
    if ref.artist==BAND:
        style += ', ' + BAND_WORKS.get(title,('','','gradual build with warm brass and guitar'))[2]
    elif ref.artist in ARTISTS and title in ARTISTS[ref.artist][3]:
        style += ', ' + SHAPES[ARTISTS[ref.artist][3][title]][6]
    if getattr(req,'take','A')=='B':
        style += '. A contrasting, more expansive live set: electric counterlines, stronger kick and snare, bass moving in the gaps'
    else:
        style += '. Close intimate ensemble, soft dynamics, leave space between phrases'
    key = plan.key.replace('大调','major').replace('小调','minor')
    chords = ' | '.join(plan.progression[:lines]+plan.progression)
    # Interpolate only server-composed musical values and fixed vocabulary.
    prompt = (
        'Overdub a real live band across this ENTIRE recording starting at 0:00. '
        f'Keep the {inst} melody on its exact timeline, including every repeated note and breath. '
        f'Build a complete {mood} arrangement around it. Style: {style}. '
        f'Keep {inst} as the main instrument. {key}, {plan.bpm} BPM, {plan.meter}. '
        f'Chord suggestions, one chord per two bars: {chords}. '
        'Keep the players under the melody from the first note. Let the last four phrases bloom '
        'into the chorus with a lift in dynamics and resolve on the final chord. Warm close mics, '
        'natural attack, human timing. No intro or extension. Instrumental only. No vocals, '
        'singing, speech, choir, humming, vocal samples or lyrics.'
    )
    return buf.getvalue(), notes, prompt


def finish(band, guide, folder, update, offset):
    import torch
    from .arrangement_mix import _check_instrumental
    torch.set_num_threads(4)
    update('checking')
    start=round(offset*SR)
    audio=resample_poly(band,147,160,axis=0)
    _check_instrumental(audio[start:start+FRAMES])
    update('mixing')
    lead_start=round(2257*SR/48000)
    n=min(len(guide),len(audio)-lead_start)
    gain=audio[lead_start:lead_start+n].std()/guide.std()*10**(-8/20)
    audio[lead_start:lead_start+n]+=guide[:n]*gain
    audio[:882]*=np.linspace(0,1,882)[:,None]
    audio[-SR:]*=np.cos(np.linspace(0,np.pi/2,SR))[:,None]**2
    full=master_audio(audio)
    clip=full[start:start+FRAMES].copy()
    if len(clip)!=FRAMES:
        raise ValueError('Missing refrain')
    clip[:882]*=np.linspace(0,1,882)[:,None]
    clip[-SR//2:]*=np.cos(np.linspace(0,np.pi/2,SR//2))[:,None]**2
    for name,x in [('full',full),('chorus',clip)]:
        path=write_pcm24(folder/(name+'.wav'),x)
        tmp=folder/'partial.m4a'
        with sf.SoundFile(path) as source:
            _encode(source,tmp,len(x))
        tmp.replace(folder/(name+'.m4a'))


def decode(raw):
    with sf.SoundFile(BytesIO(raw)) as f:
        if f.channels != 2 or f.samplerate!=48000 or not 31*48000<len(f)<=310*48000:
            raise ValueError('Unexpected music response')
        return f.read(dtype='float32')


def edit_body(band,prompt):
    import base64
    buf=BytesIO()
    sf.write(buf,band,48000,format='MP3')
    return kilo_lyria._body({'inlineData':{'mimeType':'audio/mpeg',
        'data':base64.b64encode(buf.getvalue()).decode()}},prompt)


class SongArranger:
    """Two cloud slots for the private studio. Background polling never starts inference."""
    def __init__(self, root: Path, ticket: str, credential):
        self.root = root
        self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.ticket = ticket
        self.writer = DeepSeek(credential)
        self.credential = credential
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.lock = Lock()
        self.jobs = {}

    def authorize(self,request):
        value = request.headers.get('X-Arrangement-Pass','')
        if not value or not value.isascii() or not secrets.compare_digest(value,self.ticket):
            raise HTTPException(403,'请从最新的私人编曲链接打开。')

    def start(self,plan,req,*,uid=None):
        p = req.reference
        ident = sha256(json.dumps([plan.model_dump(),req.instrument,p.genre,sorted(p.moods),
            p.expression_artist,p.timbre_artist,req.focus,getattr(req,'take','A')],sort_keys=True).encode()).hexdigest()
        return self.submit(ident,plan,req,uid=uid)

    def revise(self,change,*,uid=None):
        parent = self.get(change.base,uid=uid)
        if parent['phase']!='ready':
            raise HTTPException(409,'请等这版完成再调整。')
        if change.action=='edit' and (not change.idea.strip() or change.start+8>parent['duration']-.25):
            raise HTTPException(422,'请先选择要调整的八秒和修改方式。')
        if change.action=='extend' and parent['duration']>=125:
            raise HTTPException(422,'当前版本已达到完整曲长。')
        ident=sha256(change.model_dump_json().encode()).hexdigest()
        return self.submit(ident,None,change,uid=uid)

    def submit(self,ident,plan,req,*,uid=None):
        if uid is not None:
            ident=sha256(f'account:{uid}:{ident}'.encode()).hexdigest()
        folder=self.root/ident
        with self.lock:
            if (folder/'chorus.m4a').is_file():
                self.jobs[ident] = self.completed(ident)
            current = self.jobs.get(ident)
            if current and current['phase'] != 'failed':
                return current.copy()
            if any(j['phase'] not in ('ready','failed') for j in self.jobs.values()):
                raise HTTPException(429,'上一段还在编曲，请等它完成后再试。')
            folder.mkdir(exist_ok=True,mode=0o700)
            if uid is not None:
                (folder/'owner').write_text(str(uid))
            self.jobs[ident] = dict(id=ident,phase='preparing')
            self.pool.submit(self.run,ident,plan,req,folder)
            return self.jobs[ident].copy()

    def get(self,ident,*,uid=None):
        if uid is not None:
            if not re.fullmatch(r'[a-f0-9]{64}',ident):
                raise HTTPException(404,'未找到本次编曲。')
            path=self.root/ident/'owner'
            if not path.is_file() or path.read_text()!=str(uid):
                raise HTTPException(404,'未找到本次编曲。')
        with self.lock:
            if (ident not in self.jobs and re.fullmatch(r'[a-f0-9]{64}',ident)
                    and (self.root/ident/'chorus.m4a').is_file()):
                self.jobs[ident]=self.completed(ident)
            if ident not in self.jobs:
                raise HTTPException(404,'未找到本次编曲，请从手稿重新打开。')
            return self.jobs[ident].copy()

    def completed(self,ident):
        info=self.root/ident/'info.json'
        meta=json.loads(info.read_text()) if info.exists() else {}
        return dict(id=ident,phase='ready',**meta)

    def run(self,ident,plan,req,folder):
        def update(phase,note=''):
            with self.lock:
                self.jobs[ident] = dict(id=ident,phase=phase,detail=note)
        try:
            self.process(plan,req,folder,update)
            with self.lock:
                self.jobs[ident]=self.completed(ident)
        except ProviderUnavailable as exc:
            update('failed',str(exc))
        except (TimeoutError,ConnectionError):
            update('failed','云端连接中断，未自动重复扣费。请稍后重试。')
        except Exception as exc:
            print('arrangement failed',type(exc).__name__,flush=True)
            update('failed','这次未得到可用的器乐音频，手稿仍在。请重试。')

    def process(self,plan,req,folder,update):
        source=folder/'lyria.audio'
        if isinstance(req,Change):
            parent=self.root/req.base
            guide,_=sf.read(parent/'score.wav',always_2d=True,dtype='float32')
            dry,_=sf.read(parent/'band.wav',always_2d=True,dtype='float32')
            offset=self.get(req.base)['offset']
            if req.action=='extend':
                prompt=('Extend this instrumental song to about 155 seconds. Preserve the original recording '
                    'and its exact timeline. Append a contrasting verse, full reprise of its chorus, instrumental '
                    'bridge, final chorus and resolved ending. Use the same tempo, melody, key and players. '
                    'Only musical instruments. No singing, humming, vocals, speech or vocal samples.')
            elif not source.exists():
                update('interpreting')
                direction=self.writer.interpret(req.idea)
                stamp=lambda t:f'{t//60}:{t%60:02}'
                prompt=(f'Edit ONLY from {stamp(req.start)} to {stamp(req.start+8)} of this exact recording. '
                    f'{direction} Preserve the lead melody, tempo and key. Keep everything outside this window '
                    'identical. Keep the same length. Instrumental only, no vocals, singing, humming or speech.')
            if not source.exists():
                body=edit_body(dry,prompt)
        else:
            wav,guide,prompt=make_guide(plan,req)
            body=kilo_lyria.instrumental_request(wav,prompt)
        if not source.exists():
            update('arranging')
            status,reply=kilo_lyria.request(body,self.credential())
            if status==402:
                raise ProviderUnavailable('Kilo 可用额度不足。充值后可以从这一稿继续。')
            if status in (401,403):
                raise ProviderUnavailable('Kilo 授权不可用，请在 Mac 检查连接。')
            if status!=200:
                raise ProviderUnavailable(f'编曲服务暂时不可用（{status}），请稍后重试。')
            _,data=kilo_lyria.read_reply(reply)
            part=folder/'received.tmp'
            part.write_bytes(data)
            part.replace(source)
        band=decode(source.read_bytes())
        if isinstance(req,Change):
            if req.action=='edit':
                try:
                    band,_=kilo_lyria.patch_window(dry,band,48000,req.start,req.start+8)
                except kilo_lyria.GatewayError:
                    raise ProviderUnavailable('模型改变了选段外的音乐，已保留原版。请换个选段或描述。')
            else:
                if len(band)<max(len(dry)+10*48000,90*48000):
                    raise ProviderUnavailable('没有续写到足够的长度，原版仍保留。')
                # Preserve the approved take up to the last beat of the join.
                from scipy.signal import correlate
                n=48000*5
                lag=int(correlate(band[:n+24000,0],dry[:n,0],mode='valid').argmax())
                band=band[lag:].copy()
                if np.corrcoef(dry[:n,0],band[:n,0])[0,1]<.8:
                    raise ProviderUnavailable('扩曲偏离原版，已保留原版。')
                fade=np.linspace(0,1,24000)[:,None]
                band[:len(dry)-24000]=dry[:-24000]
                band[len(dry)-24000:len(dry)]=dry[-24000:]*(1-fade)+band[len(dry)-24000:len(dry)]*fade
        else:
            offset=round(max(0,min(len(guide)/SR+2257/48000,len(band)/48000-.005)-30),4)
        sf.write(folder/'band.wav',band,48000,subtype='FLOAT')
        sf.write(folder/'score.wav',guide,SR,subtype='FLOAT')
        (folder/'info.json').write_text(json.dumps(dict(offset=offset,duration=round(len(band)/48000,3))))
        finish(band,guide,folder,update,offset)
