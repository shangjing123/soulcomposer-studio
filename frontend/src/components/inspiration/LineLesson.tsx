"use client";

import { useEffect, useRef, useState } from "react";
import { BluetoothRisk, calibrateInput, importWindow, recordWindow } from "@/lib/recording-audio";
import { RATE } from "@/lib/recording-core";
import { exclusivePlayback } from "@/lib/inspiration";
import { Icon } from "../StudioArt";
import css from "./LineLesson.module.css";

import {persist,recall,type Take,type Draft,type Span} from "@/lib/local-finish";
import {TakeReview} from "./TakeReview";
import type {Cue} from "@/lib/vocal-studio";
type Props = {
  ticket:string;duration:number;offsetSec:number;id:string; title:string; fullUrl:string; bedUrl:string; cues:Cue[];
  approximate:boolean; onBusy:(busy:boolean)=>void; onListen:()=>void;
};
type Playback = "guide" | "mine";

// Cache the current arrangement while moving between takes. Persist raw samples on this device.
const drafts = new Map<string,Draft>();

function prepareTake(start:number,samples:Float32Array):Take {
  let squares=0;
  for(const v of samples)squares+=v*v;
  const rms=Math.sqrt(squares/samples.length);
  if(!Number.isFinite(rms)||rms<.0001)throw Error("这句没收到歌声，请检查麦克风后重试。");
  const gain=Math.min(8,.115/rms);
  const fade=Math.min(Math.round(.012*RATE),Math.floor(samples.length/2));
  for(let i=0;i<fade;i++){
    const ratio=i/fade;
    samples[i]*=ratio;
    samples[samples.length-1-i]*=ratio;
  }
  return {start,samples,gain};
}

async function backing(url:string,signal:AbortSignal){
  const response=await fetch(url,{signal});
  if(!response.ok)throw Error("伴奏暂时无法打开，请重试。");
  const buffer=await new OfflineAudioContext(2,1,RATE).decodeAudioData(await response.arrayBuffer());
  signal.throwIfAborted();
  return buffer;
}

// The backing spans the original timeline, including intro and instrumental
// breaks. Only replace recorded regions. Empty lines remain accompaniment.
function exportPractice(bed:AudioBuffer,takes:Map<number,Take>) {
  const data=new ArrayBuffer(44+bed.length*6);
  const view=new DataView(data);
  function ascii(at:number,text:string){
    for(let i=0;i<text.length;i++)view.setUint8(at+i,text.charCodeAt(i));
  }
  ascii(0,"RIFF");view.setUint32(4,data.byteLength-8,true);ascii(8,"WAVEfmt ");
  view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,2,true);
  view.setUint32(24,RATE,true);view.setUint32(28,RATE*6,true);
  view.setUint16(32,6,true);view.setUint16(34,24,true);ascii(36,"data");
  view.setUint32(40,data.byteLength-44,true);
  const ordered=[...takes.values()].sort((a,b)=>a.start-b.start);
  const bytes=new Uint8Array(data);
  for(let ch=0;ch<2;ch++){
    const music=bed.getChannelData(Math.min(ch,bed.numberOfChannels-1));
    let k=0;
    for(let i=0,pos=44+ch*3;i<bed.length;i++,pos+=6){
      while(k<ordered.length&&i>=ordered[k].start+ordered[k].samples.length)k++;
      const part=ordered[k];
      const vocal=part&&i>=part.start?part.samples[i-part.start]*part.gain:0;
      const sample=Math.round(Math.tanh(.64*music[i]+vocal)*0x7fffff);
      bytes[pos]=sample;bytes[pos+1]=sample>>8;bytes[pos+2]=sample>>16;
    }
  }
  return URL.createObjectURL(new Blob([data],{type:"audio/wav"}));
}

const fmt=(s:number)=>Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0");
const section=(name:string)=>name==="chorus"?"副歌":name==="bridge"?"桥段":name==="verse2"?"主歌二":name==="pre_chorus"?"预副歌":name==="outro"?"尾声":"主歌";

export function LineLesson(props:Props){
  if(!props.cues.length||!props.fullUrl||!props.bedUrl)return null;
  return <Practice key={props.id} {...props}/>;
}

