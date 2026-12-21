import type {HummingMetadata} from "@/types/studio";
import type {Instrument} from "./melody-audit";
import type {Side,Research} from "./vocal-studio";

export type Span={start:number;end:number};
export type Take={start:number;samples:Float32Array;gain:number};
export type Draft={takes:Map<number,Take>;windows:Map<number,Span>;line:number};
export type Manuscript={generation:string;title:string;artist:string;work:string;genre:string;words:string;idea:string};
export type LibraryItem={id:string;title:string;take:Side;duration:number;lines:number;created:number;
  project:string;generation:string;artist:string;work:string;genre:string;moods:string[];timbre?:string;
  instrument?:Instrument;melody?:HummingMetadata;words:string;legacy?:boolean;draft?:Manuscript;study?:Research};
export type Pair={clip:string;corrected:boolean};
export type Pick={clip:string;tuned:boolean};
const access="X-Arrangement-Pass";

export async function local(ticket:string,path:string,signal:AbortSignal,body?:BodyInit){
  const res=await fetch("/api/v1/inspiration/vocal-"+path,{
    method:body?"POST":"GET",cache:"no-store",body,signal,
    headers:{"X-Soul-Client":"studio",[access]:ticket,...(body?{"Content-Type":typeof body==="string"?"application/json":"application/octet-stream"}:{})}
  });
  if(!res.ok){
    const info=await res.json().catch(()=>null);
    throw Error(res.status===403?"请通过原来的工作台链接重新进入。":typeof info?.detail==="string"?info.detail:"工作台暂时无法处理，请稍后重试。");
  }
  return res;
}

function database<T>(mode:IDBTransactionMode,run:(s:IDBObjectStore)=>IDBRequest<T>){
  return new Promise<T>((resolve,reject)=>{
    const req=indexedDB.open("soul-local-takes",1);
    req.onupgradeneeded=()=>req.result.createObjectStore("drafts");
    req.onblocked=req.onerror=()=>reject(Error("浏览器录音库暂不可用。"));
    req.onsuccess=()=>{
      const db=req.result;
      try{
        const tx=db.transaction("drafts",mode);
        const op=run(tx.objectStore("drafts"));
        tx.oncomplete=()=>resolve(op.result);
        tx.onabort=()=>reject(tx.error);
      }catch(error){reject(error)}finally{db.close()}
    };
  });
}
export const recall=(id:string):Promise<Draft|undefined>=>database("readonly",s=>s.get(id));
export const persist=(id:string,draft:Draft)=>database("readwrite",s=>s.put(draft,id));
export const choiceKey=(id:string)=>"soul-choices-"+id;
export function choices(id:string):Record<number,Pick>{
  try{return JSON.parse(localStorage.getItem(choiceKey(id))||"{}")||{}}catch{return {}}
}

