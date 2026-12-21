import {useEffect, useState, useRef} from 'react';
import {encodeMonoWav} from '../lib/audio-processing';
import {RATE} from '../lib/recording-core';
import {flatten,Project,Span} from './project';
import {Icon,readLocal,writeLocal} from './shared';

type Report={state:'ready'|'queued'|'mixing'|'error';regions:number;key:string;lufs:number;
  peak:number;strength:number;leaks?:number[];message?:string};
type Props={project:Project; spans:Span[]; frames:number; projectKey:string; route:string;
  stop:()=>void; disabled:boolean; pauseRef:React.MutableRefObject<(()=>void)|null>};
type Stem='master'|'dry'|'vocal'|'bed';
const labels:Record<Stem,string>={master:'成品',dry:'原始干声',vocal:'修音人声',bed:'伴奏'};

function Review({job,dry,pauseRef,disabled,stop}:{job:string;dry?:string} & Pick<Props,'pauseRef'|'disabled'|'stop'>){
  const player=useRef<HTMLAudioElement>(null);
  const [stem,setStem]=useState<Stem>('master');
  const [failed,setFailed]=useState(false);
  const source=(kind:Stem)=>kind==='dry'?dry:'./results/'+job+'/'+kind+'.wav';
  useEffect(()=>{
    const audio=player.current!;
    pauseRef.current=()=>audio.pause();
    return ()=>{audio.pause();pauseRef.current=null;};
  },[pauseRef]);
  function change(next:Stem){
    const a=player.current!;
    if(next===stem)return;
    const t=a.currentTime,playing=!a.paused;
    a.pause();setStem(next);setFailed(false);
    a.src=source(next)!;
    a.onloadedmetadata=()=>{a.currentTime=Math.min(t,a.duration);};
    if(playing)void a.play().catch(()=>{});
  }
  return <>
    <div className="review-tabs">{(Object.keys(labels) as Stem[]).map(k=>source(k)&&
      <button key={k} disabled={disabled} onClick={()=>change(k)} aria-pressed={stem===k}>{labels[k]}</button>)}</div>
    <audio ref={player} controls controlsList="nodownload" preload="metadata" onPlay={()=>{if(disabled)player.current?.pause();else stop();}}
      src={source(stem)} onError={()=>setFailed(true)} />
    {failed&&<p role="alert">请检查与 Mac 的连接后重新打开此页。</p>}
    <div className="downloadRow">
      <a href={source('master')+'?save=1'} download><Icon name="save"/>下载母带 WAV</a>
      <a href={source('bed')+'?save=1'} download>同调伴奏</a>
      <a href={source('vocal')+'?save=1'} download>修音人声</a>
      {dry&&<a href={dry} download="等雪停了再走-录音干声.wav">干声</a>}
    </div>
  </>;
}

export function Production({project,spans,frames,projectKey,route,stop,disabled,pauseRef}:Props){
  const studio=projectKey+'/mix/'+project.revision;
  const [job,setJob]=useState(readLocal(studio)||'');
  const [kept,setKept]=useState(readLocal(projectKey+'/kept')||'');
  const [report,setReport]=useState<Report>();
  const [strength,setStrength]=useState(35);
  const [uploading,setUploading]=useState(false);
  const [error,setError]=useState('');
  const [dry,setDry]=useState('');
  const [retry,setRetry]=useState(0);
  const [showOld,show]=useState(false);
  const waiting=!!job&&!['ready','error'].includes(report?.state||'')&&!error;
  const ready=report?.state==='ready';
  useEffect(()=>{
    if(!ready)return;
    const url=URL.createObjectURL(new Blob([encodeMonoWav(flatten(project,spans,frames),RATE)],{type:'audio/wav'}));
    setDry(url);return ()=>URL.revokeObjectURL(url);
  },[ready,project,frames,spans]);
  useEffect(()=>{
    if(!job)return;
    const owner=new AbortController();
    let timer=0;
    async function poll(){
      try{
        const r=await fetch('./results/'+job,{signal:owner.signal,cache:'no-store'});
        if(!r.ok)throw Error();
        const state:Report=await r.json();
        if(owner.signal.aborted)return;
        setReport(state);
        if(state.state==='ready')setStrength(Math.round(state.strength*100));
        if(state.state==='queued'||state.state==='mixing')timer=window.setTimeout(poll,1200);
      }catch{if(!owner.signal.aborted)setError('暂时连不上制作服务，草稿已保留。');}
    }
    void poll();return ()=>{clearTimeout(timer);owner.abort();};
  },[job,retry]);
  async function produce(){
    if(disabled||waiting||uploading)return;
    stop();pauseRef.current?.();setError('');setUploading(true);
    try{
      const data=flatten(project,spans,frames);
      const r=await fetch('./produce/'+route+'?strength='+strength,{method:'POST',
        headers:{'Content-Type':'application/octet-stream','X-Soul-Action':'produce'},body:data.buffer});
      const answer=await r.json();
      if(!r.ok)throw Error(answer.message||'未收到完整录音，草稿已保留。');
      writeLocal(studio,answer.job);
      setReport(undefined);setJob(answer.job);show(false);
    }catch(e){setError(e instanceof TypeError?'没有连上 Mac，检查同一 Wi-Fi 后重试。':(e as Error).message);}
    finally{setUploading(false);}
  }
  const previous=kept&&kept!==job;
  return <section className="production" aria-label="制作成品">
    <div className="row"><h2>{ready?'听听你的单曲':'把演唱做成单曲'}</h2><small>44.1 kHz · 24 bit</small></div>
    {ready&&<p className="report">{report.lufs.toFixed(1)} LUFS　{report.peak.toFixed(2)} dBTP　{report.regions?'轻修 '+report.regions+' 处':report.strength?'未发现需修的稳定音':'修音关闭'}</p>}
    {ready&&!!report.leaks?.length&&<p className="warn">第 {report.leaks.join('、')} 句可能录到了示范声。建议戴耳机听干声，必要时用纯伴奏补录。</p>}
    {previous&&<button className="backmix" onClick={()=>show(!showOld)}>{showOld?'返回当前版本':'听上次保留的成品'}</button>}
    {(ready||showOld)&&<Review key={showOld?kept:job} {...{pauseRef,disabled,stop}} job={showOld?kept:job} dry={showOld?undefined:dry}/>}
    {ready&&!showOld&&<button className="keep" disabled={kept===job||disabled}
      onClick={()=>{writeLocal(projectKey+'/kept',job);setKept(job);}}>
      <Icon name="check"/>{kept===job?'已保留这版':'保留这版'}</button>}
    <label className="strength">自然修音 <input type="range" min="0" max="80" step="5" value={strength} disabled={waiting||uploading||disabled}
      onChange={e=>setStrength(+e.target.value)}/><strong>{strength}%</strong></label>
    <p>只轻调稳定的长音，保留滑音和颤音。自动降噪、混音并处理母带。</p>
    {report?.state==='error'&&<p role="alert">{report.message}</p>}
    {error&&<p role="alert">{error} {job&&<button onClick={()=>{setError('');setRetry(v=>v+1);}}>重新连接</button>}</p>}
    <button className="primary produce" disabled={disabled||waiting||uploading} onClick={produce}>
      {uploading?'正在把录音传给 Mac…':waiting?report?.state==='mixing'?'正在修音、混音和处理母带…':'正在准备音轨…':ready?'按新设置重新制作':'制作成品'}</button>
    <p>点击制作时，选定的干声会通过局域网发送到这台 Mac。处理后删除临时干声，成品和分轨保存在 Mac 上。</p>
  </section>;
}
