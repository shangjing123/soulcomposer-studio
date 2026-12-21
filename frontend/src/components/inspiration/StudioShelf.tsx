import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "@/lib/api-client";
import type { ProjectDetail } from "@/types/studio";
import { EXAMPLES } from "@/lib/inspiration";
import { previewPeaks } from "@/lib/preview-peaks";
import { Art, Icon, genreArt } from "../StudioArt";
import { WavePlayer } from "../WavePlayer";

const storageKey="soulcomposer.shelf";
function entries():string[] {
  try {
    const values=JSON.parse(localStorage.getItem(storageKey)??"[]");
    return values.filter((v:unknown)=>typeof v==="string"&&/^proj_[0-9a-f]{32}$/.test(v)).slice(0,8);
  } catch {return []}
}
export function addToShelf(id:string) {
  try {localStorage.setItem(storageKey,JSON.stringify([id,...entries().filter(item=>item!==id)].slice(0,8)))} catch {}
}
export function pauseMusic(){
  document.querySelectorAll("audio").forEach(audio=>audio.pause());
}
export function StudioShelf({recent,onResume}:{recent:string|null;onResume:(id:string)=>void}){
  const [items,setItems]=useState<ProjectDetail[]|null>(null);
  const [missing,setMissing]=useState(0);
  useEffect(()=>{
    const task=new AbortController();
    const ids=Array.from(new Set([...(recent?[recent]:[]),...entries()]));
    void Promise.all(ids.map(id=>api.project(id,task.signal).catch(()=>null))).then(results=>{
      if(!task.signal.aborted){
        setItems(results.filter((r):r is ProjectDetail=>!!r));
        setMissing(results.filter(r=>!r).length);
      }
    });
    return ()=>task.abort();
  },[recent]);
  if(!items)return <p className="shelf-notice" role="status">正在取出唱片…</p>;
  return <div className="record-shelf">
    {!items.length && <div className="empty-shelf"><Icon name="disc" size={72}/><p>{missing?"暂时读不到作品，请检查本机服务。":"创作第一段副歌后，就能在这里继续。"}</p></div>}
    {items.map(p=><button type="button" key={p.project_id} onClick={()=>onResume(p.project_id)}>
      <span className="shelf-sleeve">{p.selected_cover_url
        ? <img src={p.selected_cover_url} alt=""/> : <Art index={genreArt[p.inspiration.genre??""]??1}/>}</span>
      <span><strong>{p.selected_title||p.blueprint.song_title_candidates[0]}</strong>
        <small>{p.blueprint.direction?.genre} · {p.active_task?"制作中":p.full_assets?"完整作品":p.hook_versions.length?(p.hook_versions[0].instrumental?"器乐副歌":"历史试听"):"继续生成"}</small></span>
      <Icon name="arrow"/>
    </button>)}
    {!!items.length&&<p className="shelf-notice">在此浏览器最近打开的作品</p>}
  </div>
}
export function Picker({active,locked,title,onDismiss,children,kind,footer}:{
  active:boolean;locked:boolean;title:string;onDismiss:()=>void;children:ReactNode;kind:string;footer?:ReactNode
}){
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{
    const el=ref.current;
    if(!el)return;
    if(active&&!el.open){pauseMusic();el.showModal();el.scrollTop=0;}
    if(!active&&el.open){el.querySelectorAll("audio").forEach(audio=>audio.pause());el.close();}
  },[active]);
  return <dialog ref={ref} aria-label={title} className={"edit-sheet "+kind}
    onCancel={e=>{e.preventDefault();if(!locked)onDismiss()}}
    onClick={e=>{if(e.target===e.currentTarget&&!locked)onDismiss()}}>
    <div className="sheet-interior">
      <div className="sheet-bar"><h2>{title}</h2>
        <button type="button" className="quiet-icon" aria-label="关闭编辑" disabled={locked} onClick={onDismiss}><Icon name="close"/></button>
      </div>
      {children}
      {footer}
    </div>
  </dialog>
}
export function ExampleShelf({onUse}:{onUse:(index:number)=>void}){
  return <div className="record-shelf">
    {EXAMPLES.map(({label,draft},i)=>
    <div key={label} className="demo-row">
      <span className="shelf-sleeve"><Art index={i+3}/></span>
      <div><strong>{label}</strong><small>{draft.genre} · {draft.moods.join(" / ")}</small>
        <WavePlayer label={label} peaks={previewPeaks[i]} src={"/studio/take-"+i+".m4a"}/></div>
      <button type="button" onClick={()=>onUse(i)} aria-label={"使用"+label}>使用<Icon name="arrow" size={15}/></button>
    </div>)}
    <p className="shelf-notice">器乐样曲 · 使用示例会替换当前灵感和配器。</p>
  </div>
}
