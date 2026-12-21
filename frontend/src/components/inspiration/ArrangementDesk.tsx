"use client";
import {useEffect,useRef,useState} from "react";
import type {ListenRequest,SungLine} from "@/types/studio";
import {exclusivePlayback} from "@/lib/inspiration";
import {Icon} from "../StudioArt";
import {SingAlong} from "./SingAlong";
import css from "./Songwriting.module.css";

type Side="A"|"B";
type Take={id:string;duration:number;offset:number};
type Job=Take&{phase:string;detail?:string};
type Props={ticket:string;score:ListenRequest;title:string;lines:SungLine[];length:number;onPosition:(t:number)=>void};
const url="/api/v1/inspiration/arrangement";
const labels:Record<string,string>={preparing:"正在整理器乐小样",interpreting:"正在理解修改意图",arranging:"乐队编曲中",checking:"正在检查人声",mixing:"正在混音",ready:"正在载入试听"};
const stamp=(s:number)=>Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0");

export function ArrangementDesk({ticket,score,title,lines,length,onPosition}:Props){
  const [history,setHistory]=useState<Record<Side,Take[]>>({A:[],B:[]});
  const [side,setSide]=useState<Side>("A");
  const [before,setBefore]=useState(false);
  const stack=history[side],take=stack[stack.length-(before?2:1)];
  const [full,setFull]=useState(false);
  const [src,setSrc]=useState("");
  const [phase,setPhase]=useState("");
  const [error,setError]=useState("");
  const [reload,setReload]=useState(0);
  const [loadError,setLoadError]=useState(false);
  const [playing,setPlaying]=useState(false);
  const [time,setTime]=useState(0);
  const [editing,setEditing]=useState(false);
  const [at,setAt]=useState(0);
  const [idea,setIdea]=useState("");
  const task=useRef<AbortController|null>(null),audio=useRef<HTMLAudioElement>(null);
  const pendingTime=useRef(0);
  const duration=full&&take?take.duration:30;
  const offset=full?0:take?.offset||0;
  const [recording,setRecording]=useState(false);
  const locked=!!phase||recording;
  const headers={"X-Arrangement-Pass":ticket};
  const wallTime=full&&take?time-take.offset+length-30:time+length-30;
  const lyric=lines.filter(l=>l.slots[0]<=wallTime).at(-1);
  useEffect(()=>()=>task.current?.abort(),[]);
  useEffect(()=>{
    setPlaying(false);setSrc("");setLoadError(false);
    if(!take)return;
    const ctrl=new AbortController();
    let local="";
    void fetch(url+"?audio=1&id="+take.id+"&full="+Number(full),{headers,signal:ctrl.signal,cache:"no-store"})
      .then(async r=>{
        if(!r.ok||!r.headers.get("Content-Type")?.startsWith("audio/"))throw Error();
        const blob=await r.blob();
        if(!ctrl.signal.aborted){local=URL.createObjectURL(blob);setSrc(local)}
      }).catch(()=>{if(!ctrl.signal.aborted)setLoadError(true)});
    return ()=>{ctrl.abort();if(local)URL.revokeObjectURL(local)};
  },[take?.id,full,reload,ticket]);

  async function run(next:Side,action?:"edit"|"extend"){
    if(task.current||recording)return;
    const ctrl=new AbortController();task.current=ctrl;const signal=ctrl.signal;
    document.querySelectorAll("audio").forEach(el=>el.pause());
    setPhase("preparing");setError("");
    const start=take?Math.max(1,Math.min(Math.floor(take.duration)-9,Math.round(at+offset))):0;
    try{
      async function call(path:string,body?:unknown):Promise<Job>{
        const r=await fetch(path,{headers:{...headers,"Content-Type":"application/json"},method:body?"POST":"GET",
          body:body?JSON.stringify(body):undefined,signal,cache:"no-store"});
        const data=await r.json();
        if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"暂时未能读取编曲，请稍后重试。");
        return data;
      }
      let job=await call(url+(action?"/change":""),action?{base:take.id,action,start,idea}:{...score,take:next});
      let retry=0;
      while(job.phase!=="ready"){
        if(job.phase==="failed")throw Error(job.detail||"编曲未完成，请重试。");
        setPhase(job.phase);
        await new Promise(resolve=>setTimeout(resolve,1700));
        signal.throwIfAborted();
        try{job=await call(url+"?id="+job.id);retry=0}catch(e){
          if(signal.aborted||++retry>5)throw e;
          setPhase("reconnect");
        }
      }
      if(signal.aborted)return;
      pendingTime.current=action==="edit"?Math.max(0,start-offset-1.2):0;
      setTime(pendingTime.current);
      setHistory(old=>({...old,[next]:[...old[next],job]}));setSide(next);setBefore(false);
      if(action!=="edit")setFull(action==="extend");
      setIdea("");setEditing(false);
    }catch(e){if(!signal.aborted)setError(e instanceof Error?e.message:"与工作台的连接中断，请稍后重试。")}
    finally{if(!signal.aborted)setPhase("");task.current=null}
  }
  function switchTo(next:Side,old=false){
    audio.current?.pause();pendingTime.current=next===side?time:(full?0:time);
    setBefore(old);setSide(next);setEditing(false);setError("");
  }
  async function toggle(){
    const current=audio.current;
    if(!current)return;
    if(!current.paused){current.pause();return}
    exclusivePlayback(current);
    try{await current.play()}catch{setError("请再点一次试听。")}
  }
  return <section className={css.arrange} aria-label="乐队编曲">
    <div className={css.arrangeHead}><div><small>03　/　Lyria 4</small>
      <h3>{take?"听你的编曲":"给这段旋律配器"}</h3></div>
      {take&&<div className={css.tabs}>
        {(["A","B"] as const).map(v=>history[v].length>0&&<button type="button" key={v} disabled={locked}
          aria-pressed={side===v} onClick={()=>{if(side!==v)switchTo(v)}}>版本 {v}</button>)}
      </div>}
    </div>
    {!take&&!phase&&<>
      <p className={css.note}>按手稿音符编一版纯音乐。仅发送器乐小样和编曲说明，原声留在本机。</p>
      <button type="button" className={css.primary} onClick={()=>void run("A")}><Icon name="sparkle" size={16}/>用这段旋律编曲</button>
    </>}
    {phase&&<div role="status" className={css.rendering}>{labels[phase]||"正在重新连接"}…<span>可以留在这一页等候，无需重复提交。</span></div>}
    {take&&<>
      <div className={css.arrangeHead}>
        <button type="button" className={css.primary} disabled={locked||!src||loadError} onClick={()=>void toggle()}>
          <Icon name={playing?"pause":"play"} size={16}/>{playing?"暂停编曲":full?"听完整版本":"试听 30 秒"}
        </button>
        <button type="button" disabled={locked} className={css.linkBtn} onClick={()=>{
          audio.current?.pause();setEditing(false);pendingTime.current=0;setTime(0);setFull(!full)
        }}>{full?"回到 30 秒":"完整音频 · "+stamp(take.duration)}</button>
      </div>
      {src&&<audio ref={audio} key={"player:"+src} data-arrangement="" src={src} preload="auto"
        onLoadedMetadata={e=>{const t=Math.max(0,Math.min(duration-.1,pendingTime.current));if(t>0)e.currentTarget.currentTime=t;setTime(t)}}
        onTimeUpdate={e=>{const t=e.currentTarget.currentTime;setTime(t);if(!e.currentTarget.paused)onPosition(t+offset-take.offset+length-30)}}
        onPlaying={()=>setPlaying(true)} onPause={()=>setPlaying(false)} onEnded={()=>{pendingTime.current=0;setTime(0);setPlaying(false)}}
        onError={()=>setLoadError(true)}/>}
      {loadError&&<button type="button" onClick={()=>setReload(i=>i+1)}>重新载入音频</button>}
      <div className={css.seek}><time>{stamp(time)}</time>
        <input type="range" aria-label="编曲播放位置" value={Math.min(time,duration)} min={0} max={duration} step=".01"
          disabled={!src||locked} onChange={e=>{const t=Number(e.target.value);if(audio.current)audio.current.currentTime=t;setTime(t)}}/>
        <time>{stamp(duration)}</time>
      </div>
      <div className={css.follow}>{wallTime>=0&&wallTime<length&&lyric?lyric.text:"器乐间奏"}</div>
      <div className={css.changes}>
        {!before&&<button type="button" disabled={locked} onClick={()=>{
          audio.current?.pause();setAt(Math.max(full?1:0,Math.min(Math.floor(duration)-9,Math.floor(time)-2)));
          setEditing(v=>!v);
        }}>{editing?"收起修改":"这里想改"}</button>}
        {stack.length>1&&<>
          <button type="button" disabled={locked} onClick={()=>switchTo(side,!before)}>{before?"听修改后":"听修改前"}</button>
          <button type="button" disabled={locked} onClick={()=>{switchTo(side);setHistory(old=>({...old,[side]:old[side].slice(0,-1)}))}}>撤销</button>
        </>}
        {!history.B.length&&<button type="button" disabled={locked} onClick={()=>void run("B")}>再编一版 B</button>}
      </div>
      {editing&&<div className={css.revise}>
        <span>修改 {stamp(at)} – {stamp(at+8)}</span>
        <input type="range" aria-label="修改起点" min={full?1:0} max={Math.floor(duration)-9} value={at}
          onChange={e=>setAt(Number(e.target.value))}/>
        <div className={css.changes}>{["突出木吉他","暂时收掉鼓","情绪往上推","多留一点空白"].map(v=>
          <button type="button" key={v} aria-pressed={idea===v} onClick={()=>setIdea(v)}>{v}</button>)}</div>
        <textarea aria-label="修改要求" rows={2} maxLength={150} value={idea}
          placeholder="写下想法，或用手机键盘的麦克风口述" onChange={e=>setIdea(e.target.value)}/>
        <button type="button" disabled={locked||!idea.trim()} className={css.primary} onClick={()=>void run(side,"edit")}>只改这八秒</button>
      </div>}
      {!before&&<div className={css.arrangeHead}>
        {take.duration<125&&<button className={css.linkBtn} disabled={locked} type="button" onClick={()=>void run(side,"extend")}>选定这版，扩成全曲</button>}
        {src&&<a href={src} download={title+"-"+side+(full?"-完整":"-试听")+".m4a"}>保存音频</a>}
      </div>}
      {src&&!before&&!phase&&<SingAlong key={"record:"+src} src={src} title={title} duration={duration} busy={setRecording}/>}
    </>}
    <p className={css.note}>每次新编、局部修改或扩曲约 US$0.10。重听和切换不扣费。</p>
    {error&&<p role="alert">{error}</p>}
  </section>
}
