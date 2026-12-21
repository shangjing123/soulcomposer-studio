"use client";
import { describeTake, describePerformance, keyLabel } from "@/lib/band";
import { useEffect, useRef, useState } from "react";
import type { HookDemoVersion, LyricLine, ProjectDetail } from "@/types/studio";
import { Art, Icon, genreArt } from "../StudioArt";
import { WavePlayer } from "../WavePlayer";

type Side = "A" | "B";
const sideOf = (hook:HookDemoVersion):Side => hook.version_id==="ver_b"?"B":"A";

// A reopened project can come from another service or a different render path.
function arrangementLabel(hook:HookDemoVersion) {
  switch("arrangement_source" in hook && hook.arrangement_source) {
    case "lyria-4": return "云端编曲 · Lyria 4";
    case "ace-step": return "本机模型 · ACE-Step";
    case "sample": return "本地采样";
    default: return null;
  }
}

function phrase(text:string, onsets:number[]|undefined, seconds:number) {
  if(!onsets?.length) return text;
  // Match the scorer's punctuation rules without dropping the written punctuation.
  const letters=Array.from(text);
  const sounding=(char:string)=>!/[\s，。！？；、,.!?;：:“”‘’「」『』（）()—…·-]/u.test(char);
  if(letters.filter(sounding).length!==onsets.length) return text;
  const active=onsets.filter(t=>t<=seconds).length-1;
  let index=-1;
  return letters.map((char,i)=>sounding(char) && ++index===active
    ? <mark key={i}>{char}</mark> : char);
}

