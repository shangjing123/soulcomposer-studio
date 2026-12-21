import { api } from "./api-client";
import type { MelodyPlayback } from "@/types/studio";

export type Instrument = MelodyPlayback["instrument"];

// Two short original piano phrases. Analyse the audio through the same path as a recording.
export async function exampleFile(rising: boolean, signal: AbortSignal) {
  const phrase = rising ? [50,54,57,54,59,62,57,61,59,62] : [55,59,57,55,59,62,60,59,57,55];
  const timing = [
    [.08,.85], [.89,1.24], [1.29,1.71], [1.74,2.86],
    [3.37,3.77], [3.80,4.94], [4.99,5.4], [5.45,6.36],
    [6.94,7.73], [7.80,9.93]
  ];
  const notes = timing.map(([start_sec,end_sec],i)=>({midi:phrase[i],start_sec,end_sec}));
  const piano = await api.playMelody({instrument:"piano", duration_sec:10, notes}, signal);
  return new File([piano],"example.wav",{type:"audio/wav"});
}
