import type {ReferenceQuery} from "@/types/studio";
import type {Instrument} from "./melody-audit";
import {secureUuid} from "./recording-core";

export type Side="A"|"B";
export const sides:Side[]=["A","B"];
export const lyricParts=["verse","pre_chorus","chorus","verse2","bridge","final_chorus","outro"] as const;
export type LyricPart=typeof lyricParts[number];
export type Lyrics={title:string;order:LyricPart[]}&Record<LyricPart,string[]>;
export type Cue={text:string;section:Exclude<LyricPart,"final_chorus">;start:number;end:number};
export type Job={id:string;take:Side;phase:string;detail?:string;duration:number;offset:number;
  request?:{artist:string;work:string;model:string;notes?:string;instrumental_input:boolean;character_count?:number};
  peaks:number[];cues:Cue[];approximate:boolean};
export type GenerationStatus={id?:string;text:string}|null;
export type Score={project?:string;generation?:string;reference:ReferenceQuery;focus:string;instrument:Instrument;lyrics:Lyrics;research_id?:string};
export type Research={artist:string;work:string;timbre?:string;id:string;sources:string[];
  strength:35|100;production_prompt:string;character_count:number;
  credits:{lyricist:string;composer:string;arranger:string};
  ideas:{writing:string;melody:string;climax:string;highlight:string}};
export type Session={lyrics:Lyrics;ids:Partial<Record<Side,string>>};
const storage="soulcomposer.vocal.v1";
const base="/api/v1/inspiration/vocal-";
export function resumeSong():Session|null{
  try{
    const old=JSON.parse(sessionStorage.getItem(storage)||"null") as Session|null;
    if(old?.lyrics?.title&&old.ids&&Object.values(old.ids).some(id=>/^[a-f0-9]{64}$/.test(id)))return old;
  }catch{}
  return null;
}
export function saveSession(session:Session){
  try{sessionStorage.setItem(storage,JSON.stringify(session))}catch{}
}
class ConnectionLost extends Error {}
const unavailable="暂时连不上工作台，请保留当前页面，网络恢复后再试。";
async function request(url:string,ticket:string,signal:AbortSignal,body?:unknown){
  const limit=url.includes("audio=")?45000:15000;
  const timed=new AbortController();
  const cancel=()=>timed.abort();
  signal.throwIfAborted();
  signal.addEventListener("abort",cancel,{once:true});
  const deadline=setTimeout(cancel,limit);
  try{
  const response=await fetch(base+url,{method:body?"POST":"GET",signal:timed.signal,cache:"no-store",
    headers:{"X-Arrangement-Pass":ticket,...(body?{"Content-Type":"application/json"}:{})},
    body:body?JSON.stringify(body):undefined});
  if(!response.ok){
    const err=await response.json().catch(()=>null);
    const msg=err?.detail;
    if(typeof msg==="string")throw Error(msg);
    if(response.status===401)throw Error("登录已过期，请重新登录。");
    if(response.status===403)throw Error("当前访问已失效，请重新打开邀请链接。");
    if(response.status===429)throw Error("工作台正在处理其他请求，请稍后再试。");
    if(response.status===422&&url.startsWith("research"))throw Error("请只填写歌手名和参考歌名。");
    if(response.status===422)throw Error("请检查歌名和歌词。主歌、副歌必填，合计 4–48 行，每行 1–60 字，至少含一个汉字。");
    if(response.status===408||response.status>=500)throw new ConnectionLost(unavailable);
    throw Error("工作台未能处理请求（"+response.status+"），请稍后再试。");
  }
  if(url.includes("audio=")){
    if(!response.headers.get("content-type")?.startsWith("audio/"))throw new ConnectionLost(unavailable);
    return new Response(await response.blob());
  }
  if(!response.headers.get("content-type")?.includes("application/json"))throw new ConnectionLost(unavailable);
  return new Response(await response.text(),{status:response.status,headers:{"X-Lyric-Version":response.headers.get("X-Lyric-Version")||""}});
  }catch(e){
    signal.throwIfAborted();
    if(timed.signal.aborted||e instanceof TypeError)throw new ConnectionLost(unavailable);
    throw e;
  }finally{
    clearTimeout(deadline);signal.removeEventListener("abort",cancel);
  }
}
function pause(signal:AbortSignal,ms:number){
  signal.throwIfAborted();
  return new Promise<void>((resolve,reject)=>{
    const cancel=()=>{clearTimeout(timer);reject(signal.reason)};
    const timer=setTimeout(()=>{signal.removeEventListener("abort",cancel);resolve()},ms);
    signal.addEventListener("abort",cancel,{once:true});
  });
}

