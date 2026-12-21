"use client";
import { useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api-client';
import { validateTimings } from '@/lib/recording-core';
import type { ProjectDetail } from '@/types/studio';

const files=['01_正式母带_Master_44.1kHz_24bit.wav','02_纯伴奏分轨_Instrumental.wav','03_动态滚动歌词_Lyrics.lrc','04_专辑高清封面_3000x3000_无文字版.jpg','05_网易云音乐人原创过审填报指南.md','06_网易云置顶乐评与制作手记.md'];
type Props={project:ProjectDetail;busy:boolean;onAudio:()=>void;mutate:(fn:(signal:AbortSignal)=>Promise<ProjectDetail>,label:string)=>Promise<void>};
export function ReleasePanel({project,busy:parentBusy,onAudio,mutate}:Props){
  const [suggesting,setSuggesting]=useState(false);
  const suggestion=useRef<AbortController|null>(null);
  const busy=parentBusy||suggesting;
  const human=project.human_recording,assets=project.full_assets!;
  const [source,setSource]=useState<'human'|'reference'>(human?'human':'reference');
  const useHuman=source==='human'&&!!human;
  const track=useHuman?'human':'guide';
  const timeline=(useHuman?project.timeline:project.guide_timeline)??project.timeline??[];
  const timingSource=useHuman?project.lyric_timing_source:project.guide_timing_source;
  const [title,setTitle]=useState(project.selected_title||project.blueprint.song_title_candidates[0]),[artist,setArtist]=useState(''),[lyricist,setLyricist]=useState(''),[composer,setComposer]=useState('');
  const [times,setTimes]=useState<string[]>([]),[cursor,setCursor]=useState(0),[dirty,setDirty]=useState(false),[error,setError]=useState(''),[download,setDownload]=useState<{url:string;identity:string;size:number}|null>(null);
  const [playing,setPlaying]=useState(false),audio=useRef<HTMLAudioElement>(null);
  const stamps=JSON.stringify(timeline.map(t=>[t.line_id,t.start_time_sec]));
  useEffect(()=>{setSource(human?'human':'reference');},[human?.master_url]); // a new performance is the default
  useEffect(()=>{setTimes((JSON.parse(stamps) as [string,number][]).map(x=>String(x[1])));setDirty(false);setCursor(0);setPlaying(!!audio.current&&!audio.current.paused);},[stamps,human?.master_url,source]);
  const reviewUrl=useHuman?human.master_url:assets.full_mix_url,cover=project.selected_cover_url||assets.cover_candidates[0];
  useEffect(()=>{
    setSuggesting(false);
    return ()=>{suggestion.current?.abort();suggestion.current=null;};
  },[reviewUrl,project.editor_revision,project.project_id]);
  async function suggest(){
    if (busy||dirty||suggestion.current) return;
    const owner=new AbortController();suggestion.current=owner;
    setSuggesting(true);setError('');
    try{
      const result=await api.suggestTiming({project_id:project.project_id,expected_revision:project.editor_revision??0,track},owner.signal);
      owner.signal.throwIfAborted();
      const values=result.timings.map(row=>String(row.start_sec));
      if(result.timings.length!==timeline.length||result.timings.some((row,i)=>row.line_id!==timeline[i].line_id))throw Error('歌词已有变化，请重新载入。');
      validateTimings(timeline.map(t=>t.line_id),values,assets.duration_sec);
      setTimes(values);setDirty(true);setCursor(0);
    }catch(e){if(!owner.signal.aborted)setError(e instanceof Error?e.message:'校时未完成，请手动校准。');}
    finally{if(suggestion.current===owner){suggestion.current=null;setSuggesting(false);}}
  }
  const issueId=JSON.stringify([project.editor_revision,source,cover,title,artist,lyricist,composer]);
  const byId=new Map(project.blueprint.lyrics_structured.flatMap(s=>s.lines).map(l=>[l.line_id,l.text]));
  const modify=(index:number,value:string)=>{setTimes(old=>old.map((s,i)=>i===index?value:s));setDirty(true);setError('');};
  async function save(confirmed:boolean){try{
    const timings=validateTimings(timeline.map(t=>t.line_id),times,assets.duration_sec);setError('');
    await mutate(s=>api.saveTiming({project_id:project.project_id,expected_revision:project.editor_revision??0,timings,confirmed,track},s),'正在保存逐句时间…');setDirty(false);
  }catch(e){setError(e instanceof Error?e.message:'时间未保存');}}
  async function issue(){try{
      if(dirty)return;
    setError('');setDownload(null);
    await mutate(async signal=>{
      const result=await api.exportBundle({project_id:project.project_id,expected_revision:project.editor_revision??0,final_song_title:title.trim(),artist_name:artist.trim(),lyricist_name:lyricist.trim(),composer_credit:composer.trim(),selected_cover_url:cover,use_human_vocal_master:source==='human'},signal);
      if(!result.checklist_verified)throw Error('发行文件尚未通过服务端校验。');
      const updated=await api.project(project.project_id,signal);signal.throwIfAborted();
      setDownload({url:result.bundle_download_url,size:result.file_size_mb,identity:issueId});return updated;
    },'正在逐项校验发行文件…');
  }catch(e){setError(e instanceof Error?e.message:'导出失败，请重试');}}
  const currentDownload=!dirty&&download?.identity===issueId&&download.url===project.bundle_download_url?download:null;
  const initialForm=title===(project.selected_title||project.blueprint.song_title_candidates[0])&&!artist&&!lyricist&&!composer&&source===(human?'human':'reference');
  const previousUrl=!dirty&&initialForm&&!currentDownload?project.bundle_download_url:null;
  const reviewed=!!(useHuman?project.lyric_timing_confirmed:project.guide_timing_confirmed)&&!dirty;
  function discardEdits(){
    setTimes(timeline.map(row=>String(row.start_time_sec)));setError('');setDirty(false);setCursor(0);
  }
  return <details className="release-panel"><summary><span>发行准备</span><small>逐句校时 · 署名 · 下载发行包</small></summary><div className="release-columns">
    <section><h3>跟着母带，校对每一句</h3><p>当前时间{dirty?'有未保存的修改':timingSource==='manual'?(reviewed?'已经人工确认':'为人工草稿，待确认'):'来自估算，待逐句校对'}。听到一句开头时可点按标记，也可以直接填写秒数。</p>
      {!project.mock_mode&&<div className="timing-assist"><p>点击后会将{useHuman?'处理后的人声':'分离的导唱'}和歌词发送给 Gemini 分析。建议时间只填入本页，需试听确认。</p>
        <button type="button" className="secondary-button" disabled={busy||dirty} onClick={()=>void suggest()}>{suggesting?'正在聆听演唱…':'用 Gemini 预填歌词时间'}</button></div>}
      <label className="room-label">{useHuman?'校时试听 · 当前真人母带':project.music_engine==="acestep"?'校时试听 · ACE-Step 参考曲':project.mock_mode?'校时试听 · 原调合成参考曲':'校时试听 · Lyria 参考曲'}</label>
      <audio key={reviewUrl} ref={audio} aria-label="校时试听" src={reviewUrl} controls preload="none" onPlay={()=>{onAudio();setPlaying(true);}} onPause={()=>setPlaying(false)} onEnded={()=>setPlaying(false)}/>
      <div className="timing-tap"><label>要标记的歌词<select value={cursor} disabled={busy} onChange={e=>setCursor(+e.target.value)}>{timeline.map((t,i)=><option key={t.line_id} value={i}>{i+1}. {byId.get(t.line_id)}</option>)}</select></label>
      <button className="secondary-button" disabled={busy||!playing||!timeline.length} onClick={()=>{if(!audio.current)return;modify(cursor,audio.current.currentTime.toFixed(3));setCursor(Math.min(timeline.length-1,cursor+1));}}>标记此句并前进</button></div>
      <div className="timing-table"><table><caption className="sr-only">逐句开始时间</caption><thead><tr><th>歌词</th><th>开始（秒）</th></tr></thead><tbody>{timeline.map((t,i)=><tr key={t.line_id}><td>{byId.get(t.line_id)}</td><td><input aria-label={`第 ${i+1} 句开始秒数`} type="number" step=".001" min="0" value={times[i]??''} disabled={busy} onChange={e=>modify(i,e.target.value)}/></td></tr>)}</tbody></table></div>
      <div className="room-actions">{dirty&&<button type="button" className="secondary-button" disabled={busy} onClick={discardEdits}>撤销未保存的校时</button>}<button className="secondary-button" disabled={busy} onClick={()=>void save(false)}>保存时间草稿</button><button className="secondary-button" disabled={busy} onClick={()=>void save(true)}>已逐句核对，确认时间</button></div>
    </section><section><h3>署名与母带</h3><form onSubmit={e=>{e.preventDefault();void issue();}}><fieldset disabled={busy}><div className="credit-grid">{([['作品标题',title,setTitle],['演唱者',artist,setArtist],['作词者',lyricist,setLyricist],['作曲署名',composer,setComposer]] as const).map(([label,val,set])=><label key={label}>{label}<input required value={val} onChange={e=>set(e.target.value)}/></label>)}</div>
    <label>发行母带<select disabled={dirty} value={source} onChange={e=>setSource(e.target.value as typeof source)}><option value="human" disabled={!human}>真人录唱母带{human?'':'（尚未录制整曲）'}</option><option value="reference">{project.music_engine==="acestep"?'原调参考母带（ACE-Step 演唱）':project.mock_mode?'原调参考母带（合成导唱）':'原调参考母带（Lyria 演唱）'}</option></select></label>
    {dirty&&<p className="room-note">保存或撤销校时修改后即可切换母带。</p>}
    <div className="release-cover"><img alt="本次发行选定封面" src={cover}/><div><strong>{source==='human'?'真人录唱母带':project.music_engine==="acestep"?'ACE-Step 参考母带':project.mock_mode?'合成参考母带':'Lyria 参考母带'}</strong><p>{source==='human'?human?.key:project.blueprint.persona_diagnosis.recommended_key} · {source==='human'?`${human?.pitch_semitones} 半音`:'原调'}<br/>使用工作台当前选定封面</p></div></div>
    {source==='human'&&!reviewed&&<p className="room-note">请先对照当前真人母带确认歌词时间。</p>}
    <button className="primary-button" disabled={busy||dirty||!cover||(source==='human'&&(!human||!reviewed))}>校验并生成发行包</button></fieldset></form>
    {currentDownload&&<a className="room-link" href={currentDownload.url} download>下载已校验 ZIP（{currentDownload.size.toFixed(1)} MB）</a>}
    {previousUrl&&<div><a className="room-link" href={previousUrl} download>下载上次已校验发行包 ZIP</a><p>保留上次发行时的署名和歌词时间。本页表单用于准备下一次发行。</p></div>}
    {project.bundle_download_url&&!previousUrl&&!currentDownload&&<p className="room-note">发行设置有修改，已隐藏先前的下载链接。完成校时并重新打包后可下载新版。</p>}
    <details className="file-list"><summary>发行包含 6 个文件</summary><ul>{files.map(f=><li key={f}>{f}</li>)}</ul></details></section>
  </div>{error&&<p className="editor-error" role="alert">{error}</p>}</details>;
}
