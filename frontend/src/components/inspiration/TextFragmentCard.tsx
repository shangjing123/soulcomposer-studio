import { imageryWords } from "@/lib/inspiration";
import { InspirationCard } from "./InspirationCard";
import styles from "./TextFragmentCard.module.css";

function lyricsFeedback(value: string) {
  // Count nonblank lines and Unicode code points exactly as chorus_lines does.
  const lines = value.replace(/[\[\]【】\x00-\x09\x0b-\x1f]/g, "")
    .split(/[\n\u0085\u2028\u2029]/).map(s => s.trim()).filter(Boolean);
  if (!lines.length) return null;
  const lengths = lines.map(line => Array.from(line).length);
  const total = lengths.reduce((sum, n) => sum + n, 0);
  const tooLong = lengths.findIndex(n => n > 18);
  const problems = [];
  if (lines.length > 6) problems.push(`共 ${lines.length} 行，最多 6 行`);
  if (lines.length >= 4 && tooLong >= 0) problems.push(`第 ${tooLong + 1} 句有 ${lengths[tooLong]} 字，最多 18 字`);
  if (lines.length >= 4 && total > 66) problems.push(`共 ${total} 字，最多 66 字`);
  if (problems.length) return { warning: true, text: problems.join("。") + "。当前会按故事重新整理歌词。" };
  if (lines.length < 4) return { warning: false, text: "将按故事整理歌词。分成 4–6 行可提交原词。" };
  return { warning: false, text: `按原词提交 · ${lines.length} 行 · ${total}/66 字。试听时跟着旋律看词。` };
}

export function TextFragmentCard({ value, onChange, disabled, directLyrics }: { directLyrics?: boolean; value: string; onChange: (value: string) => void; disabled: boolean }) {
  const feedback = directLyrics ? lyricsFeedback(value) : null;
  return <InspirationCard title="碎片文字与旧词" subtitle={directLyrics?"写故事，或分行填入 4–6 句副歌，每行不超过 18 字，合计最多 66 字。":"不必写得像歌词，真实就很好。"} active={!!value.trim()} symbol="✎" className="writing-card">
    <label className="sr-only" htmlFor="text-fragments">碎片文字</label><textarea id="text-fragments" aria-describedby={directLyrics ? "lyric-feedback" : undefined} value={value} disabled={disabled} onChange={e => onChange(e.target.value)} maxLength={5000} rows={4} placeholder={"凌晨两点，末班车驶过空荡的街。\n口袋里还有一封没寄出的信……"} />
    {directLyrics && <p id="lyric-feedback" role="status" className={styles.feedback} data-warning={feedback?.warning}>{feedback?.text}</p>}
    <div className="fragment-footer"><div className="imagery-words" aria-label="原文意象">{imageryWords(value).map(word => <span key={word}>{word}</span>)}</div><small>{value.length} / 5000</small></div>
  </InspirationCard>;
}
