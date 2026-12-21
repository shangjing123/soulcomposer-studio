"use client";
import { useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api-client';
import { formatClock } from '@/lib/studio-utils';
import type { ProjectDetail, LyricLine, LyricAlternativesResponse, ReplaceLyricRequest, ToneProfile } from '@/types/studio';

function ToneReadout({profile}:{profile?:ToneProfile}) { return profile?<div className="tone-readout"><span>{profile.char_count} 字</span><span>声调 {profile.tones.length?profile.tones.join(' · '):'待核读音'}</span><span>韵母 {profile.rhyme_final||'待确认'}</span></div>:null; }
function Imagery({text,anchors}:{text:string;anchors:string[]}) {
  const words=anchors.filter(Boolean).sort((a,b)=>b.length-a.length);
  if(!words.length)return <>{text}</>;
  const pattern=new RegExp(`(${words.map(w=>w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|')})`,'g');
  return <>{text.split(pattern).map((part,i)=>words.includes(part)?<mark key={i}>{part}</mark>:part)}</>;
}

export function LyricSectionEditor({project,activeLine,busy,onSeek,onReplace}:{project:ProjectDetail;activeLine:string|null;busy:boolean;onSeek:(time:number)=>void;onReplace:(body:ReplaceLyricRequest)=>Promise<void>}) {
  const [editing,setEditing]=useState<{line:LyricLine;revision:number}|null>(null),[suggestions,setSuggestions]=useState<LyricAlternativesResponse|null>(null);
  const [replacement,setReplacement]=useState(''),[loading,setLoading]=useState(false),[saving,setSaving]=useState(false),[error,setError]=useState('');
  const dialog=useRef<HTMLDialogElement>(null),controller=useRef<AbortController|null>(null),generation=useRef(0);
  const alive=useRef(true);useEffect(()=>{alive.current=true;return()=>{alive.current=false;controller.current?.abort();generation.current++;};},[]);
  useEffect(()=>{if(editing&&!dialog.current?.open)dialog.current?.showModal();if(!editing&&dialog.current?.open)dialog.current.close();},[editing]);
  async function edit(line:LyricLine) {
    controller.current?.abort();const token=++generation.current;const signal=new AbortController();controller.current=signal;
    setEditing({line,revision:project.editor_revision??0});setSuggestions(null);setReplacement('');setError('');setLoading(true);
    try { const result=await api.lyricAlternatives({project_id:project.project_id,line_id:line.line_id,expected_revision:project.editor_revision??0,expected_text:line.text},signal.signal);if(token===generation.current)setSuggestions(result); }
    catch(reason){if(!signal.signal.aborted)setError(reason instanceof Error?reason.message:'暂时无法生成替选句');}
    finally{if(token===generation.current)setLoading(false);}
  }
  function close(){if(saving)return;controller.current?.abort();generation.current++;setEditing(null);}
  async function save() {
    if(!editing||saving||!replacement.trim())return;setSaving(true);setError('');
    try { await onReplace({project_id:project.project_id,line_id:editing.line.line_id,expected_revision:editing.revision,expected_text:editing.line.text,replacement_text:replacement.trim()});if(alive.current)setEditing(null); }
    catch(reason){if(alive.current)setError(reason instanceof Error?reason.message:'保存失败，请重试');}
    finally{if(alive.current)setSaving(false);}
  }
  const stale=!!editing && editing.revision!==(project.editor_revision??0);
  const originalProfile=editing?project.lyric_profiles?.find(p=>p.line_id===editing.line.line_id)?.profile:undefined;
  return <section className="lyric-notebook" aria-label="防倒字歌词本"><div className="desk-section-title"><h2>歌词本</h2><span>逐句打磨</span></div><p className="notebook-note">点击一句，听听它落在歌里的位置。</p><div className="lyric-scroll">
    {project.blueprint.lyrics_structured.map(section=><section className="notebook-section" key={section.section_id}><header><h3>{section.section_label}</h3><span>{section.section_type}</span></header>{!section.lines.length?<p className="instrumental-note">{section.arrangement_note}</p>:section.lines.map(line=>{
      const timing=project.timeline?.find(t=>t.line_id===line.line_id);
      return <div className={`notebook-line ${activeLine===line.line_id?'line-playing':''}`} key={line.line_id} data-line-id={line.line_id}>
        <button className="lyric-seek" aria-label={`定位歌词：${line.text}`} disabled={!timing} onClick={()=>timing&&onSeek(timing.start_time_sec)}><time>{timing?formatClock(timing.start_time_sec):'—'}</time><span><Imagery text={line.text} anchors={project.blueprint.anchored_imagery}/></span></button>
        <button className="rewrite-trigger" aria-label={`换词：${line.text}`} disabled={busy} onClick={()=>void edit(line)}>换词</button>
        {activeLine===line.line_id&&<p className="singing-tip">{line.singing_tip}</p>}
      </div>;
    })}</section>)}
    </div><p className="notebook-footnote">琥珀下划线标记你的意象。{!project.mock_mode && '换词会调用 Gemini，已有导唱不会随文字重唱。'}录唱后请核对歌词时间。</p>
    <dialog ref={dialog} className="rewrite-dialog" aria-labelledby="rewrite-heading" onCancel={e=>{e.preventDefault();close();}}>
      <div className="dialog-top"><h2 id="rewrite-heading">让这一句，更像你</h2><button className="text-button" disabled={saving} onClick={close} aria-label="关闭换词窗口">关闭 ×</button></div>
      {editing&&<><p className="rewrite-original">{editing.line.text}</p><ToneReadout profile={suggestions?.source_profile||originalProfile}/><p className="rewrite-explainer">逐字保持普通话词典声调、字数和句尾韵母。多音字与口语变调仍需听唱确认。</p>
        {loading&&<p role="status">正在核对替选句的读音…</p>}
        {suggestions&&<><div className="rewrite-options" role="group" aria-label="声调一致替选句">{suggestions.alternatives.map((alternative,i)=><button key={alternative.text} className="rewrite-option" aria-pressed={replacement===alternative.text} disabled={saving||stale} onClick={()=>setReplacement(alternative.text)}><span className="alternative-index">{['一','二','三'][i]}</span><span><strong>{alternative.text}</strong><small>{alternative.profile.tones.join(' · ')} · {alternative.profile.rhyme_final} 韵</small></span><span aria-hidden="true">{replacement===alternative.text?'✓':'○'}</span></button>)}</div><p className="field-note">{suggestions.note}</p></>}
        <label className="custom-lyric">也可以自己写一句<input aria-label="自定义替换句" value={replacement} maxLength={300} disabled={saving||stale} onChange={e=>setReplacement(e.target.value)} placeholder="保存前，会再次核对字数与声调" /></label>
        {(error||stale)&&<p className="editor-error" role="alert">{stale?'作品已更新，请关闭窗口后重新选择这句歌词。':error}</p>}
        <div className="rewrite-footer"><span>更改歌词不会重生音频</span><button className="primary-button" disabled={saving||loading||stale||!replacement.trim()||replacement.trim()===editing.line.text} onClick={()=>void save()}>{saving?'正在保存…':'采用这句'}</button></div>
      </>}
    </dialog>
  </section>;
}