export type ResearchReceipt={id:string;accepted:boolean};
export const newResearchReceipt=():ResearchReceipt=>({id:secureUuid().replace(/-/g,""),accepted:false});
export {ConnectionLost};
export async function researchWork(ticket:string,signal:AbortSignal,artist:string,work:string,timbre="",
    receipt=newResearchReceipt(),progress?:(text:string)=>void):Promise<Research>{
  const url="research?receipt="+receipt.id;
  const body={artist,work,...(timbre?{timbre}:{}),strength:100};
  const until=Date.now()+120000;
  let failures=0;
  while(Date.now()<until){
    try{
      // Only an unacknowledged submission may be resent, always under the same receipt.
      const response=await request(url,ticket,signal,receipt.accepted?undefined:body);
      receipt.accepted=true;
      if(response.status!==202){
        const study=await response.json();
        if(study.strength!==100||!study.production_prompt)throw Error("完整分析尚未就绪，请重新查询。");
        if(!(study.character_count>=1000))throw Error("提示词不足 1000 个汉字，已暂停发送。请重新撰写。");
        return study;
      }
      failures=0;
      progress?.("DeepSeek 正在分析参考作品，你可以继续录入哼唱。");
    }catch(e){
      signal.throwIfAborted();
      if(!(e instanceof ConnectionLost||e instanceof SyntaxError))throw e;
      failures++;
      progress?.("连接暂时中断，正在自动恢复。请保留当前页面，无需重新录音。");
    }
    await pause(signal,failures?Math.min(6000,1500*failures):2000);
  }
  throw new ConnectionLost("还没收到分析结果。请保留当前页面，点「继续获取」即可，无需重新录音。");
}
const writingStages:Record<string,string>={
  prepare:"正在整理素材…",plan:"正在构思写法…",draft:"正在写歌词…",review:"正在审稿润色…"
};
export async function draftLyrics(ticket:string,signal:AbortSignal,body:unknown,receipt=newResearchReceipt(),
    progress?:(label:string)=>void):Promise<{lyrics:Lyrics;fromDraft:boolean}>{
  const url="lyrics?receipt="+receipt.id;
  const until=Date.now()+270000;
  let failures=0;
  while(Date.now()<until){
    try{
      const response=await request(url,ticket,signal,receipt.accepted?undefined:body);
      receipt.accepted=true;
      const value=await response.json();
      if(response.status!==202)return {
        lyrics:{pre_chorus:[],verse2:[],final_chorus:[],outro:[],order:[],...value},
        fromDraft:response.headers.get("X-Lyric-Version")==="draft"
      };
      progress?.(writingStages[value.stage]||writingStages.prepare);
      failures=0;
    }catch(e){
      signal.throwIfAborted();
      if(!(e instanceof ConnectionLost||e instanceof SyntaxError))throw e;
      failures++;
      progress?.("正在恢复连接…");
    }
    await pause(signal,failures?Math.min(6000,1500*failures):1600);
  }
  throw new ConnectionLost("还没收到词稿。保留当前素材再点一次，即可继续获取。");
}
export async function createTake(ticket:string,signal:AbortSignal,score:Score,take:Side,receipt:string):Promise<Job>{
  const {project,generation,...body}=score;
  const version=project&&generation?"&project="+project+"&generation="+generation:"";
  return (await request("song?receipt="+receipt+version,ticket,signal,{...body,take})).json();
}
export async function fetchJob(ticket:string,signal:AbortSignal,id:string):Promise<Job>{
  return (await request("song?id="+encodeURIComponent(id),ticket,signal)).json();
}
export async function track(ticket:string,signal:AbortSignal,id:string,kind:"preview"|"full"|"bed"){
  const response=await request("song?id="+encodeURIComponent(id)+"&audio="+kind,ticket,signal);
  const blob=await response.blob();
  signal.throwIfAborted();
  return URL.createObjectURL(blob);
}
