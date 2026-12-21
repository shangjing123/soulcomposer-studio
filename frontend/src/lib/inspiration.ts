export interface InspirationDraft {
  expression_artist: string;
  timbre_artist: string;
  genre: string;
  moods: string[];
  text_fragments: string;
}

export const emptyDraft = (): InspirationDraft => ({ expression_artist: "", timbre_artist: "", genre: "", moods: [], text_fragments: "" });
export function activeCategoryCount(draft: InspirationDraft, humming: boolean): number {
  return [!!(draft.expression_artist.trim() || draft.timbre_artist.trim()), !!(draft.genre.trim() || draft.moods.some(m => m.trim())), !!draft.text_fragments.trim(), humming].filter(Boolean).length;
}
export function imageryWords(text: string): string[] {
  return Array.from(new Set(text.split(/[，。！？；、\n,.!?;]+/).map(s => s.trim().slice(0, 10)).filter(Boolean))).slice(0, 3);
}
export const ARTISTS = ["陈奕迅", "李宗盛", "莫文蔚", "赵雷", "宋冬野", "房东的猫", "陈粒", "周杰伦", "邓紫棋", "万能青年旅店"];
export const GENRES = ["流行抒情", "城市民谣", "原声吉他", "独立流行", "复古港风", "微醺爵士", "温柔摇滚"];
export const MOODS = ["深夜", "雨天", "释怀", "漂泊", "旧时光"];
export const EXAMPLES: { label: string; draft: InspirationDraft }[] = [
  { label: "雨夜末班车", draft: { expression_artist: "李宗盛", timbre_artist: "莫文蔚", genre: "城市民谣", moods: ["深夜", "雨天"], text_fragments: "凌晨两点，末班车驶过空荡的街。口袋里还有一封没寄出的信。" } },
  { label: "离乡的路", draft: { expression_artist: "赵雷", timbre_artist: "", genre: "原声吉他", moods: ["漂泊"], text_fragments: "绿皮火车，母亲装满的行李。离开小城那天，雨一直没停。" } },
  { label: "小城日落", draft: { expression_artist: "", timbre_artist: "房东的猫", genre: "独立流行", moods: ["释怀", "旧时光"], text_fragments: "旧唱片，橘色的日落。我们坐在天台上，把明天唱得很远。" } },
];

const LAST_PROJECT = "soulcomposer.last-project";
export function rememberProject(id: string) { try { localStorage.setItem(LAST_PROJECT, id); } catch { /* Private browsing may disable storage. */ } }
export function recalledProject(): string | null { try { const id = localStorage.getItem(LAST_PROJECT); return id && /^proj_[a-f0-9]{32}$/.test(id) ? id : null; } catch { return null; } }
export function exclusivePlayback(current: HTMLAudioElement) { document.querySelectorAll("audio").forEach(a => { if (a !== current) a.pause(); }); }
