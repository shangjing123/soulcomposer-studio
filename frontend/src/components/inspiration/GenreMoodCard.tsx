import { GENRES, MOODS, type InspirationDraft } from "@/lib/inspiration";
import { Art, genreArt } from "../StudioArt";
import { InspirationCard } from "./InspirationCard";

const vocalGenres=[...GENRES,"中文说唱","旋律说唱","当代R&B","灵魂乐","放克","电子舞曲","国风流行","独立摇滚","流行朋克","雷鬼","拉丁流行"];

export function GenreMoodCard({ value, onChange, disabled, studio=false }: { value: InspirationDraft; onChange: (patch: Partial<InspirationDraft>) => void; disabled: boolean;studio?:boolean }) {
  return <InspirationCard title="曲风与氛围" subtitle={studio?"可以只选曲风或心情，情绪可多选。":"选一种曲风，情绪可以多选。"} active={!!(value.genre || value.moods.length)} symbol="♫">
    <div className="genre-tiles" data-studio={studio} role="group" aria-label="曲风">{(studio?vocalGenres:GENRES).map(genre => <button type="button" className="choice-chip" key={genre} aria-pressed={value.genre === genre} disabled={disabled} onClick={() => onChange({ genre: value.genre === genre ? "" : genre })}><Art index={genreArt[genre]}/><span>{genre}</span></button>)}</div>
    <div className="mood-row"><span>带一点</span><div className="chip-group" role="group" aria-label="情绪">{MOODS.map(mood => <button type="button" className="mood-chip" key={mood} aria-pressed={value.moods.includes(mood)} disabled={disabled} onClick={() => onChange({ moods: value.moods.includes(mood) ? value.moods.filter(m => m !== mood) : [...value.moods, mood] })}>{mood}</button>)}</div></div>
  </InspirationCard>;
}
