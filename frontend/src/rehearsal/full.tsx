import { useEffect, useMemo, useRef, useState } from 'react';
import { BluetoothRisk, calibrateInput, InputChoice, recordWindow } from '../lib/recording-audio';
import { RATE, secureUuid } from '../lib/recording-core';
import { BLUETOOTH_WARNING } from '../lib/device-audio-check';
import { draftId, draftKeys, readDraft } from './takes';
import { Equipment, normal, friendly, readLocal, writeLocal, Icon, Song, Mode, modes, tones, Side } from './shared';
import { Arrangement, Project, Span, Range, timeline, commit, recoverChorus, coverage, flatten, names, seedProject,
  windowAt, undo, projectId, loadProject, saveProject, projects } from './project';
import { Production } from './production';
import './full.css';

type Tracks=Record<Side,Arrangement>;
type Selection={side:Side; pitch:number};
type Scope='line'|'section'|'whole';
type Source=Mode|'mine'|'dry';
type Active={win:Range;type:'record'|'play';source:Source};
const time=(s:number)=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
const sides:Side[]=['A','B'];
const shifts=Array.from({length:13},(_,i)=>i-6);
const label=(side:Side,pitch:number)=>side+' 版 · '+tones(pitch);
const version=(t:Tracks,s:Selection)=>projectId(t[s.side].id,s.pitch);
const clipUrl=(route:string,mode:Mode,w:Range)=>'./track/'+route+'/'+mode+'?at='+w.from+'&frames='+w.frames;

export function FullStudio({song}:{song:Song}){
  const [tracks,setTracks]=useState<Tracks>();
  const [selection,choose]=useState<Selection>();
  const [error,setError]=useState('');
  const [available,setAvailable]=useState<Selection[]>([]);
  const key='rehearse/'+song.songs.A.id+'/'+song.songs.B.id;
  useEffect(()=>{
    void (async()=>{
      const response=await fetch('./full.json');
      if(!response.ok)throw Error('暂时连不上录唱室，请检查与 Mac 的连接。');
      const t:Tracks=await response.json();
      const last:Side=readLocal(key)==='B'?'B':'A';
      const v=Number(readLocal(t[last].id+'/pitch'));
      const latest={side:last,pitch:shifts.includes(v)?v:0};
      const [drafts,existing]=await Promise.all([draftKeys(),projects()]);
      const saved=sides.flatMap(side=>shifts.map(pitch=>({side,pitch}))).filter(opt=>
        existing.includes(version(t,opt))||drafts.includes(draftId(t[opt.side].id,opt.pitch)));
      const previous=readLocal(key+'/fifth');
      const lastSaved=saved.find(opt=>version(t,opt)===previous);
      const chosen=saved.find(opt=>version(t,opt)===version(t,latest));
      const fromFourth=new URLSearchParams(location.search).get('from')==='chorus';
      setAvailable(saved);
      choose((fromFourth?chosen:lastSaved)||chosen||saved[0]||latest);
      setTracks(t);
    })().catch(e=>setError(e instanceof TypeError?'请连上 Mac 所在的 Wi-Fi，然后重试。':e.message));
  },[key]);
  if(!tracks||!selection)return <div className="paper A">{error||'正在找回这台手机上的副歌…'}
    {error&&<button onClick={()=>location.reload()}>重新连接</button>}</div>;
  return <Room key={version(tracks,selection)} song={song} track={tracks[selection.side]} {...selection} available={available}
    remember={(opt)=>{
      writeLocal(key+'/fifth',version(tracks,opt));
      setAvailable(a=>a.some(i=>version(tracks,i)===version(tracks,opt))?a:[...a,opt]);
    }} change={opt=>{writeLocal(key+'/fifth',version(tracks,opt));choose(opt);}}/>;
}

type Props=Selection & {song:Song;track:Arrangement;available:Selection[];
  remember:(o:Selection)=>void;change:(o:Selection)=>void};