function HookLyrics({hook,lines,seconds,bpm,onSeek,onEdit,busy}:{
  hook?:HookDemoVersion; lines:LyricLine[]; seconds:number; bpm:number;
  onSeek:(time:number)=>void; onEdit:()=>void; busy:boolean;
}) {
  const sheet=useRef<HTMLDivElement>(null);
  const cues=hook?.instrumental && Array.isArray(hook.lyric_cues)
    ? hook.lyric_cues.filter(c=>c && typeof c.line_id==="string" &&
      Number.isFinite(c.start_sec) && Number.isFinite(c.end_sec) &&
      c.start_sec>=0 && c.start_sec<c.end_sec && c.end_sec<=hook.duration_sec+.001)
    : [];
  const active=cues.find(c=>seconds>=c.start_sec && seconds<c.end_sec)?.line_id;
  const chord=hook?.instrumental && hook.chords?.[Math.floor(seconds*bpm/240)];
  useEffect(()=>{
    const list=sheet.current;
    if(!list) return;
    const row=list.querySelector<HTMLElement>('[aria-current="true"]');
    if(!row) return;
    const top=row.offsetTop - (list.clientHeight-row.offsetHeight)/2;
    list.scrollTo({top,behavior:window.matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
  },[active,hook?.version_id]);
  return <section className="hook-lyrics" data-take-id={hook?.version_id} aria-label="副歌歌词">
    <div className="lyrics-tools">
      <strong><Icon name="wave" size={17}/>{hook && hook.instrumental ? sideOf(hook)+" 版 · 器乐编曲" : "副歌词稿"}</strong>
      {chord && <span className="score-chord" aria-label={"当前和弦 "+chord}>{chord}</span>}
      <button type="button" className="text-button" onClick={onEdit} disabled={busy}>改词再编<Icon name="pen" size={14}/></button>
    </div>
    <div className="cue-sheet" ref={sheet}>
      {lines.map(line=>{
        const cue=cues.find(c=>c.line_id===line.line_id);
        if(!cue) return <p className="cue-text" key={line.line_id}>{line.text}</p>;
        return <button type="button" key={line.line_id} className="cue-line" data-line-id={line.line_id}
          aria-label={`从这句播放，${line.text}`} aria-current={active===line.line_id?"true":undefined}
          onClick={()=>onSeek(cue.start_sec)}>
          <time>0:{String(Math.floor(cue.start_sec)).padStart(2,"0")}</time>
          <span>{active===line.line_id ? phrase(line.text,cue.onsets_sec,seconds) : line.text}</span><Icon name="play" size={14}/>
        </button>;
      })}
    </div>
    {cues.length>0 && <small>跟着旋律看词 · 点一句从这里听</small>}
  </section>;
}

export function HookBlindBoxModal({ open, project, busy, stage, progress, error, selected, title, compatible, generationNote, onGenerate, onSelect, onTitle, onClose, onExpand, onRetry, onAdjust, onEditChorus }: {
  compatible:boolean; generationNote:string; onGenerate:()=>void;
  onEditChorus:()=>void;
  onAdjust:()=>void;
  open: boolean; project: ProjectDetail | null; busy: boolean; stage: string; progress: number; error: string; selected: "ver_a" | "ver_b" | null; title: string;
  onSelect: (id: "ver_a" | "ver_b") => void; onTitle: (title: string) => void; onClose: () => void; onExpand: () => void; onRetry: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current; if (!element) return;
    if (open && !element.open) element.showModal();
    if (!open && element.open) { element.querySelectorAll("audio").forEach(a => a.pause()); element.close(); }
  }, [open]);
  const [cursor,setCursor] = useState<{url:string;seconds:number}|null>(null);
  const [playError,setPlayError] = useState("");
  useEffect(()=>{setCursor(null);setPlayError("");},[project?.project_id]);
  const hooks=project?.hook_versions ?? [];
  const draft=!!project && !hooks.length && !busy && !error;
  const historical=hooks.some(hook=>hook.instrumental!==true);
  const active=hooks.find(hook=>hook.hook_audio_url===cursor?.url) ?? hooks[0];
  const current=active ? sideOf(active) : "A";
  const seconds=cursor?.url===active?.hook_audio_url ? cursor?.seconds ?? 0 : 0;
  const player=(side:Side)=>dialog.current?.querySelector<HTMLAudioElement>(`[data-take="${side}"] audio`);
  function carryTime(target:HTMLAudioElement) {
    const source=player(current);
    if (!source || source===target) return;
    source.pause();
    target.currentTime=source.ended || source.currentTime>29.95 ? 0 : source.currentTime;
  }
  async function playAt(side:Side, time?:number) {
    const target=player(side);
    if (!target) return;
    setPlayError("");
    try {
      if(time==null) carryTime(target);
      else target.currentTime=time;
      await target.play();
    } catch (reason) {
      if (!(reason instanceof DOMException && reason.name==="AbortError")) setPlayError("暂时无法播放，请点播放器重试。");
    }
  }
  function position(hook:HookDemoVersion, time:number, scrub:boolean) {
    if(scrub && current!==sideOf(hook)) player(current)?.pause();
    // A paused player's late timeupdate must not take control of the other score.
    setCursor(previous=>!scrub && previous?.url!==hook.hook_audio_url ? previous :
      {url:hook.hook_audio_url,seconds:time});
  }
  function adjust() {
    onClose();
    onAdjust();
  }
  const direction = project?.blueprint.direction;
  const band=direction?.band;
  const lines = project?.blueprint.lyrics_structured.find(s=>s.section_type==="Chorus")?.lines;
  const persona = project?.blueprint.persona_diagnosis;
  return <dialog className="hook-dialog" ref={dialog} aria-labelledby="hook-heading" onCancel={e => { e.preventDefault(); onClose(); }}>
    <div className="dialog-top"><span className="take-kicker"><Icon name="head"/> 副歌试听</span><button className="text-button" type="button" onClick={onClose} aria-label="收起试听窗口"><Icon name="close"/></button></div>
    <h2 id="hook-heading">{title||"正在制作两版副歌"}</h2>
    {direction && <div className="heard-direction">
      <strong>{persona && <>{keyLabel(persona.recommended_key)} · {persona.recommended_bpm} BPM · </>}{direction.genre}{direction.reference_title ? " · 参考《"+direction.reference_title+"》" : ""}</strong>
      <span>{band ? direction.character : direction.arrangement+" · "+direction.character}</span>
      <span>{direction.from_humming ? "编曲参考了哼唱的音高起伏和节奏" : project?.inspiration.humming_metadata ? "未捕捉到连贯音高，本次按偏好编曲" : "本次没有哼唱，按所选偏好编曲"}</span>
    </div>}
    <div className="blindbox-layout">
      <section className="persona-card" aria-label="专属音乐人格诊断卡"><p className="eyebrow">你的音乐人格</p><div className="persona-art"><Art index={genreArt[direction?.genre??""]??1}/></div><h3>{persona?.persona_tag || "正在听懂你的故事"}</h3><p>{persona?.style_summary || "把你的偏好，翻译成独有的表达。"}</p>{persona && <><div className="persona-meters"><span>{persona.recommended_bpm}<small>BPM</small></span><span>{persona.recommended_key}<small>建议调性</small></span></div><p className="vocal-range">{persona.vocal_range_hint}</p><ul>{persona.vocal_coaching_tips.map(tip => <li key={tip}>{tip}</li>)}</ul></>}</section>
      <section className="hook-options" aria-label="副歌试听盲盒">
        {historical && <div className="history-hook">
          <p>历史试听 · 旧版本可能含有歌声</p>
          <button type="button" className="secondary-button" onClick={adjust} disabled={busy}>按原设置重新编曲</button>
        </div>}
        {!!lines?.length && <HookLyrics hook={active} lines={lines} seconds={seconds} bpm={persona?.recommended_bpm??0} busy={busy}
          onSeek={time=>void playAt(current,time)} onEdit={()=>{onClose();onEditChorus()}}/>}
        {hooks.length===2 && <div className="band-compare">
          <button type="button" className="secondary-button" onClick={()=>void playAt(current==="A"?"B":"A")} disabled={busy}>同位置切换到 {current==="A"?"B":"A"}</button>
          <button type="button" className="text-button" onClick={adjust} disabled={busy}>调整配器</button>
        </div>}
        {playError && <p role="alert">{playError}</p>}
        {project?.hook_versions.map(hook => {
          const side=sideOf(hook);
          const take = side === "A" ? band?.a : band?.b;
          const detail = take ? describeTake(take) : direction
            ? side === "A" ? "精简伴奏，突出旋律" : "加强低音，变化尾句"
            : side === "A" ? "故事的第一种可能" : "另一种心跳";
          const performance = take && describePerformance(take);
          const source=arrangementLabel(hook);
          return <article data-take={side} className={`hook-option ${selected === hook.version_id ? "chosen" : ""}`} key={hook.version_id}>
            <div className="hook-title"><span className="side-letter">{side}</span><div>
              <h3>{hook.label}</h3>
              {source && <p className="arrangement-source">{source}</p>}
              <p>{detail}</p>{performance && <p className="take-performance">{performance}</p>}
            </div></div>
            <WavePlayer key={hook.hook_audio_url} src={hook.hook_audio_url} label={`试听版本 ${side}`}
              onManualPlay={carryTime}
              onStart={audio=>{setCursor({url:hook.hook_audio_url,seconds:audio.currentTime});setPlayError("")}}
              onPosition={(time,scrub)=>position(hook,time,scrub)}/>
            <button type="button" className="version-choice" disabled={busy || !!error || project.hook_versions.length!==2} aria-pressed={selected === hook.version_id} onClick={() => onSelect(hook.version_id)}>{selected === hook.version_id ? "✓ 已选" : "选择"}版本 {side}</button>
          </article>;
        })}
        {busy && <div className="generation-status" role="status"><div><i className="record-spinner" aria-hidden="true" /><span>{stage}</span></div><progress max={100} value={progress} aria-label="创作进度" /><small>可以收起窗口，创作会继续。重新打开即可查看进度。</small></div>}
        {error && <div className="generation-error" role="alert"><p>{error}</p><button type="button" className="secondary-button" onClick={onRetry}>检查进度并重试</button></div>}
        {!busy && !!project?.hook_versions.length && <label className="song-title-choice">为它选一个名字<select value={title} disabled={!!error} onChange={e => onTitle(e.target.value)}>{project.blueprint.song_title_candidates.map(t => <option key={t}>{t}</option>)}</select></label>}
        {draft && <p className="field-note">已载入创作蓝图，尚未生成副歌。{generationNote}</p>}
        {project && !busy && !compatible && <p className="field-note">请切回作品原来的创作模式，再继续生成。</p>}
        {!!hooks.length && project && !project.mock_mode && compatible && <p className="field-note">Lyria 会参考所选副歌的歌词、配器和音高走向重新生成全曲，旋律可能变化。全曲及封面约 0.114 美元。</p>}
      </section>
    </div>
    <div className="dialog-bottom">{draft ? <>
      <p>先听两版 30 秒器乐副歌。</p>
      <button type="button" className="primary-button" disabled={!compatible} onClick={onGenerate}>生成两版试听</button>
    </> : <>
      <p>{selected ? `已选版本 ${selected === "ver_a" ? "A" : "B"}` : "选择喜欢的版本，再展开全曲。"}</p>
      <button type="button" className="primary-button" disabled={!compatible || busy || !selected || !title || !!error} onClick={onExpand}>就用这版，展开完整歌曲 <span aria-hidden="true">↗</span></button>
    </>}</div>
  </dialog>;
}
