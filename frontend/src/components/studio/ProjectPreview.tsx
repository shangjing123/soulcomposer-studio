"use client";
import { useEffect, useState } from "react";
import { api, waitForTask } from "@/lib/api-client";
import { exclusivePlayback } from "@/lib/inspiration";
import type { ProjectDetail } from "@/types/studio";

export function ProjectPreview({ projectId }: { projectId: string }) {
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [error, setError] = useState("");
  const [cover, setCover] = useState(0);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController(); setError("");
    void (async () => {
      try {
        let value = await api.project(projectId, controller.signal);
        if (value.active_task) { await waitForTask(value.active_task, { signal: controller.signal }); value = await api.project(projectId, controller.signal); }
        setProject(value);
      } catch (reason) { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "无法读取作品"); }
    })();
    return () => controller.abort();
  }, [projectId, attempt]);
  const assets = project?.full_assets;
  return <main className="studio-home project-page" id="main-content"><header className="masthead"><a className="wordmark" href="/"><span className="brand-mark" aria-hidden="true">◉</span><span>声律工坊<small>SoulComposer Studio</small></span></a><a className="text-button" href="/">← 回到灵感室</a></header>
    {error ? <section className="empty-state" role="alert"><h1>这张唱片，暂时没找到。</h1><p>{error}</p><button className="secondary-button" onClick={() => setAttempt(a => a+1)}>重新读取</button></section> : !project ? <p className="empty-state" role="status">正在把作品放上唱机…</p> : !assets ? <section className="empty-state"><h1>故事还在副歌里。</h1><p>返回灵感室，继续上次创作，选定喜欢的副歌后即可展开全曲。</p><a className="primary-button" href={`/?resume=${encodeURIComponent(projectId)}`}>继续选择副歌 →</a></section> : <>
      <section className="project-heading"><p className="eyebrow">THE LISTENING ROOM / 02 作品试听</p><h1>{project.selected_title || project.blueprint.song_title_candidates[0]}</h1><p role="status">完整歌曲已准备好 · 来自版本 {assets.version_id === "ver_a" ? "A" : "B"} · {Math.round(assets.duration_sec)} 秒</p></section>
      <div className="project-preview-layout"><section className="album-art" aria-label="专辑封面"><img className="main-cover" src={assets.cover_candidates[cover]} alt="无文字专辑封面" width={3000} height={3000} /><div className="cover-choices">{assets.cover_candidates.map((url, index) => <button type="button" key={url} aria-label={`预览封面 ${index+1}`} aria-pressed={cover === index} onClick={() => setCover(index)}><img src={url} alt="" width={100} height={100} /></button>)}<span>三种画面<br />同一份心事</span></div></section>
      <section className="full-track-room" aria-label="完整歌曲试听"><span className="persona-pill">{project.blueprint.persona_diagnosis.persona_tag}</span><h2>让故事，从头唱到尾。</h2><p>{project.blueprint.persona_diagnosis.style_summary}</p><label className="track-label">完整参考曲<audio controls preload="metadata" src={assets.full_mix_url} onPlay={e => exclusivePlayback(e.currentTarget)} /></label><label className="track-label">纯伴奏<audio controls preload="metadata" src={assets.instrumental_url} onPlay={e => exclusivePlayback(e.currentTarget)} /></label><div className="track-downloads"><a href={assets.full_mix_url} download>下载参考曲 WAV ↗</a><a href={assets.instrumental_url} download>下载伴奏 WAV ↗</a></div><p className="field-note">{project.mock_mode ? "演示模式：原创合成旋律参考，导唱为旋律示意音，尚非真实演唱。" : "试听确认后，再进入下一步制作。"} 当前为作品预览，歌词精修、双轨编辑与在线录唱将在后续阶段开放。</p></section></div>
      <div className="story-and-lyrics"><section><p className="eyebrow">写在歌里的话</p><blockquote>{project.blueprint.netease_story_pack.pinned_comment}</blockquote><p>{project.blueprint.netease_story_pack.liner_notes}</p></section><details><summary>翻开这首歌的歌词 <span aria-hidden="true">＋</span></summary>{project.blueprint.lyrics_structured.map(section => <div className="lyric-section" key={section.section_id}><h3>{section.section_label}</h3>{section.lines.map(line => <p key={line.line_id}>{line.text}</p>)}</div>)}</details></div>
    </>}
    <footer><span>给每一位认真唱歌的人。</span><a href="/">再写一首 →</a></footer>
  </main>;
}
