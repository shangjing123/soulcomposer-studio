import { SoundTouchNode } from '@soundtouchjs/audio-worklet';
import { clampPitch, clampTime, modeGains, type ListenMode } from './studio-utils';

export const PROCESSOR_URL='/audio/soundtouch-processor.js';
export async function registerMonitor(context:BaseAudioContext) {
  // A LAN HTTP preview can still mix the two stems at the original pitch.
  if(!context.audioWorklet) return;
  await SoundTouchNode.register(context,PROCESSOR_URL);
}
/** Shared by the live player and the offline frequency verification fixture. */
export function createMonitorBus(context:BaseAudioContext) {
  const input=context.createGain();input.gain.value=.45;
  const shift=context.audioWorklet ? new SoundTouchNode({context}) : null;
  const limiter=context.createDynamicsCompressor();
  limiter.threshold.value=-1;limiter.knee.value=0;limiter.ratio.value=20;limiter.attack.value=.003;limiter.release.value=.1;
  const output=context.createGain();
  if(shift){input.connect(shift);shift.connect(limiter);}
  else input.connect(limiter);
  limiter.connect(output);output.connect(context.destination);
  return {input,output,canPitch:!!shift,
    setPitch(value:number) { if(shift) shift.pitchSemitones.value=clampPitch(value); },
    dispose() { input.disconnect();shift?.disconnect();shift?.port.close();limiter.disconnect();output.disconnect(); }};
}

export class StudioAudio {
  readonly context:AudioContext;
  readonly buffers:[AudioBuffer,AudioBuffer];
  readonly duration:number;
  private sources:AudioBufferSourceNode[]=[];
  private gains:[GainNode,GainNode];
  private bus:ReturnType<typeof createMonitorBus>;
  get canPitch(){return this.bus.canPitch;}
  private offset=0;
  private startedAt=0;
  private epoch=0;
  private frame=0;
  private disposed=false;
  playing=false;
  onPosition:(time:number,playing:boolean)=>void=()=>{};
  onError:(error:unknown)=>void=()=>{};

  private constructor(context:AudioContext,buffers:[AudioBuffer,AudioBuffer]) {
    this.context=context;this.buffers=buffers;this.duration=buffers[0].duration;
    this.bus=createMonitorBus(context);this.bus.output.gain.value=0;
    this.gains=[context.createGain(),context.createGain()];
    this.gains.forEach(gain=>gain.connect(this.bus.input));
  }
  static async load(urls:[string,string],signal:AbortSignal) {
    signal.throwIfAborted();
    const context=new AudioContext({latencyHint:'interactive'});
    let abort=()=>{};
    const canceled=new Promise<never>((_,reject)=>{
      abort=()=>{
        // addModule/decodeAudioData are not abortable. Release their context now,
        // independently of when the browser finishes those pending operations.
        if(context.state!=='closed')void context.close().catch(()=>{});
        reject(signal.reason??new DOMException('已取消加载','AbortError'));
      };
      signal.addEventListener('abort',abort,{once:true});
    });
    try {
      const [buffers]=await Promise.race([canceled,Promise.all([Promise.all(urls.map(async url=> {
        const response=await fetch(url,{signal});
        if(!response.ok) throw new Error('音轨读取失败，请检查服务后重新加载。');
        if(Number(response.headers.get('content-length'))>220*1024**2) throw new Error('音轨过大，请缩短音频后再试听。');
        const buffer=await context.decodeAudioData(await response.arrayBuffer());
        signal.throwIfAborted();return buffer;
      })),registerMonitor(context)])]);
      signal.throwIfAborted();
      if(Math.abs(buffers[0].duration-buffers[1].duration)>.05||buffers[0].duration<=0)throw new Error('两条音轨时长不一致，暂时不能同步试听。');
      return new StudioAudio(context,buffers as [AudioBuffer,AudioBuffer]);
    } catch(error) { if(context.state!=='closed')await context.close().catch(()=>{});throw error; }
    finally {signal.removeEventListener('abort',abort);}
  }
  position() { return clampTime(this.offset+(this.playing?Math.max(0,this.context.currentTime-this.startedAt):0),this.duration); }
  async play() {
    if(this.disposed||this.playing)return;
    const token=++this.epoch;await this.context.resume();
    if(this.disposed||token!==this.epoch)return;
    if(this.offset>=this.duration)this.offset=0;
    // Drain the worklet's overlap buffers while muted before a fresh start/seek.
    this.startedAt=this.context.currentTime+.2;
    this.bus.output.gain.cancelScheduledValues(this.context.currentTime);
    this.bus.output.gain.setValueAtTime(0,this.context.currentTime);
    this.bus.output.gain.setValueAtTime(1,this.startedAt);
    this.sources=this.buffers.map((buffer,i)=> {
      const source=this.context.createBufferSource();source.buffer=buffer;source.playbackRate.value=1;
      source.connect(this.gains[i]);source.start(this.startedAt,this.offset);return source;
    });
    this.playing=true;let emitted=0;
    const tick=(now:number)=> {
      if(this.disposed||!this.playing)return;
      if(this.position()>=this.duration){this.pause();this.offset=this.duration;this.onPosition(this.duration,false);return;}
      if(now-emitted>60){this.onPosition(this.position(),true);emitted=now;}
      this.frame=requestAnimationFrame(tick);
    };
    this.onPosition(this.position(),true);this.frame=requestAnimationFrame(tick);
  }
  pause() {
    ++this.epoch;this.offset=this.position();
    this.sources.forEach(source=>{source.stop();source.disconnect();});this.sources=[];
    this.bus.output.gain.cancelScheduledValues(this.context.currentTime);this.bus.output.gain.setValueAtTime(0,this.context.currentTime);
    this.playing=false;cancelAnimationFrame(this.frame);this.onPosition(this.offset,false);
  }
  seek(value:number){const wasPlaying=this.playing;this.pause();this.offset=clampTime(value,this.duration);this.onPosition(this.offset,false);if(wasPlaying&&this.offset<this.duration)void this.play().catch(error=>this.onError(error));}
  setMode(mode:ListenMode){modeGains(mode).forEach((value,i)=>{const gain=this.gains[i].gain;gain.cancelScheduledValues(this.context.currentTime);gain.setTargetAtTime(value,this.context.currentTime,.01);});}
  setPitch(value:number){this.bus.setPitch(value);}
  dispose(){if(this.disposed)return;this.pause();this.disposed=true;this.onPosition=()=>{};this.onError=()=>{};this.gains.forEach(gain=>gain.disconnect());this.bus.dispose();void this.context.close().catch(()=>{});}
}
