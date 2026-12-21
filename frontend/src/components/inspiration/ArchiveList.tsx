"use client";
import {useEffect,useRef,useState,type FormEvent} from "react";
import {Icon} from "../StudioArt";
import {local,type LibraryItem,type Manuscript} from "@/lib/local-finish";
import {track} from "@/lib/vocal-studio";
import {exclusivePlayback} from "@/lib/inspiration";
import css from "./LocalRoom.module.css";

type Props={items:LibraryItem[];ticket:string;open:(i:LibraryItem)=>void;onSave:(m:Manuscript)=>void;
  onContinue?:(item:LibraryItem,draft:Manuscript)=>void};
function groups(all:LibraryItem[],key:"project"|"generation"){
  const result=new Map<string,LibraryItem[]>();
  for(const row of all){
    const list=result.get(row[key])||[];list.push(row);result.set(row[key],list);
  }
  return [...result.values()];
}
const clock=(s:number)=>Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0");
const stamp=(s:number)=>new Date(s*1000).toLocaleString("zh-CN",{year:"numeric",month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"});

export function ArchiveList(props:Props){
  const projects=groups(props.items,"project");
  const first=(a:LibraryItem[])=>Math.min(...a.map(i=>i.created));
  const chronological=projects.slice().sort((a,b)=>first(a)-first(b));
  return <div className={css.catalog}>
    {projects.map(rows=>{
      const versions=groups(rows,"generation");
      return <article className={css.album} key={rows[0].project}>
        <small><span>第 {chronological.indexOf(rows)+1} 首</span><span>{versions.length} 次创作 · {rows.length} 版</span></small>
        <h3>{rows[0].title}</h3>
        {versions.map((takes,i)=><Edition key={takes[0].generation} {...props} items={takes.slice().sort((a,b)=>a.take.localeCompare(b.take))}
          latest={i===0} serial={versions.length-i}/>)}
      </article>;
    })}
  </div>;
}

function Edition({items,open,ticket,onContinue,onSave,latest,serial}:Props&{latest:boolean;serial:number}){
  const data=items[0];
  const [draft,edit]=useState<Manuscript>(()=>data.draft||{generation:data.generation,title:data.title,words:data.words,
    artist:data.artist,work:data.work,genre:data.genre,idea:""});
  const [report,status]=useState(""),[playing,play]=useState(""),[src,setSrc]=useState("");
  const [saving,wait]=useState(false);
  const player=useRef<HTMLAudioElement>(null);
  const active=useRef<AbortController|null>(null);
  const [issue,warn]=useState("");
  useEffect(()=>()=>active.current?.abort(),[]);
  useEffect(()=>()=>{if(src)URL.revokeObjectURL(src)},[src]);
  async function listen(item:LibraryItem){
    const el=player.current;if(!el)return;
    if(playing===item.id&&src){
      if(!el.paused){el.pause();return}
      void el.play().catch(()=>warn("请点播放器继续。"));return;
    }
    active.current?.abort();el.pause();warn("");setSrc("");play(item.id);
    const task=new AbortController();active.current=task;
    try{
      const url=await track(ticket,task.signal,item.id,"full");
      if(task.signal.aborted){URL.revokeObjectURL(url);return}
      setSrc(url);el.src=url;
      await el.play().catch(()=>warn("请点播放器开始回听。"));
    }catch(e){if(!task.signal.aborted){warn("未能读取保存的版本，请重新登录或检查连接。");play("")}}
  }
  async function save(e:FormEvent){
    e.preventDefault();if(saving)return;
    wait(true);status("");
    try{
      await local(ticket,"draft",new AbortController().signal,JSON.stringify(draft));
      onSave(draft);status("草稿已保存，原来的演唱保持不变。");
    }catch(e){status(e instanceof Error?e.message:"没有保存成功。")}finally{wait(false)}
  }
  const ref=[data.artist,data.work&&"《"+data.work+"》"].filter(Boolean).join("");
  function change(field:keyof Manuscript,value:string){edit(old=>({...old,[field]:value}));status("")}
  return <details className={css.edition} open={latest} onToggle={e=>{if(!e.currentTarget.open)player.current?.pause()}}>
    <summary>第 {serial} 次　{stamp(data.created)}</summary>
    <p>{ref|| (data.legacy?"旧版未保存参考":"自由创作")}{data.timbre?"　音色参考 "+data.timbre:""}</p>
    <p>{[data.genre,...(data.moods||[]),data.instrument&&({acoustic:"木吉他",electric:"电吉他",piano:"钢琴"})[data.instrument],
      data.melody&&"哼唱 "+data.melody.duration_sec.toFixed(1)+" 秒"].filter(Boolean).join(" · ")}</p>
    <div className={css.list}>
      {items.map(item=><div className={css.song} key={item.take}>
        <button type="button" aria-label={"回听 "+item.take+" 版"} onClick={()=>void listen(item)}>
          <i data-take={item.take}><b>{item.take}</b></i>
          <span><strong>{playing===item.id&&!src?"载入中":"回听 "+item.take+" 版"}</strong>
            <small>{clock(item.duration)}　{item.lines} 句</small></span>
        </button>
        <button type="button" aria-label={"录唱 "+item.take+" 版"} onClick={()=>open(item)}>去录唱<Icon name="arrow" size={15}/></button>
      </div>)}
    </div>
    <audio hidden={!src} aria-label="回听保存的歌曲" ref={player} controls onPlay={e=>exclusivePlayback(e.currentTarget)}/>
    {issue&&<p role="alert">{issue}</p>}
    <details className={css.edit}>
      <summary>{data.draft?"继续编辑草稿":"查看歌词 · 记下新想法"}</summary>
      <form onSubmit={save}>
        <label>新想法<textarea rows={2} maxLength={1500} value={draft.idea} onChange={e=>change("idea",e.target.value)} placeholder="下次想让副歌晚一点进来…"/></label>
        <label>歌名<input required maxLength={50} value={draft.title} onChange={e=>change("title",e.target.value)}/></label>
        <div>{(["artist","work"] as const).map(k=><label key={k}>{k==="artist"?"参考歌手":"参考歌曲"}
          <input value={draft[k]} maxLength={k==="artist"?60:80} onChange={e=>change(k,e.target.value)}/></label>)}</div>
        <label>曲风<input value={draft.genre} maxLength={100} onChange={e=>change("genre",e.target.value)}/></label>
        <label>歌词<textarea rows={8} maxLength={3400} value={draft.words} onChange={e=>change("words",e.target.value)}/></label>
        <p>保存不会改变旧版音频，也不会扣费。重新作曲才需要另行确认。</p>
        <button disabled={saving} type="submit">{saving?"正在保存…":"保存草稿"}</button>
        {report&&<p role="status">{report}</p>}
        {onContinue&&<button type="button" disabled={saving} onClick={()=>onContinue(data,draft)}>带入创作台</button>}
      </form>
    </details>
  </details>
}
