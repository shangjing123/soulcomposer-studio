"use client";
import { Icon } from "../StudioArt";
import { useEffect, useRef, useState } from 'react';
import type { StudioAudio } from '@/lib/studio-audio';
import { clampPitch, formatClock, waveformPeaks, type ListenMode } from '@/lib/studio-utils';
import type { FullTrackAssets } from '@/types/studio';

export function DualTrackPlayer({ace,mockMode,assets,seekRequest,onPosition,suspended,pauseToken}:{ace?:boolean;mockMode:boolean;suspended:boolean;pauseToken:number;assets:FullTrackAssets;seekRequest:{time:number;token:number}|null;onPosition:(time:number)=>void}) {
  const guideContainer=useRef<HTMLDivElement>(null),instContainer=useRef<HTMLDivElement>(null);
  const engine=useRef<StudioAudio|null>(null);
  const callbacks=useRef(onPosition); callbacks.current=onPosition;
  const latestSeek=useRef(seekRequest);latestSeek.current=seekRequest;
  const [canPitch,setCanPitch]=useState(false);
  const [ready,setReady]=useState(false),[playing,setPlaying]=useState(false),[position,setPosition]=useState(0);
  const [mode,setMode]=useState<ListenMode>('full'),[pitch,setPitch]=useState(0),[error,setError]=useState(''),[attempt,setAttempt]=useState(0);
  const preferences=useRef({mode,pitch});preferences.current={mode,pitch};
  useEffect(()=> {
    const controller=new AbortController();let destroyWaves=()=>{};let audio:StudioAudio|null=null;
    setReady(false);setError('');setPlaying(false);
    void (async()=> {
      try {
        const [{StudioAudio}, {default:WaveSurfer}]=await Promise.all([import('@/lib/studio-audio'),import('wavesurfer.js')]);
        controller.signal.throwIfAborted();
        audio=await StudioAudio.load([assets.guide_vocal_url,assets.instrumental_url],controller.signal);
        if(controller.signal.aborted) {audio.dispose();return;}
        engine.current=audio;setCanPitch(audio.canPitch);if(!audio.canPitch)setPitch(0);
        const waves=[guideContainer.current!,instContainer.current!].map((container,i)=>WaveSurfer.create({container,peaks:[waveformPeaks(audio!.buffers[i].getChannelData(0))],duration:audio!.duration,height:100,waveColor:i?'#87a49c':'#a59ec4',progressColor:i?'#234c40':'#433779',cursorColor:'#161616',cursorWidth:1,barWidth:2,barGap:2,barRadius:1,normalize:true,interact:true,dragToSeek:true,autoScroll:false}));
        waves.forEach(wave=>wave.on('interaction',time=>audio?.seek(time)));
        destroyWaves=()=>waves.forEach(wave=>wave.destroy());
        audio.onPosition=(time,isPlaying)=>{ if(controller.signal.aborted)return;setPosition(time);setPlaying(isPlaying);waves.forEach(wave=>wave.setTime(time));callbacks.current(time); };
        audio.onError=()=>setError('无法继续播放，请重新加载音轨。');
        audio.setMode(preferences.current.mode);audio.setPitch(preferences.current.pitch);
        if(latestSeek.current) audio.seek(latestSeek.current.time);
        setReady(true);
      } catch(reason) { if(!controller.signal.aborted) { setError(reason instanceof Error?reason.message:'无法加载音频');audio?.dispose(); } }
    })();
    return ()=>{controller.abort();destroyWaves();audio?.dispose();engine.current=null;};
  },[assets.guide_vocal_url,assets.instrumental_url,attempt]);
  useEffect(()=>{if(seekRequest)engine.current?.seek(seekRequest.time);},[seekRequest]);
  useEffect(()=>{engine.current?.pause();},[suspended,pauseToken]);
  const changeMode=(value:ListenMode)=>{setMode(value);engine.current?.setMode(value);};
  const changePitch=(value:number)=>{const clamped=clampPitch(value);setPitch(clamped);engine.current?.setPitch(clamped);};
  async function toggle() { if(suspended)return;document.querySelectorAll('audio').forEach(a=>a.pause());try { if(engine.current?.playing)engine.current.pause();else await engine.current?.play(); } catch {setError('无法开始播放，请重新加载音轨。');} }
  return <section className="listening-desk" aria-label="双轨试听工作台">
    <div className="desk-section-title"><h2>双轨试听</h2><span>{Math.round(assets.duration_sec)} 秒</span></div>
    <div className="transport"><button className="transport-play" aria-label={playing?'暂停播放':'播放歌曲'} disabled={suspended||!ready||!!error} onClick={()=>void toggle()}><Icon name={playing?"pause":"play"}/></button><div><span className="transport-time" data-playing={playing}>{formatClock(position)} <small>/ {formatClock(assets.duration_sec)}</small></span><p>{ready?'点击波形或歌词，跳到想练的那一句':'正在读取两条真实音轨…'}</p></div><button className="text-button" disabled={!ready} onClick={()=>engine.current?.seek(0)}>回到开头</button></div>
    {error&&<div className="editor-error" role="alert"><p>{error}</p><button className="secondary-button" onClick={()=>setAttempt(a=>a+1)}>重新加载音轨</button></div>}
    <div className={`stem-row ${mode==='instrumental'?'stem-muted':''}`}><div className="stem-label"><span>{mockMode&&!ace?'导唱旋律':'AI 导唱'}</span><small>{mode==='instrumental'?'静音':mode==='cue'?'20%':'100%'}</small></div><div ref={guideContainer} className="wave-surface" role="group" aria-label="导唱波形" data-ready={ready}/></div>
    <div className="stem-row"><div className="stem-label"><span>纯伴奏</span><small>100%</small></div><div ref={instContainer} className="wave-surface" role="group" aria-label="伴奏波形" data-ready={ready}/></div>
    <label className="seek-control">播放位置<input aria-label="播放位置" type="range" min={0} max={assets.duration_sec} step={.1} value={position} disabled={!ready} onChange={e=>engine.current?.seek(Number(e.target.value))}/></label>
    <div className="listen-modes" role="group" aria-label="监听模式">{([['full','完整导唱版'],['instrumental','纯伴奏模式'],['cue','弱导唱提词']] as const).map(([value,label])=><button key={value} disabled={!ready} aria-pressed={mode===value} onClick={()=>changeMode(value)}>{label}</button>)}</div>
    <div className="pitch-control"><div><label htmlFor="pitch-shift">找到舒服的音高</label><output htmlFor="pitch-shift">{pitch===0?'原调':`${pitch>0?'+':''}${pitch} 半音`}</output></div><input id="pitch-shift" aria-label="升降调" type="range" min={-6} max={6} step={1} value={pitch} disabled={!ready||!canPitch} onChange={e=>changePitch(Number(e.target.value))}/><div className="pitch-scale"><span>−6</span><button className="text-button" disabled={!ready||!canPitch} onClick={()=>changePitch(0)}>回到原调</button><span>+6</span></div><p>{ready&&!canPitch?'当前可原调试听和切换双轨。实时移调请用 HTTPS 或本机 localhost 打开。':'实时试听移调，速度与时长保持不变。下载音轨仍为原调。'}</p></div>
    <div className="studio-downloads"><a href={assets.full_mix_url} download>原调参考曲 WAV ↗</a><a href={assets.instrumental_url} download>原调伴奏 WAV ↗</a></div>
    <p className="studio-disclosure">{mockMode&&!ace?'演示导唱是合成旋律参考，尚非真实人声。':(ace?'ACE-Step':'Lyria')+' 生成参考歌声，本机分离导唱和伴奏。可能有串音，请试听确认实际调性与歌词。'}</p>
  </section>;
}
