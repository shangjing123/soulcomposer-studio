import { useState } from "react";
import { EXAMPLES } from "@/lib/inspiration";
import { previewPeaks } from "@/lib/preview-peaks";
import { Brand, Icon } from "../StudioArt";
import { WavePlayer } from "../WavePlayer";

interface PosterProps {
  values: string[];
  count: number;
  source: string;
  disabled: boolean;
  melodyOnly?: boolean;
  optionalInputs?: boolean;
  onOpen: (sheet: number | "mix" | "examples" | "shelf") => void;
  onStart: () => void;
}

function PressMark() {
  return <svg className="press-mark" viewBox="0 0 100 100" aria-hidden="true">
    <defs><path id="imprint" d="M50 50m-38 0a38 38 0 1 1 76 0a38 38 0 1 1 -76 0"/></defs>
    <text><textPath href="#imprint" textLength="238">SOULCOMPOSER ✦ MUSIC STUDIO ✦ </textPath></text>
    <path d="M50 29C52 46 54 48 71 50C54 52 52 54 50 71C48 54 46 52 29 50C46 48 48 46 50 29Z"/>
  </svg>;
}

const cards = [
  {field:1, label:"曲风情绪", hint:"选风格与心情", icon:"music", style:"style-note"},
  {field:2, label:"文字故事", hint:"记下灵感碎片", icon:"pen", style:"lyric-note"},
  {field:"mix", label:"副歌编曲", hint:"乐器与空间", icon:"tune", style:"mix-note"}
] as const;

const melodyCards = [
  cards[0],
  {field:0, label:"参考歌手", hint:"唱腔与音色", icon:"voice", style:"lyric-note"},
  {field:3, label:"哼唱旋律", hint:"录音或导入", icon:"wave", style:"mix-note"}
] as const;

export function StudioPoster({values, count, source, disabled, onOpen, onStart, melodyOnly=false, optionalInputs=false}:PosterProps) {
  const [demo,setDemo]=useState(0);
  const [hasListened,setHasListened]=useState(false);
  const sample=EXAMPLES[demo].label;
  return <section className="studio-poster" aria-label="声律工坊">
    <header className="house-header">
      <Brand/>
      <nav aria-label="工作室">
        {melodyOnly ? <>
          <button type="button" disabled={disabled} onClick={()=>onOpen(0)}>选歌手</button>
          <button type="button" disabled={disabled} onClick={()=>onOpen(1)}>选曲风</button>
          <button type="button" disabled={disabled} onClick={()=>onOpen(3)}>哼唱</button>
        </> : <>
          <button type="button" onClick={onStart}>灵感创作</button>
          <button type="button" disabled={disabled} onClick={()=>onOpen("mix")}>编曲室</button>
          <button type="button" disabled={disabled} onClick={()=>onOpen("examples")}>样曲库</button>
        </>}
      </nav>
      <button type="button" className="my-records" disabled={disabled} onClick={()=>melodyOnly ? onStart() : onOpen("shelf")}>
        {melodyOnly ? "旋律工作台" : "我的作品"}<Icon name={melodyOnly?"down":"open"} size={15}/>
      </button>
    </header>
    <PressMark/>
    <div className="poster-copy">
      <h1 lang="en">Your story,<em>set to music.</em></h1>
      {optionalInputs?<p>从一句话、一种心情，<br/>或一段哼唱开始。</p>:melodyOnly ? <p>选一位喜欢的歌手，哼一段自己的旋律。<br/>听听它适合怎样唱。</p>
        : <p>把你的故事和哼唱写成歌。<br/>任选两份灵感，跟着两版器乐副歌看词。</p>}
      <div className="poster-actions">
        <button type="button" onClick={onStart} className="start-writing">
          {melodyOnly ? values[3] ? "查看旋律" : "开始创作" : count ? count>=2?"查看创作设置":"再添一份灵感" : "开始创作"}<Icon name="arrow" size={17}/>
        </button>
        {melodyOnly ? <button type="button" className="spin-key" disabled={disabled} onClick={()=>onOpen("examples")}>
          <Icon name="music" size={17}/>试试示例</button> : <div className={hasListened?"sample-player sample-active":"sample-player"}>
          <WavePlayer key={demo} label={"示例 "+sample} listenLabel="试听样曲" caption={sample} onStart={()=>setHasListened(true)}
            src={"/studio/take-"+demo+".m4a"} peaks={previewPeaks[demo]}/>
          <button type="button" className="next-demo" aria-label="下一首示例"
            onClick={()=>setDemo(i=>(i+1)%EXAMPLES.length)}><Icon name="next" size={16}/></button>
        </div>}
      </div>
    </div>
    <svg className="orbit-path" aria-hidden="true" viewBox="0 0 1000 500" preserveAspectRatio="none">
      <path d="M149 184C116 377 307 359 480 367S895 374 853 238" fill="none" stroke="currentColor" vectorEffect="non-scaling-stroke"/>
    </svg>
    <button className="floating-page voice-page" aria-label="录入哼唱旋律" type="button" disabled={disabled} onClick={()=>onOpen(3)}>
      <span className="voice-print" aria-hidden="true">{[6,13,21,11,18,26,31,19,10,15,5].map((height,i)=><i style={{height}} key={i}/>)}</span>
      <strong>哼唱旋律</strong>
      <small>{values[3]||"哼一段旋律\n只需 8–15 秒"}</small>
      <Icon name={values[3]?"check":"open"} size={15}/>
    </button>
    <button className="floating-page singer-page" aria-label="选择参考歌手" type="button" disabled={disabled} onClick={()=>onOpen(0)}>
      <span className="artist-faces" aria-hidden="true"><i/><i/><i/><b><Icon name={values[0]?"check":"plus"} size={14}/></b></span>
      <strong>参考歌手</strong>
      <small>{values[0]||"选择喜欢的\n唱腔与音色"}</small>
    </button>
    <div className="portrait-stage">
      <div className="behind-frames" aria-hidden="true"><i/><i/><i/></div>
      <img src="/studio/portrait.jpg" className="song-portrait" alt="" fetchPriority="high" width={1536} height={1024}/>
      <div aria-hidden="true" className="film-cut peak"/><div aria-hidden="true" className="film-cut crescent"/>
      {(melodyOnly?melodyCards:cards).map(({field,label,hint,icon,style})=>{
        const detail=field==="mix"?"":values[field];
        return <button key={field} aria-label={"编辑"+label} type="button" className={"glass-note "+style}
          disabled={disabled} onClick={()=>onOpen(field)}>
          <span className="note-badge"><Icon name={detail?"check":icon} size={17}/></span>
          <span><strong>{label}</strong><small>{detail||hint}</small></span>
        </button>;
      })}
    </div>
    <div className="imprint-foot">
      <span aria-hidden="true">✦</span>
      <span className="creation-source" role="status">{source}</span>
    </div>
  </section>;
}
