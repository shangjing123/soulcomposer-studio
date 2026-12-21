"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api-client";
import type { DemoPreview } from "@/types/studio";

export function DemoPlayer() {
  const [demo, setDemo] = useState<DemoPreview | null>(null);
  const [error, setError] = useState("");
  const [playing, setPlaying] = useState(false);
  const [progress, setProgress] = useState(0);
  const audio = useRef<HTMLAudioElement>(null);
  useEffect(() => { let mounted = true; api.demo().then(data => { if (mounted) setDemo(data); }).catch(() => { if (mounted) setError("试听服务暂未连接，请稍后刷新页面。"); }); return () => { mounted = false; }; }, []);
  const available = !!demo?.audio_url;
  async function toggle() {
    if (!audio.current) return;
    if (playing) audio.current.pause();
    else try { await audio.current.play(); } catch { setError("音频暂时无法播放，请刷新后重试。"); }
  }
  return <section className="listening-room" aria-label="30 秒参考试听">
    <div className="record-stage">
      <div className={`vinyl ${playing ? "vinyl-playing" : ""}`} aria-hidden="true">
        <div className="record-label"><span>声律</span><small>夜晚的来信</small><i /></div>
      </div>
      <div className="album-sleeve">
        {demo?.cover_url ? <img src={demo.cover_url} alt="雨夜窗边与一盏暖灯的专辑封面" width={3000} height={3000} /> : <div className="sleeve-fallback" aria-hidden="true"><span /></div>}
        <div className="sleeve-caption"><span>夜晚的来信</span><small>声律工坊 / 试听习作</small></div>
      </div>
    </div>
    <div className="player-info"><div><h2>先听见，一点可能。</h2><p>指弹木吉他 · 温暖长音 · 30 秒</p></div><span className="duration">{Math.floor(progress).toString().padStart(2, "0")} / 30″</span></div>
    <div className="playback-line"><button className="play-button" disabled={!available} onClick={toggle} aria-label={playing ? "暂停试听" : "播放 30 秒参考旋律"}>{playing ? "Ⅱ" : "▶"}</button><div className="wave-bars" aria-hidden="true">{Array.from({ length: 54 }, (_, i) => <span key={i} style={{ height: `${10 + ((i * 17 + i*i * 7) % 31)}px`, background: i / 54 < progress / 30 ? "#D97706" : undefined }} />)}</div></div>
    {demo?.audio_url && <audio ref={audio} src={demo.audio_url} preload="metadata" onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} onTimeUpdate={() => setProgress(audio.current?.currentTime ?? 0)} onError={() => setError("试听素材无法加载，请刷新页面重试。")} />}
    <p className="reference-note" role="status">{error || (!demo ? "正在连接试听间…" : !demo.available ? "试听素材尚未准备好，请稍后回来。" : "合成旋律参考，不含真人演唱。")}</p>
    {demo?.bundle_url && <a className="sample-download" href={demo.bundle_url} download>下载这份示例发行包 <span>6 件套 .zip</span></a>}
  </section>;
}
