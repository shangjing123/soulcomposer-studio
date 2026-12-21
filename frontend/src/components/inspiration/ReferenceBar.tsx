"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api-client";
import type { InspirationDraft } from "@/lib/inspiration";
import type { HummingMetadata, ReferenceOptions } from "@/types/studio";

function PitchLine({ metadata }: {metadata: HummingMetadata}) {
  const pitch = (metadata.pitch_contour_hz ?? []).map(hz => hz ? 12*Math.log2(hz) : null);
  const voiced = pitch.filter((v): v is number => v !== null);
  if (!voiced.length) return null;
  const low = Math.min(...voiced), high = Math.max(...voiced);
  const d = pitch.map((v,i) => v === null ? "" :
    `${pitch[i-1] == null ? "M" : "L"}${i*180/pitch.length} ${20-(v-(high+low)/2)*32/Math.max(high-low,4)}`).join(" ");
  return <svg viewBox="0 0 180 40" role="img" aria-label="哼唱音高走向">
    <path d="M0 8 H180 M0 20 H180 M0 32 H180" stroke="currentColor" strokeOpacity=".18"/>
    <path d={d} stroke="currentColor" strokeWidth="1.7" fill="none" strokeLinejoin="round"/>
  </svg>;
}

type Props = {
  draft: InspirationDraft; metadata?: HummingMetadata; choice: string;
  onChoice: (s: string) => void; disabled: boolean;
};

export function ReferenceBar({draft, metadata, choice, onChoice, disabled}: Props) {
  const { expression_artist, timbre_artist, genre } = draft;
  const artist = expression_artist.trim() || timbre_artist.trim();
  const [result, setResult] = useState<ReferenceOptions | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    setResult(null); setError(false);
    if (!artist) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      void api.references({ expression_artist, timbre_artist, genre, humming_metadata:metadata }, controller.signal)
        .then(v => { if (!controller.signal.aborted) setResult(v); })
        .catch(() => { if (!controller.signal.aborted) setError(true); });
    }, 220);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [artist,expression_artist,timbre_artist,genre,metadata]);
  if (!artist && !metadata) return null;
  const chosen = choice || result?.suggested;
  const option = result?.options.find(o => o.title === chosen);
  const heading = option ? `${result?.artist}《${chosen}》` : artist ? `${artist} · ${genre || "曲风待选"}` : "已收下你的哼唱";
  const hint = error ? "暂时读不到曲库，请稍后重试。" : !artist ? "填入歌手，可从其作品中匹配基调。" :
    result?.reason ?? "正在查看这位歌手的参考作品…";
  return <section className="reference-bar" aria-label="创作基调">
    <div className="reference-data" aria-live="polite">
      <small>{choice ? "手选参考" : option ? "基调相近 · 人工标签" : "创作基调"}{genre && option ? "  /  "+genre : ""}</small>
      <h3>{heading}</h3>
      {option && <p className="reference-character">{option.character}</p>}
      <p>{hint}</p>
      {metadata && result?.comparison==="not_configured" && <p>仅供风格参考，未接入原曲比对库。</p>}
    </div>
    {metadata && <PitchLine metadata={metadata} />}
    {!!result?.options.length && <label>参考作品
      <select aria-label="参考作品" value={choice} disabled={disabled} onChange={e => onChoice(e.target.value)}>
        <option value="">{result.suggested ? "自动 · "+result.suggested : "按哼唱自动匹配"}</option>
        {result.options.map(o => <option key={o.title} value={o.title}>{o.title}</option>)}
      </select>
      <span>本地精选 {result.options.length} 首 · 按基调推荐</span>
    </label>}
  </section>;
}
