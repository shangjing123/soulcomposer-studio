import { alignSamples, measureDelay, RATE, releaseStreamOnCancel } from './recording-core';
import { verifyAudioFile } from './audio-processing';
import { isBluetoothLabel, microphoneDevices } from './device-audio-check';

export class BluetoothRisk extends Error {
  constructor(public deviceLabel:string){super('这个输入可能是蓝牙耳机。');}
}
export function hardwareKey(track:MediaStreamTrack,outputs:Pick<MediaDeviceInfo,'deviceId'|'label'>[]=[]){
  // Browser group IDs can rotate on every document load for the same hardware.
  const s=track.getSettings();return JSON.stringify([s.deviceId||'',track.label||'',s.sampleRate||0,s.channelCount||0,outputs.map(d=>[d.deviceId,d.label]).sort()]);
}
export const secureMic=()=>window.isSecureContext&&!!navigator.mediaDevices?.getUserMedia;
export interface InputChoice { device:string; bypass:boolean; expectedHardware:string; onHardware:(key:string)=>void; onDevices:(d:MediaDeviceInfo[])=>void }
async function withInput<T>(choice:InputChoice,signal:AbortSignal,run:(stream:MediaStream,context:AudioContext,signal:AbortSignal)=>Promise<T>){
  if(!secureMic())throw Error('麦克风需要 HTTPS 或本机 localhost。可改为上传干声文件。');
  const ctx=new AudioContext({sampleRate:RATE,latencyHint:'interactive'});
  const owner=new AbortController(),cancel=()=>owner.abort(signal.reason);
  signal.addEventListener('abort',cancel,{once:true});if(signal.aborted)cancel();
  const close=()=>{if(ctx.state!=='closed')void ctx.close().catch(()=>{});};owner.signal.addEventListener('abort',close,{once:true});
  try{
    await ctx.resume();owner.signal.throwIfAborted();
    if(!ctx.audioWorklet)throw Error('当前浏览器不支持 AudioWorklet。请换用新版浏览器或上传干声。');
    const devices=await microphoneDevices().catch(()=>[]);owner.signal.throwIfAborted();choice.onDevices(devices);
    const chosen=choice.device?devices.find(d=>d.deviceId===choice.device):devices.find(d=>d.deviceId==='default')||devices[0];
    if(isBluetoothLabel(chosen?.label||'')&&!choice.bypass)throw new BluetoothRisk(chosen!.label);
    return await releaseStreamOnCancel(navigator.mediaDevices.getUserMedia({video:false,audio:{
      ...(choice.device?{deviceId:{exact:choice.device}}:{}),channelCount:{ideal:1},echoCancellation:false,noiseSuppression:false,autoGainControl:false
    }}),owner.signal,async stream=>{
      const track=stream.getAudioTracks()[0];if(!track)throw Error('未取得音频输入。');
      const ended=()=>owner.abort(Error('麦克风已断开。请重新选择设备，本次录音未保存。'));
      track.addEventListener('ended',ended,{once:true});
      try{
        if(track.readyState==='ended')ended();
        const named=await microphoneDevices().catch(()=>[]);owner.signal.throwIfAborted();choice.onDevices(named);
        const actual=named.find(d=>d.deviceId===track.getSettings().deviceId);
        const label=[actual?.label,track.label].find(x=>x&&isBluetoothLabel(x));
        if(label&&!choice.bypass)throw new BluetoothRisk(label);
        const outputs=(await navigator.mediaDevices.enumerateDevices?.().catch(()=>[])??[]).filter(d=>d.kind==='audiooutput');
        owner.signal.throwIfAborted();const key=hardwareKey(track,outputs);choice.onHardware(key);
        if(choice.expectedHardware&&choice.expectedHardware!==key)throw Error('输入硬件或采样设置已改变。请重新确认延迟后录音。');
        await ctx.audioWorklet.addModule('/worklets/recording-pcm.js');owner.signal.throwIfAborted();
        return await run(stream,ctx,owner.signal);
      }finally{track.removeEventListener('ended',ended);}
    });
  }finally{signal.removeEventListener('abort',cancel);owner.signal.removeEventListener('abort',close);close();}
}

