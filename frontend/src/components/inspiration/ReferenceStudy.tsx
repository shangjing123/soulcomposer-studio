"use client";

import {useEffect,useRef,useState} from "react";
import type {LibraryItem} from "@/lib/local-finish";
import {api} from "@/lib/api-client";
import {ConnectionLost,newResearchReceipt,researchWork,type Research,type ResearchReceipt,type GenerationStatus} from "@/lib/vocal-studio";
import type {ReferenceOptions} from "@/types/studio";
import css from "./MelodyDesk.module.css";

export function workName(value:string) {
  const name=value.normalize("NFKC").trim().replace(/^《(.*)》$/,"$1").trim();
  return name==="10年"?"十年":name;
}

export function WorkInput({artist,value,onChange}:{artist:string;value:string;onChange:(s:string)=>void}) {
  const [options,setOptions]=useState<string[]>([]);
  useEffect(()=>{
    const controller=new AbortController();
    setOptions([]);
    const timer=setTimeout(()=>{
      void api.references({expression_artist:artist},controller.signal)
        .then(r=>{if(!controller.signal.aborted)setOptions(r.options.map(o=>o.title))}).catch(()=>{});
    },200);
    return ()=>{clearTimeout(timer);controller.abort()};
  },[artist]);
  return <div className={css.workInput}>
    <label>参考作品 <small>选填</small>
      <input aria-label="参考歌名" value={value} maxLength={80} list="song-choices" autoComplete="off"
        placeholder="输入歌名，或只参考歌手" onChange={e=>onChange(e.target.value)}/>
    </label>
    <datalist id="song-choices">{options.map(t=><option key={t} value={t}/>)}</datalist>
    {!!options.length&&<div>{options.slice(0,4).map(t=><button type="button" key={t} aria-pressed={workName(value)===t}
      onClick={()=>onChange(workName(value)===t?"":t)}>{t}</button>)}</div>}
    <small>点完成后，DeepSeek 用歌手、歌名与选填的音色参考联网分析。首次查询会消耗文字与搜索额度。</small>
  </div>
}

type Lookup={key:string;data?:Research;error?:string;interrupted?:boolean};
export function useStudy(ticket:string,artist:string,work:string,editing:boolean,restored?:LibraryItem,timbre="") {
  const key=JSON.stringify([artist,work,timbre]);
  const [lookup,setLookup]=useState<Lookup>();
  const [shortKey,setShortKey]=useState("");
  const [retry,setRetry]=useState(0);
  const pending=useRef<{key:string;receipt:ResearchReceipt}>();
  const [progress,showProgress]=useState<{key:string;text:string}>();
  const skip=key===shortKey;
  const [permitted,permit]=useState("");
  const reused=restored?.study?.artist===artist&&restored.study.work===work&&
    (restored.study.timbre??restored.timbre??"")===timbre?restored.study:undefined;
  const current:Lookup|undefined=reused?{key,data:reused}:lookup?.key===key?lookup:undefined;
  const deferred=!!restored&&!current&&permitted!==key;
  const active=!!ticket&&!!artist;
  const direct=skip||!!current?.error||deferred;
  useEffect(()=>{
    if(!active||editing||direct||current||deferred)return;
    const ctrl=new AbortController();
    const timer=setTimeout(async()=>{
      try{
        if(pending.current?.key!==key)pending.current={key,receipt:newResearchReceipt()};
        const data=await researchWork(ticket,ctrl.signal,artist,work,timbre,pending.current.receipt,
          text=>{if(!ctrl.signal.aborted)showProgress({key,text})});
        if(!ctrl.signal.aborted){pending.current=undefined;setLookup({key,data})}
      }catch(err){
        if(ctrl.signal.aborted)return;
        const interrupted=err instanceof ConnectionLost;
        if(!interrupted)pending.current=undefined;
        setLookup({key,interrupted,error:err instanceof Error?err.message:"分析未完成，请稍后再试。"});
      }
    },400);
    return ()=>{ctrl.abort();clearTimeout(timer)};
  },[active,artist,work,timbre,key,ticket,editing,direct,current,retry,deferred]);
  return {
    active,artist,work,direct,deferred,research:()=>permit(key),
    id:!active||direct?"direct":current?.data?.id,
    data:current?.data,error:current?.error,
    interrupted:current?.interrupted,progress:progress?.key===key?progress.text:undefined,
    useShort:()=>setShortKey(key),reset:()=>{setShortKey("");showProgress(undefined);if(current?.error){setLookup(undefined);setRetry(x=>x+1)}}
  };
}

