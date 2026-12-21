"use client";
import { useEffect, useRef, useState } from "react";
import type { MelodyReading, PerformedNote } from "@/types/studio";
import type { Instrument } from "@/lib/melody-audit";
import { api } from "@/lib/api-client";
import { exclusivePlayback } from "@/lib/inspiration";
import { Icon } from "../StudioArt";
import type { HummingClip } from "./HummingRecorderCard";
import css from "./MelodyDesk.module.css";

type Track = "raw" | "notes";
const instruments = [["acoustic","木吉他"],["piano","钢琴"],["electric","清音电吉他"]] as const;

export function MelodyCompare({clip,reading,edit,instrument,onInstrument}:{
  clip:HummingClip; reading:MelodyReading; edit:()=>void;
  instrument:Instrument; onInstrument:(value:Instrument)=>void;
}) {
  const raw=useRef<HTMLAudioElement>(null), tones=useRef<HTMLAudioElement>(null);
  const takes=useRef(new Map<Instrument,string>());
  const resume=useRef(false);
  const [source,setSource]=useState("");
  const [failed,setFailed]=useState(false);
  const [attempt,setAttempt]=useState(0);
  const [playing,setPlaying]=useState<Track|null>(null);
  const [view,setView]=useState<Track>("raw");
  const [cursor,setCursor]=useState(0);
  const [error,setError]=useState("");
  const selected=useRef<Track>("raw");
  const duration=clip.metadata.duration_sec;
  const notes:PerformedNote[]=reading.phrase?.length?reading.phrase:reading.notes;
  const connected=view==="notes"&&!!reading.phrase?.length;
  const displayed:PerformedNote[]=connected?notes:reading.notes;
  const pitches=reading.notes.map(n=>n.midi);
  const low=Math.min(...pitches),high=Math.max(...pitches);
  const y=(midi:number)=>44.5-(midi-(high+low)/2)*68/Math.max(4,high-low);
  const passing=notes.filter(n=>n.articulation==="passing").length;
  const player=(id:Track)=>id==="raw"?raw.current:tones.current;

  useEffect(()=>{
    const cache=takes.current;
    return ()=>{
      cache.forEach(url=>URL.revokeObjectURL(url));
      cache.clear();
    };
  },[notes,duration]);

  useEffect(()=>{
    if(!notes.length)return;
    const cached=takes.current.get(instrument);
    if(cached){setSource(cached);return}
    const request=new AbortController();
    void api.playMelody({notes,duration_sec:duration,instrument},request.signal).then(wav=>{
      if(request.signal.aborted)return;
      const url=URL.createObjectURL(wav);
      takes.current.set(instrument,url);
      setSource(url);
    }).catch(()=>{
      if(!request.signal.aborted){resume.current=false;setFailed(true)}
    });
    return ()=>request.abort();
  },[notes,duration,instrument,attempt]);

  function choose(next:Instrument){
    if(next===instrument)return;
    const audio=tones.current;
    if(audio&&!audio.paused){
      setCursor(audio.currentTime);
      resume.current=true;
      audio.pause();
    }
    setSource("");setFailed(false);setError("");
    onInstrument(next);
  }

  async function switchTrack(id:Track) {
    resume.current=false;
    const next=player(id), prior=player(selected.current);
    if(!next) return;
    if(next===prior&&!next.paused){next.pause();return}
    setError("");
    const time=prior&&!prior.paused ? prior.currentTime : cursor;
    selected.current=id;
    exclusivePlayback(next);
    try {
      next.currentTime=time>duration-.09?0:time;
      await next.play();
    } catch(e) {
      if(!(e instanceof DOMException && e.name==="AbortError")) setError("未能播放，点一下再试。");
    }
  }

  function channel(id:Track,url:string,label:string) {
    const pending=id==="notes"&&!url;
    return <div>
      <audio data-track={id} preload="auto" ref={id==="raw"?raw:tones} src={url||undefined}
        onLoadedMetadata={()=>{
          if(id!=="notes"||!resume.current)return;
          resume.current=false;
          if(selected.current==="notes"&&!document.querySelector("dialog[open]")&&!document.hidden)void switchTrack(id);
        }}
        onError={()=>{
          if(id!=="notes"||!url)return;
          takes.current.delete(instrument);
          URL.revokeObjectURL(url);
          resume.current=false;setSource("");setFailed(true);
        }}
        onPlaying={()=>{if(selected.current===id){setPlaying(id);setView(id)}}}
        onTimeUpdate={e=>{if(selected.current===id&&e.currentTarget.readyState&&!resume.current)setCursor(e.currentTarget.currentTime)}}
        onPause={()=>setPlaying(was=>was===id?null:was)}
        onEnded={()=>{if(selected.current===id){setPlaying(null);setCursor(0)}}}/>
      {pending?<button type="button" disabled={!failed} onClick={()=>{setFailed(false);setAttempt(n=>n+1)}}>
        {failed?"重试加载琴音":"准备琴音…"}
      </button>:<button type="button" onClick={()=>void switchTrack(id)} aria-pressed={playing===id}>
        <Icon name={playing===id?"pause":"play"} size={15}/>{playing===id?"暂停":"听"}{label}
      </button>}
    </div>;
  }
  return <section aria-label="旋律对照" className={css.compare}>
    <header><h3>{notes.length?reading.motion:"再哼一段试试"}</h3>
      <button className={css.link} type="button" onClick={edit}><Icon name="replay" size={16}/>重新录入</button></header>
    {notes.length>0 ? <>
      <p>{connected
        ? <>{reading.pitch_range} · 连奏{passing>0&&" · "+passing+" 个经过音"} · {notes.filter(n=>n.articulation==="attack").length} 句</>
        : <>{reading.pitch_range} · {reading.notes.length} 个音 · {reading.pauses} 处停顿 · {reading.bpm?"约 "+reading.bpm+" BPM":"节拍待定"}</>}</p>
      <div className={css.score}>
        <svg viewBox="0 0 320 90" preserveAspectRatio="none" aria-label={connected?"连奏旋律走向":"哼唱音高走向"} role="img">
          {[9,27,45,63,81].map(y=><path key={y} stroke="#e5e3dd" d={"M0 "+y+"h320"}/>)}
          {connected&&notes.map((n,i)=>{
            if(!i||n.articulation==="attack")return null;
            const prev=displayed[i-1],x=n.start_sec*320/duration;
            const bend=Math.min(6,Math.min(n.end_sec-n.start_sec,prev.end_sec-prev.start_sec)*125/duration);
            return <path key={n.start_sec} data-link="" stroke="#ab99e3" strokeWidth="2.6" fill="none"
              d={`M${x-bend} ${y(prev.midi)} C${x} ${y(prev.midi)},${x} ${y(n.midi)},${x+bend} ${y(n.midi)}`}/>;
          })}
          {displayed.map(n=>{
            const articulation=n.articulation;
            const added=articulation==="passing";
            return <rect key={n.start_sec} data-midi={n.midi} data-articulation={articulation}
              fill={n.start_sec<=cursor&&cursor<n.end_sec?"#674eca":added?"#967ed9":"#211f1c"}
              x={n.start_sec*320/duration} y={y(n.midi)-(added?2.5:3.5)}
              width={Math.max(1.5,(n.end_sec-n.start_sec)*320/duration-1.5)} height={added?5:7} rx={3.5}/>;
          })}
          <line x1={320*cursor/duration} y1="0" x2={320*cursor/duration} y2="90" stroke="#7259d0" strokeWidth="1.5"/>
        </svg>
        <input type="range" aria-label="对照播放位置" min={0} max={duration} step=".01" value={cursor}
          onChange={e=>{const t=Number(e.target.value);setCursor(t);const el=player(selected.current);if(el)el.currentTime=t;}}/>
      </div>
      <div className={css.time}><span>{cursor.toFixed(1)} 秒</span><span>{duration.toFixed(1)} 秒</span></div>
      <div className={css.instruments} role="group" aria-label="旋律音色">
        {instruments.map(([id,name])=><button key={id} type="button" aria-pressed={instrument===id}
          onClick={()=>choose(id)}>{name}</button>)}
      </div>
    </> : <p>没有听到连贯的音高变化。靠近麦克风，唱出两句有起伏的旋律。</p>}
    <div className={css.transport}>{clip.url&&channel("raw",clip.url,"原声")}{notes.length>0&&channel("notes",source,"旋律")}</div>
    {failed&&<p role="alert">琴音没加载成功。可重试或换一种乐器，原声仍可播放。</p>}
    {error&&<p role="alert">{error}</p>}
    {notes.length>0&&<p className={css.listenHint}>{connected
      ? (passing?"浅紫色是补入的经过音，留白处换气。":"按乐句连奏，留白处换气。")+"拖动可跳听。"
      : "听旋律时，乐器会把你哼的音连成乐句。"}</p>}
  </section>;
}
