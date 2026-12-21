"use client";
import {useEffect,useRef,useState} from "react";
import {createTake, fetchJob, saveSession, sides, track, type Job, type Score, type Session, type Side, type GenerationStatus} from "@/lib/vocal-studio";
import {exclusivePlayback} from "@/lib/inspiration";
import {LineLesson} from "./LineLesson";

import {Icon} from "../StudioArt";
import sheet from "./Songwriting.module.css";
import css from "./VocalStudio.module.css";

type Take={job?:Job;src?:string;issue?:string};
type Props={busy:(v:boolean)=>void;ticket:string;initial:Session;score?:Score;raw?:string;onBack:()=>void;onProgress?:(s:GenerationStatus)=>void};
const phase:Record<string,string>={preparing:"准备请求",singing:"等待 Lyria 4 返回",separating:"正在分离伴奏",locating:"正在找副歌",ready:"正在载入"};
const clock=(s:number)=>Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0");
const stop=()=>document.querySelectorAll("audio").forEach(el=>el.pause());
function lyricAt(job:Job,time:number,preview=false){
  return job.cues.find(line=>(!preview||line.section==="chorus")&&time>=line.start&&time<line.end)?.text||"";
}

export function VocalPair({busy,ticket,initial,score,raw,onBack,onProgress}:Props){
  const [takes,setTakes]=useState<Record<Side,Take>>({A:{},B:{}});
  const [chosen,setChosen]=useState<Side|null>(null);
  const [active,setActive]=useState<Side|null>(null);
  const [playing,setPlaying]=useState<Side|null>(null);
  const [pos,setPos]=useState(0);
  const [played,setPlayed]=useState<Partial<Record<Side,boolean>>>({});
  const [issue,setIssue]=useState("");
  const [compare,setCompare]=useState(false);
  const [locked,setLocked]=useState(false);
  const players=useRef<Partial<Record<Side,HTMLAudioElement|null>>>({});
  const comparison=useRef<HTMLAudioElement>(null);
  const tasks=useRef<Partial<Record<Side,AbortController>>>({});
  const urls=useRef(new Set<string>());
  const ids=useRef({...initial.ids});
  const receipts=useRef<Session["ids"]>({});
  const area=useRef<HTMLElement>(null);
  const full=useRef<HTMLDivElement>(null);
  const {lyrics}=initial;
  const current=active?takes[active].job:null;
  const hasMelody=score?!!score.reference.humming_metadata:takes.A.job?.request?.instrumental_input;
  const progress=sides.map(s=>{
    const take=takes[s];
    return s+" · "+(take.issue?"暂未完成":take.src?"可以试听":phase[take.job?.phase||""]||"正在提交");
  }).join("　");
  useEffect(()=>{
    if(score&&onProgress)onProgress({id:score.research_id,text:progress});
  },[score,progress,onProgress]);
  useEffect(()=>()=>onProgress?.(null),[onProgress]);

  useEffect(()=>{busy(locked);return ()=>busy(false)},[busy,locked]);

  async function load(side:Side,retry=false){
    if(tasks.current[side])return;
    const ctrl=new AbortController(),signal=ctrl.signal;
    tasks.current[side]=ctrl;
    setTakes(old=>({...old,[side]:{}}));
    try{
      const saved=ids.current[side];
      if(!score&&!saved)throw Error("尚未提交这版。");
      let job=saved&&!retry?await fetchJob(ticket,signal,saved):await createTake(ticket,signal,score!,side,receipts.current[side]!);
      signal.throwIfAborted();
      ids.current[side]=job.id;
      saveSession({lyrics,ids:{...receipts.current,...ids.current}});
      let failures=0;
      while(true){
        const result=job;
        setTakes(old=>({...old,[side]:{job:result}}));
        if(job.phase==="failed")throw Error(job.detail||"这版没有完成。");
        if(job.phase==="ready")break;
        await new Promise(resolve=>setTimeout(resolve,1800));
        signal.throwIfAborted();
        try{job=await fetchJob(ticket,signal,job.id);failures=0}
        catch(e){if(++failures>=6||signal.aborted)throw e}
      }
      const src=await track(ticket,signal,job.id,"preview");
      urls.current.add(src);
      setTakes(old=>({...old,[side]:{job,src}}));
    }catch(e){
      if(!signal.aborted)setTakes(old=>({...old,[side]:{...old[side],issue:e instanceof Error?e.message:"连接中断，请稍后重试。"}}));
    }finally{if(tasks.current[side]===ctrl)delete tasks.current[side]}
  }
  useEffect(()=>{
    // No POST during React's mount probe, and no automatic resubmission on a restored session.
    const timer=setTimeout(()=>{
      if(score){
        // A phone may suspend the tab between the paid POST and its response.
        for(const s of sides)receipts.current[s]=Array.from(crypto.getRandomValues(new Uint8Array(32)),n=>n.toString(16).padStart(2,"0")).join("");
        saveSession({lyrics,ids:receipts.current});
      }
      for(const s of sides)if(score||ids.current[s])void load(s);
    },0);
    const cache=urls.current, requests=tasks.current;
    return ()=>{clearTimeout(timer);sides.forEach(s=>requests[s]?.abort());cache.forEach(url=>URL.revokeObjectURL(url));cache.clear()};
    // A mounted pair is a snapshot of exactly one confirmed draft.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[]);
  useEffect(()=>{
    if(chosen)full.current?.scrollIntoView({block:"start",behavior:"instant"});
  },[chosen]);
  async function play(side:Side){
    if(locked)return;
    const el=players.current[side];if(!el)return;
    if(!el.paused){el.pause();return}
    exclusivePlayback(el);
    setIssue("");setActive(side);
    if(el.ended||el.currentTime>29.9||side!==active)el.currentTime=0;
    setPos(el.currentTime);
    try{await el.play()}catch(e){if((e as Error).name!=="AbortError")setIssue("未能播放，点一下再试。")}
  }
  function choose(){
    if(!active||!played[active])return;
    stop();setChosen(active);
    if(chosen===active)full.current?.scrollIntoView({block:"start"});
  }
  return <>
    <section ref={area} className={sheet.sheet+" "+css.pair} aria-label="副歌试听">
      <header className={css.heading}>
        <button type="button" disabled={locked} onClick={()=>{stop();onBack()}}><Icon name="back" size={15}/>{score?"回到词稿":"收起"}</button>
        {raw&&<><audio src={raw} ref={comparison} onPlay={()=>setCompare(true)} onPause={()=>setCompare(false)}/>
          <button type="button" disabled={locked} onClick={()=>{
            const player=comparison.current;if(!player)return;
            if(!player.paused){player.pause();return}
            player.currentTime=0;exclusivePlayback(player);
            void player.play().catch(()=>setIssue("暂时无法播放原声。"))
          }}><Icon name={compare?"pause":"wave"} size={15}/>{compare?"暂停哼唱":"我的哼唱"}</button></>}
      </header>
      <h2>{lyrics.title}</h2>
      {(score||sides.some(s=>takes[s].job?.request))&&<div className={css.dispatch}>
        <strong>03　Lyria 4</strong>
        {score&&<p className={sheet.note} role="status">{progress}</p>}
        {sides.map(side=>{
          const request=takes[side].job?.request;
          if(!request)return null;
          return <details key={side}>
            <summary>{side} 版创作说明{request.instrumental_input?" · 附器乐短句":" · 仅文字"}</summary>
            <p className={sheet.note}>{request.artist}{request.work?"《"+request.work+"》":""}
              {request.character_count?" · 制作提示 "+request.character_count+" 汉字":""}</p>
            {request.notes&&<div>{request.notes}</div>}
          </details>
        })}
      </div>}
      <p className={sheet.note}>先听 30 秒。哪一种唱法更像你？</p>
      <div className={css.duet}>
        {sides.map(s=>{
          const {job,issue,src}=takes[s];
          const on=active===s,now=playing===s;
          return <div key={s} className={css.take} data-selected={on}>
            <button type="button" disabled={!src||locked} aria-label={(now?"暂停 ":"试听 ")+s+" 版"} onClick={()=>void play(s)}>
              <span className={css.record} data-side={s} data-running={now}><b>{s}</b>
                {src&&<i><Icon name={now?"pause":"play"} size={16}/></i>}</span>
              <strong>{hasMelody===undefined?s+" 版":hasMelody?(s==="A"?"顺着哼唱":"自由谱曲"):(s==="A"?"顺着词意":"节奏先行")}</strong>
              <small role="status">{issue?"暂未完成":src?(now?"暂停":played[s]?"再听一次":"听副歌"):!score&&!ids.current[s]?"未提交":phase[job?.phase||""]||"正在准备"}</small>
            </button>
            {src&&<audio data-preview={s} preload="auto" ref={el=>{players.current[s]=el}} src={src}
              onPlaying={()=>{setPlaying(s);setPlayed(old=>({...old,[s]:true}))}}
              onPause={()=>setPlaying(old=>old===s?null:old)}
              onTimeUpdate={e=>{if(on)setPos(e.currentTarget.currentTime)}} onEnded={()=>setPos(30)}/>}
            {issue&&<div role="alert">{issue}
              {(score||job?.phase!=="failed")&&<button className={css.retry} type="button" onClick={()=>void load(s,job?.phase==="failed")}>
                {job?.phase==="failed"?"重试这版 · 或扣费":ids.current[s]?"重新连接":"重试提交"}</button>}
            </div>}
          </div>;
        })}
      </div>
      <p className={css.couplet}>{(current&&lyricAt(current,current.offset+pos,true))||lyrics.chorus[0]}</p>
      {current&&active?<div className={css.wave}>
        <span>{clock(pos)}</span>
        <div><div aria-hidden="true">{current.peaks.map((h,i)=><i key={i} style={{height:Math.max(6,h)+"%"}} data-heard={i/current.peaks.length<pos/30}/>)}</div>
          <input type="range" aria-label="试听进度" value={pos} max={30} step={.05} onChange={e=>{
            const a=players.current[active];if(a){a.currentTime=+e.target.value;setPos(a.currentTime)}
          }}/></div><span>0:30</span>
      </div>:<p className={sheet.note}>{sides.some(s=>takes[s].src)?"轻点唱片试听，随时可以换另一版。":"两版分开制作，先唱好的可以先听。"}</p>}
      {active&&played[active]&&<button type="button" disabled={locked} className={sheet.primary+" "+css.choose} onClick={choose}>
        就唱 {active} 版 <Icon name="arrow" size={16}/></button>}
      {issue&&<p role="alert">{issue}</p>}
    </section>
    <div ref={full} className={sheet.anchor}>{chosen&&takes[chosen].job&&
      <SongRoom key={chosen} job={takes[chosen].job!} title={lyrics.title} ticket={ticket} locked={locked} setLocked={setLocked}
        back={()=>{stop();setChosen(null);area.current?.scrollIntoView({block:"start",behavior:"instant"})}}/>}</div>
  </>;
}

export function SongRoom({job,title,ticket,locked,setLocked,back,backText="再比一比"}:{
  job:Job;title:string;ticket:string;locked:boolean;setLocked:(v:boolean)=>void;back:()=>void;backText?:string
}){
  const [urls,setUrls]=useState<{full:string;bed:string}|null>(null);
  const [music,setMusic]=useState(false);
  const [playing,setPlaying]=useState(false);
  const [time,setTime]=useState(0);
  const [error,setError]=useState("");
  const [retry,setRetry]=useState(0);

  const player=useRef<HTMLAudioElement>(null);
  const seek=useRef(0);
  useEffect(()=>{
    const task=new AbortController(),saved:string[]=[];
    const load=async (kind:"full"|"bed")=>{
      const src=await track(ticket,task.signal,job.id,kind);
      saved.push(src);return src;
    };
    setError("");
    void Promise.all([load("full"),load("bed")]).then(([full,bed])=>{
      if(!task.signal.aborted)setUrls({full,bed})
    }).catch(()=>{if(!task.signal.aborted)setError("暂时无法载入音频，请稍后重试。")});
    return ()=>{task.abort();saved.forEach(url=>URL.revokeObjectURL(url))};
  },[ticket,job.id,retry]);
  const label=music?"伴奏":"演唱";
  return <section className={sheet.sheet+" "+css.room} aria-label="录唱工作台">
    <header className={css.heading}>
      <button type="button" disabled={locked} onClick={back}><Icon name="back" size={15}/>{backText}</button>
      <span>{job.take} 版 · AI 示范</span>
    </header>
    <h2>{title}</h2>
    {urls?<>
      <div className={css.listen}>
        <button type="button" disabled={locked} className={sheet.primary} onClick={()=>{
          const a=player.current;if(!a)return;
          if(!a.paused){a.pause();return}
          exclusivePlayback(a);setError("");
          void a.play().catch(()=>setError("请再点一次播放。"))
        }}><Icon name={playing?"pause":"play"} size={14}/>{playing?"暂停"+label:"听完整"+label}</button>
        <div className={sheet.tabs}>{[false,true].map(value=><button key={String(value)} type="button" disabled={locked} aria-pressed={music===value}
          onClick={()=>{if(value===music)return;seek.current=time;player.current?.pause();setPlaying(false);setMusic(value)}}>
          {value?"纯伴奏":"人声"}</button>)}</div>
      </div>
      <audio data-full key={label} ref={player} src={music?urls.bed:urls.full} preload="auto"
        onLoadedMetadata={e=>{e.currentTarget.currentTime=seek.current}} onTimeUpdate={e=>setTime(e.currentTarget.currentTime)}
        onPlaying={()=>setPlaying(true)} onPause={()=>setPlaying(false)} onEnded={()=>{setTime(0);seek.current=0}}/>
      <div className={sheet.seek}><span>{clock(time)}</span><input type="range" aria-label="整首进度" value={time} min={0} max={job.duration} step={.05} disabled={locked}
        onChange={e=>{const t=+e.target.value;if(player.current)player.current.currentTime=t;setTime(t)}}/><span>{clock(job.duration)}</span></div>
      {playing&&<p className={css.couplet}>{lyricAt(job,time)||"·　·　·"}</p>}
      <LineLesson id={job.id} title={title} fullUrl={urls.full} bedUrl={urls.bed} cues={job.cues}
        ticket={ticket} duration={job.duration} offsetSec={job.offset} approximate={job.approximate}
        onBusy={setLocked} onListen={stop}/>
    </>:!error&&<p className={sheet.note} role="status">正在打开完整演唱和伴奏…</p>}
    {error&&<p role="alert">{error}{!urls&&<button type="button" onClick={()=>setRetry(n=>n+1)}>重新载入</button>}</p>}
  </section>
}
