"use client";
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, waitForTask } from '@/lib/api-client';
import { currentLine } from '@/lib/studio-utils';
import type { ProjectDetail, ReplaceLyricRequest, RedrawCoverRequest } from '@/types/studio';
import { Brand, Icon } from "../StudioArt";
import { addToShelf } from "../inspiration/StudioShelf";
import { DualTrackPlayer } from './DualTrackPlayer';
import { LyricSectionEditor } from './LyricSectionEditor';
import { RecordingRoom } from './RecordingRoom';
import { ReleasePanel } from './ReleasePanel';
import { AlbumPanel } from './AlbumPanel';

export function StudioWorkspace({projectId}:{projectId:string}) {
  const [project,setProject]=useState<ProjectDetail|null>(null),[loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(''),[status,setStatus]=useState(''),[attempt,setAttempt]=useState(0);
  const [time,setTime]=useState(0),[seekRequest,setSeekRequest]=useState<{time:number;token:number}|null>(null);
  const [room,setRoom]=useState(false),[pauseToken,setPauseToken]=useState(0);
  const pauseDesk=()=>setPauseToken(n=>n+1);
  const lock=useRef(false),operation=useRef<AbortController|null>(null),alive=useRef(true);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;operation.current?.abort();};},[]);
  useEffect(()=> {
    const controller=new AbortController();
    operation.current=controller;lock.current=true;
    setLoading(true);setBusy(true);setError('');setStatus('正在读取最新作品…');
    void(async()=>{
      try {
        let value=await api.project(projectId,controller.signal);controller.signal.throwIfAborted();setProject(value);
        if(value.active_task) {setStatus('作品正在生成，完成后将自动更新');await waitForTask(value.active_task,{signal:controller.signal});value=await api.project(projectId,controller.signal);controller.signal.throwIfAborted();setProject(value);}
        setStatus('所有修改已保存');
      }catch(reason){if(!controller.signal.aborted){setStatus('尚未读取最新版本');setError(reason instanceof Error?reason.message:'无法读取作品');}}
      finally{if(operation.current===controller&&!controller.signal.aborted){operation.current=null;setLoading(false);setBusy(false);lock.current=false;}}
    })();
    return()=>controller.abort();
  },[projectId,attempt]);
  const onPosition=useCallback((value:number)=>setTime(value),[]);
  async function mutate(work:(signal:AbortSignal)=>Promise<ProjectDetail>, label:string) {
    if(lock.current)throw new Error('请等待当前操作完成');
    lock.current=true;setBusy(true);setError('');setStatus(label);const owner=new AbortController();operation.current=owner;const signal=owner.signal;
    try {const value=await work(signal);if(alive.current&&!signal.aborted&&operation.current===owner){setProject(value);setStatus('所有修改已保存');}}
    catch(reason){if(!signal.aborted&&alive.current){setStatus('尚未保存');setError(reason instanceof Error?reason.message:'保存失败，请重试');}throw reason;}
    finally{if(operation.current===owner){operation.current=null;lock.current=false;if(alive.current)setBusy(false);}}
  }
  const replace=(body:ReplaceLyricRequest)=>mutate(signal=>api.replaceLyric(body,signal),'正在保存歌词…');
  async function select(url:string){if(!project)return;try{await mutate(signal=>api.selectCover({project_id:projectId,expected_revision:project.editor_revision??0,selected_cover_url:url},signal),'正在保存封面…');}catch{/* Error remains visible above the desk. */}}
  async function redraw(theme:RedrawCoverRequest['theme']){if(!project)return;try{await mutate(async signal=>{const task=await api.redrawCover({project_id:projectId,expected_revision:project.editor_revision??0,theme},signal);await waitForTask(task.task_id,{signal,onProgress:()=>{if(alive.current)setStatus('正在描绘新画面，原封面会保留');}});return api.project(projectId,signal);},'正在准备重绘…');}catch{/* Retain the previous artwork and show retry guidance. */}}
  const assets=project?.full_assets;
  useEffect(()=>{if(project)addToShelf(project.project_id)},[project?.project_id]);
  function jump(selector:string) {
    const section=document.querySelector(selector);
    if(section instanceof HTMLDetailsElement)section.open=true;
    section?.scrollIntoView({block:"start"});
  }
  return <main className="studio-workspace" id="main-content"><header className="workspace-masthead"><Brand/><a className="text-button" href="/">回到灵感室</a></header>
    {loading&&!project?<p className="workspace-empty" role="status">正在把作品放上唱机…</p>:!project?<section className="workspace-empty"><h1>暂时无法读取这首歌</h1><p role="alert">{error}</p><button className="secondary-button" onClick={()=>setAttempt(n=>n+1)}>重新读取</button></section>:!assets?<section className="workspace-empty"><h1>故事还在副歌里。</h1><p>选定喜欢的版本，再展开完整歌曲。</p><a className="primary-button" href={`/?resume=${encodeURIComponent(projectId)}`}>继续选择副歌 →</a></section>:<>
      <div className="workspace-title">
        <span className="desk-record" aria-hidden="true"><i/><img alt="" src={project.selected_cover_url||assets.cover_candidates[0]}/></span>
        <div><p>词曲工作台 <span>来自版本 {assets.version_id==='ver_a'?'A':'B'}</span></p><h1>{project.selected_title||project.blueprint.song_title_candidates[0]}</h1></div><div className="workspace-save"><span className={busy?'saving':''} role="status">{status}</span><small>{project.blueprint.persona_diagnosis.recommended_bpm} BPM · {project.blueprint.persona_diagnosis.recommended_key}</small></div></div>
      {error&&<div className="workspace-error" role="alert"><p>{error}</p><button disabled={busy} className="secondary-button" onClick={()=>setAttempt(n=>n+1)}>重新载入作品</button></div>}
      <div className="room-entry"><div><h2>录下你的声音</h2><p>30 秒副歌 · 完整单曲</p></div><button className="primary-button" disabled={busy||!project.recording_backing} onClick={()=>{document.querySelectorAll('audio').forEach(a=>a.pause());pauseDesk();setRoom(true);}}><Icon name="mic" size={18}/>进入录音室</button></div>
      <nav aria-label="作品工具" className="desk-tools">
        {([[".listening-desk","wave","双轨"],[".lyric-notebook","pen","歌词"],[".album-panel","disc","封面"],[".release-panel","stack","发行"]] as const).map(([target,icon,name])=>
          <button key={target} type="button" onClick={()=>jump(target)}><Icon name={icon} size={17}/>{name}</button>)}
      </nav>
      <div className="three-column-desk"><LyricSectionEditor project={project} activeLine={currentLine(project.timeline??[],time)} busy={busy} onSeek={value=>setSeekRequest({time:value,token:Date.now()})} onReplace={replace}/><DualTrackPlayer mockMode={project.mock_mode} ace={project.music_engine==="acestep"} suspended={room} pauseToken={pauseToken} assets={assets} seekRequest={seekRequest} onPosition={onPosition}/><AlbumPanel project={project} busy={busy} onSelect={select} onRedraw={redraw}/></div>
      <ReleasePanel project={project} busy={busy||room} mutate={mutate} onAudio={pauseDesk}/>
      {room&&<RecordingRoom project={project} onProject={setProject} onClose={()=>{setRoom(false);setAttempt(n=>n+1);}}/>}
      <footer className="workspace-footer"><span>先把这首歌唱顺，再把它唱给别人。</span><span>声律工坊</span></footer>
    </>}
  </main>;
}
