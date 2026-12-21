import { useEffect, useMemo, useState } from "react";
import { excerptWav } from "@/lib/audio-processing";
import { exclusivePlayback } from "@/lib/inspiration";
import { RATE } from "@/lib/recording-core";
import { Icon } from "../StudioArt";

export type LocalMemo = {samples: Float32Array; name: string; converted: boolean};

function peaks(samples: Float32Array) {
  const bars = 80;
  const width = samples.length/bars;
  const heights = Array.from({length:bars}, (_,i)=>{
    let peak = 0;
    for(let j=Math.floor(i*width); j<(i+1)*width; j+=Math.max(1,Math.floor(width/512))) {
      peak = Math.max(peak,Math.abs(samples[j]));
    }
    return peak;
  });
  const max = Math.max(.001, ...heights);
  return heights.map(h=>Math.max(5, 94*h/max));
}

interface Props {
  memo: LocalMemo;
  sending: boolean;
  error: string;
  onEdit: () => void;
  onConfirm: (file: File) => void;
  onDiscard: () => void;
  onCancel: () => void;
}

export function MemoExcerpt({memo, sending, error, onEdit, onConfirm, onDiscard, onCancel}: Props) {
  const {samples}=memo;
  const total=Math.floor(samples.length*10/RATE)/10;
  const [start,setStart]=useState(0);
  const [length,setLength]=useState(Math.min(total,15));
  const bars=useMemo(()=>peaks(samples),[samples]);
  const [preview,setPreview]=useState<{url:string;file:File;start:number;length:number}|null>(null);
  const end=start+length;
  const ready=preview?.start===start && preview.length===length;
  useEffect(()=>{
    let url="";
    const timer=window.setTimeout(()=>{
      const file=excerptWav(samples,start,length);
      url=URL.createObjectURL(file);
      setPreview({file,url,start,length});
    },80);
    return ()=>{window.clearTimeout(timer);if(url)URL.revokeObjectURL(url)};
  },[samples,start,length]);

  return <div className="memo-excerpt">
    <div className="memo-heading"><Icon name="wave"/><strong>{memo.name}</strong><span>{total.toFixed(1)} 秒</span></div>
    <div className="memo-window" aria-hidden="true">
      <div style={{left:start/total*100+"%",width:length/total*100+"%"}}/>
      {bars.map((height,i)=><i key={i} style={{height:height+"%"}} data-active={i*total/bars.length>=start && i*total/bars.length<end}/>)}
    </div>
    <div className="memo-time"><span>{start.toFixed(1)} – {end.toFixed(1)} 秒</span><b>选中 {length.toFixed(1)} 秒</b></div>
    {total>8 && <div className="memo-ranges">
      <label>选段起点<input type="range" min="0" max={(total-length).toFixed(1)} step="0.1" value={start}
        disabled={sending||length===total} aria-valuetext={start.toFixed(1)+" 秒"}
        onChange={e=>{onEdit();setStart(e.currentTarget.valueAsNumber)}}/></label>
      <label>选段时长<input type="range" min="8" max={Math.min(total,15)} step="0.1" value={length}
        disabled={sending} aria-valuetext={length.toFixed(1)+" 秒"}
        onChange={e=>{const n=e.currentTarget.valueAsNumber;onEdit();setStart(Math.min(start,Math.round((total-n)*10)/10));setLength(n)}}/></label>
    </div>}
    <audio controls aria-label="试听选段" preload="metadata" src={ready?preview.url:undefined} onPlay={e=>exclusivePlayback(e.currentTarget)}/>
    <p className="memo-notice">{memo.converted?"电脑已转换录音。":"在本机回听。"}确认后将选段发到工作台分析音高。</p>
    {error && <p className="form-error" role="alert">{error}</p>}
    <div className="capture-actions">
      <button type="button" className="text-button" onClick={sending?onCancel:onDiscard}>{sending?"取消":"放弃选段"}</button>
      <button type="button" className="primary-button" disabled={!ready||sending} onClick={()=>{if(ready)onConfirm(preview.file)}}>
        {sending?"正在分析…":error?"重试这段录音":"使用这段录音"}
      </button>
    </div>
  </div>;
}
