export type ListenMode = 'full' | 'instrumental' | 'cue';
export function modeGains(mode: ListenMode): [number, number] { return [mode === 'instrumental' ? 0 : mode === 'cue' ? .2 : 1, 1]; }
export function clampPitch(value: number) { return Number.isFinite(value) ? Math.min(6, Math.max(-6, Math.round(value))) : 0; }
export function clampTime(value: number, duration: number) { return Number.isFinite(value) ? Math.min(duration, Math.max(0, value)) : 0; }
export function formatClock(value: number) { const seconds=Math.max(0,Math.floor(value)); return `${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,'0')}`; }
export function waveformPeaks(samples: Float32Array, count=2400): number[] {
  const length=Math.min(count,samples.length); const peaks:number[]=[];
  for(let i=0;i<length;i++) { let peak=0; for(let j=Math.floor(i*samples.length/length);j<Math.floor((i+1)*samples.length/length);j++) if(Math.abs(samples[j])>Math.abs(peak)) peak=samples[j]; peaks.push(peak); }
  return peaks;
}
export function currentLine(lines: {line_id:string;start_time_sec:number;end_time_sec:number}[], time:number): string|null {
  return lines.find(line=>time>=line.start_time_sec && time<line.end_time_sec)?.line_id ?? null;
}
