"use client";
import {useEffect,useRef,useState} from "react";
import {local,choices,choiceKey,type Pair,type Pick,type Take} from "@/lib/local-finish";
import {exclusivePlayback} from "@/lib/inspiration";
import type {Cue} from "@/lib/vocal-studio";
import {Icon} from "../StudioArt";
import css from "./TakeReview.module.css";

type Props={id:string;title:string;cues:Cue[];ticket:string;takes:Map<number,Take>;locked:boolean;
  stop:()=>void;onRemake:(line:number)=>void;onBusy:(v:boolean)=>void};
type Ready={take:Take;pair?:Pair;error?:string};
type Preview={index:number;tuned:boolean};
const message=(e:unknown)=>e instanceof Error&&!(e instanceof TypeError)?e.message:"暂时连不上本机，请检查 Wi-Fi。";

export function TakeReview({id,title,cues,ticket,takes,locked,stop,onRemake,onBusy}:Props) {
  const [ready,setReady]=useState<Record<number,Ready>>({});
  const [saved,setSaved]=useState(()=>choices(id));
  const [pass,setPass]=useState(0);
  const [playing,setPlaying]=useState<Preview|null>(null);
  const [working,setWorking]=useState(false),[result,setResult]=useState("");
  const [issue,setIssue]=useState("");
  const active=useRef<{ctx:AudioContext;task:AbortController}|null>(null);
  const final=useRef<AbortController|null>(null);
  const player=useRef<HTMLAudioElement>(null);
  const cache=useRef(new WeakMap<Take,Pair>());
  const previous=useRef(takes);
  function halt(){
    const old=active.current;
    if(old){
      active.current=null;old.task.abort();
      if(old.ctx.state!=="closed")void old.ctx.close().catch(()=>{});
    }
    setPlaying(null);
  }
  useEffect(()=>{
    const pause=()=>{if(active.current)halt()};
    const hide=()=>{if(document.hidden)pause()};
    document.addEventListener("play",pause,true);document.addEventListener("visibilitychange",hide);
    return ()=>{document.removeEventListener("play",pause,true);document.removeEventListener("visibilitychange",hide);
      pause();final.current?.abort();if(final.current)onBusy(false)};
  },[onBusy]);
  useEffect(()=>{if(locked)halt()},[locked]);
  useEffect(()=>()=>{if(result)URL.revokeObjectURL(result)},[result]);
  useEffect(()=>{
    if(previous.current!==takes){halt();setResult("");setIssue("");previous.current=takes}
    const task=new AbortController();
    async function prepare(){
      for(const [index,take] of takes){
        if(task.signal.aborted)return;
        let pair=cache.current.get(take);
        if(pair)continue;
        try{
          const url="line?song="+id+"&index="+index+"&start="+take.start;
          const r=await local(ticket,url,task.signal,new Blob([take.samples]));
          const value:Pair=await r.json();
          if(task.signal.aborted)return;
          cache.current.set(take,value);
          setReady(old=>({...old,[index]:{pair:value,take}}));
        }catch(e){
          if(!task.signal.aborted)setReady(old=>({...old,[index]:{take,error:message(e)}}));
        }
      }
    }
    void prepare();
    return ()=>task.abort();
  },[id,ticket,takes,pass]);
  const pairFor=(i:number)=>ready[i]?.take===takes.get(i)?ready[i]?.pair:undefined;
  function pick(i:number):Pick|undefined{
    const pair=pairFor(i);
    if(!pair)return;
    return {clip:pair.clip,tuned:saved[i]?.clip===pair.clip?saved[i].tuned:pair.corrected};
  }
  const completed=cues.filter((_,i)=>pick(i)).length;
  const done=completed===cues.length;
  const failed=Object.values(ready).some(r=>r.error&&Array.from(takes.values()).includes(r.take));
  function retry(){
    cache.current=new WeakMap();setReady({});setIssue("");setPass(n=>n+1);
  }
  async function audition(index:number,tuned:boolean){
    const pair=pairFor(index);
    if(!pair||working||locked)return;
    if(playing?.index===index&&playing.tuned===tuned){halt();return}
    stop();halt();setIssue("");
    if(pick(index)?.tuned!==tuned)setResult("");
    const next={...saved,[index]:{clip:pair.clip,tuned}};
    setSaved(next);
    try{localStorage.setItem(choiceKey(id),JSON.stringify(next))}catch{setIssue("选择只会保留到离开本页。")}
    const task=new AbortController();
    try{
      const ctx=new AudioContext();active.current={ctx,task};setPlaying({index,tuned});
      await ctx.resume();
      const r=await local(ticket,"line?clip="+pair.clip+"&tuned="+tuned,task.signal);
      const buffer=await ctx.decodeAudioData(await r.arrayBuffer());
      if(task.signal.aborted)return;
      const node=ctx.createBufferSource();node.buffer=buffer;node.loop=true;node.connect(ctx.destination);node.start();
      if(!pair.corrected&&tuned)setIssue("这句没有需要轻修的稳定音，已保留原来的唱法。");
    }catch(e){if(!task.signal.aborted){halt();setIssue(message(e))}}
  }
  async function finish(){
    if(!done||locked||final.current)return;
    halt();stop();setIssue("");onBusy(true);setWorking(true);
    const task=new AbortController();final.current=task;
    try{
      const r=await local(ticket,"master",task.signal,JSON.stringify({song:id,picks:cues.map((_,i)=>pick(i))}));
      const audio=await r.blob();task.signal.throwIfAborted();
      setResult(URL.createObjectURL(audio));
    }catch(e){if(!task.signal.aborted)setIssue(message(e))}
    finally{if(!task.signal.aborted){final.current=null;onBusy(false);setWorking(false)}}
  }
  useEffect(()=>{if(result)player.current?.scrollIntoView({block:"center",behavior:"smooth"})},[result]);
  if(!takes.size)return null;
  return <section className={css.review} aria-label="逐句选择">
    <header><h3>留下喜欢的唱法</h3><small>{completed} / {cues.length} 句</small></header>
    <p>点「原唱」或「修音」循环试听，再点一次停止。选择会自动保留。</p>
    <div className={css.scroll}>
      {cues.map((cue,i)=>{
        const choice=pick(i),recorded=takes.has(i);
        const error=ready[i]?.take===takes.get(i)?ready[i]?.error:"";
        return <div className={css.row} data-playing={playing?.index===i} key={i}>
          <button className={css.lyric} type="button" disabled={locked||working} aria-label={"去录第 "+(i+1)+" 句"} onClick={()=>{halt();onRemake(i)}}>
            <small>{String(i+1).padStart(2,"0")}</small><span>{cue.text}</span>
          </button>
          {choice?<div className={css.options} role="group" aria-label={"第 "+(i+1)+" 句"}>
            {[false,true].map(tuned=><button type="button" key={String(tuned)} disabled={locked||working}
              aria-pressed={choice.tuned===tuned} onClick={()=>void audition(i,tuned)}>
              {playing?.index===i&&playing.tuned===tuned&&<Icon name="pause" size={10}/>}{tuned?"修音":"原唱"}
            </button>)}
          </div>:recorded&&!error?<small role="status">正在整理</small>:
            <button className={css.redo} disabled={locked||working} type="button" onClick={()=>{halt();onRemake(i)}}>{error?"补录":"去录"}</button>}
          {error&&<p role="alert">{error}</p>}
        </div>;
      })}
    </div>
    {playing&&<button type="button" className={css.stop} onClick={halt}>停止循环 · 第 {playing.index+1} 句</button>}
    {issue&&<p role="status">{issue}</p>}
    {(failed||issue.includes("重新整理"))&&<button type="button" className={css.stop} onClick={retry}>重新整理录音</button>}
    {result?<div className={css.finished}>
      <strong>你的成品已就绪</strong>
      <audio controls src={result} ref={player} onPlay={e=>exclusivePlayback(e.currentTarget)}/>
      <a download={title+"-我的演唱.wav"} href={result}><Icon name="down" size={16}/>保存成品 WAV</a>
    </div>:<button className={css.finish} type="button" disabled={!done||working||locked} onClick={()=>void finish()}>
      {working?"正在制作成品…":done?"一键生成成品":takes.size===cues.length?failed?"请先补录标记的句子":"正在整理录音…":"还有 "+(cues.length-takes.size)+" 句没录"}</button>}
  </section>
}
