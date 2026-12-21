"use client";
import {useEffect,useRef,useState} from "react";
import {ConnectionLost, draftLyrics, lyricParts as parts, newResearchReceipt, resumeSong, type LyricPart, type ResearchReceipt, type Lyrics, type Score, type Session, type GenerationStatus} from "@/lib/vocal-studio";
import {secureUuid} from "@/lib/recording-core";
import type {Manuscript} from "@/lib/local-finish";
import {Art, Icon} from "../StudioArt";
import {SongwritingDesk} from "./SongwritingDesk";
import {VocalPair} from "./VocalPair";
import sheet from "./Songwriting.module.css";
import css from "./VocalStudio.module.css";

type Props=Omit<Score,"lyrics">&{ticket:string;ready:boolean;raw:string;restored?:Manuscript;busy:(v:boolean)=>void;studyStatus:string;localFocus:string;onProgress?:(s:GenerationStatus)=>void};
const showProfessionalTools = process.env.NEXT_PUBLIC_SHOW_PRO_TOOLS === "true";
const split=(text:string)=>text.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
const sections={verse:"主歌一",pre_chorus:"预副歌",chorus:"副歌",verse2:"主歌二",bridge:"桥段",final_chorus:"尾副歌",outro:"尾声"};
const originalParts:LyricPart[]=["verse","chorus","bridge"];
function songOrder(l:Lyrics,editing=false):LyricPart[]{
  const order=l.order.length?l.order:originalParts;
  return editing?Array.from(new Set(order)):order.filter(k=>l[k].some(line=>line.trim()));
}
const stop=()=>document.querySelectorAll("audio").forEach(el=>el.pause());

export function ReturnToSong({ticket,busy}:{ticket:string;busy:(v:boolean)=>void}){
  const [saved,setSaved]=useState<Session|null>(null);
  const [open,setOpen]=useState(false);
  useEffect(()=>setSaved(resumeSong()),[]);
  if(!saved)return null;
  return <section className={sheet.work}>
    {open?<VocalPair busy={busy} ticket={ticket} initial={saved} onBack={()=>setOpen(false)}/>:
    <button type="button" className={css.resume} onClick={()=>setOpen(true)}>
      <Icon name="disc"/>回到上次的歌《{saved.lyrics.title}》<Icon name="arrow" size={16}/>
    </button>}
  </section>
}

