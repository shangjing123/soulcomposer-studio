"use client";
import {useEffect,useRef,useState} from "react";
import type { ReferenceQuery, SongSketch, SungLine } from "@/types/studio";
import {api} from "@/lib/api-client";
import {exclusivePlayback} from "@/lib/inspiration";
import type {Instrument} from "@/lib/melody-audit";
import {ArrangementDesk} from "./ArrangementDesk";
import {Icon} from "../StudioArt";
import css from "./Songwriting.module.css";

const directions={echo:"副歌用重复加深记忆",lift:"副歌的应句向上推",answer:"副歌用下行旋律应答"};
const instruments=[["acoustic","木吉他"],["piano","钢琴"],["electric","清音电吉他"]] as const;
function clock(t:number){return Math.floor(t/60)+":"+String(Math.floor(t%60)).padStart(2,"0")}

function LineEditor({line,close,save}:{line:SungLine;close:()=>void;save:(value:SungLine)=>void}){
  const [value,setValue]=useState(line.text);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  async function apply(){
    if(busy)return;
    setBusy(true);setError("");
    try{
      const checked=await api.checkLine({original:line.text,replacement:value,pitches:line.pitches});
      save({...line,...checked,original:line.original&&value===line.text});
    }catch(e){setError(e instanceof Error?e.message:"暂时无法检查歌词。")}
    finally{setBusy(false)}
  }
  return <div className={css.editor}>
    <div className={css.note}>{line.chars.length} 字 · 声调 {line.tones.join(" ")} · 韵脚 {line.rhyme}</div>
    <input aria-label="替换歌词" type="text" maxLength={42} value={value} disabled={busy}
      onChange={e=>{setValue(e.target.value);setError("")}}/>
    {line.alternatives.length>0&&<div className={css.alternatives}><span>同调可换</span>{line.alternatives.map(item=>
      <button type="button" data-alternative="" key={item} disabled={busy} onClick={()=>{setValue(item);setError("")}}>{item}</button>)}</div>}
    {error&&<p role="alert">{error}</p>}
    <div className={css.save}><button disabled={busy} type="button" onClick={close}>取消</button>
      <button className={css.primary} type="button" disabled={!value.trim()||busy} onClick={()=>void apply()}>保存这一句</button>
    </div>
  </div>;
}

