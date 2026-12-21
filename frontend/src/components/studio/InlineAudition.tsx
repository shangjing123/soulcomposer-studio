"use client";

import { useRef } from "react";
import type { ProjectDetail } from "@/types/studio";
import { WavePlayer } from "../WavePlayer";
import styles from "./InlineAudition.module.css";

export function InlineAudition({ project }: { project: ProjectDetail | null }) {
  const last = useRef<HTMLAudioElement | null>(null);
  function switchTake(next: HTMLAudioElement) {
    const prior = last.current;
    if (prior && prior !== next && prior.isConnected) {
      prior.pause();
      next.currentTime = prior.ended || prior.currentTime >= 29.95 ? 0 : prior.currentTime;
    }
    last.current = next;
  }
  return <div className={styles.pair} role="group" aria-label="副歌试听">
    {(["A","B"] as const).map(side => {
      const id = "ver_" + side.toLowerCase();
      const take = project?.hook_versions.find(t => t.version_id === id && t.instrumental === true &&
        t.duration_sec === 30 && t.hook_audio_url.startsWith("/media/" + project.project_id + "/") &&
        /^\/media\/proj_[a-f0-9]{32}\/task_[a-f0-9]{32}\/hook_ver_[ab]\.wav$/.test(t.hook_audio_url) &&
        t.hook_audio_url.endsWith("/hook_" + id + ".wav"));
      return take ? <WavePlayer key={take.hook_audio_url} buttonOnly={side}
        src={take.hook_audio_url} label={"副歌音频 " + side} onManualPlay={switchTake}/> :
        <button key={side} type="button" disabled>试听 {side}</button>;
    })}
  </div>;
}