function Room({side,pitch,song,track,available,change,remember}:Props){
  const key=projectId(track.id,pitch), route=side+'/'+pitch;
  const spans=useMemo(()=>timeline(track),[track]);
  const [project,setProject]=useState<Project>();
  const [selected,select]=useState(0);
  const [scope,setScope]=useState<Scope>('section');
  const [mode,setMode]=useState<Mode>('soft');
  const [open,setOpen]=useState(false);
  const [hardware,setHardware]=useState<Equipment>(normal);
  const [devices,setDevices]=useState<MediaDeviceInfo[]>([]);
  const [active,setActive]=useState<Active>();
  const [loading,setLoading]=useState(false);
  const [calibrating,setCalibrating]=useState(false);
  const [writing,setWriting]=useState(false);
  const [fault,setFault]=useState(false);
  const [now,tick]=useState(0), [meter,setMeter]=useState(0);
  const [retry,setRetry]=useState<'mic'|'delay'>();
  const [err,setErr]=useState(''),[note,setNote]=useState('');
  const [seek,setSeek]=useState(0);
  const job=useRef<AbortController>();
  const review=useRef<(()=>void)|null>(null);
  const board=useRef<HTMLElement>(null);
  const recording=active?.type==='record',locked=!!(recording||writing||calibrating);
  const playing=active?.type==='play';
  const duration=track.frames/RATE;
  const done=project?coverage(project):spans.map(()=>false),total=done.filter(Boolean).length;
  const complete=total===spans.length;
  const imported=project?.clips.filter(c=>c?.session==='chorus').length||0;
  const missing=done.findIndex(d=>!d);
  const part=spans[selected].part;
  const group=(idx:number)=>spans.map((s,i)=>s.part===idx?i:-1).filter(i=>i>=0);
  function windowFor(kind:Scope){
    const list=group(part);
    return kind==='whole'?windowAt(spans,track.frames,0,spans.length-1,true):
      kind==='line'?windowAt(spans,track.frames,selected,selected):
      windowAt(spans,track.frames,list[0],list[list.length-1]);
  }
  const win=windowFor(scope);
  const cursor=active?active.win.from/RATE+Math.max(0,now):0;
  const focused=active?Math.max(active.win.first,Math.min(active.win.last,
    spans.filter(s=>s.start<=cursor+.08).length-1)):selected;
  const list=group(spans[focused].part);
  const view=active&&list.length>4?list.slice(Math.min(Math.max(0,list.indexOf(focused)-1),list.length-4),
    Math.min(Math.max(0,list.indexOf(focused)-1),list.length-4)+4):list;
  const allSelected=done.slice(win.first,win.last+1).every(Boolean);
  const status=active&&spans[active.win.first].start-cursor;

  useEffect(()=>{
    let mounted=true;
    void (async()=>{
      let p=await loadProject(key);
      if(!p){
        const initial=await readDraft(draftId(track.id,pitch));
        if(initial.temporary&&!initial.draft)throw Error('当前浏览器不能读取副歌草稿。请在上次使用的浏览器中打开。');
        p=seedProject(spans,track.offset,initial.draft?.current);
        if(p.clips.some(Boolean))await saveProject(key,p);
      }
      if(!mounted)return;
      const pos=coverage(p).findIndex(v=>!v);
      select(pos<0?0:pos);setProject(p);
      if(p.clips.some(Boolean))remember({side,pitch});
    })().catch(e=>{if(mounted)setErr(e instanceof DOMException?'无法读取本机草稿，请检查浏览器可用空间。':e.message);});
    const hide=()=>{if(document.hidden&&job.current){stop();setNote('页面离开前台，已保留原录音。');}};
    document.addEventListener('visibilitychange',hide);
    return ()=>{mounted=false;document.removeEventListener('visibilitychange',hide);job.current?.abort();};
  },[key,spans,track,side,pitch]);

  function stop(){
    job.current?.abort();job.current=undefined;
    setActive(undefined);setCalibrating(false);setLoading(false);tick(0);setMeter(0);
  }
  function start(){
    stop();review.current?.();setErr('');setRetry(undefined);setNote('');
    job.current=new AbortController();return job.current.signal;
  }
  function go(i:number,how:Scope){
    if(locked)return;
    stop();review.current?.();select(i);setScope(how);setErr('');setNote('');setRetry(undefined);
  }
  function switchVersion(side:Side,pitch:number){
    if(locked)return;
    stop();change({side,pitch});
  }
  async function persist(p:Project){
    setWriting(true);setProject(p);
    try{
      await saveProject(key,p);setFault(false);remember({side,pitch});
    }catch{
      setFault(true);setErr('浏览器储存空间不足，请先释放空间并重试保存，暂时不要刷新。');
    }finally{setWriting(false);}
  }
  async function listen(source:Source,range=win,position?:number){
    if(!project||locked)return;
    if(playing&&active.source===source&&active.win.from===range.from&&active.win.frames===range.frames&&position===undefined){
      stop();return;
    }
    const signal=start();
    setActive({win:range,source,type:'play'});setLoading(true);
    try{
      const ctx=new AudioContext({sampleRate:RATE});
      let raf=0;
      signal.addEventListener('abort',()=>{cancelAnimationFrame(raf);void ctx.close().catch(()=>{});},{once:true});
      await ctx.resume();signal.throwIfAborted();
      let audio:AudioBuffer;
      if(source==='dry')audio=ctx.createBuffer(1,range.frames,RATE);
      else{
        const response=await fetch(clipUrl(route,source==='mine'?'bed':source,range),{signal});
        if(!response.ok)throw Error('音轨无法载入，请重试。');
        audio=await ctx.decodeAudioData(await response.arrayBuffer());
      }
      signal.throwIfAborted();
      if(source==='mine'||source==='dry'){
        const raw=flatten(project,spans,track.frames).subarray(range.from,range.from+range.frames);
        let energy=0,samples=0;
        for(const x of raw)if(Math.abs(x)>.001){energy+=x*x;samples++;}
        const gain=Math.min(15,.125/Math.sqrt(energy/Math.max(1,samples)));
        for(let c=0;c<audio.numberOfChannels;c++){
          const ch=audio.getChannelData(c);
          for(let i=0;i<raw.length;i++)ch[i]=Math.tanh(.76*ch[i]+gain*raw[i]);
        }
      }
      const node=ctx.createBufferSource();node.buffer=audio;node.connect(ctx.destination);
      node.onended=()=>{if(!signal.aborted){stop();setSeek(0);}};
      const startAt=ctx.currentTime;
      const offset=Math.max(0,Math.min(range.frames/RATE-.03,(position||0)-range.from/RATE));
      node.start(startAt,offset);setLoading(false);
      function sync(){
        const t=ctx.currentTime-startAt+offset;tick(t);
        if(range.frames===track.frames)setSeek(t);
        raf=requestAnimationFrame(sync);
      }
      sync();
    }catch(e){if(!signal.aborted){stop();setErr(friendly(e));}}
  }

  async function restore(file:File){
    if(!project||locked)return;
    stop();setErr('');setWriting(true);
    try{
      if(file.size!==44+30*RATE*6)throw Error('请选择第四步下载的原始 30 秒 WAV 文件。');
      const ctx=new OfflineAudioContext(2,1,RATE);
      const bed=await fetch('./'+track.id+'/'+pitch+'-bed.wav');
      if(!bed.ok)throw Error('无法核对伴奏，请检查 Wi-Fi。');
      const stereo=async(buffer:ArrayBuffer)=>{
        const audio=await ctx.decodeAudioData(buffer);
        if(audio.numberOfChannels!==2)throw Error('请选择第四步的立体声 WAV。');
        return [audio.getChannelData(0),audio.getChannelData(1)];
      };
      const take=recoverChorus(await stereo(await file.arrayBuffer()),await stereo(await bed.arrayBuffer()));
      const seed=seedProject(spans,track.offset,take);
      const clips=project.clips.map((c,i)=>c||seed.clips[i]);
      await persist({clips,revision:secureUuid(),previous:project.clips,oldRevision:project.revision});
      setNote('已从保存的 WAV 还原副歌，建议先回听。');
    }catch(e){setErr(friendly(e));}finally{setWriting(false);}
  }
  async function capture(calibrate=false,allowBluetooth=false){
    if(!project||locked)return;
    const signal=start();
    const choice:InputChoice={device:hardware.device,bypass:allowBluetooth,
      expectedHardware:calibrate?'':hardware.hardware,onDevices:setDevices,
      onHardware:value=>setHardware(h=>({...h,hardware:value,offset:h.hardware&&value!==h.hardware?0:h.offset}))};
    try{
      if(calibrate){
        setCalibrating(true);
        const info=await calibrateInput(choice,signal);
        signal.throwIfAborted();setHardware(h=>({...h,offset:info.offsetMs}));stop();
        setNote('已补偿 '+info.offsetMs+' 毫秒。');return;
      }
      setOpen(false);setActive({win,type:'record',source:mode});setLoading(true);
      if(navigator.wakeLock)void navigator.wakeLock.request('screen').then(lock=>{
        if(signal.aborted)void lock.release();
        else signal.addEventListener('abort',()=>void lock.release(),{once:true});
      }).catch(()=>{});
      const pcm=await recordWindow(choice,signal,{url:clipUrl(route,mode,win),start:0,frames:win.frames,
        offsetMs:hardware.offset,onClock:t=>{setLoading(false);tick(t);},
        onLevel:v=>setMeter(Math.min(1,Math.sqrt(v)*1.9))});
      signal.throwIfAborted();
      const session=secureUuid();
      const p=commit(project,spans,win,pcm,session);
      stop();await persist(p);
      const missed=p.clips.map((clip,i)=>i>=win.first&&i<=win.last&&clip?.session!==session?i+1:0).filter(Boolean);
      setNote(missed.length?'第 '+missed.join('、')+' 句没有声音，已保留原状态。':
        p.clips.every(Boolean)?'整首录齐了。可以回听，再制作成品。':'已录好，可以回听或接着录。');
      setSeek(p.clips.every(Boolean)?0:Math.max(0,spans[win.first].start-2));
    }catch(e){
      if(signal.aborted)return;
      stop();
      if(e instanceof BluetoothRisk)setRetry(calibrate?'delay':'mic');
      else setErr(friendly(e));
    }
  }

  const phrase=scope==='whole'?'整首':scope==='line'?'这句':names[part];
  const remaining=active?time(Math.ceil(active.win.frames/RATE-Math.max(0,now))):'';
  const isFull=active?.win.frames===track.frames;
  const missingInPart=group(part).find(n=>!done[n]);
  const next=scope==='line'&&missingInPart!==undefined?missingInPart:missing;
  const nextLabel=scope==='line'&&missingInPart!==undefined?'下一句':next>=0?names[spans[next].part]:'';
  const cue=loading?'正在准备同调音轨…':recording&&now<0?'准备 · '+Math.min(2,Math.ceil(-now)):
    status&&status>.12?'还有 '+status.toFixed(1)+' 秒开唱':cursor>spans[spans.length-1].end?'尾奏 · 等伴奏结束':
    recording?'录音中 · '+modes[mode]:playing?(active.source==='mine'?'我的演唱':active.source==='dry'?'我的干声':modes[active.source]):'';
  const warnings=project?.clips.flatMap((c,i)=>c?.warning?[{note:c.warning,i}]:[])||[];
  return <div className={'paper fullRoom '+side}>
    <header><b><Icon name="sound"/>声律工坊</b>
      <button disabled={locked} onClick={()=>{stop();setOpen(!open);}} aria-expanded={open}><Icon name="settings"/>{label(side,pitch)}</button>
    </header>
    <div className="title">
      <div><div className="kicker">05　/　我的单曲　·　{time(Math.round(duration))}</div><h1>{song.title}</h1></div>
      <div className={'record'+(active?' spin':'')} aria-hidden><span>{side}</span></div>
    </div>
    {open&&<section className="tune">
      <div className="row">版本<select aria-label="切换版本" value={side} disabled={locked} onChange={e=>{
        const to=e.target.value as Side;switchVersion(to,available.find(s=>s.side===to)?.pitch||0);
      }}><option value="A">A · 哼唱灵感</option><option value="B">B · 自由创作</option></select></div>
      <div className="row">升降调<select aria-label="升降调" disabled={locked} value={pitch} onChange={e=>switchVersion(side,+e.target.value)}>
        {shifts.map(n=><option key={n} value={n}>{tones(n)}{available.some(x=>x.side===side&&x.pitch===n)?' · 有草稿':''}</option>)}</select></div>
      <p>版本与调性分开保存，切回来可以继续唱。</p>
      <label className="row">麦克风<select value={hardware.device} disabled={locked} onChange={e=>setHardware({...normal,device:e.target.value})}>
        <option value="">系统默认</option>{devices.filter(d=>d.deviceId&&d.deviceId!=='default').map((d,i)=>
          <option key={d.deviceId} value={d.deviceId}>{d.label||'设备 '+(i+1)}</option>)}</select></label>
      <label className="row">延迟补偿<input type="range" min="-250" max="1150" disabled={locked} value={hardware.offset}
        onChange={e=>setHardware({...hardware,offset:+e.target.value})}/>{hardware.offset} ms</label>
      <p>自动校准请用外放，让麦克风听到三次提示音。</p>
      <div className="row"><button disabled={writing} onClick={()=>calibrating?stop():capture(true)}>{calibrating?'取消校准':'自动校准'}</button>
        <button disabled={locked} onClick={()=>setOpen(false)}>完成调音</button></div>
    </section>}
    {project&&<>
      <div className="carry">
        <span>{imported===4?'已沿用你录的第一遍副歌':imported?'已沿用副歌中的 '+imported+' 句':complete?'整首演唱已录齐':total?'已恢复本机录音':'当前版本还没有录音'}</span>
        <b>{total} / {spans.length} 句</b>
      </div>
      {!imported&&!spans.some((s,i)=>s.part===1&&done[i])&&!recording&&<div className="emptyTake">
        当前版本没有找到副歌。请用上次的手机和浏览器打开，或在右上角切换版本和调性。
        <label className="restore">从第四步保存的 WAV 恢复
          <input type="file" accept=".wav,audio/wav" disabled={locked} onChange={e=>{
            const file=e.target.files?.[0];e.target.value='';if(file)void restore(file);
          }}/></label>
        {available.length>0&&<div>{available.map(s=><button key={label(s.side,s.pitch)} disabled={locked} onClick={()=>switchVersion(s.side,s.pitch)}>找回 {label(s.side,s.pitch)}</button>)}</div>}
      </div>}
      <nav className="parts" aria-label="录唱段落">
        {names.map((name,i)=>{
          const lines=group(i), filled=lines.filter(n=>done[n]).length;
          return <button key={i} disabled={locked} aria-pressed={spans[focused].part===i} onClick={()=>go(lines.find(n=>!done[n])??lines[0],'section')}>
            <i><em style={{width:filled*100/lines.length+'%'}}/></i><span>{['主歌','副歌一','桥段','副歌二'][i]}</span>
            {filled===lines.length?<Icon name="check"/>:<small>{filled}/{lines.length}</small>}
          </button>;
        })}
      </nav>
      <section className={'lyrics'+(recording&&(loading||now<0||(status||0)>.12)?' waiting':'')} ref={board}>
        <div className="row eyebrow">
          {active?<><span className={recording?'live':''}>{cue}</span>
            {recording&&<span className="meter">{Array.from({length:12},(_,i)=><i key={i} className={i<12*meter?'on':''}/>)}</span>}
            <span>{remaining}</span></>:<><span>{names[part]} · {time(spans[list[0]].start)}</span><span>点歌词可单句补录</span></>}
        </div>
        {view.map(i=><button key={i} className="lyric" disabled={locked} aria-pressed={focused===i} onClick={()=>go(i,'line')}>
          <small>{String(i+1).padStart(2,'0')}</small><span>{spans[i].text}</span>
          <small>{done[i]?<Icon name="check"/>:i===focused?<Icon name="sound"/>:null}</small></button>)}
      </section>
    </>}
    {err&&<p className="warn" role="alert">{err}
      {!project&&<button onClick={()=>location.reload()}>重试</button>}
      {fault&&project&&<button onClick={()=>persist(project)}>重试保存</button>}</p>}
    {retry&&<div className="warn">{BLUETOOTH_WARNING}<div className="row">
      <button onClick={()=>setRetry(undefined)}>先换设备</button><button onClick={()=>capture(retry==='delay',true)}>仍用当前设备</button></div></div>}
    {project&&<>
      {recording?<><div className="takeTime"><i style={{width:(Math.max(0,now)*RATE/win.frames*100)+'%'}}/></div>
        <div className="transport"><button className="cancel" onClick={stop}><Icon name="stop"/>取消本次录音</button></div>
        <p className="help">留在这个页面，伴奏结束后会自动保存。</p></>:
      <>
        <div className="choiceRow" aria-label="选择录法">
          {(['line','section','whole'] as Scope[]).map((k,i)=><button key={k} disabled={locked} aria-pressed={scope===k}
            onClick={()=>go(selected,k)}>{['逐句录','按段录','从头唱完'][i]}</button>)}
        </div>
        {scope==='whole'&&<p className="note">录完将采用这一遍演唱。第四步的副歌原稿仍会保留。</p>}
        <div className="monitors"><span>跟唱</span>{(Object.keys(modes) as Mode[]).map(m=>
          <button key={m} disabled={locked} aria-pressed={m===mode} onClick={()=>{setMode(m);if(playing&&active.source!=='mine'&&active.source!=='dry')void listen(m,active.win,cursor);}}>{modes[m]}</button>)}</div>
        <div className="transport">
          <button disabled={locked} className="listen" onClick={()=>playing?stop():listen('guide')}>
            <Icon name={playing?'stop':'play'}/>{playing?'停止':'听示范'}</button>
          <button className="primary" disabled={locked} onClick={()=>capture()}><Icon name="mic"/>{allSelected?'重录':'录'}{phrase}</button>
        </div>
        {note&&<p role="status" className="note">{note}</p>}
        {writing&&<p role="status">正在保存录音…</p>}
        <div className="actions">
          {done.slice(win.first,win.last+1).some(Boolean)&&<button disabled={locked} onClick={()=>listen('mine')}>
            <Icon name={playing&&active.source==='mine'?'stop':'play'}/>听我唱的</button>}
          {project.previous&&<button disabled={locked} onClick={()=>{stop();review.current?.();setNote('已切换录次。');void persist(undo(project));}}>换回上一遍</button>}
          {!complete&&allSelected&&<button className="nextPart" disabled={locked} onClick={()=>{
            go(next,scope==='line'&&missingInPart!==undefined?'line':'section');board.current?.scrollIntoView({block:'nearest'});
          }}>接着录{nextLabel} →</button>}
          {complete&&<button className="toProduct" onClick={()=>document.querySelector('.production')?.scrollIntoView({block:'start'})}>查看制作与下载 ↓</button>}
        </div>
        {!complete&&!note&&<p className="help">建议戴有线耳机 · 两声预备后听前奏，等歌词亮起再唱</p>}
        {total>0&&<section className="rough">
          <div className="row"><h2>整首回听</h2><small>{complete?'已录齐':'未录的句子只放伴奏'}</small></div>
          <div className="row scrub"><span>{time(seek)}</span>
            <input aria-label="整首进度" type="range" min="0" max={duration-.1} step=".1" value={seek} disabled={locked}
              onChange={e=>{if(playing)stop();setSeek(+e.target.value);}}/><span>{time(Math.round(duration))}</span></div>
          <div className="row audition">
            {(['mine','dry','guide','bed'] as Source[]).map((s,i)=><button key={s} disabled={locked}
              aria-pressed={playing&&isFull&&active.source===s}
              onClick={()=>playing&&isFull&&active.source===s?stop():listen(s,windowFor('whole'),seek)}>
              <Icon name={playing&&isFull&&active.source===s?'stop':'play'}/>{['试混','干声','示范','伴奏'][i]}</button>)}
          </div>
          {warnings.length>0&&<div className="warnings">建议复听
            {warnings.map(w=><button key={w.i} disabled={locked} onClick={()=>{go(w.i,'line');board.current?.scrollIntoView({block:'start'});}}>
              第{w.i+1}句 · {w.note}</button>)}</div>}
        </section>}
        {complete?<Production key={project.revision} project={project} frames={track.frames} spans={spans}
          projectKey={key} disabled={locked||fault} stop={stop} pauseRef={review} route={route}/>:
          <p className="todo">再录 {spans.length-total} 句，就可以自动修音、混音和制作母带。</p>}
        <footer><a href="./">回到副歌录唱</a><a href={'./track/'+route+'/guide?file=1'} download>下载同调示范</a></footer>
      </>}
    </>}
  </div>;
}