function readPcm(ctx:AudioContext,stream:MediaStream,first:number,length:number,signal:AbortSignal,level:(peak:number,frames:number)=>void,finish?:AbortSignal){
  const input=ctx.createMediaStreamSource(stream),node=new AudioWorkletNode(ctx,'recording-pcm',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[1],processorOptions:{startFrame:first,endFrame:first+length}});
  const out=new Float32Array(length);let cursor=0;
  return new Promise<Float32Array>((resolve,reject)=>{
    const cleanup=()=>{signal.removeEventListener('abort',abort);finish?.removeEventListener('abort',stop);clearTimeout(timer);node.onprocessorerror=null;node.port.onmessage=null;node.port.close();node.disconnect();input.disconnect();};
    const stop=()=>{cleanup();resolve(out.slice(0,cursor));};
    const fail=(reason:unknown)=>{cleanup();reject(reason);};
    const abort=()=>fail(signal.reason||Error('已取消'));
    const timer=setTimeout(()=>fail(Error('音频时钟已暂停。请保持页面在前台后重录。')),Math.max(0,(first+length)/ctx.sampleRate-ctx.currentTime)*1000+7000);
    node.port.onmessage=({data})=>{
      if(data.pcm){if(cursor+data.pcm.length>length){fail(Error('录音帧数异常，请重录。'));return;}out.set(data.pcm,cursor);cursor+=data.pcm.length;level(data.peak,cursor);}
      if(data.done){cleanup();if(cursor===length&&data.frames===length)resolve(out);else reject(Error('录音中断，片段未保存。'));}
    };
    node.onprocessorerror=()=>fail(Error('录音处理器中断，请重录。'));
    signal.addEventListener('abort',abort,{once:true});
    finish?.addEventListener('abort',stop,{once:true});
    if(signal.aborted){abort();return;}
    // Worklet produces only silent output. Input is never connected to speakers.
    try{input.connect(node);node.connect(ctx.destination);}catch(error){fail(error);}
  });
}

