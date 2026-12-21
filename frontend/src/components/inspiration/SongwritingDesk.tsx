"use client";
import { useEffect, useRef, useState } from "react";
import type { ReferenceQuery, SongRequest, SongSketch } from "@/types/studio";
import type { Instrument } from "@/lib/melody-audit";
import { api } from "@/lib/api-client";
import { Art, Icon } from "../StudioArt";
import { LeadSheet } from "./SongwritingSheet";
import css from "./Songwriting.module.css";

const ideas=[
  ["末班车","末班车开走了，我一个人坐在站台，手里的两杯豆浆还热着。",2],
  ["外婆的橘子","小时候外婆总坐在院子里剥橘子，放学回家，书包里就多了一瓣。",8],
] as const;

// The private phone pass is separate from any provider credential. Strip it from the address bar.
export function useWriterTicket(){
  const [value,setValue]=useState("");
  useEffect(()=>{
    const field="soulcomposer.writer";
    const params=new URLSearchParams(location.hash.slice(1));
    const arrangement=params.get("arrange")||"";
    const raw=/^[\w-]{32}$/.test(arrangement)?"studio."+arrangement:params.get("write")??"";
    if(/^(?:studio\.)?[\w-]{32}$/.test(raw)){
      setValue(raw);
      try{sessionStorage.setItem(field,raw)}catch{}
      history.replaceState(history.state,"",location.pathname+location.search);
    }else{
      try{setValue(sessionStorage.getItem(field)||"")}catch{}
    }
  },[]);
  return value;
}

type Props={ticket:string; reference:ReferenceQuery;focus:string;instrument:Instrument;ready:boolean};
type Work={song:SongSketch; request:SongRequest;instrument:Instrument};
export function SongwritingDesk({ticket,reference,focus,instrument,ready}:Props){
  const [mode,setMode]=useState<SongRequest["mode"]>("story");
  const [texts,setTexts]=useState({story:"",original:""});
  const [engine,setEngine]=useState<"gemini"|"claude"|"local"|"loading"|"offline">(ticket?"loading":"local");
  const [refresh,setRefresh]=useState(0);
  const [busy,setBusy]=useState(false);
  const [work,setWork]=useState<Work|null>(null);
  const [error,setError]=useState("");
  const task=useRef<AbortController|null>(null);
  const sheet=useRef<HTMLDivElement>(null);
  const story=texts[mode];
  const rows=story.trim().split(/\n/).filter(v=>v.trim());
  const verbatim=mode==="original"||(rows.length>=4&&rows.length<=8&&rows.every(r=>r.trim().length<=18));
  const unavailable=engine==="offline"||engine==="loading";
  useEffect(()=>{
    if(ticket.startsWith("studio.")){setEngine("claude");return}
    if(!ticket){setEngine("local");return}
    const ctrl=new AbortController();
    setEngine("loading");
    void api.writer(ticket,ctrl.signal).then(r=>{
      if(!ctrl.signal.aborted)setEngine(r.gemini?"gemini":"offline");
    }).catch(()=>{if(!ctrl.signal.aborted)setEngine("offline")});
    return ()=>ctrl.abort();
  },[ticket,refresh]);
  useEffect(()=>()=>task.current?.abort(),[]);
  useEffect(()=>{
    if(!work)return;
    const frame=requestAnimationFrame(()=>sheet.current?.scrollIntoView({block:"start",behavior:"instant"}));
    return ()=>cancelAnimationFrame(frame);
  },[work]);

  async function write(){
    if(busy||!ready||engine==="loading"||engine==="offline")return;
    if(verbatim&&(rows.length<4||rows.length>8)){setError("请写 4–8 行原词，最后四行作为副歌。");return}
    if(story.trim().length<2){setError("写两句故事，或点上面的示例试试。");return}
    setBusy(true);setError("");
    document.querySelectorAll("audio").forEach(a=>a.pause());
    const controller=new AbortController();
    task.current=controller;
    const request:SongRequest={reference,focus,story:story.trim(),mode:verbatim?"original":"story",engine};
    try{
      const song=await api.writeSong(request,ticket,controller.signal);
      if(!controller.signal.aborted)setWork({song,request,instrument});
    }catch(e){
      if(!controller.signal.aborted)setError(e instanceof Error?e.message:"暂时无法写歌，素材仍然保留。");
    }finally{
      if(task.current===controller)setBusy(false);
    }
  }
  return <section className={css.work} aria-label="词曲手稿">
    <div className={css.entry}>
      <div className={css.entryHead}>
        <div><small>02　/　词曲手稿</small><h2>给这段旋律填词</h2></div>
        <div role="group" aria-label="素材类型" className={css.tabs}>
          {(["story","original"] as const).map(id=><button type="button" key={id} aria-pressed={id===mode}
            disabled={busy} onClick={()=>{setMode(id);setError("")}}>{id==="story"?"故事片段":"我的原词"}</button>)}
        </div>
      </div>
      <textarea aria-label="创作素材" disabled={busy} maxLength={600} rows={mode==="story"?4:7} value={story}
        placeholder={mode==="story"?"写下一个忘不掉的画面。那天下了雨，你在等谁？":"每行一句，写 4–8 行。最后四句作为副歌。"}
        onChange={e=>{setTexts({...texts,[mode]:e.target.value});setError("")}}/>
      {verbatim?<p className={css.note}>保留原词 · 每句 2–14 个汉字，最后四行作为副歌。</p>:
        <div className={css.ideas}>
          <span>试试</span>{ideas.map(([label,text,index])=><button type="button" key={label} disabled={busy}
            onClick={()=>{setTexts({...texts,story:text});setError("")}}><i><Art index={index}/></i>{label}</button>)}
        </div>}
      <div className={css.write}>
        <div className={css.note}>{engine==="claude"?"Claude 按旋律写词，发送文字和乐句特征，使用 Kilo 额度。":engine==="gemini"?"Gemini 写词并选择旋律走向。仅发送文字和音乐特征，点击生成会使用 API 额度。":
          engine==="loading"?"正在确认本机连接…":engine==="offline"?"未连接 Gemini。在 Mac 完成输入后，点此重新检查。":"本地规则试写 · 不调用云端模型。"}
          {engine==="offline"&&<button type="button" onClick={()=>setRefresh(v=>v+1)}>检查连接</button>}
        </div>
        <button type="button" className={css.primary} disabled={!ready||busy||unavailable} onClick={()=>void write()}>
          <Icon name="sparkle" size={17}/>{busy?"正在写词配曲…":work?"重新写一稿":"生成词曲手稿"}
        </button>
      </div>
      {work&&<p className={css.note}>重写会替换这一稿。如需保留，先点下方「保存手稿」。</p>}
      {!ready&&<p role="status">正在确认新的旋律和基调。请先完成上方的旋律分析。</p>}
      {error&&<p role="alert">{error}</p>}
    </div>
    <div ref={sheet} className={css.anchor}>
      {work&&<LeadSheet key={JSON.stringify([work.song.title,work.song.lyrics,work.song.plan.progression,work.instrument])}
        ticket={ticket.startsWith("studio.")?ticket.slice(7):""} initial={work.song} reference={work.request.reference} focus={work.request.focus||""} initialInstrument={work.instrument}/>}
    </div>
  </section>;
}
