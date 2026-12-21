import { RATE, secureUuid } from '../lib/recording-core';
import { Line, Take, FRAMES } from './takes';

type Cue = Line & {section:string};
export type Arrangement={id:string;frames:number;offset:number;cues:Cue[]};
export type Span=Cue & {left:number;right:number;part:number};
type Clip={raw:Float32Array; session:string; warning:string};
type Slots=(Clip|null)[];
export type Project={clips:Slots; revision:string; previous?:Slots; oldRevision?:string};
export const projectId=(id:string,pitch:number)=>'full-v1/'+id+'/'+pitch;
export const coverage=(p:Project)=>p.clips.map(Boolean);
export const names=['主歌','第一遍副歌','桥段','最后的副歌'];

export function timeline(song:Arrangement):Span[]{
  let part=0;
  return song.cues.map((cue,i,list)=>{
    const prev=list[i-1], next=list[i+1];
    if(prev&&prev.section!==cue.section)part++;
    return {...cue,part,
      left:Math.round((prev?(prev.end+cue.start)/2:Math.max(0,cue.start-.65))*RATE),
      right:Math.round((next?(cue.end+next.start)/2:Math.min(song.frames/RATE,cue.end+1.25))*RATE)};
  });
}
function inspect(samples:Float32Array){
  let peak=0, power=0, onset=-1, count=0;
  const hop=Math.round(.04*RATE);
  for(let start=0;start<samples.length;start+=hop){
    let e=0;
    for(let i=start;i<Math.min(start+hop,samples.length);i++){
      const v=samples[i];e+=v*v;peak=Math.max(peak,Math.abs(v));
      if(Math.abs(v)>.998)count++;
    }
    power+=e;
    if(onset===-1&&Math.sqrt(e/hop)>.008)onset=start/RATE;
  }
  const rms=Math.sqrt(power/samples.length);
  if(!Number.isFinite(rms)||rms<.0001)return null;
  if(count>12)return '音量过高';
  if(rms<.003)return '声音偏轻';
  if(onset>1.6)return '检查入拍';
  return '';
}
export function seedProject(spans:Span[],offset:number,chorus?:Take):Project{
  let n=0;
  const clips=spans.map(span=>{
    if(span.part!==1||!chorus||chorus.pcm.length!==FRAMES||!chorus.lines[n++])return null;
    const a=span.left-offset,b=span.right-offset;
    if(a<0||b>FRAMES)return null;
    const raw=chorus.pcm.slice(a,b),warning=inspect(raw);
    return warning===null?null:{raw,session:'chorus',warning};
  });
  return {clips,revision:secureUuid()};
}
export function windowAt(spans:Span[],length:number,first:number,last:number,all=false){
  const from=all?0:Math.max(0,spans[first].left-Math.round(2.4*RATE));
  const end=all?length:Math.min(length,spans[last].right+Math.round(.48*RATE));
  return {first,last,from,frames:end-from};
}
export type Range=ReturnType<typeof windowAt>;
export function commit(p:Project,spans:Span[],win:Range,raw:Float32Array,session:string):Project{
  if(raw.length!==win.frames)throw Error('录音中断，上一遍仍然保留。');
  const clips=p.clips.slice();
  let added=0;
  for(let i=win.first;i<=win.last;i++){
    const span=spans[i];
    const data=raw.slice(span.left-win.from,span.right-win.from);
    const warning=inspect(data);
    // Never replace an accepted phrase with a silent microphone.
    if(warning===null)continue;
    clips[i]={raw:data,session,warning};added++;
  }
  if(!added)throw Error('没有收到声音，请检查麦克风再试。上一遍仍然保留。');
  return {clips,revision:session,previous:p.clips,oldRevision:p.revision};
}
export function undo(p:Project):Project{
  return p.previous&&p.oldRevision ?
    {clips:p.previous,revision:p.oldRevision,previous:p.clips,oldRevision:p.revision}:p;
}
export function flatten(p:Project,spans:Span[],length:number){
  const out=new Float32Array(length),fade=Math.round(.009*RATE);
  p.clips.forEach((clip,i)=>{
    if(!clip)return;
    const {left,right}=spans[i];
    if(clip.raw.length!==right-left||right>length)throw Error('录音与歌词位置不匹配。');
    out.set(clip.raw,left);
    const head=p.clips[i-1]?.session!==clip.session;
    const tail=p.clips[i+1]?.session!==clip.session;
    for(let j=0;j<fade;j++){
      const a=Math.sin(Math.PI*.5*j/fade);
      if(head)out[left+j]*=a;
      if(tail)out[right-1-j]*=a;
    }
  });
  return out;
}

// Keep a single copy of each session in IndexedDB via structured clone.
// V4 records are always read-only, in their own database.
function transaction<T>(write:boolean,fn:(store:IDBObjectStore)=>IDBRequest<T>){
  return new Promise<T>((resolve,reject)=>{
    const open=indexedDB.open('soul-full-project',1);
    open.onupgradeneeded=()=>open.result.createObjectStore('projects');
    open.onblocked=open.onerror=()=>reject(Error('录音库无法打开。'));
    open.onsuccess=()=>{
      const db=open.result;
      try{
        const tx=db.transaction('projects',write?'readwrite':'readonly');
        const req=fn(tx.objectStore('projects'));
        tx.oncomplete=()=>resolve(req.result);
        tx.onabort=()=>reject(tx.error);
      }catch(e){reject(e);}finally{db.close();}
    };
  });
}
export const loadProject=(key:string):Promise<Project|undefined>=>transaction(false,s=>s.get(key));
export const saveProject=(key:string,value:Project)=>transaction(true,s=>s.put(value,key));
export const projects=()=>transaction(false,s=>s.getAllKeys());

// Backup path for a different browser. The old rehearsal export added a
// centred mono vocal to .77 * bed, with the soft knee used by mixTake.
export function recoverChorus(mix:Float32Array[],bed:Float32Array[]):Take{
  if(mix.length!==2||bed.length!==2||[...mix,...bed].some(c=>c.length!==FRAMES))
    throw Error('需要第四步下载的 30 秒双声道 WAV 文件。');
  function undoKnee(v:number){
    if(Math.abs(v)<=.78)return v;
    return Math.sign(v)*(.78+.18*Math.atanh(Math.min(.99999,(Math.abs(v)-.78)/.18)));
  }
  const pcm=new Float32Array(FRAMES);
  let different=0;
  for(let i=0;i<FRAMES;i++){
    const l=undoKnee(mix[0][i])-.77*bed[0][i],r=undoKnee(mix[1][i])-.77*bed[1][i];
    if(Math.abs(l-r)>.0001)different++;
    pcm[i]=Math.max(-1,Math.min(1,(l+r)/2));
  }
  if(different>FRAMES*.005||inspect(pcm)===null)
    throw Error('这个文件和当前伴奏对不上，请核对 A/B 版本、调性和第四步保存的 WAV。');
  return {pcm,lines:[true,true,true,true]};
}
