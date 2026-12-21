"use client";
import { useEffect, useRef, useState } from "react";
import { exclusivePlayback } from "@/lib/inspiration";
import { Icon } from "./StudioArt";

// Read only a small set of frames per bar from our interleaved PCM WAVs.
// No second audio context or real-time microphone access is needed.
function amplitudes(buffer:ArrayBuffer) {
  const data=new DataView(buffer);
  if(data.getUint32(0)!==0x52494646) return [];
  let stride=0,bits=0;
  for(let i=12;i+8<buffer.byteLength;){
    const tag=data.getUint32(i), length=data.getUint32(i+4,true);
    if(tag===0x666d7420){stride=data.getUint16(i+20,true);bits=data.getUint16(i+22,true);}
    if(tag===0x64617461 && stride && (bits===16 || bits===24)){
      const frames=Math.floor(Math.min(length,buffer.byteLength-i-8)/stride);
      const heights=Array.from({length:76},(_,j)=>{
        let sum=0;
        for(let t=0;t<110;t++) {
          const frame=Math.floor((j+t/110)*frames/76);
          const value=data.getInt16(i+8+frame*stride+bits/8-2,true);
          sum+=value*value;
        }
        return Math.sqrt(sum);
      });
      const max=Math.max(1,...heights);
      return heights.map(v=>Math.round(v*98/max));
    }
    i+=8+length+length%2;
  }
  return [];
}
const clock=(time:number)=>"0:"+String(Math.floor(time)).padStart(2,"0");

function previewPeaks(value:unknown):value is {m4a:true;peaks:number[]} {
  return !!value && typeof value==="object" && "m4a" in value && value.m4a===true &&
    "peaks" in value && Array.isArray(value.peaks) && value.peaks.length===76 &&
    value.peaks.every(v=>Number.isFinite(v) && v>=0 && v<=100);
}

