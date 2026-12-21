import type {Line} from './takes';
export type Side='A'|'B';
type Track={lines:Line[]; id:string; wave:number[]};
export type Song={title:string; songs:Record<Side,Track>};
export type Mode='guide'|'soft'|'bed';
export type Equipment={device:string; hardware:string; offset:number};
export const normal:Equipment={device:'',hardware:'',offset:0};
export const tones=(v:number)=>v===0?'原调':(v>0?'+':'')+v+' 半音';
export const modes:Record<Mode,string>={guide:'示范',soft:'轻声导唱',bed:'纯伴奏'};
export const clock=(s:number)=>'0:'+String(Math.max(0,Math.floor(s))).padStart(2,'0');
const signs={
  mic:<><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M9 22h6"/></>,
  play:<path fill="currentColor" d="M6 4l13 8-13 8z"/>,
  stop:<rect x="5" y="5" width="14" height="14" rx="3" fill="currentColor"/>,
  settings:<path d="M3 7h5m5 0h8M3 17h10m5 0h3M8 7a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0m5 10a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0"/>,
  save:<path d="M4 15v5h16v-5M12 3v12m-5-5 5 5 5-5"/>,
  sound:<path d="M3 10v4m4.5-9v14M12 2v20m4.5-16v12M21 9v6"/>,
  repeat:<path d="M5 12a6 6 0 0 1 6-6h9l-3-3m3 3-3 3M19 12a6 6 0 0 1-6 6H3l3-3m-3 3 3 3"/>,
  check:<path d="m5 12 5 5L20 7"/>,
};
export function Icon({name}:{name:keyof typeof signs}){
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{signs[name]}</svg>;
}
export function readLocal(k:string){
  try{return localStorage.getItem(k);}catch{return null;}
}
export function writeLocal(k:string,v:string){
  try{localStorage.setItem(k,v);}catch{/* IndexedDB reports persistence separately */}
}
export function friendly(error:unknown){
  if(error instanceof DOMException){
    if(error.name==='NotAllowedError')return '请在浏览器的网站设置中允许麦克风，再点录音。';
    if(error.name==='NotFoundError'||error.name==='OverconstrainedError')return '找不到这个麦克风，请在调音里选系统默认。';
    if(error.name==='NotReadableError')return '麦克风可能被占用。请结束通话或其他录音后再试。';
    return '音频启动失败，请用系统浏览器打开并保持屏幕常亮。';
  }
  if(error instanceof TypeError)return '音频读取失败，请确认手机和电脑连着同一个 Wi-Fi，再试一次。';
  return error instanceof Error?error.message:'录音中断，请重试。';
}
