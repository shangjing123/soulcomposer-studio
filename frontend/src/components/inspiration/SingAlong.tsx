"use client";
import {useEffect,useRef,useState} from "react";
import {BluetoothRisk,calibrateInput,recordWindow} from "@/lib/recording-audio";
import {encodeMonoWav} from "@/lib/audio-processing";
import {RATE} from "@/lib/recording-core";
import {exclusivePlayback} from "@/lib/inspiration";
import css from "./Songwriting.module.css";

type Props={src:string;title:string;duration:number;busy:(v:boolean)=>void};
export function SingAlong({src,title,duration,busy}:Props){
  const [offset,setOffset]=useState(0),[bypass,setBypass]=useState(false);
  const [running,setRunning]=useState(false),[risk,setRisk]=useState(false);
  const [mix,setMix]=useState(""),[note,setNote]=useState("");
  const control=useRef<AbortController|null>(null);
  useEffect(()=>()=>{control.current?.abort();busy(false)},[busy]);
  useEffect(()=>()=>{if(mix)URL.revokeObjectURL(mix)},[mix]);
  async function start(calibrate:boolean){
    if(control.current)return;
    const ctrl=new AbortController(),signal=ctrl.signal;
    control.current=ctrl;busy(true);setRunning(true);setNote(calibrate?"校准中，请打开扬声器":"正在准备麦克风…");
    document.querySelectorAll("audio").forEach(el=>el.pause());
    const choice={device:"",bypass,expectedHardware:"",onHardware:()=>{},onDevices:()=>{}};
    try{
      if(calibrate){
        const result=await calibrateInput(choice,signal);
        setOffset(result.offsetMs);setNote("已校准 "+result.offsetMs+" 毫秒");return;
      }
      const frames=Math.floor((duration-.04)*RATE);
      const raw=await recordWindow(choice,signal,{url:src,start:0,frames,offsetMs:offset,onLevel:()=>{},
        onClock:t=>setNote(t<0?"预备 "+Math.ceil(-t):"录唱中 · "+Math.max(0,Math.ceil(duration-t))+" 秒")});
      signal.throwIfAborted();
      const bed=await new OfflineAudioContext(1,1,RATE).decodeAudioData(await (await fetch(src,{signal})).arrayBuffer());
      signal.throwIfAborted();
      const a=bed.getChannelData(0),b=bed.getChannelData(Math.min(1,bed.numberOfChannels-1));
      let energy=0;
      for(const v of raw)energy+=v*v;
      const rms=Math.sqrt(energy/frames);
      if(rms<.0001)throw Error("没有收到有效歌声，检查输入设备后再试。");
      const gain=Math.min(8,.14/rms);
      for(let i=0;i<frames;i++)raw[i]=Math.tanh(raw[i]*gain+.30*(a[i]+b[i]));
      setMix(URL.createObjectURL(new Blob([encodeMonoWav(raw)],{type:"audio/wav"})));
      setNote("试唱已合成，离开本页前请保存。");
    }catch(e){
      if(e instanceof BluetoothRisk){
        setRisk(true);setNote("检测到蓝牙耳机，通话模式可能降至 8 kHz 单声道。建议改用内置麦克风和有线耳机。");
      }else setNote(signal.aborted?"录音已取消":e instanceof Error?e.message:"请允许麦克风后重试。");
    }finally{busy(false);setRunning(false);control.current=null}
  }
  return <details>
    <summary>跟着这版录唱</summary>
    <p className={css.note}>戴好有线耳机，听两声预备音后跟唱。录音仅在手机上合成。</p>
    <div className={css.changes}>
      {running?<button type="button" onClick={()=>control.current?.abort()}>取消录音</button>:<>
        <button type="button" onClick={()=>void start(true)}>延迟校准</button>
        <button type="button" onClick={()=>void start(false)}>开始录唱</button>
        {risk&&!bypass&&<button type="button" onClick={()=>{setBypass(true);setNote("可以重新开始录唱。")}}>仍使用当前设备</button>}
      </>}
    </div>
    <p role="status" className={css.note}>{note}</p>
    {mix&&<><audio controls src={mix} onPlay={e=>exclusivePlayback(e.currentTarget)}/><a href={mix} download={title+"-试唱.wav"}>保存试唱</a></>}
  </details>
}
