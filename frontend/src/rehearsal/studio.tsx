import { createRoot } from 'react-dom/client';
import { useState, useEffect, useRef } from 'react';
import { BluetoothRisk, calibrateInput, recordWindow, InputChoice } from '../lib/recording-audio';
import { BLUETOOTH_WARNING } from '../lib/device-audio-check';
import { RATE } from '../lib/recording-core';
import { Draft, Line, FRAMES, draftId, readDraft, storeDraft, windowFor, replaceTake, mixTake, encodeStereo } from './takes';
import './studio.css';

import { Side, Song, Mode, Equipment, Icon, tones, modes, clock, normal, readLocal, writeLocal, friendly } from './shared';
import { FullStudio } from './full';
type Track=Song['songs']['A'];
type Listen=Mode|'mine'|'full';
type Action={kind:'play';source:Listen;line:number|null}|{kind:'rec';line:number|null}|{kind:'calibrate'};
type MicJob='calibrate'|number|null;
const path=(track:Track,pitch:number,mode:Mode)=>'./'+track.id+'/'+pitch+'-'+mode+'.wav';
async function wav(url:string,signal:AbortSignal){
  const r=await fetch(url,{signal});
  if(!r.ok)throw Error('当前音轨没有载入，请再试一次。');
  const buf=await new OfflineAudioContext(2,1,RATE).decodeAudioData(await r.arrayBuffer());
  if(buf.length!==FRAMES||buf.numberOfChannels!==2)throw Error('音频读取不完整，请重新载入。');
  return buf;
}

function Studio({song}:{song:Song}){
  const key='rehearse/'+song.songs.A.id+'/'+song.songs.B.id;
  const [side,setSide]=useState<Side>(readLocal(key)==='B'?'B':'A');
  const track=song.songs[side];
  const [tuning,setTuning]=useState(false);
  const [hardware,setHardware]=useState<Equipment>(normal);
  const [inputs,setInputs]=useState<MediaDeviceInfo[]>([]);
  const [busy,setBusy]=useState(false);
  const [mode,setMode]=useState<Mode>('soft');
  const [pitch,setPitch]=useState(()=>{
    const n=Number(readLocal(track.id+'/pitch'));
    return Number.isInteger(n)&&Math.abs(n)<=6?n:0;
  });
  function select(s:Side,p:number){
    if(busy)return;
    setSide(s);setPitch(p);writeLocal(key,s);writeLocal(song.songs[s].id+'/pitch',String(p));
  }
  return <div className={'paper '+side}>
    <header><b><Icon name="sound"/>声律工坊</b><button disabled={busy} onClick={()=>setTuning(v=>!v)} aria-expanded={tuning}>
      <Icon name="settings"/>调音 · {tones(pitch)}</button></header>
    <Session key={draftId(track.id,pitch)} {...{side,pitch,track,mode,setMode,tuning,setTuning,hardware,setHardware,
      inputs,setInputs,select,song,setBusy}}/>
  </div>;
}
type Props={side:Side; pitch:number; track:Track; song:Song; mode:Mode; setMode:(m:Mode)=>void;
  tuning:boolean; setTuning:(b:boolean)=>void; hardware:Equipment; setHardware:(s:Equipment)=>void;
  inputs:MediaDeviceInfo[]; setInputs:(d:MediaDeviceInfo[])=>void;
  select:(s:Side,n:number)=>void; setBusy:(v:boolean)=>void};