interface WaveProps {
  src:string; label:string; peaks?:number[]; caption?:string; listenLabel?:string;
  buttonOnly?:"A"|"B";
  onStart?:(audio:HTMLAudioElement)=>void;
  onManualPlay?:(audio:HTMLAudioElement)=>void;
  onPosition?:(seconds:number,scrub:boolean)=>void;
}
export function WavePlayer({src,label,peaks,onStart,onPosition,onManualPlay,caption,listenLabel,buttonOnly}:WaveProps) {
  const ref=useRef<HTMLAudioElement>(null);
  const preview=!peaks && /(?:^|\/)hook_ver_[ab]\.wav$/.test(src) ? src.slice(0,-4) : null;
  const wantsPlay=useRef(false);
  const [position,setPosition]=useState(0);
  const [playing,setPlaying]=useState(false);
  const [shape,setShape]=useState<number[]>([]);
  const [error,setError]=useState(false);
  const positionCallback=useRef(onPosition);
  useEffect(()=>{positionCallback.current=onPosition},[onPosition]);
  useEffect(()=>{
    if(!playing || !positionCallback.current) return;
    // Browser timeupdate can skip short syllables. Always follow the real audio clock.
    const clock=window.setInterval(()=>{
      const audio=ref.current;
      if(audio && !audio.paused && !audio.seeking) positionCallback.current?.(audio.currentTime,false);
    },50);
    return ()=>window.clearInterval(clock);
  },[playing]);
  useEffect(()=>{
    const audio=ref.current;
    if(peaks || !audio) return;
    const task=new AbortController();
    const manifest=new AbortController();
    const timeout=window.setTimeout(()=>manifest.abort(),2500);
    async function load(player:HTMLAudioElement) {
      if(preview) {
        try {
          const response=await fetch(preview+".preview.json",{signal:manifest.signal});
          const data:unknown=response.ok ? await response.json() : null;
          if(task.signal.aborted) return;
          if(previewPeaks(data)) {
            if(!buttonOnly) setShape(data.peaks);
            // A tap or an A/B switch before the manifest arrives already uses WAV.
            // Never interrupt that playback or trust a URL from the manifest.
            if(player.paused && !player.currentTime && !player.readyState && !wantsPlay.current &&
              player.canPlayType('audio/mp4; codecs="mp4a.40.2"')) {
              player.src=preview+".m4a";
            }
            player.preload="metadata";
            return;
          }
        } catch { /* Older takes and unavailable manifests use the WAV below. */ }
        finally { clearTimeout(timeout); }
      }
      if(task.signal.aborted || buttonOnly) return;
      const response=await fetch(src,{signal:task.signal});
      if(response.ok) {
        player.preload="metadata";
        const values=amplitudes(await response.arrayBuffer());
        if(!task.signal.aborted) setShape(values);
      }
    }
    void load(audio).catch(()=>{});
    return ()=>{clearTimeout(timeout);manifest.abort();task.abort();audio.pause()};
  },[peaks,preview,src,buttonOnly]);
  const values=peaks??shape;
  function failed(audio:HTMLAudioElement) {
    if(audio!==ref.current) return;
    if(preview && audio.getAttribute("src")===preview+".m4a") {
      const at=audio.currentTime;
      const resume=wantsPlay.current || !audio.paused;
      audio.src=src;
      if(at>0) audio.currentTime=at;
      if(resume) play(audio);
      return;
    }
    wantsPlay.current=false;
    setPlaying(false);
    setError(true);
  }
  function play(audio:HTMLAudioElement) {
    const requested=audio.src;
    wantsPlay.current=true;
    void audio.play().catch(reason=>{
      if(reason.name!=="AbortError" && audio.src===requested) failed(audio);
    });
  }
  function toggle(){
    const audio=ref.current;
    if(!audio)return;
    if(!audio.paused) audio.pause();
    else {
      if(error) audio.load();
      onManualPlay?.(audio);
      play(audio);
    }
  }
  function update(seconds:number,scrub=false) {
    setPosition(seconds);
    onPosition?.(seconds,scrub);
  }
  const audioElement=<audio key={src} ref={ref} aria-label={label} src={src} preload={preview?"none":"metadata"}
      onPlay={e=>{wantsPlay.current=true;exclusivePlayback(e.currentTarget);setError(false);setPlaying(true);onStart?.(e.currentTarget)}}
      onPause={e=>{if(e.currentTarget.paused){wantsPlay.current=false;setPlaying(false)}}}
      onTimeUpdate={e=>update(e.currentTarget.currentTime)} onSeeked={e=>update(e.currentTarget.currentTime)}
      onError={e=>failed(e.currentTarget)} onEnded={()=>{wantsPlay.current=false;setPlaying(false)}} />;
  if(buttonOnly) return <>
    {audioElement}
    <button type="button" aria-pressed={playing} onClick={toggle}>
      <Icon name={playing?"pause":error?"replay":"play"} size={18}/>
      {playing?"暂停":error?"重试":"试听"} {buttonOnly}
    </button>
  </>;
  return <div className={"wave-deck"+(playing?" is-playing":"")}>
    {audioElement}
    <button type="button" className="spin-key" aria-label={(playing?"暂停":"播放")+label} onClick={toggle}><Icon name={playing?"pause":"play"} size={19}/>{listenLabel&&(playing?"暂停试听":listenLabel)}</button>
    <div className="wave-line">
      {caption&&<span>{caption}</span>}
      <div className="wave-scrub">
        <div aria-hidden="true" className="wave-shape">
          {values.map((h,i)=><i key={i} style={{height:Math.max(7,peaks?h*h/100:h)+"%"}} className={i/values.length<position/30?"heard":""}/>)}
        </div>
        <input aria-label={label+"进度"} type="range" min={0} max={30} step={.05} value={Math.min(position,30)}
          onChange={e=>{const t=Number(e.currentTarget.value);if(ref.current)ref.current.currentTime=t;update(t,true)}}/>
      </div>
    </div>
    <time>{error?"重试":clock(position>0?position:30)}</time>
  </div>;
}