type Props={ticket:string;initial:SongSketch;initialInstrument:Instrument;reference:ReferenceQuery;focus:string};
export function LeadSheet({ticket,initial,initialInstrument,reference,focus}:Props){
  const [instrument,setInstrument]=useState(initialInstrument);
  const [lyrics,setLyrics]=useState(initial.lyrics);
  const [edit,setEdit]=useState(-1);
  const [url,setUrl]=useState("");
  const [error,setError]=useState("");
  const [reload,setReload]=useState(0);
  const [playing,setPlaying]=useState(false);
  const [time,setTime]=useState(0);
  const [copied,setCopied]=useState("");
  const audio=useRef<HTMLAudioElement>(null);
  const stop=useRef<number|null>(null);
  const {plan,title,development}=initial;
  const {duration_sec:duration,lines}=plan;
  const active=lines.findIndex(line=>time>=line.start_sec&&time<line.end_sec);
  const hasRisk=lyrics.some(row=>row.risks.length);
  useEffect(()=>{
    const ctrl=new AbortController();
    let src="";
    setError("");setUrl("");setTime(0);setPlaying(false);stop.current=null;
    void api.playSong({reference,focus,development,instrument},ctrl.signal).then(blob=>{
      if(!ctrl.signal.aborted){src=URL.createObjectURL(blob);setUrl(src)}
    }).catch(()=>{if(!ctrl.signal.aborted)setError("手稿仍在。琴音暂时没加载成功。")});
    return ()=>{ctrl.abort();if(src)URL.revokeObjectURL(src)};
  },[development,reference,focus,instrument,reload]);

  useEffect(()=>{
    const el=audio.current;
    if(!el||!playing)return;
    let raf=0;
    function draw(){
      if(!el||el.paused)return;
      if(stop.current!==null&&el.currentTime>=stop.current){
        el.pause();stop.current=null;
      }else{
        setTime(el.currentTime);
        raf=requestAnimationFrame(draw);
      }
    }
    draw();
    return ()=>cancelAnimationFrame(raf);
  },[playing,url]);

  async function play(index?:number,onlyLine=false){
    const el=audio.current;if(!el||!url)return;
    if(index===undefined&&!el.paused){el.pause();return}
    exclusivePlayback(el);setError("");
    stop.current=onlyLine&&index!==undefined?lines[index].end_sec+.1:null;
    const at=index!==undefined?lines[index].start_sec:time>duration-.1?0:time;
    try{
      el.currentTime=at;setTime(at);await el.play();
    }catch(e){if(!(e instanceof DOMException&&e.name==="AbortError"))setError("播放被暂停，请再点一次。")}
  }
  function download(){
    const file=JSON.stringify({...initial,lyrics,instrument},null,2);
    const href=URL.createObjectURL(new Blob([file],{type:"application/json"}));
    const link=document.createElement("a");
    link.href=href;link.download=title.replace(/[^\u3400-\u9fffa-zA-Z0-9]/g,"")+"-词曲手稿.json";
    document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(href),30000);
  }
  async function copy(){
    try{
      await navigator.clipboard.writeText("《"+title+"》\n"+lyrics.map((l,i)=>(i===0?"\n主歌\n":i===4?"\n副歌\n":"")+l.text).join("\n"));
      setCopied("已复制");
    }catch{setCopied("未能复制，请长按选取")}
  }
  return <article className={css.sheet} aria-label="歌曲手稿">
    <header className={css.head}>
      <div>
        <small>{initial.engine==="claude"?"Claude 写词":initial.engine==="deepseek"?"DeepSeek 写词":initial.engine==="gemini"?"Gemini 协作":"本机试写"}　/　{plan.key} · {plan.meter} · <span style={{whiteSpace:"nowrap"}}>{plan.bpm} BPM</span></small>
        <h2>{title}</h2>
        <p>{plan.groove}。{directions[development]}。</p>
      </div>
      <i aria-hidden="true" className={css.disc}><i>SC</i></i>
    </header>
    <div className={css.bar}>
      <div className={css.controls}>
        <audio data-song="" ref={audio} preload="auto" src={url||undefined}
          onPlaying={()=>setPlaying(true)} onPause={e=>{setTime(e.currentTarget.currentTime);setPlaying(false)}}
          onEnded={()=>{stop.current=null;setPlaying(false);setTime(0)}}
          onError={()=>{if(url){setUrl("");setError("设备未能读取琴音。")}}}/>
        {url?<button className={css.primary} type="button" onClick={()=>void play()}>
          <Icon name={playing?"pause":"play"} size={15}/>{playing?"暂停手稿":time>.05&&time<duration-.1?"继续听":"听全段"}
        </button>:error?<button className={css.primary} type="button" onClick={()=>setReload(old=>old+1)}>重试试听</button>:
          <span role="status" className={css.wait}>在准备琴音…</span>}
        <button type="button" className={css.hook} disabled={!url} onClick={()=>void play(4)}>从副歌听</button>
        <select aria-label="手稿乐器" value={instrument} onChange={e=>{audio.current?.pause();setInstrument(e.target.value as Instrument)}}>
          {instruments.map(([id,label])=><option key={id} value={id}>{label}</option>)}
        </select>
      </div>
      <div className={css.seek}><time>{clock(time)}</time>
        <input aria-label="手稿播放位置" type="range" min={0} max={duration} step=".01" value={time} disabled={!url} onChange={e=>{
          stop.current=null;const t=Number(e.target.value);if(audio.current)audio.current.currentTime=t;setTime(t);
        }}/><time>{clock(duration)}</time>
      </div>
      {error&&<p role="alert">{error}</p>}
    </div>
    {ticket&&<ArrangementDesk key={JSON.stringify([reference,focus,development,instrument])}
      ticket={ticket} score={{reference,focus,development,instrument}} title={title} lines={lyrics}
      length={duration} onPosition={t=>{if(!playing)setTime(t)}}/>}
    <div className={css.notebook}>
      {[0,4].map(start=><section key={start}>
        <h3>{start===0?"主歌":"副歌"}<small>{start===0?"Verse":"Chorus"}</small></h3>
        {lyrics.slice(start,start+4).map((line,i)=>{
          const index=start+i;
          const current=active===index;
          return <div className={css.row} key={index}>
            <div className={css.verse} data-lyric={line.text} aria-current={current}>
              <button type="button" aria-label={"试听第"+(index+1)+"句"} disabled={!url} onClick={()=>void play(index,true)}>
                <span className={css.chord}>{lines[index].chord}</span>
                <span className={css.words} style={{fontSize:line.chars.length>10?"15px":undefined}}>
                  {Array.from(line.chars).map((c,j)=><span key={j}
                    data-singing={current&&time>=line.slots[j]&&time<(line.slots[j+1]??lines[index].end_sec)}
                    data-long={line.held.includes(j)} data-risk={line.risks.includes(j)}>{c}</span>)}
                  <em>／</em>
                </span>
              </button>
              <button className={css.pen} type="button" aria-label={"修改第"+(index+1)+"句"} onClick={()=>setEdit(edit===index?-1:index)}>
                <Icon name={edit===index?"close":"pen"} size={16}/>
              </button>
            </div>
            {edit===index&&<LineEditor line={line} close={()=>setEdit(-1)} save={v=>{
              setLyrics(old=>old.map((l,j)=>j===index?v:l));setEdit(-1);setCopied("");
            }}/>}
          </div>;
        })}
      </section>)}
    </div>
    <div className={css.legend}>点歌词听单句 · 下划线为长音 · ／ 换气{hasRisk&&<> · <b>橙点</b>提示可能倒字</>}</div>
    <details className={css.detail}><summary>看和弦与唱法</summary>
      <p>建议和弦　{plan.progression.slice(0,4).join(" → ")}　／　{plan.progression.slice(4).join(" → ")}</p>
      <p>调性与速度为写作建议。试听只演奏主旋律，保留你哼的起句，用在副歌第一句和第三句。</p>
      <p>按普通话词典声调和音高跳进提示可能倒字。换词需字数、逐字声调与末字韵母相同，多音字和变调请自己试唱。</p>
    </details>
    <div className={css.actions}>
      <button type="button" onClick={()=>void copy()}><Icon name="copy" size={16}/>{copied||"复制歌词"}</button>
      <button className={css.primary} type="button" onClick={download}><Icon name="down" size={16}/>保存手稿</button>
    </div>
    <div className={css.note}>手稿文件含歌词、和弦、音符与字位。刷新前请先保存。</div>
  </article>;
}
