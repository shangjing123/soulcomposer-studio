export const RATE=44100;
export const HANDLE=Math.round(RATE*.01);
export interface Segment { start:number; frames:number }
export function segments(duration:number,rate=RATE):Segment[] {
  const total=Math.round(duration*rate), result:Segment[]=[];
  for(let start=0;start<total;start+=30*rate)result.push({start,frames:Math.min(30*rate,total-start)});
  return result;
}
/** Raw input includes the count-in and (for a positive delay) a post-roll. */
export function alignSamples(raw:Float32Array,countIn:number,offsetMs:number,frames:number,rate=RATE) {
  const shift=Math.round(offsetMs*rate/1000), dest=Math.min(frames,Math.max(0,-shift));
  const from=countIn+Math.max(0,shift),out=new Float32Array(frames);
  out.set(raw.subarray(from,from+frames-dest),dest);return out;
}
export function splitTake(pcm:Float32Array,spans:Segment[],handle=HANDLE){
  return spans.map(({start,frames})=>pcm.slice(start,start+frames+handle));
}
export function assemble(parts:(Float32Array|null)[],spans:Segment[],handle=HANDLE){
  if(!spans.length||spans.some(({frames},i)=>!parts[i]||parts[i]!.length<frames))throw Error('请先录完全部分段。');
  const last=spans[spans.length-1],out=new Float32Array(last.start+last.frames);
  spans.forEach(({start,frames},i)=>{
    const part=parts[i]!;out.set(part.subarray(0,frames),start);
    if(i){const prev=parts[i-1]!,boundary=spans[i-1].frames,n=Math.min(handle,frames);
      // A recorded handle gives a true overlap. For an imported segment that
      // ends exactly on the boundary, ramp its last sample into the new take.
      for(let j=0;j<n;j++){const a=(j+1)/(n+1),l=prev[Math.min(boundary+j,prev.length-1)];out[start+j]=l+(part[j]-l)*a;}
    }
  });return out;
}
export interface Identity { project:string;native:string;bed:string;version:string;pitch:number;key:string;mode:string;start:number;duration:number;lyrics:string[][] }
export function draftIdentity(i:Identity){return JSON.stringify([i.project,i.native,i.bed,i.version,i.pitch,i.key,i.mode,i.start,i.duration,i.lyrics]);}
export function validateTimings(ids:string[],values:string[],duration:number){
  if(!ids.length||ids.length!==values.length)throw Error('请标记全部歌词。');
  let previous=-1;
  return ids.map((line_id,i)=>{const v=Math.round(Number(values[i])*1000)/1000;
    if(!values[i].trim()||!Number.isFinite(v)||v<=previous||v<0||v>=duration)throw Error(`第 ${i+1} 行时间须在曲长内，并晚于上一行至少 0.001 秒。`);
    previous=v;return {line_id,start_sec:v};});
}
export function secureUuid(c:Pick<Crypto,'getRandomValues'>&Partial<Pick<Crypto,'randomUUID'>>=globalThis.crypto){
  if(c?.randomUUID)return c.randomUUID();
  if(!c?.getRandomValues)throw Error('浏览器不支持安全随机数，请更换浏览器。');
  const a=c.getRandomValues(new Uint8Array(16));a[6]=(a[6]&15)|64;a[8]=(a[8]&63)|128;
  const hex=Array.from(a,b=>b.toString(16).padStart(2,'0')).join('');
  return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-');
}
export async function releaseStreamOnCancel<T extends {getTracks:()=>{stop:()=>void}[]},R>(pending:Promise<T>,signal:AbortSignal,use:(stream:T)=>Promise<R>):Promise<R>{
  const stream=await pending;
  let stopped=false;
  const stop=()=>{if(stopped)return;stopped=true;for(const track of stream.getTracks()){try{track.stop();}catch{/* still release sibling tracks */}}};
  signal.addEventListener('abort',stop,{once:true});
  try{signal.throwIfAborted();return await use(stream);}finally{signal.removeEventListener('abort',stop);stop();}
}
/** Normalized matched filter on three separately emitted broadband chirps.
 * Only a repeatable delay with an audible, unambiguous peak is accepted. */
export function measureDelay(pcm:Float32Array,probe:Float32Array,rate:number,clicks:number[],maxDelaySec:number){
  const step=Math.max(1,Math.floor(rate/8000)),refs:number[]=[];
  for(let i=0;i<probe.length;i+=step)refs.push(probe[i]);
  const energy=refs.reduce((a,x)=>a+x*x,0),lags:number[]=[],scores:number[]=[];
  for(const when of clicks){
    const from=Math.round(when*rate),values:number[]=[];let best=0,win=0;
    for(let delay=0;delay<=maxDelaySec*rate&&from+delay+probe.length<=pcm.length;delay+=step){
      let dot=0,e=0;for(let k=0;k<refs.length;k++){const v=pcm[from+delay+k*step];dot+=v*refs[k];e+=v*v;}
      const score=e>refs.length*1e-7?Math.abs(dot)/Math.sqrt(energy*e):0;
      values.push(score);if(score>best){best=score;win=values.length-1;}
    }
    if(best<.48||values.some((v,i)=>Math.abs(i-win)*step>rate*.012&&v>best*.87))return null;
    lags.push(win*step/rate*1000);scores.push(best);
  }
  if(lags.length<3||Math.max(...lags)-Math.min(...lags)>8)return null;
  return {offsetMs:Math.round(lags.sort((a,b)=>a-b)[Math.floor(lags.length/2)]),confidence:Math.min(...scores)};
}
