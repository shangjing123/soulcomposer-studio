"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api-client";
import { AUDIO_TYPES, convertOnComputer, excerptWav, readHumming, UnsupportedCodec } from "@/lib/audio-processing";
import { MemoExcerpt, type LocalMemo } from "./MemoExcerpt";
import { Icon } from "../StudioArt";
import { BLUETOOTH_WARNING } from "@/lib/device-audio-check";
import { BluetoothRisk, recordHumming, secureMic } from "@/lib/recording-audio";
import { RATE } from "@/lib/recording-core";
import { exclusivePlayback } from "@/lib/inspiration";
import type { HummingMetadata } from "@/types/studio";
import { InspirationCard } from "./InspirationCard";

export interface HummingClip { file?: File; url: string; metadata: HummingMetadata }
type Stage = "idle" | "preparing" | "countdown" | "recording" | "processing" | "sending";

function supportsMicrophone() {
  return secureMic() && typeof AudioContext === "function" && typeof AudioWorkletNode === "function";
}

export function HummingRecorderCard({ clip, onChange, onBusy, onIssue, disabled }: { onIssue: (value: boolean) => void; clip: HummingClip | null; onChange: (clip: HummingClip | null) => void; onBusy: (busy: boolean) => void; disabled: boolean }) {
  const [stage, setStage] = useState<Stage>("idle");
  const [canRecord, setCanRecord] = useState(false);
  const [levels, setLevels] = useState<number[]>([]);
  const [memo, setMemo] = useState<LocalMemo | null>(null);
  const [conversion, setConversion] = useState<Blob | null>(null);
  const [failed, setFailed] = useState(false);
  const [countdown, setCountdown] = useState(3);
  const [elapsed, setElapsed] = useState(0);
  const [warning, setWarning] = useState(false);
  const [error, setError] = useState("");
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState("");
  const epoch = useRef(0);
  const finish = useRef<AbortController | null>(null);
  const controller = useRef<AbortController | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  function release() {
    finish.current = null;
    controller.current?.abort(); controller.current = null;
  }
  useEffect(() => {
    setCanRecord(supportsMicrophone());
    const interrupt = () => {
      if (!document.hidden || !finish.current) return;
      epoch.current++; release(); setStage("idle"); onBusy(false);
      setError("已停止录音，未发送片段。请保持页面在前台，重新哼唱。");
    };
    document.addEventListener("visibilitychange",interrupt);
    return () => {
      document.removeEventListener("visibilitychange",interrupt);
      epoch.current++; release();
    };
  }, [onBusy]);
  function discard() {
    setMemo(null); setConversion(null); setFailed(false); setError(""); onIssue(false);
  }
  function cancel() {
    epoch.current++; release(); setStage("idle"); onBusy(false);
    if (!memo) discard();
  }
  async function prepare(blob: Blob, token: number, convert = false) {
    if (token !== epoch.current) return;
    setStage("processing"); onBusy(true); setError(""); setWarning(false);
    setFailed(false);
    controller.current = new AbortController();
    const signal = controller.current.signal;
    try {
      const audio = convert ? await convertOnComputer(blob, signal) : blob;
      const samples = await readHumming(audio, signal);
      if (token !== epoch.current) return;
      setMemo({samples, name:blob instanceof File ? blob.name : "我的哼唱", converted:convert});
      setConversion(null); onIssue(true);
    } catch (reason) {
      if (token !== epoch.current) return;
      setFailed(true); onIssue(true);
      setConversion(!convert && reason instanceof UnsupportedCodec ? blob : null);
      setError(reason instanceof Error && /[\u4e00-\u9fff]/.test(reason.message) ? reason.message :
        convert ? "转换失败，请检查连接或选择其他录音。" : "无法读取文件，请重新导出为 M4A、MP3 或 WAV。");
    } finally {
      if (token === epoch.current) {release();setStage("idle");onBusy(false)}
    }
  }
  async function analyze(file: File, token: number, liveSamples?: Float32Array) {
    if (token !== epoch.current) return;
    document.querySelectorAll("audio").forEach(a=>a.pause());
    controller.current = new AbortController();
    setStage("sending"); onBusy(true); setError("");
    try {
      const metadata = await api.analyzeHumming(file, controller.current.signal);
      if (token !== epoch.current) return;
      onChange({file,metadata,url:URL.createObjectURL(file)});
      discard();
    } catch (reason) {
      if (token !== epoch.current) return;
      if (liveSamples) {
        setMemo({ samples: liveSamples, name:"我的哼唱", converted:false });
        onIssue(true);
      }
      setError(reason instanceof TypeError ? "没有连上工作台，选段已保留。请检查网络后重试。" :
        reason instanceof Error ? reason.message : "无法分析录音，请重试。");
    } finally {
      if (token === epoch.current) {release();setStage("idle");onBusy(false)}
    }
  }
  function confirm(file: File) {
    if (!memo || disabled || stage !== "idle") return;
    void analyze(file, ++epoch.current);
  }
  async function start(allowBluetooth = false) {
    if (disabled || stage !== "idle" || memo || controller.current) return;
    discard();
    const token = ++epoch.current;
    document.querySelectorAll("audio").forEach(a=>a.pause());
    setWarning(false); setStage("preparing"); onBusy(true); setLevels([]); setElapsed(0);
    const capture = controller.current = new AbortController();
    const stop = finish.current = new AbortController();
    try {
      const samples = await recordHumming({
        device:deviceId, bypass:allowBluetooth, expectedHardware:"", onHardware:()=>{}, onDevices:setDevices
      }, capture.signal, stop.signal, seconds=>{
        setCountdown(seconds); setStage("countdown");
      }, (seconds,peak)=>{
        setStage("recording"); setElapsed(seconds);
        setLevels(previous=>[...previous.slice(-39),peak]);
      });
      if (token !== epoch.current) return;
      finish.current = null;
      const file = excerptWav(samples,0,samples.length/RATE);
      await analyze(file, token, samples);
    } catch (reason) {
      if (token !== epoch.current) return;
      release(); setStage("idle"); onBusy(false);
      if (reason instanceof BluetoothRisk) { setWarning(true); return; }
      if (reason instanceof DOMException && reason.name === "NotAllowedError") {
        setError("请在浏览器的网站设置中允许麦克风，然后点「开始哼唱」重试。");
      } else if (reason instanceof DOMException && reason.name === "NotFoundError") {
        setError("没有找到麦克风，请检查设备后重试。");
      } else {
        setError(reason instanceof Error && /[一-龥]/.test(reason.message) ? reason.message :
          "麦克风暂时不可用。请关闭占用麦克风的应用，再试一次。");
      }
    }
  }
  function upload(file?: File) {
    if (!file || disabled || stage !== "idle" || memo) return;
    document.querySelectorAll("audio").forEach(a=>a.pause());
    setConversion(null);
    void prepare(file, ++epoch.current);
  }

  const busy = stage !== "idle";
  return <InspirationCard title="哼一段旋律" subtitle={canRecord?"哼唱 8–15 秒，只取音高和节奏，不转写歌词。":"选取 8–15 秒，只取旋律，不转写歌词。"} active={!!clip} symbol="♩">
    <div className="humming-zone" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();upload(e.dataTransfer.files[0])}}>
      {memo ? <MemoExcerpt memo={memo} sending={stage==="sending"} error={error} onEdit={()=>setError("")}
        onConfirm={confirm} onDiscard={discard} onCancel={cancel}/> : busy ?
        <div className="capture-state">
          {stage==="recording" && <div className="live-levels" role="img" aria-label="实时音量">
            {Array.from({length:40},(_,i)=>{
              const peak=levels[levels.length-40+i];
              return <i key={i} data-input={peak!==undefined} style={{height:(peak?Math.min(100,6+Math.sqrt(peak)*130):6)+"%"}}/>;
            })}
          </div>}
          <span className="capture-time" aria-hidden="true">{stage==="countdown" ? countdown : stage==="recording" ? elapsed.toFixed(1)+"s" : "◌"}</span>
          <span role="status">{stage==="preparing"?"正在连接麦克风…":stage==="countdown"?"准备好，轻轻哼唱":
            stage==="recording"?(elapsed>=2 && levels.every(p=>p<0.001)?"声音很轻，请靠近麦克风":"至少 8 秒 · 15 秒自动结束"):
            stage==="sending"?"正在识别旋律…":conversion?"正在电脑上转换录音…":"正在本机读取录音…"}</span>
          <div className="capture-actions">
            {stage==="recording" && <button type="button" className="record-button" disabled={elapsed<8} onClick={()=>finish.current?.abort()}>完成录音</button>}
            <button type="button" className="text-button" onClick={cancel}>{stage==="sending"?"停止等待":"取消"}</button>
          </div>
        </div> : <>
        {clip ? <div className="humming-preview">
          <div className="memo-heading"><Icon name="check"/><strong>已加入灵感</strong><span>{clip.metadata.duration_sec.toFixed(1)} 秒</span></div>
          <div className="actual-wave" aria-label="哼唱采样波形">{clip.metadata.waveform_peaks?.map((peak,i)=><i key={i} style={{height:Math.max(4,peak*100)+"%"}}/>)}</div>
          {clip.url&&<audio controls preload="metadata" src={clip.url} onPlay={e=>exclusivePlayback(e.currentTarget)} aria-label="回听我的哼唱"/>}
          <p>{clip.metadata.median_f0_hz ? "中位音高 "+Math.round(clip.metadata.median_f0_hz)+" Hz" : "音高待确认"}
            {clip.metadata.bpm ? " · 约 "+clip.metadata.bpm+" BPM" : " · 节拍待确认"}</p>
          <button type="button" className="text-button" disabled={disabled} onClick={()=>{discard();onChange(null)}}>移除片段</button>
        </div> : <div className="mic-hero"><div aria-hidden="true"/><p>{canRecord?"跟着感觉，哼一小段":"从录音里，选一段旋律"}</p></div>}
        <div className="capture-actions">
          {canRecord && <button type="button" className="record-button memo-live" disabled={disabled} onClick={()=>void start()}>
            <Icon name="mic" size={19}/>{clip?"重新录一段":"开始哼唱"}
          </button>}
          <button type="button" className={(canRecord?"text-button":"record-button")+" memo-import"} disabled={disabled} onClick={()=>fileInput.current?.click()}>
            <Icon name="audioFile" size={17}/>{clip?"更换录音":"导入录音"}
          </button>
        </div>
        {canRecord ? <p className="memo-formats">录完自动发送至工作台分析，取消录音不会发送。</p> :
          !clip && <p className="memo-formats">M4A、MP3、WAV 等，最多 5 分钟、20 MB</p>}
      </>}
      <input ref={fileInput} aria-label="上传哼唱音频" type="file" hidden accept={AUDIO_TYPES} disabled={disabled||busy||!!memo}
        onChange={e=>{const file=e.currentTarget.files?.[0];e.currentTarget.value="";upload(file)}}/>
    </div>
    {!memo && !busy && <>
      {error && <p className="form-error" role="alert">{error}</p>}
      {conversion && <div className="conversion">
        <p>工作台电脑将收到整个文件，仅转换前 15 秒供试听。也可以重新选择文件。</p>
        <button type="button" className="secondary-button" onClick={()=>void prepare(conversion,++epoch.current,true)}>同意发送原文件并转换</button>
      </div>}
      {failed && <button className="text-button" type="button" onClick={discard}>{clip?"沿用上一段":"不使用这段录音"}</button>}
      {devices.length>1 && <label className="device-choice">录音麦克风<select value={deviceId} disabled={disabled} onChange={e=>setDeviceId(e.target.value)}>
        <option value="">系统默认</option>{devices.filter(d=>d.deviceId && d.deviceId!=="default").map((d,i)=>
          <option key={d.deviceId} value={d.deviceId}>{d.label || "麦克风 "+(i+1)}</option>)}</select></label>}
      {warning && <div className="device-warning" role="alert"><p>{BLUETOOTH_WARNING}</p>
        <button type="button" className="secondary-button" disabled={disabled} onClick={()=>void start(true)}>仍用此麦克风</button></div>}
      {!clip && <p className="memo-trust"><Icon name="check" size={16}/>
        {canRecord?"只在你点「开始哼唱」后开启麦克风，不使用摄像头。":"此页面无法开启麦克风，请用 HTTPS 主页和支持录音的浏览器。"}
      </p>}
    </>}
  </InspirationCard>;
}
