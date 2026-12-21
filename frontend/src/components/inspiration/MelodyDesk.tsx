"use client";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api-client";
import { emptyDraft, type InspirationDraft } from "@/lib/inspiration";
import { exampleFile, type Instrument } from "@/lib/melody-audit";
import type { ReferenceOptions } from "@/types/studio";
import { Art, Icon } from "../StudioArt";
import { ArtistSelectorCard } from "./ArtistSelectorCard";
import { GenreMoodCard } from "./GenreMoodCard";
import { HummingRecorderCard, type HummingClip } from "./HummingRecorderCard";
import { SongwritingDesk, useWriterTicket } from "./SongwritingDesk";
import { VocalStudio, ReturnToSong } from "./VocalStudio";
import {AccountGate} from "./AccountGate";
import type {LibraryItem,Manuscript} from "@/lib/local-finish";
import {SongLibrary} from "./LocalRoom";
import {StudyPanel, useStudy, WorkInput, workName} from "./ReferenceStudy";
import type {GenerationStatus} from "@/lib/vocal-studio";
import { MelodyCompare } from "./MelodyCompare";
import { StudioPoster } from "./StudioPoster";
import { Picker } from "./StudioShelf";
import css from "./MelodyDesk.module.css";

const fields=[0,1,3] as const;
const titles=["参考歌手","曲风情绪","","哼唱旋律"];
const prompts=["唱腔与音色","挑选适合你的风格","","录音或导入 8–15 秒"];
const checks={
  not_configured:"未接入原曲比对库，仅按人工风格标签推荐。",
  no_match:"在当前比对库内未发现近似片段，仍需核对旋律来源。",
  unavailable:"旋律比对暂不可用，请检查本机比对库。",
  insufficient:"可比对的音符偏少，暂时无法查重。",
  possible_match:"检测到相近旋律。请重新哼唱自己的原创片段。"
};
type Sheet=typeof fields[number] | "examples" | null;

function Direction({result,genre,focus,onFocus}:{
  result:ReferenceOptions;genre:string;focus:string;onFocus:(title:string)=>void
}) {
  const profile=result.style;
  const best=result.options.find(o=>o.title===(focus||result.suggested));
  const blocked=result.comparison==="possible_match";
  return <section aria-label="创作基调" className={css.direction}>
    <p className={css.kind}>{blocked?"旋律提醒":focus?"手选基调":best?"风格参考 · 人工标签":"创作方向"}{genre&&" · "+genre}</p>
    <h3>{blocked?"请换一段旋律":best?result.artist+"《"+best.title+"》":result.artist||"保留自己的唱法"}</h3>
    {best&&<p>{best.character}</p>}
    {!blocked&&!best&&<p>{result.reason}</p>}
    {!!result.options.length&&<label className={css.focus}>参考作品
      <select aria-label="参考作品" value={focus} onChange={e=>onFocus(e.target.value)}>
        <option value="">自动{result.suggested?" · "+result.suggested:" · 暂不推荐"}</option>
        {result.options.map(o=><option key={o.title} value={o.title}>{o.title}</option>)}
      </select>
    </label>}
    {profile&&!blocked&&<dl>
      <div><dt>配器</dt><dd>{profile.arrangement}</dd></div>
      <div><dt>叙事</dt><dd>{profile.writing}</dd></div>
    </dl>}
    {!!profile?.references&&<details>
      <summary>查看 {profile.references} 首参考作品的风格标签</summary>
      {result.options.slice(0,profile.references).map(o=><p key={o.title}>《{o.title}》 {o.character}</p>)}
      <p>按音高跨度、音程、首尾走向、节奏与所选曲风加权。只借鉴表达和配器，歌名不代表识曲结果。</p>
    </details>}
    <p className={css.disclosure} role="status">{checks[result.comparison??"not_configured"]}</p>
  </section>;
}

export function MelodyDesk({trial=false}:{trial?:boolean}){
  const ticket=useWriterTicket();
  if(trial)return <AccountGate trial><Desk ticket="studio.trial"/></AccountGate>;
  return ticket.startsWith("studio.")?<AccountGate><Desk ticket={ticket}/></AccountGate>:<Desk ticket={ticket}/>;
}