function Practice({ticket,duration,offsetSec,id,title,cues,approximate,fullUrl,bedUrl,onBusy,onListen}:Props) {
  const [draft,setDraft]=useState<Draft>(()=>drafts.get(id)??{line:0,takes:new Map(),windows:new Map()});
  const {takes,windows}=draft;
  const index=Math.min(cues.length-1,draft.line),line=cues[index],mine=takes.get(index);
  const bounds=windows.get(index)??line;
  const [hydrated,hydrate]=useState(false),[storageIssue,warnStorage]=useState(false);
  const [clock,setClock]=useState(0);
  const top=useRef<HTMLElement>(null);
  const [offset,setOffset]=useState(0),[hardware,setHardware]=useState("");
  const [bypass,setBypass]=useState(false),[risk,setRisk]=useState(false);
  const [busy,setBusy]=useState<"record"|"calibrate"|"save"|"whole"|"chorus"|"import"|null>(null);
  const [playing,setPlaying]=useState<Playback|null>(null);
  const [status,setStatus]=useState(""),[mix,setMix]=useState("");
  const [endLimit,setEndLimit]=useState(cues[cues.length-1].end);
  const action=useRef<AbortController|null>(null);
  const sound=useRef<AudioContext|null>(null);
  const callback=useRef(onBusy);
  callback.current=onBusy;

  useEffect(()=>{
    let alive=true;
    void recall(id).then(saved=>{
      if(!alive)return;
      if(saved&&!drafts.has(id)&&saved.line<cues.length){drafts.set(id,saved);setDraft(saved)}
    }).catch(()=>{if(alive)warnStorage(true)}).finally(()=>{if(alive)hydrate(true)});
    return ()=>{alive=false};
  },[id,cues.length]);

  function commit(next:Partial<Draft>){
    const current={...draft,...next};
    drafts.clear();drafts.set(id,current);setDraft(current);
    if(next.takes||next.windows)void persist(id,current).catch(()=>warnStorage(true));
  }

  function stop(){
    const ctx=sound.current;
    sound.current=null;
    if(ctx&&ctx.state!=="closed")void ctx.close().catch(()=>{});
    setPlaying(null);
  }
  function listen(){
    onListen();
    document.querySelectorAll("audio").forEach(a=>a.pause());
    stop();setStatus("");
  }
  useEffect(()=>{
    const external=()=>{if(sound.current)stop();action.current?.abort()};
    const hide=()=>{if(document.hidden){external();action.current?.abort()}};
    document.addEventListener("play",external,true);
    document.addEventListener("visibilitychange",hide);
    return ()=>{
      document.removeEventListener("play",external,true);
      document.removeEventListener("visibilitychange",hide);
      external();
      if(action.current){action.current.abort();action.current=null;callback.current(false)}
    };
  },[]);
  useEffect(()=>()=>{if(mix)URL.revokeObjectURL(mix)},[mix]);
  useEffect(()=>{
    const probe=new Audio();
    probe.preload="metadata";
    probe.onloadedmetadata=()=>{
      if(Number.isFinite(probe.duration))setEndLimit(Math.max(0,probe.duration-.05));
    };
    probe.src=bedUrl;
    return ()=>{probe.onloadedmetadata=null;probe.removeAttribute("src");probe.load()};
  },[bedUrl]);

  async function play(which:Playback,span:Span=bounds){
    if(action.current)return;
    listen();
    let ctx:AudioContext|undefined;
    try{
      ctx=new AudioContext({sampleRate:RATE});
      sound.current=ctx;setPlaying(which);
      await ctx.resume();
      if(sound.current!==ctx)return;
      const file=await fetch(which==="guide"?fullUrl:bedUrl);
      if(!file.ok)throw Error();
      const buffer=await ctx.decodeAudioData(await file.arrayBuffer());
      if(sound.current!==ctx)return;
      const start=which==="mine"&&mine?mine.start/RATE:span.start;
      const length=which==="mine"&&mine?mine.samples.length/RATE:span.end-start;
      if(length<=0||start>=buffer.duration)throw Error();
      const when=ctx.currentTime+.05;
      const music=ctx.createBufferSource(),level=ctx.createGain();
      level.gain.value=which==="mine" ? .64 : 1;
      music.buffer=buffer;music.connect(level).connect(ctx.destination);
      if(which==="mine"&&mine){
        const singer=ctx.createBufferSource(),voice=ctx.createGain();
        singer.buffer=ctx.createBuffer(1,mine.samples.length,RATE);
        singer.buffer.getChannelData(0).set(mine.samples);
        voice.gain.value=mine.gain;
        singer.connect(voice).connect(ctx.destination);singer.start(when);
      }
      music.onended=()=>{if(sound.current===ctx)stop()};
      music.start(when,start,length);
    }catch{
      if(!ctx||sound.current===ctx){stop();setStatus("这句暂时无法播放，请再点一次。")}
    }
  }

  function select(line:number){
    if(action.current||line<0||line>=cues.length)return;
    commit({line});
    void play("guide",windows.get(line)??cues[line]);
  }

  async function start(mode:NonNullable<typeof busy>,file?:File){
    if(action.current)return;
    listen();
    const ctrl=new AbortController(),signal=ctrl.signal;
    action.current=ctrl;callback.current(true);setBusy(mode);
    let key="";
    const input={device:"",bypass,expectedHardware:mode==="calibrate"?"":hardware,
      onHardware:(k:string)=>{key=k},onDevices:()=>{}};
    try{
      if(mode==="save"){
        setStatus("正在把你的声音放回伴奏…");
        const bed=await backing(bedUrl,signal);
        signal.throwIfAborted();
        setMix(exportPractice(bed,takes));
        setStatus(takes.size<cues.length?"还没录的部分只保留伴奏。":"已把每句试唱连在一起。");
        return;
      }
      if(mode==="calibrate"){
        setStatus("打开扬声器，让麦克风听到三声提示音。");
        const result=await calibrateInput(input,signal);
        signal.throwIfAborted();setHardware(key);setOffset(result.offsetMs);
        setStatus("已校准 "+result.offsetMs+" 毫秒。");return;
      }
      if(mode==="whole"||mode==="chorus"||mode==="import"){
        const from=mode==="chorus"?Math.round(offsetSec*RATE):0;
        const length=Math.floor((mode==="chorus"?Math.min(30,duration-offsetSec):duration-.055)*RATE);
        setStatus(file?"正在读取干声…":"正在准备麦克风…");setClock(from/RATE);
        const raw=file?await importWindow(file,length,0,0,signal):
          await recordWindow(input,signal,{url:bedUrl,start:from/RATE,frames:length,offsetMs:offset,onLevel:()=>{},
            onClock:t=>{setClock(from/RATE+t);setStatus(t<0?"预备 "+Math.ceil(-t):"录唱中　"+Math.max(0,Math.ceil(length/RATE-t))+" 秒")}});
        signal.throwIfAborted();
        const updated=new Map(takes);
        let added=0;
        const range=cues.map((c,i)=>windows.get(i)??c);
        range.forEach((c,i)=>{
          if(mode==="chorus"&&(cues[i].section!=="chorus"||c.start<from/RATE-.35||c.end>(from+length)/RATE+.35))return;
          const targetStart=Math.max(from,Math.round(RATE*c.start));
          const targetEnd=Math.min(from+length,Math.round(RATE*c.end));
          if(targetEnd-targetStart<.2*RATE)return;
          if(Array.from(updated).some(([n,t])=>n!==i&&(n<i?t.start+t.samples.length>targetStart:t.start<targetEnd)))return;
          const part=raw.slice(targetStart-from,targetEnd-from);
          try{updated.set(i,prepareTake(targetStart,part));added++}catch{/* Never overwrite a saved take with silence. */}
        });
        if(!added)throw Error("没有录到完整的歌词，请逐句补录。");
        const nextLine=cues.findIndex((_,i)=>!updated.has(i));
        commit({takes:updated,line:nextLine<0?0:nextLine});
        setStatus("已保留 "+added+" 句。"+(nextLine<0?"现在可以逐句选择唱法。":"还可以继续录剩下的歌词。"));
        setRisk(false);setMix("");return;
      }
      const sample=Math.round(bounds.start*RATE);
      const frames=Math.round(Math.min(bounds.end,endLimit)*RATE)-sample;
      if(frames<=0)throw Error("这句超出了伴奏长度，请调整开始位置。");
      setStatus("正在准备麦克风…");
      const raw=await recordWindow(input,signal,{url:bedUrl,start:sample/RATE,frames,offsetMs:offset,onLevel:()=>{},
        onClock:t=>setStatus(t<0?"预备 "+Math.min(2,Math.ceil(-t)):"录唱中　"+Math.max(0,Math.ceil(frames/RATE-t))+" 秒")});
      signal.throwIfAborted();
      const next=prepareTake(sample,raw);
      commit({takes:new Map(takes).set(index,next)});
      setStatus("录好了。听听自己，再决定要不要重唱。");
      setMix("");setRisk(false);
    }catch(e){
      if(key&&hardware&&key!==hardware){setHardware("");setOffset(0)}
      if(e instanceof BluetoothRisk){
        setRisk(true);setStatus("蓝牙耳机的通话模式可能降到 8 kHz 单声道，并产生明显延迟。建议用内置麦克风和有线耳机。");
      }else setStatus(signal.aborted?"已取消。":e instanceof Error?e.message:"请允许麦克风后重试。");
    }finally{
      if(action.current===ctrl){action.current=null;callback.current(false);setBusy(null)}
    }
  }

  const previous=windows.get(index-1)??cues[index-1];
  const next=windows.get(index+1)??cues[index+1];
  let earliest=Math.max(0,line.start-3),latest=Math.min(endLimit,line.end+3);
  if(previous)earliest=Math.max(earliest,previous.start+.3);
  if(next)latest=Math.min(latest,next.end-.3);
  for(const [n,t] of takes){
    if(n<index)earliest=Math.max(earliest,(t.start+t.samples.length)/RATE);
    if(n>index)latest=Math.min(latest,t.start/RATE);
  }
  function nudge(edge:"start"|"end",delta:number){
    stop();
    const low=edge==="start"?earliest:bounds.start+.3;
    const high=edge==="start"?bounds.end-.3:latest;
    const value=Math.max(low,Math.min(high,bounds[edge]+delta));
    const adjusted=new Map(windows).set(index,{...bounds,[edge]:value});
    // Share a moved boundary with its neighbour. A saved take never shifts.
    if(edge==="start"&&previous&&value<previous.end)adjusted.set(index-1,{...previous,end:value});
    if(edge==="end"&&next&&value>next.start)adjusted.set(index+1,{...next,start:value});
    commit({windows:adjusted});
    setStatus(Math.abs(value-bounds[edge])<.001?"已到可调边界。":mine?"新范围用于试听和重录，已录内容暂时保留。":"");
  }
  const locked=!!busy||!hydrated;
  const continuous=busy==="whole"||busy==="chorus";
  const now=continuous?cues.find(c=>c.end>=clock):null;
  const [replace,setReplace]=useState<"chorus"|"whole"|null>(null);
  function begin(mode:"chorus"|"whole"){
    if(takes.size&&replace!==mode){setReplace(mode);return}
    setReplace(null);void start(mode);
  }
  if(!hydrated)return <p role="status">正在恢复录音…</p>;
  return <section ref={top} aria-label="逐句练唱" className={css.lesson}>
    <div className={css.heading}>
      <h3>录下你的声音</h3>
      <span>已录 {takes.size} / {cues.length} 句</span>
    </div>
    <div className={css.ticks} aria-hidden>
      {cues.map((_,i)=><i key={i} data-here={i===index} data-done={takes.has(i)}/>)}
    </div>
    {!busy&&<div className={css.modes}>
      {replace?<><span>新录音会替换{replace==="whole"?"整首":"这段副歌"}中已录的句子。</span>
        <button type="button" onClick={()=>begin(replace)}>继续录制</button>
        <button type="button" onClick={()=>setReplace(null)}>取消</button></>:<>
        <button type="button" onClick={()=>begin("whole")}>整首录唱</button>
        <button type="button" onClick={()=>begin("chorus")}>录 30 秒副歌</button>
        <label>导入干声<input type="file" accept="audio/*" aria-label="导入整首干声" onChange={e=>{
          const f=e.currentTarget.files?.[0];e.currentTarget.value="";
          if(f&&(!takes.size||window.confirm("导入整首干声会更新已录的句子，继续吗？")))void start("import",f);
        }}/></label>
      </>}
    </div>}
    <div className={css.pick}>
      <span>{section(line.section)}　第 {index+1} 句　{fmt(bounds.start)} <Icon name="down" size={14}/></span>
      <select aria-label="选择练唱歌词" value={index} disabled={locked} onChange={e=>select(Number(e.target.value))}>
        {cues.map((c,i)=><option value={i} key={i}>{takes.has(i)?"✓ ":""}{i+1}　{c.text}</option>)}
      </select>
    </div>
    <div className={css.paper}>
      <button type="button" aria-label="上一句" disabled={locked||!index} onClick={()=>select(index-1)}><Icon name="back"/></button>
      <button className={css.words} type="button" disabled={locked} onClick={()=>void play("guide")}>{continuous?now?.text||"尾奏":line.text}</button>
      <button type="button" aria-label="下一句" disabled={locked||index===cues.length-1} onClick={()=>select(index+1)}><Icon name="back"/></button>
    </div>
    <div className={css.controls}>
      {busy?<button className={css.record} type="button" onClick={()=>action.current?.abort()}>
        {busy==="record"||continuous?"取消录音":busy==="calibrate"?"取消校准":"取消合成"}</button>:<>
        <button type="button" onClick={()=>playing==="guide"?stop():void play("guide")}>
          <Icon name={playing==="guide"?"pause":"play"} size={14}/>{playing==="guide"?"停止示范":"听示范"}</button>
        <button type="button" className={css.record} onClick={()=>void start("record")}>
          <Icon name="mic" size={17}/>{mine?"重录这句":"录这一句"}</button>
        {mine&&<button type="button" onClick={()=>playing==="mine"?stop():void play("mine")}>
          <Icon name={playing==="mine"?"pause":"play"} size={14}/>{playing==="mine"?"停止回听":"听我唱"}</button>}
      </>}
    </div>
    <p className={css.message} role="status">{status||"戴好耳机，听两声提示后跟着伴奏唱。"}</p>
    {risk&&!bypass&&!busy&&<button className={css.link} type="button" onClick={()=>{setBypass(true);setStatus("可以重新开始录唱。")}}>仍使用当前设备</button>}
    <details className={css.settings}>
      <summary>{approximate?"分句为估算，可微调起止和延迟":"调整起止与录音延迟"}</summary>
      {(["start","end"] as const).map(edge=><div key={edge}>
        <span>{edge==="start"?"开始":"结束"}　{bounds[edge].toFixed(1)} 秒</span>
        <button type="button" disabled={locked} onClick={()=>nudge(edge,-.2)}>早 0.2 秒</button>
        <button type="button" disabled={locked} onClick={()=>nudge(edge,.2)}>晚 0.2 秒</button>
      </div>)}
      <div><span>延迟　{offset} 毫秒</span><button type="button" disabled={locked} onClick={()=>void start("calibrate")}>延迟校准</button></div>
    </details>
    <p className={css.privacy}>{storageIssue?"浏览器没有保存草稿，请不要刷新。":"录音草稿保存在此浏览器。选段会发送至工作台处理，不提交给生成模型。"}</p>
    <TakeReview id={id} title={title} cues={cues} ticket={ticket} takes={takes} locked={locked}
      onBusy={onBusy} stop={listen} onRemake={i=>{select(i);top.current?.scrollIntoView({block:"start",behavior:"smooth"})}}/>
    {takes.size>0&&<div className={css.export}>
      {mix?<><audio controls={!locked} src={mix} onPlay={e=>exclusivePlayback(e.currentTarget)}/>
        <a download={title+"-逐句试唱.wav"} href={mix}>保存试唱 WAV</a></>:
        <button className={css.link} type="button" disabled={locked} onClick={()=>void start("save")}>合成我的试唱</button>}

    </div>}
  </section>;
}