// Start and stop against the audio clock, not a UI timer. The microphone is
// released by withInput before the caller encodes or sends any audio.
export function recordHumming(choice:InputChoice, signal:AbortSignal, finish:AbortSignal,
  count:(seconds:number)=>void, progress:(seconds:number,peak:number)=>void) {
  return withInput(choice,signal,async(stream,ctx,live)=>{
    const first=Math.ceil((ctx.currentTime+3)*RATE);
    let last=3;
    count(last);
    const clock=setInterval(()=>{
      const remaining=Math.ceil(first/RATE-ctx.currentTime);
      if(remaining>0 && remaining!==last){last=remaining;count(last);}
    },50);
    try {
      return await readPcm(ctx,stream,first,15*RATE,live,
        (peak,frames)=>progress(frames/RATE,peak),finish);
    } finally { clearInterval(clock); }
  });
}
function sound(ctx:AudioContext,buffer:AudioBuffer,time:number,offset=0,duration=buffer.duration){
  const src=ctx.createBufferSource();src.buffer=buffer;src.connect(ctx.destination);src.start(time,offset,duration);return src;
}
function bufferFrom(ctx:AudioContext,samples:Float32Array){
  const buf=ctx.createBuffer(1,samples.length,ctx.sampleRate);buf.getChannelData(0).set(samples);return buf;
}
function stopNodes(nodes:AudioBufferSourceNode[]){for(const n of nodes){try{n.stop();}catch{}n.disconnect();}}
interface Capture {url:string;start:number;frames:number;offsetMs:number;onClock:(time:number)=>void;onLevel:(peak:number)=>void}
export async function recordWindow(choice:InputChoice,signal:AbortSignal,take:Capture){
  return withInput(choice,signal,async(stream,ctx,live)=>{
    const r=await fetch(take.url,{signal:live});if(!r.ok)throw Error('无法读取当前调性的伴奏。');
    const bed=await ctx.decodeAudioData(await r.arrayBuffer());live.throwIfAborted();
    if(bed.duration+.02<take.start+take.frames/RATE)throw Error('伴奏时长与当前录制窗口不符，请重新载入作品。');
    const count=2*RATE,first=Math.ceil((ctx.currentTime+.18)*RATE),downbeat=(first+count)/RATE;
    const length=count+take.frames+Math.max(0,Math.ceil(take.offsetMs*RATE/1000));
    const nodes:AudioBufferSourceNode[]=[];let raf=0;
    try{
      const cue=bufferFrom(ctx,Float32Array.from({length:Math.round(.045*RATE)},(_,i)=>.18*Math.sin(2*Math.PI*880*i/RATE)*Math.exp(-i/(RATE*.008))));
      for(let i=0;i<2;i++)nodes.push(sound(ctx,cue,first/RATE+i));
      nodes.push(sound(ctx,bed,downbeat,take.start,take.frames/RATE));
      const tick=()=>{take.onClock(ctx.currentTime-downbeat);raf=requestAnimationFrame(tick);};tick();
      const raw=await readPcm(ctx,stream,first,length,live,take.onLevel);live.throwIfAborted();
      return alignSamples(raw,count,take.offsetMs,take.frames);
    }finally{cancelAnimationFrame(raf);stopNodes(nodes);}
  });
}
export async function calibrateInput(choice:InputChoice,signal:AbortSignal){
  return withInput(choice,signal,async(stream,ctx,live)=>{
    const clicks=[.25,1.85,3.59],maxLag=1.15;
    const probe=Float32Array.from({length:Math.round(RATE*.025)},(_,i)=>{const t=i/RATE;return .25*Math.sin(Math.PI*i/(RATE*.025))**2*Math.sin(2*Math.PI*(700*t+36000*t*t));});
    const buf=bufferFrom(ctx,probe),first=Math.ceil((ctx.currentTime+.2)*RATE),nodes:AudioBufferSourceNode[]=[];
    try{for(const t of clicks)nodes.push(sound(ctx,buf,first/RATE+t));
      const raw=await readPcm(ctx,stream,first,Math.ceil((clicks[2]+maxLag+.04)*RATE),live,()=>{});
      live.throwIfAborted();const result=measureDelay(raw,probe,RATE,clicks,maxLag);
      if(!result)throw Error('未找到三个一致的回声。请开启扬声器、靠近麦克风后再测，或使用手动延迟。');
      return result;
    }finally{stopNodes(nodes);}
  });
}
export async function importWindow(file:File,coreFrames:number,handle:number,offsetMs:number,signal:AbortSignal){
  if(!file.size||file.size>64*1024**2)throw Error('请选择不超过 64 MB 的干声文件。');
  await verifyAudioFile(file);
  signal.throwIfAborted();
  const ctx=new AudioContext({sampleRate:RATE}),close=()=>{if(ctx.state!=='closed')void ctx.close().catch(()=>{});};
  signal.addEventListener('abort',close,{once:true});
  try{
    let data:AudioBuffer;
    try{data=await ctx.decodeAudioData(await file.arrayBuffer());}catch{signal.throwIfAborted();throw Error('无法解码音频，请上传有效的 WAV、MP3 或 M4A 干声。');}
    signal.throwIfAborted();const duration=coreFrames/RATE;
    if(data.numberOfChannels>2||data.duration<duration-.25||data.duration>duration+6)throw Error(`此位置需要 ${duration.toFixed(2)} 秒的单声道或双声道干声（容许少 0.25 秒、尾部多 6 秒）。`);
    const cropped=Math.max(0,Math.round(offsetMs*RATE/1000));
    if(data.length-cropped<coreFrames-Math.round(.25*RATE))throw Error(`裁去 ${offsetMs} ms 延迟后，干声不足 ${duration.toFixed(2)} 秒（最多容许少 0.25 秒）。请保留延迟尾音后重新上传。`);
    const raw=new Float32Array(data.length);
    for(let c=0;c<data.numberOfChannels;c++){const ch=data.getChannelData(c);for(let i=0;i<ch.length;i++)raw[i]+=ch[i]/data.numberOfChannels;}
    // Keep only real overlap beyond the target. A shortfall at the end is silence.
    const available=Math.max(0,raw.length-Math.round(offsetMs*RATE/1000)-coreFrames);
    return alignSamples(raw,0,offsetMs,coreFrames+Math.min(handle,available));
  }finally{signal.removeEventListener('abort',close);close();}
}