export function VocalStudio(props:Props){
  const {ticket,reference,focus,instrument,research_id,raw}=props;
  const ready=props.ready&&!!research_id;
  const hasMelody=!!reference.humming_metadata;
  const hasIdea=!!(hasMelody||reference.expression_artist||reference.timbre_artist||reference.genre||reference.moods?.length);
  const [fromDraft,setFromDraft]=useState(false);
  const [writtenWith,setWrittenWith]=useState("");
  const direction=JSON.stringify([reference.expression_artist,reference.timbre_artist,reference.genre,reference.moods,focus,research_id,reference.humming_metadata]);
  const [project]=useState(()=>props.project||secureUuid().replace(/-/g,""));
  const [mode,setMode]=useState<"story"|"original">(props.restored?"original":"story");
  const [input,setInput]=useState({story:props.restored?.idea||"",original:props.restored?.words||""});
  const [writing,setWriting]=useState(false);
  const [stage,setStage]=useState("");
  const pending=useRef<{key:string;receipt:ResearchReceipt}|null>(null);
  const [lyrics,setLyrics]=useState<Lyrics|null>(null);
  const [editing,setEditing]=useState(false);
  const [error,setError]=useState("");
  const [pair,setPair]=useState<Score|null>(null);
  const [pro,setPro]=useState(false);
  const ctrl=useRef<AbortController|null>(null);
  const top=useRef<HTMLElement>(null);
  const here=useRef(false);
  const story=input[mode];
  const autoSplit=mode==="original"&&split(story).length>4&&
    !/\n\s*\n|^\s*[【\[]/m.test(story.trim());
  const sectionsToSplit=lyrics?[...lyrics.verse,...lyrics.chorus]:[];
  const view=pair?"pair":lyrics?"draft":"input";
  useEffect(()=>()=>ctrl.current?.abort(),[]);
  useEffect(()=>{
    if(ctrl.current){ctrl.current.abort();ctrl.current=null;setWriting(false)}
    setError("");
  },[direction]);
  useEffect(()=>{
    if(here.current)top.current?.scrollIntoView({block:"start",behavior:"instant"});
    here.current=true;
  },[view]);
  async function write(){
    if(!ready||ctrl.current)return;
    if(!story.trim()&&(mode==="original"||!hasIdea)){
      setError(mode==="original"?"请贴入想保留的原词。":"写一个词或选一项灵感，就可以开始。");return;
    }
    stop();setError("");setStage("正在整理素材…");setWriting(true);
    const body={reference,focus,research_id,story:story.trim(),mode};
    const key=JSON.stringify(body);
    if(pending.current?.key!==key)pending.current={key,receipt:newResearchReceipt()};
    const task=new AbortController();ctrl.current=task;
    try{
      const {lyrics:result,fromDraft}=await draftLyrics(ticket,task.signal,body,pending.current.receipt,label=>{
        if(!task.signal.aborted)setStage(label);
      });
      if(task.signal.aborted)return;
      pending.current=null;
      setFromDraft(fromDraft);
      setLyrics(mode==="original"&&props.restored?{...result,title:props.restored.title}:result);
      setEditing(false);setWrittenWith(direction);
    }catch(e){
      if(task.signal.aborted)return;
      if(!(e instanceof ConnectionLost))pending.current=null;
      setError(e instanceof Error?e.message:"词稿未完成，素材还在。");
    }finally{if(ctrl.current===task){ctrl.current=null;setWriting(false)}}
  }
  function confirm(){
    if(!lyrics||pair||!ready)return;
    const clean={...lyrics,title:lyrics.title.trim()};
    for(const part of parts)clean[part]=split(lyrics[part].join("\n"));
    clean.order=clean.order.filter(k=>clean[k].length);
    const rows=parts.flatMap(k=>clean[k]);
    if(clean.order.flatMap(k=>clean[k]).length>64){
      setError("含重复演唱的部分最多 64 行，请稍微精简一下。");return;
    }
    if(parts.some(k=>clean[k].length>20)){
      setError("每个段落最多 20 行，请检查较长的段落。");return;
    }
    if(!clean.title||!clean.chorus.length||!clean.verse.length||rows.length<4||rows.length>48||
      rows.some(row=>row.length>60||!/[\u3400-\u9fff]/.test(row))){
      setError("请填写歌名、主歌和副歌。共 4–48 行，每行 1–60 字，至少含一个汉字。");return;
    }
    stop();setError("");setLyrics(clean);setEditing(false);
    setPair({reference,focus,instrument,lyrics:clean,research_id,project,generation:secureUuid().replace(/-/g,"")});
  }
  return <section className={sheet.work+" "+css.studio} ref={top}>
    {pair?<VocalPair busy={props.busy} ticket={ticket} score={pair} raw={pair.reference.humming_metadata===reference.humming_metadata?raw:""} onProgress={props.onProgress} initial={{lyrics:pair.lyrics,ids:{}}} onBack={()=>setPair(null)}/>:
    !lyrics?<div className={sheet.entry}>
      <div className={sheet.entryHead}>
        <div><small>你的歌词</small><h2>你想唱给谁听？</h2></div>
        <div className={sheet.tabs} role="group" aria-label="素材类型">
          {(["story","original"] as const).map(id=><button type="button" key={id} aria-pressed={id===mode}
            disabled={writing} onClick={()=>{setMode(id);setError("")}}>{id==="story"?"故事片段":"我的原词"}</button>)}
        </div>
      </div>
      <textarea aria-label="创作素材" maxLength={mode==="original"?3400:1500} disabled={writing} value={story} rows={mode==="story"?4:8}
        placeholder={mode==="story"?(hasIdea?"还想写进歌里什么？也可以留空。":"那天，谁说了一句你一直记得的话？"):"把写好的词放在这里，每句一行。\n\n主歌和副歌之间空一行。"}
        onChange={e=>{setInput({...input,[mode]:e.target.value});setError("")}}/>
      {mode==="story"?<div className={sheet.ideas}><span>试试</span>
        <button type="button" disabled={writing} onClick={()=>setInput({...input,story:"末班车开走了，我一个人坐在站台，手里的两杯豆浆还热着。"})}><i><Art index={2}/></i>末班车</button>
        <button type="button" disabled={writing} onClick={()=>setInput({...input,story:"小时候外婆坐在院子里剥橘子，放学回家，书包里就多了一瓣。"})}><i><Art index={8}/></i>外婆的橘子</button>
      </div>:<p className={sheet.note}>用空行分隔主歌、副歌和桥段。整稿会保留原文。只写一到四句时，保留为副歌，补写其他段落。</p>}
      <div className={sheet.write}>
        <p className={sheet.note}>{!ready?props.studyStatus:mode==="story"?(hasIdea?"直接用已选灵感写词，也可以补充你的故事。":"写下一句话就能开始。"):"完整原词在本机分段，短稿保留原句并补写。"}</p>
        <button type="button" className={sheet.primary} onClick={()=>void write()} disabled={!ready||writing}>
          <Icon name="pen" size={16}/>{writing?<span role="status">{stage}</span>:mode==="original"?"整理我的歌词":"写一稿歌词"}</button>
      </div>
      {error&&<p role="alert">{error}</p>}
    </div>:<section className={sheet.sheet} aria-label="歌词确认">
      <header className={css.heading}>
        <button type="button" onClick={()=>{setLyrics(null);setError("")}}><Icon name="back" size={15}/>回到素材</button>
        <button type="button" onClick={()=>setEditing(!editing)}><Icon name={editing?"check":"pen"} size={15}/>{editing?"看词稿":"修改歌词"}</button>
      </header>
      {fromDraft&&<p className={sheet.note} role="status">审稿结果未能使用，已保留完整初稿。你可以直接修改。</p>}
      {editing?<div className={css.edit}>
        <label>歌名<input value={lyrics.title} maxLength={50} onChange={e=>setLyrics({...lyrics,title:e.target.value})}/></label>
        {songOrder(lyrics,true).map(part=>
          <label key={part}>{part==="verse"&&!lyrics.verse2.length?"主歌":sections[part]}<textarea rows={Math.max(2,lyrics[part].length)} value={lyrics[part].join("\n")}
            onChange={e=>setLyrics({...lyrics,[part]:e.target.value.split("\n")})}/></label>)}
      </div>:<>
        <h2>{lyrics.title}</h2>
        <div className={css.byline}>{[reference.genre,...(reference.moods||[])].filter(Boolean).join(" · ")||"原创词稿"}</div>
        {autoSplit&&!lyrics.bridge.length&&sectionsToSplit.length>4&&<div className={css.split}>
          <label>副歌从哪一句开始？
            <select aria-label="副歌起句" value={lyrics.verse.length} onChange={e=>{
              const at=Number(e.target.value);
              setLyrics({...lyrics,verse:sectionsToSplit.slice(0,at),chorus:sectionsToSplit.slice(at)});
            }}>
              {sectionsToSplit.map((line,i)=>i>0&&i<=20&&sectionsToSplit.length-i<=12?
                <option key={i} value={i}>第 {i+1} 句 · {line}</option>:null)}
            </select>
          </label>
          <p className={sheet.note}>原词没有标段，默认取最后四句。紫色部分会唱两遍。想让 AI 另写副歌，可回到素材选「故事片段」。</p>
        </div>}
        <article className={css.words}>
          {songOrder(lyrics).map((part,i)=><div key={i} data-hook={part==="chorus"||part==="final_chorus"}>
            <span>{part==="verse"&&!lyrics.verse2.length?"主歌":sections[part]}</span><p>{lyrics[part].join("\n")}</p>
          </div>)}
        </article>
      </>}
      {!ready?<p className={sheet.note} role="status">{props.studyStatus}</p>:
        writtenWith!==direction&&<p className={sheet.note} role="status">方向已更换。保留当前词稿，作曲使用新方向。也可以回到素材重写。</p>}
      <div className={css.send}>
        <p>{hasMelody?"A 顺着你的哼唱，B 为同一份词独立谱曲。":"A 顺着词意写旋律，B 从节奏出发。"}<br/>先听两段副歌，再决定想唱哪一版。</p>
        <button type="button" className={sheet.primary} disabled={!ready} onClick={confirm}>发送给 Lyria 4 · 生成两版 <Icon name="arrow" size={16}/></button>
      </div>
      <p className={sheet.note}>两首完整演唱共约 US$0.20。发送确认的歌词与创作方向。{hasMelody&&"A 另附器乐短句，不上传原声。"}本机保存版本与创作选择，方便以后修改。</p>
      {error&&<p role="alert">{error}</p>}
    </section>}
    {showProfessionalTools&&!pair&&<details className={css.pro} onToggle={e=>setPro(e.currentTarget.open)}>
      <summary>专业工具 · 谱面与器乐编曲</summary>
      {pro&&<SongwritingDesk ticket={"studio."+ticket} reference={reference} focus={props.localFocus} ready={props.ready} instrument={instrument}/>}
    </details>}
  </section>
}
