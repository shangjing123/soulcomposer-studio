import { RATE } from '../lib/recording-core';

export const FRAMES = RATE * 30;
export type Line = { start:number; end:number; text:string };
export type Take = { pcm:Float32Array; lines:boolean[] };
export type Draft = { current:Take; previous?:Take };
export const draftId = (id:string, pitch:number) => 'chorus-v1/'+id+'/'+pitch;
const round = (s:number) => Math.round(s*RATE);

// Record a little context so the singer can come in on a sustained phrase.
// Only punch between the neighbouring breath points, even on a re-take.
export function windowFor(lines:Line[], line:number|null, earlier=0, later=0) {
  if (line===null) return {line, from:0, frames:FRAMES, left:0, right:FRAMES};
  const cue=lines[line], prev=lines[line-1], next=lines[line+1];
  const left = Math.max(0,round((prev ? (prev.end+cue.start)/2 : cue.start-.5) + earlier));
  const right = Math.min(FRAMES,round((next ? (next.start+cue.end)/2 : cue.end+.6) + later));
  if (right<=left) throw Error('请重新调整这一句的起止位置。');
  const from=Math.max(0,left-round(1.25));
  return {line,from,frames:Math.min(FRAMES,right+round(.32))-from,left,right};
}

export function replaceTake(base:Take|undefined, span:ReturnType<typeof windowFor>,
                            input:Float32Array, count:number):Take {
  const {left,right,from,frames,line}=span;
  if(input.length!==frames) throw Error('本次录音不完整，请再唱一遍。');
  let power=0;
  for(let i=left;i<right;i++) power+=input[i-from]**2;
  if(!Number.isFinite(power) || power/(right-left)<1e-8)
    throw Error('没有收到声音。请检查麦克风或耳机连接后再录。');
  const pcm=base?.pcm.slice() ?? new Float32Array(FRAMES);
  const lines=base?.lines.slice() ?? Array<boolean>(count).fill(false);
  const fade=round(.012);
  for(let i=left;i<right;i++){
    const a=Math.min(1,(i-left)/fade,(right-1-i)/fade);
    pcm[i]=input[i-from]*a+(line===null?0:pcm[i]*(1-a));
  }
  if(line!==null) lines[line]=true;
  else lines.fill(true);
  return {pcm,lines};
}

// A rehearsal monitor with a gentle peak limiter. The dry take stays untouched.
// The only source here is the separated instrumental, never the teacher mix.
export function mixTake(take:Take, bed:Float32Array[]) {
  const voice=take.pcm;
  let energy=0,active=0;
  for(const v of voice){ if(Math.abs(v)>.0005){energy+=v*v;active++;} }
  const gain=Math.min(14, .127/Math.sqrt(energy/Math.max(1,active)));
  return bed.map(channel=>{
    if(channel.length!==FRAMES) throw Error('伴奏长度不一致，请重新载入。');
    const out=new Float32Array(FRAMES);
    for(let i=0;i<FRAMES;i++){
      const v=.77*channel[i]+gain*voice[i], level=Math.abs(v);
      out[i]=level<.78 ? v : Math.sign(v)*(.78+.18*Math.tanh((level-.78)/.18));
    }
    return out;
  });
}

export function encodeStereo(channels:Float32Array[]){
  if(channels.length!==2 || channels.some(c=>c.length!==FRAMES)) throw Error('请检查双声道时长。');
  const out=new ArrayBuffer(44+FRAMES*6), view=new DataView(out);
  const bytes=new Uint8Array(out);
  const ascii=(pos:number,s:string)=>{for(let i=0;i<s.length;i++)bytes[pos+i]=s.charCodeAt(i);};
  ascii(0,'RIFF');view.setUint32(4,out.byteLength-8,true);ascii(8,'WAVEfmt ');
  view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,2,true);
  view.setUint32(24,RATE,true);view.setUint32(28,RATE*6,true);
  view.setUint16(32,6,true);view.setUint16(34,24,true);
  ascii(36,'data');view.setUint32(40,out.byteLength-44,true);
  for(let frame=0,pos=44;frame<FRAMES;frame++) for(let c=0;c<2;c++){
    const value=Math.round(Math.min(1,Math.max(-1,channels[c][frame]))*0x7fffff);
    bytes[pos++]=value;bytes[pos++]=value>>8;bytes[pos++]=value>>16;
  }
  return out;
}

const fallback=new Map<string,Draft>();
function transaction(id:string,save?:Draft) {
  return new Promise<Draft|undefined>((resolve,reject)=>{
    const open=indexedDB.open('soul-chorus-takes',1);
    open.onupgradeneeded=()=>open.result.createObjectStore('takes');
    open.onerror=()=>reject(open.error);
    open.onblocked=()=>reject(Error('录音库被占用'));
    open.onsuccess=()=>{
      const db=open.result;
      try{
        const tx=db.transaction('takes', save?'readwrite':'readonly');
        const store=tx.objectStore('takes');
        const request=save?store.put(save,id):store.get(id);
        tx.oncomplete=()=>resolve(save ?? request.result);
        tx.onabort=()=>reject(tx.error);
      }catch(e){reject(e);}finally{db.close();}
    };
  });
}

export async function readDraft(id:string){
  if(fallback.has(id)) return {draft:fallback.get(id),temporary:true};
  try{return {draft:await transaction(id),temporary:false};}
  catch{return {draft:undefined,temporary:true};}
}
export async function storeDraft(id:string, draft:Draft) {
  fallback.set(id,draft);
  try{await transaction(id,draft);fallback.delete(id);return true;}
  catch{return false;}
}

// Discover the original studio's drafts without transferring their audio.
export function draftKeys():Promise<string[]>{
  return new Promise((resolve,reject)=>{
    const open=indexedDB.open('soul-chorus-takes',1);
    open.onupgradeneeded=()=>open.result.createObjectStore('takes');
    open.onerror=open.onblocked=()=>reject(Error('无法检查本机录音库'));
    open.onsuccess=()=>{
      const db=open.result;
      const req=db.transaction('takes','readonly').objectStore('takes').getAllKeys();
      req.onsuccess=()=>resolve(req.result.map(String));
      req.onerror=()=>reject(req.error);
      db.close();
    };
  });
}
