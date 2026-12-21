import type { MixVocalOptions } from '../types/studio';

export interface InputSettings {
  device:string;hardware:string;bypass:boolean;source:'uncalibrated'|'manual'|'loopback';offset:number;confidence?:number
}
export const defaultInput=():InputSettings=>({device:'',hardware:'',bypass:false,source:'uncalibrated',offset:0});
export const dependsOnHardware=(s:InputSettings)=>!!s.hardware||s.source!=='uncalibrated';
export interface Draft {identity:string;revision:number;settings:InputSettings;parts:(Float32Array|null)[]}
export interface Submission {identity:string;file:Blob;id:string;task?:string;attempt?:number;unresolvedPosts?:number;unreservedAtAttempt?:number;fields:Record<string,string>;options:Required<MixVocalOptions>}
export const mayReleaseRejected=(s:Submission)=>!!s.attempt&&!s.task&&(s.unresolvedPosts===0||s.unreservedAtAttempt===s.attempt);
// IndexedDB completion, not request success, acknowledges a durable submission.
let connection:Promise<IDBDatabase>|undefined;
function open(){
  if(!connection){connection=new Promise<IDBDatabase>((resolve,reject)=>{
    const req=indexedDB.open('soulcomposer.recordings.v1',1);
    req.onupgradeneeded=()=>{req.result.createObjectStore('room');};req.onerror=()=>reject(req.error);
    req.onsuccess=()=>{const db=req.result;db.onversionchange=()=>{db.close();connection=undefined;};resolve(db);};
  }).catch(e=>{connection=undefined;throw e;});}
  return connection;
}
async function tx<T>(mode:IDBTransactionMode,edit:(s:IDBObjectStore)=>IDBRequest<T>):Promise<T>{
  const db=await open();return new Promise<T>((resolve,reject)=>{
    const transaction=db.transaction('room',mode),request=edit(transaction.objectStore('room'));
    transaction.oncomplete=()=>resolve(request.result);transaction.onabort=()=>reject(transaction.error||Error('本机存储不可用'));
    transaction.onerror=()=>reject(transaction.error);
  });
}
// The read and optional write must share a single readwrite transaction.
// IndexedDB serializes these transactions across tabs for this object store.
async function changeRecord<T>(key:string,edit:(current?:T)=>T|undefined){
  const db=await open();return new Promise<T|undefined>((resolve,reject)=>{
    const transaction=db.transaction('room','readwrite'),store=transaction.objectStore('room'),read=store.get(key);
    let next:T|undefined;
    read.onsuccess=()=>{
      try{
        const current=read.result as T|undefined;next=edit(current);
        if(next!==current){if(next)store.put(next,key);else store.delete(key);}
      }catch(error){transaction.abort();reject(error);}
    };
    transaction.oncomplete=()=>resolve(next);transaction.onabort=()=>reject(transaction.error||Error('本机存储不可用'));
    transaction.onerror=()=>reject(transaction.error);
  });
}
const changePending=changeRecord<Submission>;
export const roomStore={
  removeHardwareDraft:(key:string)=>changeRecord<Draft>(key,current=>current&&dependsOnHardware(current.settings)?undefined:current),
  reservePending:async(key:string,proposal:Submission)=>(await changePending(key,current=>current??proposal))!,
  // Every POST has its own monotonically increasing attempt. Lost responses
  // remain outstanding until an authoritative task receipt resolves the UUID.
  beginPendingPost:(key:string,id:string)=>changePending(key,current=>current?.id===id&&!current.task?
    {...current,attempt:(current.attempt??0)+1,unresolvedPosts:(current.unresolvedPosts??0)+1}:current),
  rejectedPost:(key:string,id:string,attempt:number,outcome:'invalid'|'retryable'|'unreserved_superseded_revision')=>changePending(key,current=>{
    if(current?.id!==id||current.task)return current;
    const unresolvedPosts=Math.max(0,(current.unresolvedPosts??1)-1);
    if(outcome==='unreserved_superseded_revision'&&current.attempt===attempt){
      // Only this POST has returned. Keep the other outstanding attempts
      // counted, and scope the definitive proof to this attempt number.
      return {...current,unresolvedPosts,unreservedAtAttempt:attempt};
    }
    return outcome==='invalid'&&current.attempt===attempt&&!unresolvedPosts?undefined:{...current,unresolvedPosts};
  }),
  releaseRejected:(key:string,id:string,attempt:number)=>changePending(key,current=>
    current?.id===id&&current.attempt===attempt&&mayReleaseRejected(current)?undefined:current),
  setPendingTask:(key:string,id:string,task:string)=>changePending(key,current=>current?.id===id&&!current.task?{...current,task,unresolvedPosts:0}:current),
  finishPending:(key:string,id:string)=>changePending(key,current=>current?.id===id?undefined:current),
  get:<T>(key:string)=>tx<T|undefined>('readonly',s=>s.get(key)),
  put:(key:string,value:unknown)=>tx('readwrite',s=>s.put(value,key)),
  remove:(key:string)=>tx('readwrite',s=>s.delete(key))
};
