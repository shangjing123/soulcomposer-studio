import type {ReactNode} from "react";
import { ARTISTS, type InspirationDraft } from "@/lib/inspiration";
import { InspirationCard } from "./InspirationCard";

export function ArtistSelectorCard({ value, onChange, disabled, children }: { value: InspirationDraft; onChange: (patch: Partial<InspirationDraft>) => void; disabled: boolean; children?: ReactNode }) {
  const active = !!(value.expression_artist.trim() || value.timbre_artist.trim());
  return <InspirationCard title="唱腔与榜样" subtitle="选一位歌手，按作品的风格标签找基调。" active={active} symbol="♮">
    <div className="chip-group artist-shortcuts" role="group" aria-label="常用参考歌手">{ARTISTS.map(name =>
      <button type="button" key={name} className="choice-chip" disabled={disabled} aria-pressed={value.expression_artist===name}
        onClick={() => onChange({expression_artist: value.expression_artist===name ? "" : name})}>{name}</button>)}</div>
    <div className="artist-inputs"><label>我平时擅长唱谁的歌<input list="artist-options" value={value.expression_artist} maxLength={80} disabled={disabled} onChange={e => onChange({ expression_artist: e.target.value })} placeholder="例如：李宗盛" /></label><label>我的嗓音更接近谁<input list="artist-options" value={value.timbre_artist} maxLength={80} disabled={disabled} onChange={e => onChange({ timbre_artist: e.target.value })} placeholder="例如：莫文蔚" /></label></div>
    <datalist id="artist-options">{ARTISTS.map(name => <option value={name} key={name} />)}</datalist>
    {children}
  </InspirationCard>;
}