export function StudyPanel({study,options,onFocus,onEdit,generation,hasMelody}:{
  hasMelody:boolean;
  generation:GenerationStatus;study:ReturnType<typeof useStudy>;options?:ReferenceOptions;onFocus:(work:string)=>void;onEdit:()=>void
}){
  const {artist,work,direct,data,error}=study;
  if(!study.active)return null;
  const suggested=options?.suggested;
  const active=generation&&generation.id===study.id?generation.text:"";
  return <section className={css.direction+" "+css.study} aria-label="作品研究">
    <ol className={css.route}>
      <li>
        <div className={css.row}>
          <small>你提交的参考</small>
          <button type="button" className={css.link} onClick={onEdit}>更换</button>
        </div>
        <h3>{artist}{work?"《"+work+"》":""}</h3>
        {options&&!!options.options.length&&<label className={css.focus}>参考作品
          <select aria-label="参考作品" value={work} onChange={e=>onFocus(e.target.value)}>
            <option value="">只选歌手</option>
            {work&&!options.options.some(o=>o.title===work)&&<option value={work}>{work}</option>}
            {options.options.map(o=><option key={o.title} value={o.title}>{o.title}{o.title===suggested?" · 哼唱推荐":""}</option>)}
          </select>
        </label>}
        {!direct&&work&&data&&<div className={css.credits}>{([["词",data.credits.lyricist],["曲",data.credits.composer],["编",data.credits.arranger]] as const)
          .map(([role,name])=><span key={role}><small>{role}</small><strong>{name||"待核"}</strong></span>)}</div>}
      </li>
      <li data-waiting={!data&&!direct}>
        <strong>DeepSeek 制作提示词</strong>
        {error?<div>
          <p role="status">联网参考未完成，仍可按已有灵感写歌。</p>
          <details><summary>查看原因</summary><p>{error}</p></details>
          <button type="button" className={css.link} onClick={study.reset}>{study.interrupted?"继续获取":"重新联网分析 · 消耗额度"}</button>
        </div>:study.deferred?<div>
          <p>旧版参考仍在。继续修改无需重新联网。</p>

          <button type="button" className={css.link} onClick={study.research}>重新联网分析 · 消耗额度</button>
        </div>:direct?<div className={css.row}><small>已跳过作品分析</small>
          <button type="button" className={css.link} onClick={study.reset}>恢复联网参考</button></div>:!data?<div>
          <p role="status">{study.progress||"正在联网研究词曲、唱法和编曲，撰写至少 1000 字的提示词…"}</p>
          <div className={css.row}>
            <button type="button" className={css.link} onClick={study.useShort}>直接用已有灵感</button>
          </div>
        </div>:<>
          <div className={css.strength}><span>制作方向已就绪</span><small>词曲正文 {data.character_count} 个汉字</small></div>
          <details>
            <summary>查看词曲与编排提示</summary>
            <div className={css.brief} aria-label="两版共同制作提示词">{data.production_prompt}</div>
            <p>两版共用这些创作方向。字数按完整分析正文统计。资料来自 {data.sources.map(url=>new URL(url).hostname.replace(/^www\./,"")).join(" · ")}</p>
          </details>
        </>}
      </li>
      <li data-waiting={!active}>
        <strong>发送给 Lyria 4</strong>
        <p role="status">{active||(!data&&!direct?"等待制作提示词":hasMelody?"确认词稿后点发送。A 另附哼唱转出的器乐短句，B 独立谱曲。":"确认词稿后，按同一份歌词创作两种旋律。")}</p>
      </li>
    </ol>
  </section>
}
