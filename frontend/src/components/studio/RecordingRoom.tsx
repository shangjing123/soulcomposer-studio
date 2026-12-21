"use client";
import { useEffect, useRef, useState } from 'react';
import { api, ApiError, waitForTask } from '@/lib/api-client';
import { BLUETOOTH_WARNING, microphoneDevices } from '@/lib/device-audio-check';
import { AUDIO_TYPES, encodeMonoWav } from '@/lib/audio-processing';
import { assemble, draftIdentity, HANDLE, RATE, secureUuid, segments, splitTake } from '@/lib/recording-core';
import { BluetoothRisk, calibrateInput, importWindow, recordWindow, secureMic, type InputChoice } from '@/lib/recording-audio';
import { defaultInput, dependsOnHardware, mayReleaseRejected, roomStore, type Draft, type InputSettings, type Submission } from '@/lib/recording-storage';
import { currentLine, formatClock } from '@/lib/studio-utils';
import type { ProjectDetail, Recording, RecordingSpan } from '@/types/studio';

type Mode='chorus_30s'|'full_song';
type Props={project:ProjectDetail;onProject:(p:ProjectDetail)=>void;onClose:()=>void};
const memory=new Map<string,Draft>();
function Results({recording:r,card,show,onCard,onPlay}:{recording:Recording;card?:string|null;show:boolean;onCard:()=>void;onPlay:(audio:HTMLAudioElement)=>void}){
  return <section className="take-result" aria-label="录唱成品" tabIndex={-1}><h3>{r.record_mode==='full_song'?'真人录唱母带':'副歌录唱成品'}</h3><p>{r.key} · {r.duration_sec.toFixed(1)} 秒 · {r.metrics.sample_rate/1000} kHz / {r.metrics.subtype.replace('PCM_','')} bit · 立体声</p>
    <audio aria-label="播放录唱成品" controls preload="none" src={r.master_url} onPlay={e=>onPlay(e.currentTarget)}/>
    <p>实测响度 {r.metrics.integrated_lufs.toFixed(2)} LUFS · 真峰值 {r.metrics.true_peak_dbtp.toFixed(2)} dBTP<br/>修音强度 {r.pitch_correction_strength} · 已调整 {r.processing.corrected_regions} 处稳定音符</p>
    <div className="room-actions"><a href={r.master_url} download>下载录唱母带</a><a href={r.processed_vocal_url} download>下载处理后人声</a></div>
    {card&&<><div className="room-actions"><button type="button" className="secondary-button" onClick={onCard}>{show?'关闭分享卡预览':'预览动态分享卡'}</button><a href={card} download>下载动态分享卡 HTML</a></div>{show&&<iframe title="动态分享卡预览" sandbox="allow-scripts" src={card}/>}</>}
  </section>;
}
export function RecordingRoom(props:Props){
  const {project,onClose}=props,[mode,setMode]=useState<Mode>(project.recording_window?.chorus_30s?'chorus_30s':'full_song');
  const [locked,setLocked]=useState(false),dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const d=dialog.current;d?.showModal();return()=>{d?.close();};},[]);
  const span=project.recording_window?.[mode],back=project.recording_backing;
  const identity=span&&back?draftIdentity({project:project.project_id,native:back.source_instrumental_url,bed:back.instrumental_url,version:back.version_id,pitch:back.pitch_semitones,key:back.key,mode,start:span.start_sec,duration:span.duration_sec,lyrics:project.blueprint.lyrics_structured.flatMap(s=>s.lines.map(l=>[l.line_id,l.text]))}):'';
  return <dialog className="recording-room" aria-labelledby="room-title" ref={dialog} onCancel={e=>{e.preventDefault();onClose();}}>
    <header className="room-head"><div><p>真人录音室</p><h2 id="room-title">{project.selected_title||project.blueprint.song_title_candidates[0]}</h2></div><button className="room-close" onClick={onClose} aria-label="关闭录音室">关闭 ×</button></header>
    <div className="room-body"><div className="room-tabs" role="group" aria-label="录唱模式">{(['chorus_30s','full_song'] as const).map(m=><button key={m} aria-pressed={mode===m} disabled={locked||!project.recording_window?.[m]} onClick={()=>setMode(m)}>{m==='chorus_30s'?'30 秒副歌':'完整单曲'}{m==='full_song'&&<small>{formatClock(project.full_assets!.duration_sec)}</small>}</button>)}</div>
    {span&&back?<Session key={identity} {...props} mode={mode} span={span} identity={identity} lock={setLocked}/>:<p>还没有可用的录音伴奏，请先展开完整歌曲。</p>}</div>
  </dialog>;
}
type SessionProps=Props&{mode:Mode;span:RecordingSpan;identity:string;lock:(v:boolean)=>void};
function Session({project,mode,span,identity,onProject,lock}:SessionProps){
  const back=project.recording_backing!,pid=project.project_id,revision=project.editor_revision??0,spans=segments(span.duration_sec);
  const draftKey=`draft:${pid}:${mode}`,pendingKey='pending:'+pid;
  const [settings,setSettings]=useState(defaultInput),input=useRef(settings),[parts,setParts]=useState<(Float32Array|null)[]>([]),pieces=useRef(parts);
  const [ready,setReady]=useState(false),[action,setAction]=useState(''),[notice,setNotice]=useState(''),[error,setError]=useState(''),[storage,setStorage]=useState(''),[risk,setRisk]=useState('');
  const [devices,setDevices]=useState<MediaDeviceInfo[]>([]),[secure,setSecure]=useState(false),[target,setTarget]=useState(-1),[pitch,setPitch]=useState(back.pitch_semitones);
  const [strength,setStrength]=useState(.35),[room,setRoom]=useState<Recording['reverb_preset']>('intimate_room'),[clock,setClock]=useState<number|null>(null),[peak,setPeak]=useState(0);
  const [pending,setPending]=useState<Submission|null>(null),[preview,setPreview]=useState(''),[focusResult,setFocusResult]=useState(false);
  const [cardOpen,setCardOpen]=useState(false);
  const live=useRef(false),owner=useRef<AbortController|null>(null),play=useRef<HTMLAudioElement|null>(null),kind=useRef(''),resultBox=useRef<HTMLDivElement>(null);
  const selected=target<0?{start:0,frames:Math.round(span.duration_sec*RATE)}:spans[target];
  const at=span.start_sec+selected.start/RATE, extra=target>=0&&target<spans.length-1?HANDLE:0;
  const full=spans.every((s,i)=>(parts[i]?.length??0)>=s.frames);
  const result=mode==='full_song'?project.human_recording:project.chorus_recording;
  const busy=!!action||!ready,editable=!busy&&!pending;
  const recordParts=(p:(Float32Array|null)[])=>{pieces.current=p;setParts(p);};
  const useSettings=(s:InputSettings)=>{input.current=s;setSettings(s);};
  const resetPreview=()=>{setPreview('');play.current?.pause();};
  function persist(p:(Float32Array|null)[],s:InputSettings){
    const value={identity,revision,settings:s,parts:p};for(const key of memory.keys())if(!key.startsWith('draft:'+pid+':'))memory.delete(key);memory.set(draftKey,value);
    void roomStore.put(draftKey,value).catch(()=>{if(live.current)setStorage('本机草稿未写入，容量不足或存储被禁用。请保留此页面。');});
  }
  function discardOther(){const key=`draft:${pid}:${mode==='full_song'?'chorus_30s':'full_song'}`;memory.delete(key);void roomStore.remove(key).catch(()=>{});}
  function changeSettings(next:InputSettings){
    const had=pieces.current.some(Boolean);resetPreview();recordParts([]);useSettings(next);persist([],next);setFocusResult(false);
    if(had)setNotice('设置已更新，请重新录制。');
  }
  function discardOtherHardwareDraft(){
    const key=`draft:${pid}:${mode==='full_song'?'chorus_30s':'full_song'}`,saved=memory.get(key);
    if(saved&&dependsOnHardware(saved.settings))memory.delete(key);void roomStore.removeHardwareDraft(key).catch(()=>{});
  }
  function selectInput(next:InputSettings){
    const s=input.current;
    if(s.hardware||(s.device&&s.device!==next.device&&dependsOnHardware(s))){changeSettings(next);return;}
    // No captured hardware to invalidate. Keep the file's existing alignment.
    const updated={...s,device:next.device,bypass:next.bypass};useSettings(updated);persist(pieces.current,updated);
  }
  function acquireChoice(){
    const s=input.current;let acquired=s;
    const choice:InputChoice={device:s.device,bypass:s.bypass,expectedHardware:s.hardware,onDevices:setDevices,onHardware:key=>{
      if(s.hardware&&s.hardware!==key){
        changeSettings({...defaultInput(),device:s.device,hardware:key,bypass:s.bypass});discardOtherHardwareDraft();
        throw Error('输入硬件已改变，请重新确认延迟后再开始。');
      }
      // Bind this fingerprint only when the capture or calibration succeeds.
      acquired={...s,hardware:key};
    }};
    return {choice,settings:()=>acquired};
  }
  function stopListening(){play.current?.pause();setClock(null);}
  function pauseOtherPreviews(active?:HTMLAudioElement){
    play.current?.closest('dialog')?.querySelectorAll('audio').forEach(audio=>{if(audio!==active)audio.pause();});
    if(active!==play.current)setClock(null);
    if(active)setCardOpen(false);
  }
  async function perform(name:string,fn:(signal:AbortSignal)=>Promise<void>){
    if(owner.current)return;
    const own=new AbortController();owner.current=own;kind.current=name;pauseOtherPreviews();setCardOpen(false);resetPreview();setFocusResult(false);setAction(name);setError('');setNotice('');setPeak(0);setRisk('');lock(true);
    try{await fn(own.signal);}catch(e){
      if(live.current&&owner.current===own){
        if(e instanceof BluetoothRisk)setRisk(e.deviceLabel);
        else if(!own.signal.aborted||own.signal.reason instanceof Error&&own.signal.reason.name!=='AbortError')setError(e instanceof Error?e.message:'操作未完成，请重试。');
      }
    }finally{if(owner.current===own){owner.current=null;kind.current='';if(live.current){setAction('');setClock(null);setPeak(0);lock(false);}}}
  }
  function cancel(){owner.current?.abort();owner.current=null;kind.current='';setAction('');setClock(null);setPeak(0);lock(false);setNotice('已取消本次操作，先前的录音仍保留。');}
  useEffect(()=>{
    live.current=true;setSecure(secureMic());const init=new AbortController();let serial=0;
    const enumerate=async(validate=false):Promise<void>=>{const token=++serial,requestedDevice=input.current.device;try{
      const list=await microphoneDevices();if(init.signal.aborted||token!==serial)return;
      const current=input.current;
      if(validate&&current.device&&!list.some(d=>d.deviceId===current.device)){
        if(current.device!==requestedDevice){void enumerate(true);return;}
        const next={...current,device:''};useSettings(next);persist(pieces.current,next);
      }
      setDevices(list);
    }catch{if(!init.signal.aborted&&token===serial)setNotice('无法枚举输入设备。请检查权限或上传干声。');}};
    const changed=()=>{
      // Stop the current operation immediately. Completed file-only takes are
      // independent of this device event and remain available for replacement.
      if(['读取干声','录音','测量延迟'].includes(kind.current))owner.current?.abort(Error('设备发生变化，本次采集或导入已取消。'));
      if(dependsOnHardware(input.current)){
        changeSettings({...defaultInput(),device:input.current.device});setNotice('音频设备发生变化，请重新校准并录制。');
      }
      discardOtherHardwareDraft();
      void enumerate(true);
    };void enumerate();navigator.mediaDevices?.addEventListener('devicechange',changed);
    const hide=()=>{owner.current?.abort();play.current?.pause();};window.addEventListener('pagehide',hide);
    void(async()=>{
      try{
        const [stored,p]=await Promise.all([roomStore.get<Draft>(draftKey),roomStore.get<Submission>(pendingKey)]);
        init.signal.throwIfAborted();const draft=memory.get(draftKey)||stored;
        if(draft?.identity===identity){recordParts(draft.parts);useSettings(draft.settings);if(draft.parts.some(Boolean))setNotice('已恢复此调性与录音窗口的草稿。');}
        if(p){setPending(p);if(p.task)void perform('恢复处理进度',s=>send(p,s));else setNotice('上一次提交的回执尚未确认，可用原请求恢复。');}
      }catch{if(!init.signal.aborted){const draft=memory.get(draftKey);if(draft?.identity===identity){recordParts(draft.parts);useSettings(draft.settings);}setStorage('浏览器本机存储不可用。此页仍可录制、试听及下载干声。');}}
      finally{if(!init.signal.aborted)setReady(true);}
    })();
    return()=>{live.current=false;init.abort();owner.current?.abort();owner.current=null;lock(false);navigator.mediaDevices?.removeEventListener('devicechange',changed);window.removeEventListener('pagehide',hide);play.current?.pause();};
  // Session is remounted when its exact source, key, window or lyric identity changes.
  },[identity]);
  useEffect(()=>()=>{if(preview)URL.revokeObjectURL(preview);},[preview]);
  useEffect(()=>{if(focusResult&&result)resultBox.current?.scrollIntoView({block:'nearest'});},[focusResult,result]);
  function accept(pcm:Float32Array,s:InputSettings){const next=target<0?splitTake(pcm,spans):[...pieces.current];if(target>=0)next[target]=pcm;
    resetPreview();recordParts(next);useSettings(s);persist(next,s);setNotice('本次干声已就位，可试听或补录。');}
  function capture(){void perform('录音',async signal=>{setNotice('正在准备输入与伴奏…');
    const acquired=acquireChoice(),pcm=await recordWindow(acquired.choice,signal,{url:back.instrumental_url,start:at,frames:selected.frames+extra,offsetMs:input.current.offset,onClock:t=>{setClock(t);setNotice(t<0?'预备，等待伴奏进入。':t>=selected.frames/RATE?'正在收录延迟尾音…':'伴奏播放中，麦克风已开启。');},onLevel:setPeak});signal.throwIfAborted();accept(pcm,acquired.settings());
  });}
  function calibrate(){void perform('测量延迟',async signal=>{
    const acquired=acquireChoice(),reading=await calibrateInput(acquired.choice,signal);signal.throwIfAborted();
    changeSettings({...acquired.settings(),source:'loopback',offset:reading.offsetMs,confidence:reading.confidence});setNotice('三次回声一致，已采用实测延迟。');
  });}
  function importFile(f:File){void perform('读取干声',async signal=>{
    const original=input.current,p=await importWindow(f,selected.frames,extra,original.offset,signal);signal.throwIfAborted();
    if(input.current!==original)throw Error('录制设置已改变，请重新导入干声。');
    accept(p,(target<0||spans.length===1)&&original.source==='uncalibrated'?{...original,hardware:''}:original);
  });}
  async function prepare(signal:AbortSignal){
    const receipt=await api.prepareRecording({project_id:pid,expected_revision:revision,pitch_semitones:pitch},signal);
    await waitForTask(receipt.task_id,{signal,onProgress:t=>setNotice(`正在生成所选调性的伴奏 · ${t.progress}%`)});
    const updated=await api.project(pid,signal);signal.throwIfAborted();memory.delete(draftKey);discardOther();await roomStore.remove(draftKey).catch(()=>{});signal.throwIfAborted();onProject(updated);
  }
  async function send(sub:Submission,signal:AbortSignal){
    const read=await roomStore.beginPendingPost(pendingKey,sub.id);signal.throwIfAborted();
    if(read?.id!==sub.id){
      setPending(read??null);const updated=await api.project(pid,signal);signal.throwIfAborted();onProject(updated);
      setNotice(read?'另一页已有待确认的录唱提交，可恢复原请求。':'另一页已处理此提交，作品已刷新。');return;
    }
    let task=read.task;
    const finish=async()=>{const next=await roomStore.finishPending(pendingKey,sub.id);signal.throwIfAborted();setPending(next??null);return next;};
    if(!task){const form=new FormData();Object.entries({...read.fields,...read.options}).forEach(([k,v])=>form.set(k,String(v)));form.set('raw_vocal_audio',read.file,'vocal.wav');
      try{
        const receipt=await api.mixVocal(form,signal);signal.throwIfAborted();
        const current=await roomStore.setPendingTask(pendingKey,sub.id,receipt.task_id);signal.throwIfAborted();setPending(current??null);
        if(current?.id!==sub.id||!current.task){setNotice('此请求已由另一页处理。');return;}task=current.task;
      }catch(e){
        signal.throwIfAborted();
        // Busy/queue conflicts and transport/server failures can race another
        // tab's accepted replay. They must never discard the immutable body.
        const terminal=e instanceof ApiError&&[400,404,413,422].includes(e.status);
        const current=e instanceof ApiError&&(terminal||e.status===409)?
          await roomStore.rejectedPost(pendingKey,sub.id,read.attempt!,e.recordingConflict??(terminal?'invalid':'retryable')):await roomStore.get<Submission>(pendingKey);
        signal.throwIfAborted();setPending(current??null);
        if(current?.id!==sub.id||!current.task)throw e;task=current.task;
      }
    }
    let failed=false;
    try{await waitForTask(task,{signal,onProgress:t=>{failed=t.status==='FAILED';setNotice(`正在处理干声 · ${t.progress}%`);}});}
    catch(e){if(failed)await finish();throw e;}
    const updated=await api.project(pid,signal);signal.throwIfAborted();const remaining=await finish();if(remaining)return;
    onProject(updated);setNotice('录唱成品已保存到作品。');setFocusResult(true);
  }
  function submit(){void perform('处理干声',async signal=>{
    if(pending){await send(pending,signal);return;}
    const file=new Blob([encodeMonoWav(assemble(pieces.current,spans))],{type:'audio/wav'}),id=secureUuid(),s=input.current;
    const sub:Submission={id,identity,file,fields:{project_id:pid,expected_revision:String(revision),version_id:back.version_id,request_id:id},
      options:{record_mode:mode,pitch_semitones:back.pitch_semitones,calibration_offset_ms:s.offset,latency_offset_ms:0,calibration_source:s.source,is_bluetooth_warning_bypassed:s.bypass,pitch_correction_strength:strength,reverb_preset:room}};
    let claimed:Submission;try{claimed=await roomStore.reservePending(pendingKey,sub);}catch{throw Error('无法保存提交回执与原始干声。请先下载干声，释放浏览器空间后重试。');}
    signal.throwIfAborted();setPending(claimed);
    if(claimed.id!==id){setNotice('另一页已有待确认的提交。已保留原始干声与请求，可恢复处理。');return;}
    await send(claimed,signal);
  });}
  function releaseRejected(){if(!pending||!mayReleaseRejected(pending))return;
    void perform('刷新提交状态',async signal=>{
      const current=await roomStore.releaseRejected(pendingKey,pending.id,pending.attempt!);signal.throwIfAborted();setPending(current??null);
      if(current){setNotice('其他页面已更新提交状态，请恢复原请求。');return;}
      const updated=await api.project(pid,signal);signal.throwIfAborted();onProject(updated);setNotice('已结束被拒绝的提交，可以继续编辑。');
    });
  }
  function audition(){try{const pcm=target<0?assemble(parts,spans):parts[target]!.subarray(0,selected.frames);setPreview(URL.createObjectURL(new Blob([encodeMonoWav(pcm)],{type:'audio/wav'})));setError('');}catch(e){setError(e instanceof Error?e.message:'试听失败');}}
  const absolute=at+Math.max(0,clock??0),lineId=currentLine(project.timeline||[],absolute),line=project.blueprint.lyrics_structured.flatMap(s=>s.lines).find(l=>l.line_id===lineId);
  const enteredMic=devices.find(d=>d.deviceId===settings.device)||devices[0];
  return <><div className="room-grid"><section className="room-stage"><div className="room-score"><div className="score-heading"><span>{back.key} · {back.pitch_semitones===0?'原调':`${back.pitch_semitones>0?'+':''}${back.pitch_semitones} 半音`}</span><span>{mode==='full_song'?'整曲':'副歌'} {formatClock(span.start_sec)} 起</span></div>
    <div className="score-line">{clock!==null&&clock<0?`预备 · ${Math.ceil(-clock)}`:line?.text||'听伴奏，等下一句进入'}</div><div className="score-time">{formatClock(Math.min(selected.frames/RATE,Math.max(0,clock??0)))} <small>/ {formatClock(selected.frames/RATE)}</small></div>
    <progress aria-label="录唱进度" value={Math.max(0,clock??0)} max={selected.frames/RATE}/>
    <div className="record-transport">{action==='录音'||action==='测量延迟'?<button className="record-trigger" onClick={cancel}>■ 取消{action}</button>:<button className="record-trigger" disabled={!editable||!secure||pitch!==back.pitch_semitones} onClick={capture}><i/>开始录音</button>}
    <button className="secondary-button" disabled={!editable||pitch!==back.pitch_semitones} onClick={()=>{const a=play.current;if(!a)return;if(!a.paused){stopListening();return;}setPreview('');a.currentTime=at;void a.play().catch(()=>setError('伴奏未能播放，请重试。'));}}>{!action&&clock!==null?'暂停伴奏':'试听伴奏'}</button></div>
    {action==='录音'&&<div className="input-level"><span>输入电平</span>
      <div role="meter" aria-label="输入电平" aria-valuemin={0} aria-valuemax={1} aria-valuenow={Math.min(1,Math.max(0,peak))}>
        {Array.from({length:30},(_,i)=><i key={i} data-on={peak>(i/30)**2}/>)}
      </div></div>}
    <audio ref={play} preload="none" src={back.instrumental_url} onPlay={e=>pauseOtherPreviews(e.currentTarget)} onTimeUpdate={()=>{const a=play.current;if(!a||a.paused)return;const t=a.currentTime-at;if(t>=selected.frames/RATE)stopListening();else setClock(Math.max(0,t));}} onEnded={stopListening}/></div>
    <div className="take-strip"><label>录制范围<select value={target} disabled={!editable} onChange={e=>{stopListening();resetPreview();setTarget(+e.target.value);}}><option value={-1}>一次录完整个{mode==='full_song'?'单曲':'副歌'}</option>{spans.length>1&&spans.map((s,i)=><option value={i} key={i}>第 {i+1} 段 · {formatClock(s.start/RATE)}–{formatClock((s.start+s.frames)/RATE)}{parts[i]?' · 已录':''}</option>)}</select></label>
    <p>已录 {spans.filter((_,i)=>!!parts[i]).length} / {spans.length} 段。可重录当前范围，旧稿在新录音完成后替换。</p>
    <div className="room-actions"><button className="secondary-button" disabled={!editable||!(target<0?full:parts[target])} onClick={audition}>试听干声</button><button className="text-button" disabled={!editable||!(target<0?parts.some(Boolean):parts[target])} onClick={()=>{const next=target<0?[]:[...parts];if(target>=0)next[target]=null;resetPreview();recordParts(next);persist(next,input.current);setNotice('已删除所选范围的干声。');}}>删除所选干声</button></div>
    {preview&&<div><audio aria-label="干声试听" controls preload="metadata" src={preview} onPlay={e=>pauseOtherPreviews(e.currentTarget)}/><a href={preview} download="vocal.wav">下载当前干声 WAV</a></div>}
    <label className="upload-take">导入当前范围的干声<input type="file" aria-label="上传干声文件" accept={AUDIO_TYPES} disabled={!editable||pitch!==back.pitch_semitones} onChange={e=>{const f=e.target.files?.[0];e.target.value='';if(f)importFile(f);}}/></label>
    {!secure&&<p className="room-note">此地址无法使用麦克风。请通过 HTTPS 或本机 localhost 打开，或在手机录好干声后上传。</p>}</div></section>
    <aside className="room-settings"><details open><summary>输入与调性</summary><label>麦克风<select value={settings.device} disabled={!editable} onChange={e=>{selectInput({...defaultInput(),device:e.target.value});setRisk('');}}><option value="">系统默认输入</option>{devices.filter(d=>d.deviceId).map((d,i)=><option key={d.deviceId} value={d.deviceId}>{d.label||`未命名输入 ${i+1}`}</option>)}</select></label><p>{enteredMic?.label?`输入标签 · ${enteredMic.label}`:'设备类型未知，授权后将重新检查。'} 浏览器无法确认蓝牙通话模式。</p>
    {risk&&<div className="editor-error" role="alert"><strong>{risk}</strong><p>{BLUETOOTH_WARNING}</p><button className="secondary-button" onClick={()=>{selectInput({...settings,bypass:true});setRisk('');setNotice('已接受此设备的风险，可重新开始。');}}>了解风险，继续使用</button><button className="text-button" onClick={()=>{selectInput(defaultInput());setRisk('');setNotice('请在麦克风列表中选择其他输入。');}}>改用其他麦克风</button></div>}
    {settings.bypass&&<p>已接受蓝牙录音风险。</p>}<label>录音升降调<select value={pitch} disabled={!editable} onChange={e=>{setPitch(+e.target.value);stopListening();}}>{Array.from({length:13},(_,i)=>i-6).map(n=><option value={n} key={n}>{n===0?'原调':`${n>0?'+':''}${n} 半音`}</option>)}</select></label>
    {pitch!==back.pitch_semitones&&<><p>换调会清除旧调性的草稿与录唱成品。</p><button className="secondary-button" disabled={!editable} onClick={()=>void perform('准备伴奏',prepare)}>准备所选调性伴奏</button></>}</details>
    <details><summary>录音延迟 <small>{settings.source==='manual'?'手动':settings.source==='loopback'?'实测':'未校准'} · {settings.offset} ms</small></summary><p>扬声器外放三声短音，把麦克风靠近扬声器。录唱时请用有线耳机防止串音。更换已绑定设备或调整延迟会清除当前模式依赖这些设置的草稿。</p>
    <button className="secondary-button" disabled={!editable||!secure} onClick={calibrate}>测量回环延迟</button>{settings.source==='loopback'&&<p>回声相关度 {Math.round((settings.confidence??0)*100)}%</p>}
    <label>对齐方式<select value={settings.source} disabled={!editable} onChange={e=>changeSettings({...settings,source:e.target.value as InputSettings['source'],offset:0,confidence:undefined})}><option value="uncalibrated">明确使用未校准（0 ms）</option><option value="manual">手动输入偏移</option>{settings.source==='loopback'&&<option value="loopback">采用本次实测值</option>}</select></label>
    {settings.source==='manual'&&<label>手动偏移（毫秒）<input type="number" min={-5000} max={5000} step="1" defaultValue={settings.offset} disabled={!editable} onBlur={e=>{const v=Number(e.target.value);if(!e.target.value.trim()||!Number.isInteger(v)||Math.abs(v)>5000){setError('偏移须为 −5000 至 +5000 的整数。');e.target.value=String(input.current.offset);}else if(v!==settings.offset)changeSettings({...settings,offset:v});}}/></label>}<p>正值裁掉延迟，负值在开头补静音。</p></details>
    <details><summary>人声处理 <small>修音 {strength.toFixed(2)}</small></summary><label>自然修音强度<input type="range" min="0" max=".8" step=".05" value={strength} disabled={!editable} onChange={e=>setStrength(+e.target.value)}/></label><p>轻调偏离音阶的稳定音符，保留滑音与颤音。</p><label>空间混响<select value={room} disabled={!editable} onChange={e=>setRoom(e.target.value as typeof room)}><option value="intimate_room">近声小房间</option><option value="warm_plate">温暖板式</option><option value="concert_hall">音乐厅</option></select></label></details>
    <button className="primary-button mix-button" disabled={busy||(!pending&&(!full||pitch!==back.pitch_semitones))} onClick={submit}>{pending?'恢复原请求并检查进度':'制作录唱成品'}</button>{pending&&mayReleaseRejected(pending)&&<button className="text-button" disabled={busy} onClick={releaseRejected}>结束已拒绝的提交，返回编辑</button>}</aside></div>
    <div className="room-messages" role="status">{action&&<strong>{action}中　</strong>}{notice}</div>{storage&&<p className="room-note">{storage}</p>}{error&&<div className="editor-error" role="alert">{error}</div>}
    {result&&!action&&<div ref={resultBox}><Results key={result.master_url} recording={result} card={mode==='chorus_30s'?project.share_card_url:null} show={cardOpen} onPlay={pauseOtherPreviews} onCard={()=>{pauseOtherPreviews();setCardOpen(v=>!v);}}/></div>}
  </>;
}
