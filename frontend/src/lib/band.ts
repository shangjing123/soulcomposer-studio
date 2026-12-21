import type { BandSettings, BandTake, PerformanceSettings } from "../types/studio";

export type Part = BandTake["parts"][number];
export const PARTS: Part[] = ["acoustic","electric","piano","bass","drums"];
export const PART_NAME: Record<Part,string> = {acoustic:"木吉他",electric:"电吉他",piano:"钢琴",bass:"贝斯",drums:"架子鼓"};
export const PLAYING: Record<Part, [string,string]> = {
  acoustic:["指弹","扫弦"], electric:["清音分解","延音和弦"], piano:["分解和弦","切分和弦"],
  bass:["长音","走句"], drums:["轻敲鼓边","军鼓重拍"],
};
export const TEXTURES = { fret_noise:"琴弦摩擦", breathing:"呼吸留白", human_timing:"节拍微移" } as const;
export const SPACES:Record<PerformanceSettings["space"],string> = {dry:"干声录音棚",tavern:"小酒馆现场",street:"街头弹唱"};
export const ARCS:Record<PerformanceSettings["arc"],string> = {restrained:"克制叙事",build:"逐渐铺开",lift:"副歌爆发"};
export function initialPerformance(side:"a"|"b"):PerformanceSettings {
  return {fret_noise:true,breathing:true,human_timing:true,
    space:side==="a"?"dry":"tavern",arc:side==="a"?"restrained":"build"};
}
export function hasGuitar(take:BandTake) {
  return take.parts.some(part=>part==="acoustic" || part==="electric");
}
export function describePerformance(take:BandTake) {
  const p=take.performance;
  if (!p) return "";
  const texture=[p.fret_noise && hasGuitar(take) && "擦弦",p.breathing && "留白",p.human_timing && "微移"].filter(Boolean);
  return [SPACES[p.space],ARCS[p.arc],texture.join("、") || "整齐节拍"].join(" · ");
}
export const ROOTS = ["C","C#","D","Eb","E","F","F#","G","Ab","A","Bb","B"];
export function keyLabel(key:string) {
  return key.replace(" Major"," 大调").replace(" Minor"," 小调");
}
export function initialBand(genre:string): BandSettings {
  const piano = ["复古港风","流行抒情","微醺爵士"].includes(genre);
  const rock = ["独立流行","温柔摇滚"].includes(genre);
  return {key:null,bpm:null,
    a:{parts:piano?["piano"]:["acoustic"],playing:"intimate",performance:initialPerformance("a")},
    b:{parts:rock?["electric","bass","drums"]:piano?["piano","bass","drums"]:["acoustic","bass","drums"],playing:"live",performance:initialPerformance("b")}};
}
export function bandProblem(band:BandSettings) {
  for (const side of ["a","b"] as const) {
    if (!band[side].parts.some(p=>p==="acoustic"||p==="electric"||p==="piano")) {
      return side.toUpperCase()+" 版需要一件吉他或钢琴来演奏旋律。";
    }
  }
  if (band.bpm!=null && (!Number.isInteger(band.bpm)||band.bpm<40||band.bpm>200)) return "速度请填写 40–200 之间的整数。";
  return "";
}
export function describeTake(take:BandTake) {
  return take.parts.map(p=>PART_NAME[p]).join(" · ");
}
