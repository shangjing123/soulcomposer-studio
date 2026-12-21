"use client";
import {useEffect,useRef,useState} from "react";
import {Icon} from "../StudioArt";
import {AccountGate} from "./AccountGate";
import {ArchiveList} from "./ArchiveList";
import {fetchJob,type Job} from "@/lib/vocal-studio";
import {local,type LibraryItem,type Manuscript} from "@/lib/local-finish";
import {SongRoom} from "./VocalPair";
import sheet from "./Songwriting.module.css";
import css from "./LocalRoom.module.css";

export function LocalRoom(){
  const [,setLocked]=useState(false);
  return <div className={css.wrap}>
    <header className={css.brand}><span><Icon name="wave" size={20}/> 声律工坊</span><small>本地录唱</small></header>
    <AccountGate><SongLibrary ticket="account" busy={setLocked}/></AccountGate>
  </div>;
}


export function SongLibrary({ticket,busy,compact=false,onContinue}:{ticket:string;onContinue?:(item:LibraryItem,draft:Manuscript)=>void;busy:(v:boolean)=>void;compact?:boolean}){
  const [items,setItems]=useState<LibraryItem[]>([]);
  const [expanded,expand]=useState(!compact);
  const [job,setJob]=useState<Job>();
  const [selected,select]=useState<LibraryItem>();
  const [locked,lock]=useState(false);
  const [error,setError]=useState("");
  const [loading,load]=useState(true);
  const [version,retry]=useState(0);
  const head=useRef<HTMLElement>(null);
  useEffect(()=>{busy(locked);return ()=>busy(false)},[locked,busy]);
  useEffect(()=>{
    if(!expanded)return;
    const task=new AbortController();
    load(true);setError("");
    const request=selected?fetchJob(ticket,task.signal,selected.id).then(value=>{
      if(!task.signal.aborted)setJob(value);
    }):local(ticket,"library",task.signal).then(r=>r.json()).then(list=>{
      if(!task.signal.aborted)setItems(list);
    });
    void request.catch(e=>{if(!task.signal.aborted)setError(e instanceof Error?e.message:"暂时无法载入作品，请稍后重试。")})
      .finally(()=>{if(!task.signal.aborted)load(false)});
    return ()=>task.abort();
  },[ticket,selected,version,expanded]);
  function open(item?:LibraryItem){
    if(locked)return;
    document.querySelectorAll("audio").forEach(a=>a.pause());
    setJob(undefined);select(item);
    head.current?.scrollIntoView({block:"start"});
  }
  return <section className={sheet.work+" "+css.library} ref={head}>
    {compact&&<button type="button" className={css.open} disabled={locked} onClick={()=>expand(!expanded)}>
      <Icon name="library" size={16}/>{expanded?"收起录唱":"最近的歌 · 继续录唱"} <Icon name="down" size={14}/></button>}
    {expanded&&(selected&&job?<SongRoom key={job.id} title={selected.title} job={job} ticket={ticket}
      locked={locked} setLocked={lock} back={()=>open()} backText="最近的歌"/>:<>
      <h2>我的作品</h2>
      <p className={css.description}>回听已保存的版本，或从喜欢的一版继续。</p>
      {loading?<p role="status">正在打开…</p>:error?<p role="alert">{error} <button type="button" onClick={()=>retry(version+1)}>重试</button></p>:
       !items.length?<p>还没有完成的歌曲。</p>:<ArchiveList items={items} ticket={ticket} open={open}
         onContinue={onContinue} onSave={draft=>setItems(prev=>prev.map(v=>v.generation===draft.generation?{...v,draft}:v))}/>}
    </>)}
  </section>;
}
