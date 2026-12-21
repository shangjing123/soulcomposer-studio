"use client";
import { secureUuid } from '@/lib/recording-core';
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api, waitForTask } from "@/lib/api-client";
import { activeCategoryCount, emptyDraft, EXAMPLES, recalledProject, rememberProject, type InspirationDraft } from "@/lib/inspiration";
import { initialBand, bandProblem } from "@/lib/band";
import { BandPanel } from "./BandPanel";
import type { BandSettings, ProjectDetail } from "@/types/studio";
import { ArtistSelectorCard } from "./ArtistSelectorCard";
import { ReferenceBar } from "./ReferenceBar";
import { GenreMoodCard } from "./GenreMoodCard";
import { TextFragmentCard } from "./TextFragmentCard";
import { HummingRecorderCard, type HummingClip } from "./HummingRecorderCard";
import { HookBlindBoxModal } from "../studio/HookBlindBoxModal";
import { InlineAudition } from "../studio/InlineAudition";

import { Art, Icon } from "../StudioArt";
import { addToShelf, ExampleShelf, pauseMusic, Picker, StudioShelf } from "./StudioShelf";
import { StudioPoster } from "./StudioPoster";
import { BandSummary } from "./BandPanel";

const categories=["参考歌手","曲风情绪","文字故事","哼唱旋律"] as const;
const prompts=["选择唱腔与音色","搭配风格和心情","写下只言片语","哼唱 8–15 秒"];
type Sheet=number|"mix"|"shelf"|"examples"|null;
type Action="resume"|"generate"|"expand";
const cloudNote="Gemini 生成创作蓝图，Lyria 4 编曲。两版各 0.10 美元，另计文字费用。A/B 共用本机乐器演奏的主旋律。发给 Lyria 4 的是纯器乐参考，不上传哼唱原声，不加入歌声。";
const textNote="Gemini 处理文字和哼唱音高，两版器乐试听只计文本费用。";