function Session({side,pitch,track,song,mode,setMode,tuning,setTuning,hardware,setHardware,inputs,setInputs,select,setBusy}:Props){
  const id=draftId(track.id,pitch), lines=track.lines;
  const [loaded,setLoaded]=useState(false);
  const [draft,setDraft]=useState<Draft>();
  const [temp,setTemp]=useState(false);
  const [line,setLine]=useState(0);
  const [bounds,setBounds]=useState<Record<number,[number,number]>>({});
  const [time,setTime]=useState(0), [lead,setLead]=useState(0), [level,setLevel]=useState(0);
  const [action,setAction]=useState<Action>();
  const [loading,setLoading]=useState(false);
  const [writing,setWriting]=useState(false);
  const [err,setErr]=useState(''), [note,setNote]=useState('');
  const [retry,setRetry]=useState<{target:MicJob}>();
  const [download,setDownload]=useState('');
  const [mixError,setMixError]=useState(false);
  const [mixIndex,setMixIndex]=useState(0);
  const [repeat,setRepeat]=useState(false);
  const task=useRef<AbortController>();
  const full=useRef<HTMLAudioElement>(null);
  const mixed=useRef<AudioBuffer>();
  const isPlay=action?.kind==='play', isMic=action?.kind==='rec';
  const locked=!!(writing||isMic||action?.kind==='calibrate');
  const complete=draft?.current.lines.every(Boolean);
  const count=draft?.current.lines.filter(Boolean).length||0;
  const [left,right]=bounds[line]||[0,0];
  const progress=action&&action.kind!=='calibrate'&&!(isPlay&&action.source==='full');
  const active=progress?(action.line??Math.max(0,lines.filter(c=>c.start<=time+.08).length-1)):line;
  const windowAt=(n:number|null)=>windowFor(lines,n,...(n===null?[0,0] as const:bounds[n]||[0,0] as const));
  const isPlaying=(source:Listen,n:number|null=null)=>isPlay&&action.source===source&&action.line===n;
  const monitorUrl=path(track,pitch,mode);

  useEffect(()=>{
    let mounted=true;
    readDraft(id).then(result=>{
      if(!mounted)return;
      setDraft(result.draft);setTemp(result.temporary);setLoaded(true);
      const stored=Number(readLocal(id+'/line'));
      if(Number.isInteger(stored)&&lines[stored])setLine(stored);
    });
    const hide=()=>{if(document.hidden&&task.current){stop();setNote('已暂停，原来的录音还在。');}};
    document.addEventListener('visibilitychange',hide);
    return ()=>{mounted=false;document.removeEventListener('visibilitychange',hide);task.current?.abort();};
  },[id,lines]);
  useEffect(()=>{
    setBusy(locked);
    return ()=>setBusy(false);
  },[locked,setBusy]);
  // Build the actual download *before* the tap to respect Safari user gestures.
  useEffect(()=>{
    if(!draft)return;
    const task=new AbortController();
    let url='';
    setMixError(false);setDownload('');
    wav(path(track,pitch,'bed'),task.signal).then(buf=>{
      if(task.signal.aborted)return;
      const mix=mixTake(draft.current,[buf.getChannelData(0),buf.getChannelData(1)]);
      mix.forEach((samples,c)=>buf.getChannelData(c).set(samples));
      mixed.current=buf;
      url=URL.createObjectURL(new Blob([encodeStereo(mix)],{type:'audio/wav'}));
      setDownload(url);
    }).catch(()=>{if(!task.signal.aborted)setMixError(true);});
    return ()=>{task.abort();mixed.current=undefined;if(url)URL.revokeObjectURL(url);};
  },[draft,pitch,track,mixIndex]);

  function stop(){
    task.current?.abort();task.current=undefined;
    if(full.current)full.current.pause();
    setLoading(false);setLevel(0);setAction(undefined);setLead(0);setTime(0);
  }
  function begin(next:Action){
    stop();setNote('');setErr('');setRetry(undefined);
    const job=new AbortController();task.current=job;
    setAction(next);setLoading(true);return job.signal;
  }
  function choose(n:number){
    stop();setLine(n);setRetry(undefined);setNote('');setErr('');writeLocal(id+'/line',String(n));
  }
  function switchTo(s:Side,p:number){
    if(locked)return;
    stop();select(s,p);
  }
  function compare(s:Side){
    const n=Number(readLocal(song.songs[s].id+'/pitch'));
    switchTo(s,Number.isInteger(n)&&Math.abs(n)<=6?n:0);
  }
  async function listen(source:Listen,n:number|null=null,at?:number){
    if(locked)return;
    if(isPlaying(source,n)&&at===undefined){stop();return;}
    const signal=begin({kind:'play',source,line:n});
    try{
      if(source==='full'){
        const audio=full.current!;
        audio.currentTime=0;
        signal.addEventListener('abort',()=>audio.pause(),{once:true});
        await audio.play();if(!signal.aborted)setLoading(false);return;
      }
      const ctx=new AudioContext({sampleRate:RATE});
      let raf=0;
      signal.addEventListener('abort',()=>{cancelAnimationFrame(raf);void ctx.close().catch(()=>{});},{once:true});
      await ctx.resume();signal.throwIfAborted();
      const buffer=source==='mine'?mixed.current:await wav(path(track,pitch,source),signal);
      if(!buffer)throw Error('回听正在准备，请稍后再点一次。');
      signal.throwIfAborted();
      const span=windowAt(n);
      const from=span.from/RATE, until=(span.from+span.frames)/RATE;
      const offset=at!==undefined&&at>=from&&at<until?at:from;
      const node=ctx.createBufferSource();
      node.buffer=buffer;node.connect(ctx.destination);
      node.loop=repeat&&n!==null;
      node.loopStart=from;node.loopEnd=until;
      const start=ctx.currentTime+.03;
      node.onended=()=>{if(!signal.aborted)stop();};
      if(node.loop)node.start(start,offset);else node.start(start,offset,until-offset);
      setLoading(false);
      const tick=()=>{
        const pos=offset+Math.max(0,ctx.currentTime-start);
        setTime(node.loop?from+(pos-from)%(until-from):Math.min(until,pos));
        raf=requestAnimationFrame(tick);
      };
      tick();
    }catch(e){if(!signal.aborted){stop();setErr(friendly(e));}}
  }
  async function keep(next:Draft){
    setWriting(true);setDraft(next);setDownload('');
    const saved=await storeDraft(id,next);
    setTemp(!saved);setWriting(false);
  }
  async function record(target:MicJob,bypass=false){
    if(locked||!loaded)return;
    const calibrating=target==='calibrate';
    const signal=begin(calibrating?{kind:'calibrate'}:{kind:'rec',line:target});
    if(!calibrating)setTuning(false);
    let current=hardware;
    if(!calibrating && navigator.wakeLock){
      void navigator.wakeLock.request('screen').then(lock=>{
        if(signal.aborted) void lock.release();
        else signal.addEventListener('abort',()=>void lock.release(),{once:true});
      }).catch(()=>{ /* Recording still works with screen lock disabled manually. */ });
    }
    const choice:InputChoice={device:hardware.device,bypass,expectedHardware:calibrating?'':hardware.hardware,
      onDevices:setInputs,onHardware:key=>{
        current={...hardware,hardware:key,offset:hardware.hardware&&hardware.hardware!==key?0:hardware.offset};
        setHardware(current);
      }};
    try{
      if(calibrating){
        const result=await calibrateInput(choice,signal);
        signal.throwIfAborted();setHardware({...current,offset:result.offsetMs});
        stop();setNote('延迟已补偿 '+result.offsetMs+' 毫秒。');return;
      }
      const span=windowAt(target);
      let peak=0;
      const raw=await recordWindow(choice,signal,{url:monitorUrl,start:span.from/RATE,frames:span.frames,
        offsetMs:hardware.offset,onClock:t=>{
          setLoading(false);setLead(t);setTime((span.from+Math.max(0,t*RATE))/RATE);
        },onLevel:v=>{peak=Math.max(peak,v);setLevel(Math.min(1,Math.sqrt(v)*1.9));}});
      signal.throwIfAborted();
      const take=replaceTake(draft?.current,span,raw,lines.length);
      stop();await keep({current:take,previous:draft?.current});
      if(peak>=.998)setNote('有些音偏响，下次可以稍微离远一点。');
      else if(target!==null&&!take.lines.every(Boolean))setNote('第 '+(target+1)+' 句录好了，点下一行接着唱。');
    }catch(e){
      if(signal.aborted)return;
      stop();
      if(e instanceof BluetoothRisk)setRetry({target});
      else setErr(friendly(e));
    }
  }
  const entrance=progress?lines[action.line??0].start-time:0;
  const status=loading?(isMic?'请允许麦克风，正在准备伴奏…':'正在载入…')
    : isMic&&lead<0?'准备 · '+Math.min(2,Math.ceil(-lead))
    : progress&&entrance>.1?'还有 '+entrance.toFixed(1)+' 秒开唱'
    : isMic?'录音中 · '+modes[mode]
    : isPlay?(action.source==='mine'?'我唱的':action.source==='full'?'完整示范 · 原调':modes[action.source])
    : draft?(complete?'我的副歌 · 已录好':'已录 '+count+' / '+lines.length+' 句'):'副歌 · 点击歌词选句';
  const lineMode=action&&action.kind!=='calibrate'&&action.line!==null;
  const first=active===0;
  return <>
    <div className="title">
      <div><div className="kicker">04　/　副歌录唱</div><h1>{song.title}</h1></div>
      <button className={'record'+(progress||isPlaying('full')?' spin':'')} aria-label="播放或停止副歌" disabled={locked}
        onClick={()=>isPlay?stop():listen('guide')}><span>{side}</span></button>
    </div>
    <div className="switch">
      {(['A','B'] as Side[]).map(v=><button key={v} disabled={locked} aria-pressed={v===side} onClick={()=>compare(v)}>
        <b>{v}</b>{v==='A'?'哼唱灵感':'自由创作'}</button>)}
      <button disabled={locked} onClick={()=>listen('full')}><Icon name={isPlaying('full')?'stop':'play'}/>{isPlaying('full')?'停止':'听整首'}</button>
    </div>
    <audio preload="none" ref={full} controls={isPlaying('full')} hidden={!isPlaying('full')} src={'./'+track.id+'/full.m4a'} onEnded={stop}/>
    {tuning&&<section className="tune">
      <div className="row">副歌调性<div className="pitch">
        <button aria-label="降半音" disabled={locked||pitch===-6} onClick={()=>switchTo(side,pitch-1)}>−</button>
        <button disabled={locked} onClick={()=>switchTo(side,0)}>{tones(pitch)}</button>
        <button aria-label="升半音" disabled={locked||pitch===6} onClick={()=>switchTo(side,pitch+1)}>＋</button>
      </div></div>
      <label className="row">麦克风<select disabled={locked} value={hardware.device} onChange={e=>setHardware({...normal,device:e.target.value})}>
        <option value="">系统默认</option>{inputs.filter(v=>v.deviceId&&v.deviceId!=='default').map((d,i)=><option key={d.deviceId} value={d.deviceId}>{d.label||'设备 '+(i+1)}</option>)}
      </select></label>
      <label className="row">延迟补偿 <input type="range" disabled={locked} min={-250} max={1150} step={1} value={hardware.offset}
        onChange={e=>setHardware({...hardware,offset:+e.target.value})}/><span>{hardware.offset} ms</span></label>
      <p>校准时用外放，让麦克风听到三声提示音。换耳机后可手动微调。</p>
      <div className="row"><button disabled={!loaded||locked&&action?.kind!=='calibrate'}
        onClick={()=>action?.kind==='calibrate'?stop():record('calibrate')}>{action?.kind==='calibrate'?'取消校准':'自动校准'}</button>
        <button disabled={locked} onClick={()=>setTuning(false)}>完成调音</button></div>
    </section>}
    <section className={isMic&&(loading||lead<0||entrance>.1)?"lyrics waiting":"lyrics"}>
      <div className="row eyebrow">
        <span role="status" className={isMic?'live':''}>{status}</span>
        {isMic?<span className="meter" aria-label="麦克风电平">{Array.from({length:14},(_,i)=>
          <i key={i} className={level*14>=i+1?'on':''}/>)}</span>:
        <button disabled={locked} className="loop" aria-pressed={repeat} onClick={()=>{stop();setRepeat(!repeat);}}><Icon name="repeat"/>单句循环{repeat?'开':'关'}</button>}
      </div>
      {lines.map((l,i)=><button className="lyric" key={i} disabled={locked} onClick={()=>choose(i)} aria-pressed={i===active}>
        <small>0{i+1}</small><span>{l.text}</span><small>{draft?.current.lines[i]?<Icon name="check"/>:i===active?<Icon name="sound"/>:null}</small>
      </button>)}
      <div className="seek"><span>{clock(time)}</span>
        <div className="wave">{track.wave.map((v,i)=><i key={i} style={{height:Math.max(2,Math.round(v*26))}} className={i/track.wave.length<time/30?'played':''}/>)}
          <input type="range" min="0" max="29.95" step=".05" aria-label="副歌进度" disabled={locked} value={Math.min(29.95,time)}
            onChange={e=>{const t=+e.target.value;stop();setTime(t);setLine(Math.max(0,lines.filter(l=>l.start<=t).length-1));}}
            onPointerUp={e=>{const t=+e.currentTarget.value;void listen('guide',null,t);}}
            onKeyUp={e=>{if(e.key==='Enter')void listen('guide',null,+e.currentTarget.value);}}/>
        </div><span>0:30</span></div>
    </section>
    {err&&<p role="alert" className="warn">{err}</p>}
    {retry&&<div className="warn">{BLUETOOTH_WARNING}
      <div className="row"><button onClick={()=>setRetry(undefined)}>先换设备</button>
        <button onClick={()=>record(retry.target,true)}>仍用当前设备</button></div></div>}
    {note&&<p className="note">{note}</p>}
    {draft&&!isMic&&<section className="mine">
      <div className="row">
        <button className="minePlay" disabled={!download||locked} onClick={()=>listen('mine')}>
          <Icon name={isPlaying('mine')?'stop':'play'}/>{isPlaying('mine')?'停止回听':'听我唱的'}</button>
        {download&&complete&&!locked?<a download={song.title+'-'+side+'版-'+tones(pitch)+'-我的副歌.wav'} href={download}>
          <Icon name="save"/>保存 30 秒 WAV</a>:mixError?<button onClick={()=>setMixIndex(i=>i+1)}>重新加载伴奏</button>:
          <span>{writing?'保存中…':!download?'合成回听中…':complete?'已录好':'还差 '+(lines.length-count)+' 句'}</span>}
      </div>
      <div className="row"><small>{temp?'请先下载，刷新后可能丢失':'草稿保存在此浏览器'}</small>
        {draft.previous&&<button disabled={locked} onClick={()=>{stop();setNote('已切换录音。');void keep({current:draft.previous!,previous:draft.current});}}>切换上一遍</button>}</div>
    </section>}
    {complete&&!locked&&!temp&&<a className="continueFull" href="?stage=5&from=chorus">沿用这段副歌，接着录整首　→</a>}
    {!isMic&&<div className="lineTools">
      <button disabled={locked} onClick={()=>listen('guide',line)}><Icon name={isPlaying('guide',line)?'stop':'play'}/>{isPlaying('guide',line)?'停止示范':'听这一句'}</button>
      <button disabled={locked||!loaded} onClick={()=>record(line)}><Icon name="mic"/>{draft?.current.lines[line]?'重录这句':'我唱这句'}</button>
      {draft?.current.lines[line]&&<button disabled={locked||!download} onClick={()=>listen('mine',line)}>{isPlaying('mine',line)?'停止':'对比这句'}</button>}
    </div>}
    {tuning&&!locked&&<section className="adjust">
      <span>第 {line+1} 句补录范围</span>
      {(['起点','终点'] as const).map((label,i)=><label key={label}>{label}
        <select value={i?right:left} onChange={e=>setBounds({...bounds,[line]:i?[left,+e.target.value]:[+e.target.value,right]})}>
          {[-.5,-.25,0,.25,.5].map(t=><option value={t} key={t}>{t===0?'自动':(t>0?'+':'')+t+' 秒'}</option>)}
        </select></label>)}
    </section>}
    {!isMic&&<div className="monitors" aria-label="录音时耳机里的声音">
      <span>跟唱</span>{(Object.keys(modes) as Mode[]).map(m=><button key={m} disabled={locked} aria-pressed={m===mode}
        onClick={()=>{setMode(m);if(isPlay&&action.source!=='mine'&&action.source!=='full'&&action.source!==m)void listen(m,action.line,time);}}>{modes[m]}</button>)}
    </div>}
    <div className="transport">
      {!isMic&&<button className="listen" disabled={locked} onClick={()=>isPlay&&!lineMode?stop():listen(mode)}>
        <Icon name={isPlay&&!lineMode?'stop':'play'}/>{isPlay&&!lineMode?'停止':'听副歌'}</button>}
      {isMic?<button className="cancel" onClick={stop}><Icon name="stop"/>取消本次录音</button>:
        <button className="primary" disabled={locked||!loaded} onClick={()=>record(null)}><Icon name="mic"/>{complete?'重录 30 秒副歌':'录 30 秒副歌'}</button>}
    </div>
    <p className="help">{isMic?loading?'请保持页面在前台':lead<0?'两声提示后伴奏开始，等第一句亮起再唱。':
      entrance>.1?'跟着前奏，准备唱「'+lines[active].text+'」':first?'跟着亮起的歌词唱，结束后自动保存。':'唱完请等伴奏结束，录音会自动保存。':
      '建议戴有线耳机 · 两声预备后开始 · 录音不上传'}</p>
    {temp&&!draft&&<p className="warn">浏览器暂时不能保存草稿，录完后请及时下载。</p>}
  </>;
}

const root=createRoot(document.querySelector('#root')!);
fetch('./song.json').then(r=>r.json()).then((song:Song)=>{
  document.title=song.title+' · 声律工坊';
  const full=new URLSearchParams(location.search).get('stage')==='5';
  root.render(full?<FullStudio song={song}/>:<Studio song={song}/>);
}).catch(()=>root.render(<button onClick={()=>location.reload()}>请连上电脑所在的 Wi-Fi，点此重试</button>));