function Desk({ticket}:{ticket:string}){
  const [restored,restore]=useState<{project:string;draft:Manuscript;item:LibraryItem}>();
  const [writing,setWriting]=useState(false);
  const [recording,setRecording]=useState(false);
  const inputs=useRef<HTMLDivElement>(null);
  useEffect(()=>{if(inputs.current)inputs.current.inert=recording},[recording]);
  const manuscript=useRef<HTMLDivElement>(null);
  const [draft,setDraft]=useState(emptyDraft);
  const [clip,setClip]=useState<HummingClip|null>(null);
  const [sample,setSample]=useState("");
  const [instrument,setInstrument]=useState<Instrument>("acoustic");
  const [sheet,setSheet]=useState<Sheet>(null);
  const [busy,setBusy]=useState(false);
  const [issue,setIssue]=useState(false);
  const [reset,setReset]=useState(0);
  const [error,setError]=useState("");
  const [retry,setRetry]=useState(0);
  const [exampleError,setExampleError]=useState("");
  const [result,setResult]=useState<ReferenceOptions|null>(null);
  const [focus,setFocus]=useState("");
  const [generation,setGeneration]=useState<GenerationStatus>(null);
  const desk=useRef<HTMLElement>(null);
  const review=useRef<HTMLDivElement>(null);
  const demoRequest=useRef<AbortController|null>(null);
  const {expression_artist,timbre_artist,genre,moods}=draft;
  const studio=ticket.startsWith("studio.");
  const work=expression_artist.trim()?workName(focus):"";
  const artist=expression_artist.trim()||timbre_artist.trim();
  const timbre=timbre_artist.trim()===artist?"":timbre_artist.trim();
  const study=useStudy(studio?ticket.slice(7):"",artist,work,sheet===0,restored?.item,timbre);
  const localFocus=studio?"":focus;
  const names=[expression_artist,timbre_artist].filter(Boolean).join(" / ");
  const values=[names,[genre,...moods].filter(Boolean).join(" · "),"",clip?(sample||"已录入")+" · "+clip.metadata.duration_sec.toFixed(1)+" 秒":""];
  const count=values.filter(Boolean).length;
  const field=typeof sheet==="number"?sheet:null;
  const patch=(change:Partial<InspirationDraft>)=>{
    if(change.expression_artist!==undefined || (!expression_artist.trim()&&change.timbre_artist!==undefined))setFocus("");
    setDraft(d=>({...d,...change}));
  };
  useEffect(()=>()=>{if(clip)URL.revokeObjectURL(clip.url)},[clip]);
  useEffect(()=>()=>demoRequest.current?.abort(),[]);
  useEffect(()=>{
    setResult(null);setError("");
    if(!clip)return;
    const controller=new AbortController();
    const timer=setTimeout(()=>{
      void api.references({expression_artist,timbre_artist,genre,moods,humming_metadata:clip.metadata},controller.signal,localFocus)
        .then(v=>{if(!controller.signal.aborted){
          if(v.analysis)setResult(v);else setError("分析服务需要更新，请重新启动旋律验收。");
        }}).catch(()=>{if(!controller.signal.aborted)setError("暂时读不到分析结果，录音还在本页。")});
    },160);
    return ()=>{clearTimeout(timer);controller.abort()};
  },[clip,expression_artist,timbre_artist,genre,moods,retry,localFocus]);

  function scroll(target:HTMLElement|null){
    target?.scrollIntoView({block:"start",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
  }
  useEffect(()=>{
    if(sheet!==null||issue||(!result&&!error))return;
    const frame=requestAnimationFrame(()=>scroll(review.current));
    return ()=>cancelAnimationFrame(frame);
  },[sheet,result,error,issue]);
  function write(){
    document.querySelectorAll("audio").forEach(el=>el.pause());
    setWriting(true);
    requestAnimationFrame(()=>scroll(manuscript.current));
  }
  function close(){setSheet(null)}
  function clear(){
    if(field===0){patch({expression_artist:"",timbre_artist:""})}
    if(field===1)patch({genre:"",moods:[]});
  }
  async function tryDemo(rising:boolean){
    if(busy)return;
    const request=new AbortController();
    demoRequest.current=request;setBusy(true);setExampleError("");
    try{
      const file=await exampleFile(rising,request.signal);
      const metadata=await api.analyzeHumming(file,request.signal);
      if(request.signal.aborted)return;
      if(!studio&&!names)patch({expression_artist:"陈奕迅"});
      if(!studio&&!genre)patch({genre:"流行抒情"});
      if(!studio){setWriting(false);setFocus("")}setSample(rising?"上行示例":"叙述示例");
      setClip({file,metadata,url:URL.createObjectURL(file)});
      setReset(n=>n+1);setIssue(false);setSheet(null);
    }catch{
      if(!request.signal.aborted)setExampleError("示例分析失败，请确认工作台连接后重试。");
    }finally{setBusy(false)}
  }
  function continueSong(item:LibraryItem,manuscript:Manuscript){
    document.querySelectorAll("audio").forEach(a=>a.pause());
    restore({project:item.project,draft:manuscript,item});
    setDraft({...emptyDraft(),expression_artist:manuscript.artist,timbre_artist:item.timbre||"",
      genre:manuscript.genre,moods:item.moods||[]});
    setFocus(manuscript.work);setInstrument(item.instrument||"acoustic");setWriting(false);
    setClip(null);setSample("");setIssue(false);setReset(n=>n+1);
    if(item.melody){
      setClip({url:"",metadata:item.melody});setSample("已恢复旋律");
    }
    requestAnimationFrame(()=>scroll(desk.current));
  }
  function showIdeas(){scroll(clip?review.current:desk.current)}
  const usableMelody=!!clip&&!!result?.analysis&&result.analysis.notes.length>=3
    &&new Set(result.analysis.notes.map(n=>n.midi)).size>=2
    &&result.comparison!=="possible_match"&&result.comparison!=="unavailable";
  const analyzing=!!clip&&!result&&!error;
  const ready=studio?!analyzing:usableMelody;
  const selected=usableMelody?clip:null;
  const studyPanel=<StudyPanel hasMelody={!!selected} study={study} generation={generation} options={result||undefined} onFocus={setFocus} onEdit={()=>setSheet(0)}/>;
  const startWriting=<button type="button" className={css.write} onClick={write} disabled={busy||!ready}>
    <Icon name="pen" size={17}/>{writing?"回到词曲手稿":"开始写歌"}<Icon name="arrow" size={18}/>
  </button>;
  return <>
    <StudioPoster melodyOnly optionalInputs={studio} source="本机 · 旋律分析" disabled={busy||recording} count={count} values={values}
      onOpen={next=>{if(next===0||next===1||next===3||next==="examples")setSheet(next)}}
      onStart={showIdeas}/>
    <section className={"creation-desk "+css.desk} ref={desk} aria-label="旋律工作台">
      {restored&&<div className={css.returning}>
        <span>续写《{restored.draft.title}》</span>
        <button type="button" disabled={busy||recording} onClick={()=>{restore(undefined);setDraft(emptyDraft());setFocus("");setClip(null);setWriting(false);setSample("");setSheet(null)}}>另写一首</button>
      </div>}
      <div ref={inputs}>
      <div className="idea-heading"><h2>{studio?"你的灵感":"你的旋律"}</h2><span>{studio?"均为选填":`已添加 ${count} / 3`}</span>
        <button type="button" onClick={()=>setSheet("examples")} disabled={busy}><Icon name="shuffle" size={16}/>换个示例</button></div>
      <div className={"sleeve-grid "+css.sleeves}>
        {fields.map(i=><button type="button" className={"sleeve"+(values[i]?" recorded":"")} key={i} aria-label={titles[i]}
          aria-haspopup="dialog" disabled={busy} onClick={()=>setSheet(i)}>
          <Art source="sleeves" index={i}/>
          <span className="sleeve-mark"><Icon name={values[i]?"check":"plus"} size={19}/></span>
          <span className="sleeve-type"><strong>{titles[i]}</strong><small>{values[i]||prompts[i]}</small></span>
        </button>)}
      </div>
      <div ref={review} className={css.reading}>
        {(!clip||issue||error||!result?.analysis)&&studyPanel}
        {issue?<button type="button" className={css.link} onClick={()=>setSheet(3)}>继续确认哼唱选段</button>:
        !clip?<p>{studio?(count?"按已选的灵感创作，也可以再加几句故事。":"也可以直接从一句话或一段原词开始。"):"先选歌手和曲风，或直接哼唱。录完点「完成」，就能对照原声和旋律。"}</p>:
        error?<p role="alert">{error} <button className={css.link} onClick={()=>setRetry(n=>n+1)}>重试分析</button></p>:
        result?.analysis?<div className={css.columns}>
          <div><MelodyCompare key={clip.url} clip={clip} instrument={instrument} onInstrument={setInstrument} reading={result.analysis} edit={()=>setSheet(3)}/>
          {!studio&&ready&&startWriting}</div>
          {studio?<div>{studyPanel}{!study.active&&usableMelody&&<p>将用这段哼唱为 A 版寻找副歌旋律。</p>}
            <p className={css.disclosure} role="status">{checks[result.comparison??"not_configured"]}</p></div>:
          <Direction result={result} genre={genre} focus={focus} onFocus={setFocus}/>}
        </div>:<p role="status">正在整理音高与停顿…</p>}
        {studio&&clip&&!analyzing&&!usableMelody&&<p role="status">这段哼唱暂不参与作曲，可以直接用其他灵感继续。</p>}
        {studio&&startWriting}
      </div>
      </div>
      <div ref={manuscript} className={css.manuscript}>
        {writing&&studio&&<VocalStudio busy={setRecording} key={restored?.draft.generation||"new"} ticket={ticket.slice(7)} raw={selected?.url||""} restored={restored?.draft} project={restored?.project}
          reference={{expression_artist:expression_artist.trim(),timbre_artist:timbre_artist.trim(),genre,moods,humming_metadata:selected?.metadata}}
          ready={ready} instrument={instrument} focus={work} research_id={study.id} onProgress={setGeneration}
          localFocus={result?.options.some(o=>o.title===work)?work:""}
          studyStatus={analyzing?"正在分析哼唱，可以先写下故事。":"正在整理参考资料，可以先写下故事。"}/>}
        {!clip&&studio&&<SongLibrary compact ticket={ticket.slice(7)} onContinue={continueSong} busy={setRecording}/>}
        {!clip&&ticket.startsWith("studio.")&&<ReturnToSong busy={setRecording} ticket={ticket.slice(7)}/>}
        {writing&&clip&&!ticket.startsWith("studio.")&&<SongwritingDesk ticket={ticket} ready={!!ready} instrument={instrument} focus={focus}
          reference={{expression_artist,timbre_artist,genre,moods,humming_metadata:clip.metadata}}/>}
      </div>
      {clip&&<p className={css.privacy}>生成后保留旋律走向与节奏，哼唱原声不归档。</p>}
    </section>
    <Picker active={sheet!==null} locked={busy} title={field!==null?titles[field]:"旋律示例"} kind="" onDismiss={close}
      footer={field!==null&&(field!==3||(!busy&&!issue&&!!clip))&&<div className="sheet-footer">
        {field===3?<span/>:<button className="text-button" type="button" onClick={clear}>清空此项</button>}
        <button type="button" className="primary-button" disabled={busy} onClick={close}><Icon name="check" size={17}/>完成</button>
      </div>}>
      {field!==null&&field!==3&&<div className="sheet-cover"><Art source="sleeves" index={field}/></div>}
      {field===0&&<ArtistSelectorCard value={draft} onChange={patch} disabled={busy}>
        {studio&&expression_artist.trim()&&<WorkInput artist={expression_artist.trim()} value={focus} onChange={setFocus}/>}
      </ArtistSelectorCard>}
      {field===1&&<GenreMoodCard value={draft} onChange={patch} disabled={busy} studio={studio}/>}
      <div hidden={field!==3}><HummingRecorderCard key={reset} clip={clip} onChange={value=>{if(!studio){setWriting(false);setFocus("")}setSample("");setClip(value)}} onBusy={setBusy} onIssue={setIssue} disabled={false}/></div>
      {sheet==="examples"&&<div className="record-shelf">
        <p className="shelf-notice">两段原创钢琴短句，沿用你选的歌手和曲风。{clip||issue?"选择示例会替换当前录音。" :studio?"":"未选择时用陈奕迅和流行抒情作参考。"}</p>
        {["轻声叙述","向上推进"].map((title,i)=><button type="button" key={title} aria-label={title} disabled={busy} onClick={()=>void tryDemo(i===1)}>
          <span className="shelf-sleeve"><Art index={i+3}/></span>
          <span><strong>{title}</strong><small>{i?"大跳与上行":"平缓起伏，留两处停顿"} · 10 秒</small></span><Icon name="arrow"/>
        </button>)}
        {busy&&<p role="status">正在分析示例…</p>}{exampleError&&<p role="alert">{exampleError}</p>}
      </div>}
    </Picker>
  </>;
}