export function InspirationGrid() {
  const [sheet,setSheet]=useState<Sheet>(null);
  const router = useRouter();
  const [choice, setChoice] = useState("");
  const [draft, setDraft] = useState(emptyDraft);
  const [mix, setMix] = useState<BandSettings | null>(null);
  const suggested = initialBand(draft.genre);
  const band = mix ?? suggested;
  const issue = bandProblem(band);
  const [clip, setClip] = useState<HummingClip | null>(null);
  const [hummingIssue, setHummingIssue] = useState<boolean | "missing">(false);
  const [hummingBusy, setHummingBusy] = useState(false);
  const [resetKey, setResetKey] = useState(0);
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [recent, setRecent] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const results = useRef<HTMLDivElement>(null);
  const [busy, setBusy] = useState(false);
  const [stage, setStage] = useState("");
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<"ver_a" | "ver_b" | null>(null);
  const [title, setTitle] = useState("");
  const [mode, setMode] = useState<'mock'|'acestep'|'gemini'|'missing_key'|'offline'|'outdated'|null>(null);
  const [cloudArrangement,setCloudArrangement]=useState(false);
  const lock = useRef(false);
  const controller = useRef<AbortController | null>(null);
  const pendingProject = useRef<string | null>(null);
  const synthesisPayload = useRef<FormData | null>(null);
  const restoredProjectId = useRef<string | null>(null);
  const editedChorusProjectId = useRef<string | null>(null);
  const intent = useRef<Action>("resume");
  const hasAudio = !!project?.hook_versions.some(t => t.instrumental);
  const showResults = hasAudio && !error && intent.current !== "expand";
  useEffect(() => {
    if (!showResults || editing || !open) return;
    setOpen(false);
    results.current?.scrollIntoView({block:"center",behavior:"instant"});
    results.current?.querySelector<HTMLButtonElement>("button:enabled")?.focus({preventScroll:true});
  }, [showResults, editing, open]);
  const count = activeCategoryCount(draft, !!clip);
  useEffect(() => {
    const resume = new URL(window.location.href).searchParams.get("resume");
    if(window.location.hash==="#arrange") setSheet("mix");
    setRecent(resume && /^proj_[a-f0-9]{32}$/.test(resume) ? resume : recalledProject());
    const status = new AbortController();
    void api.health(status.signal).then(info => {
      if(status.signal.aborted) return;
      const caps=info.capabilities;
      const cloud=info.creation_mode==="gemini" && !!caps && "cloud_arrangement" in caps && caps.cloud_arrangement===true;
      setCloudArrangement(cloud);
      setMode(info.creation_mode==="gemini" && !cloud && !caps?.performance_settings ? "outdated" : info.creation_mode);
    }).catch(() => {
      if (!status.signal.aborted) setMode('offline');
    });
    return () => {status.abort();controller.current?.abort();};
  }, []);
  useEffect(() => () => { if (clip) URL.revokeObjectURL(clip.url); }, [clip]);
  const patch = (value: Partial<InspirationDraft>) => {
    if (value.text_fragments !== undefined && project) editedChorusProjectId.current = project.project_id;
    if (value.expression_artist !== undefined || (!draft.expression_artist.trim() && value.timbre_artist !== undefined)) setChoice("");
    if (mix && value.genre !== undefined && value.genre !== draft.genre) {
      const next = initialBand(value.genre);
      for (const side of ["a", "b"] as const) {
        const prior = mix[side];
        const manualParts = prior.parts.join() !== suggested[side].parts.join();
        next[side] = {...prior, parts:manualParts ? prior.parts : next[side].parts};
      }
      setMix({...next, key:mix.key, bpm:mix.bpm});
    }
    setDraft(d => ({ ...d, ...value }));
  };
  const onHummingBusy = useCallback((value: boolean) => setHummingBusy(value), []);
  function acceptProject(value: ProjectDetail) { addToShelf(value.project_id); setProject(value); setTitle(t => t || value.selected_title || value.blueprint.song_title_candidates[0]); }
  async function followTask(taskId: string, signal: AbortSignal) {
    await waitForTask(taskId, { signal, onProgress: task => {
      if (signal.aborted || task.task_id !== taskId || task.project_id !== pendingProject.current) return;
      const takes = task.result?.hook_versions;
      const preview = task.kind === "hooks" && Array.isArray(takes) && takes.length === 1 ? takes[0] : null;
      const ready = (preview?.version_id === "ver_a" || preview?.version_id === "ver_b") && preview.duration_sec === 30 &&
        preview.instrumental === true && typeof preview.label === "string" &&
        preview.hook_audio_url === `/media/${task.project_id}/${taskId}/hook_${preview.version_id}.wav`;
      if (ready) {
        // Keep the partial result in the modal only. The project stays uncommitted until both takes pass.
        setProject(current => {
          if (!current || current.project_id !== task.project_id || current.hook_versions.length) return current;
          const local = current.mock_mode && current.music_engine === "acestep";
          const paid = !current.mock_mode && current.music_engine === "lyria";
          return local || paid ? {...current,hook_versions:[preview]} : current;
        });
      }
      const first = preview?.version_id === "ver_b" ? "B" : "A";
      setStage(task.kind === "covers" ? "正在描绘新的封面…" : task.kind === "expand" ? "正在铺开完整曲式与专辑画面…" :
        ready ? `${first} 版可以先听，${first==="A"?"B":"A"} 版正在编曲中…` : "正在为两段副歌编曲…");
      setProgress(task.progress);
    } });
  }
  async function prepare(id: string, signal: AbortSignal, action:Action) {
    let current = await api.project(id, signal); acceptProject(current);
    if (current.active_task) { await followTask(current.active_task, signal); current = await api.project(id, signal); acceptProject(current); }
    if (current.full_assets) { router.push(`/studio/${id}`); return; }
    if (!current.hook_versions.length) {
      // Opening or reconnecting to an unfinished project only reads its status.
      if (action!=="generate") return;
      setStage("正在为两段副歌编曲…"); setProgress(0);
      const task = await api.generateHooks({ project_id: id }, signal);
      await followTask(task.task_id, signal); current = await api.project(id, signal); acceptProject(current);
    }
    if (action==="expand" && selected && title) {
      setStage("正在铺开完整曲式与专辑画面…"); setProgress(0);
      const task = await api.expand({ project_id: id, selected_version_id: selected, selected_title: title }, signal);
      await followTask(task.task_id, signal); router.push(`/studio/${id}`);
    }
  }
  async function perform(work: (signal: AbortSignal) => Promise<void>) {
    if (lock.current) return;
    pauseMusic();
    lock.current = true; setBusy(true); setError(""); setEditing(false); setOpen(true);
    controller.current = new AbortController(); const signal = controller.current.signal;
    try { await work(signal); }
    catch (reason) {
      if (!signal.aborted) {
        setError(reason instanceof Error ? reason.message : "暂时无法完成创作，请重试。");
      }
    }
    finally { lock.current = false; if (!signal.aborted) setBusy(false); }
  }
  function create() {
    if (mode==='outdated' || count < 2 || issue || hummingIssue || hummingBusy || lock.current) return;
    intent.current = "generate"; pendingProject.current = null; setProject(null); setSelected(null); setTitle("");
    void perform(async signal => {
      setStage("正在整理歌词和创作方向…"); setProgress(0);
      const data = new FormData(); data.set("expression_artist", draft.expression_artist); data.set("timbre_artist", draft.timbre_artist); data.set("genre", draft.genre);
      data.set("band", JSON.stringify(band));
      if (choice) data.set("reference_title", choice);
      data.set("moods", JSON.stringify(draft.moods)); data.set("text_fragments", draft.text_fragments); if (clip?.file) data.set("humming_audio", clip.file);
      const requestId = secureUuid().replaceAll("-", "");
      data.set("request_id", requestId); synthesisPayload.current = data;
      pendingProject.current = `proj_${requestId}`;
      rememberProject(pendingProject.current); setRecent(pendingProject.current);
      const blueprint = await api.synthesize(data, signal);
      pendingProject.current = blueprint.project_id; rememberProject(blueprint.project_id); setRecent(blueprint.project_id);
      await prepare(blueprint.project_id, signal,"generate");
    });
  }
  function resume(id: string) {
    if (id !== pendingProject.current) {
      restoredProjectId.current = null;
      editedChorusProjectId.current = null;
    }
    setSheet(null); setProject(null); setSelected(null); setTitle(""); pendingProject.current = id; synthesisPayload.current = null; rememberProject(id);
    intent.current = "resume"; setStage("正在读取作品…"); setProgress(0);
    void perform(signal => prepare(id, signal,"resume"));
  }
  function editArrangement() {
    // A reopened preview brings back the exact score and the original local take.
    if (project && !synthesisPayload.current && restoredProjectId.current !== project.project_id) {
      restoredProjectId.current = project.project_id;
      const src=project.inspiration;
      setDraft({expression_artist:src.expression_artist??"",timbre_artist:src.timbre_artist??"",
        genre:src.genre??"",moods:src.moods??[],text_fragments:src.text_fragments??""});
      setMix(project.blueprint.direction?.band??null);
      setChoice(src.reference_title??"");
      setClip(null);setHummingIssue(false);setResetKey(k=>k+1);
      const metadata=src.humming_metadata;
      const url=metadata?.audio_url;
      if(metadata && url && url==="/media/"+project.project_id+"/humming.wav"){
        setHummingBusy(true);
        const request=new AbortController();
        const timeout=window.setTimeout(()=>request.abort(),15000);
        void fetch(url,{signal:request.signal}).then(async response=>{
          if(!response.ok)throw new Error("take");
          const file=new File([await response.blob()],"humming.wav",{type:"audio/wav"});
          setClip({file,url:URL.createObjectURL(file),metadata});
        }).catch(()=>{setHummingIssue("missing")}).finally(()=>{window.clearTimeout(timeout);setHummingBusy(false)});
      }
    }
    setSheet("mix");
  }
  function editChorus() {
    editArrangement();
    if (project && editedChorusProjectId.current !== project.project_id) {
      editedChorusProjectId.current = project.project_id;
      const lines = project.blueprint.lyrics_structured.find(s=>s.section_type==="Chorus")?.lines;
      if (lines?.length) setDraft(d=>({...d,text_fragments:lines.map(line=>line.text).join("\n")}));
    }
    setSheet(2);
  }
  const compatible=!!project && (project.mock_mode
    ? mode==="acestep" || (mode==="mock" && project.music_engine!=="acestep")
    : mode==="gemini");
  function continueProject(action:"generate"|"expand") {
    if (!project || lock.current || !compatible || (action==="expand" && !selected)) return;
    intent.current=action;
    void perform(signal=>prepare(project.project_id,signal,action));
  }
  function retry() {
    const id = pendingProject.current;
    if (!id) create();
    else void perform(async signal => {
      if (!project && synthesisPayload.current) await api.synthesize(synthesisPayload.current, signal);
      await prepare(id, signal, intent.current);
    });
  }
  const values=[
    [draft.expression_artist,draft.timbre_artist].filter(Boolean).join(" / "),
    [draft.genre,...draft.moods].filter(Boolean).join(" · "),
    draft.text_fragments.trim(),
    clip ? clip.metadata.duration_sec.toFixed(1)+" 秒 · 已录入" : ""
  ];
  const locked=busy||hummingBusy;
  const field=typeof sheet==="number"?sheet:null;
  const active=sheet!==null;
  function close(){setSheet(null)}
  function showIdeas() {
    const board=document.getElementById("ideas");
    if (!board) return;
    board.focus({preventScroll:true});
    board.scrollIntoView({block:"start",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
  }
  function useExample(index:number){
    setDraft(EXAMPLES[index].draft);setChoice("");setMix(null);setClip(null);setHummingIssue(false);
    setResetKey(k=>k+1);close();requestAnimationFrame(showIdeas);
  }
  function clearField(){
    if(field===0)patch({expression_artist:"",timbre_artist:""});
    if(field===1)patch({genre:"",moods:[]});
    if(field===2)patch({text_fragments:""});
    if(field===3){setClip(null);setHummingIssue(false);setResetKey(k=>k+1);}
  }
  const status=issue?"请检查编曲":hummingIssue==="missing"?"请重新导入或清空哼唱":hummingIssue?"请确认或放弃哼唱选段":count>=2?"可以生成两版副歌":count?"再添加一份灵感":"任选两项即可开始";
  return <>
    <StudioPoster
      source={mode==="acestep"?"本机 · 器乐编曲":mode==="gemini"?(cloudArrangement?"Gemini · Lyria 4":"Gemini 编曲"):mode==="mock"?"本地演示":mode?"服务待连接":"连接中"}
      values={values} count={count} disabled={locked} onOpen={setSheet} onStart={showIdeas}
    />
    <div className="creation-desk">
    <section id="ideas" tabIndex={-1} className="idea-board" aria-label="灵感采集">
      <div className="idea-heading">
        <h2>灵感采集</h2>
        <span>已添加 <strong>{count}</strong> / 4</span>
        <button type="button" disabled={locked} onClick={()=>setSheet("examples")}><Icon name="shuffle" size={17}/>试试示例</button>
      </div>
      <div className="sleeve-grid">
        {categories.map((name,i)=><button type="button" key={name} className={"sleeve"+(values[i]?" recorded":"")} aria-label={name}
          aria-haspopup="dialog" disabled={locked} onClick={()=>setSheet(i)}>
          <Art source="sleeves" index={i}/>
          <span className="sleeve-mark"><Icon name={values[i]?"check":"plus"} size={19}/></span>
          <span className="sleeve-type"><strong>{name}</strong><small>{values[i]||prompts[i]}</small></span>
        </button>)}
      </div>
      <ReferenceBar draft={draft} metadata={clip?.metadata} choice={choice} onChoice={setChoice} disabled={locked}/>
      <BandSummary band={band} disabled={locked} onEdit={()=>setSheet("mix")}/>
    </section>
    {mode && mode!=="mock" && mode!=="acestep" && <p className="service-note" role="status">
      {mode==="gemini"?(cloudArrangement?cloudNote:textNote)+"全曲和封面约 0.114 美元。":
        mode==="outdated"?"请重启 Gemini 服务加载新版编曲。":mode==="missing_key"?"请先配置 Gemini 密钥。":"暂时连不上创作服务，请刷新后再试。"}
    </p>}
    <div className="creation-bar">
      <div>
        <div className="lit-dots" aria-hidden="true">{values.map((v,i)=><i key={i} className={v?"lit":""}/>)}</div>
        <p role="status">{status}<span>{cloudArrangement?"两版各 0.10 美元 + 文字费":mode==="acestep"?"器乐编曲 · 每版 30 秒":mode==="mock"?"乐器采样演奏 · 无人声 · 免费":"器乐试听 · 每版 30 秒"}</span></p>
      </div>
      <button type="button" className="primary-button" disabled={count<2||!!issue||locked||!!hummingIssue||!mode||mode==="outdated"||mode==="missing_key"||mode==="offline"} onClick={create}>
        <Icon name="sparkle" size={19}/>{busy?"创作中…":"生成两版副歌"}</button>
    </div>
    {showResults && project && <div ref={results}><InlineAudition key={project.project_id} project={project}/></div>}
    <div className="continuation-row">
      {(busy||project||error)?<button type="button" className="text-button" onClick={()=>{pauseMusic();setEditing(true);setOpen(true)}}>{showResults?"选版与编辑":busy?"查看创作进度":error?"查看生成情况":project?.hook_versions.length?"回听上一版":"查看创作蓝图"} →</button>
        :recent&&<button type="button" className="text-button" onClick={()=>resume(recent)}>继续上次创作 →</button>}
    </div>
    </div>
    <Picker active={active} kind={sheet==="mix"?"mix-sheet":""} locked={hummingBusy} onDismiss={close}
      title={field!==null?categories[field]:sheet==="mix"?"副歌编曲":sheet==="examples"?"灵感示例":"我的作品"}
      footer={(field!==null||sheet==="mix")&&!(field===3 && (hummingBusy || hummingIssue===true || (!clip && !hummingIssue)))&&<div className="sheet-footer">
        {field===3 && !hummingIssue ? <span/> : field!==null ? <button className="text-button" type="button" onClick={clearField} disabled={hummingBusy}>清空此项</button>
          : <button className="text-button" type="button" onClick={()=>setMix(null)}>恢复推荐</button>}
        <button type="button" className="primary-button" disabled={hummingBusy||(sheet==="mix"&&!!issue)} onClick={close}><Icon name="check" size={17}/>完成</button>
      </div>}>
      {field!==null&&field!==3&&<div className="sheet-cover"><Art source="sleeves" index={field}/></div>}
      {field===0&&<ArtistSelectorCard value={draft} onChange={patch} disabled={busy}/>}
      {field===1&&<GenreMoodCard value={draft} onChange={patch} disabled={busy}/>}
      {field===2&&<TextFragmentCard directLyrics={mode==="acestep"||cloudArrangement} value={draft.text_fragments} onChange={value=>patch({text_fragments:value})} disabled={busy}/>}
      {field===3 && hummingIssue==="missing" && <p className="form-error" role="alert">未能恢复上次的哼唱，请重新导入或清空此项。</p>}
      <div hidden={field!==3}><HummingRecorderCard key={resetKey} clip={clip} onChange={setClip} onBusy={onHummingBusy} onIssue={setHummingIssue} disabled={busy}/></div>
      {sheet==="mix"&&<BandPanel band={band} disabled={busy} onChange={setMix}/>}
      {sheet==="examples"&&<ExampleShelf onUse={useExample}/>}
      {sheet==="shelf"&&<StudioShelf recent={recent} onResume={resume}/>}
    </Picker>
    {(!showResults || editing) && <HookBlindBoxModal open={open} project={project} busy={busy} stage={stage} progress={progress} error={error} selected={selected} title={title}
      compatible={compatible} generationNote={mode==="gemini" && !project?.mock_mode ? cloudArrangement?cloudNote:textNote : ""}
      onSelect={setSelected} onTitle={setTitle} onClose={()=>setOpen(false)}
      onGenerate={()=>continueProject("generate")} onExpand={()=>continueProject("expand")} onRetry={retry}
      onEditChorus={editChorus} onAdjust={editArrangement}/>}
  </>;
}
