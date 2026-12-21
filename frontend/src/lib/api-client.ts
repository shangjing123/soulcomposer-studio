import type { ReferenceOptions, InspirationInput, MixVocalConflict, PrepareRecordingRequest, LyricTimingRequest, DemoPreview, PersonaBlueprint, HookRequest, ExpandRequest, ExportRequest, ExportResult, TaskReceipt, TaskState, ProjectDetail, HummingMetadata } from "@/types/studio";
import type { LyricRequest, ReplaceLyricRequest, LyricAlternativesResponse, SelectCoverRequest, RedrawCoverRequest } from '@/types/studio';
import type { CheckedText, ChangeRequest, SongRequest, SongSketch, ListenRequest, MelodyPlayback, SuggestTimingRequest, SuggestedTiming } from '@/types/studio';

export class ApiError extends Error {
  constructor(message: string, public status: number, public recordingConflict?: NonNullable<MixVocalConflict['code']>) { super(message); }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v1${path}`, init);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const proof=path==='/studio/mix-vocal'&&response.status===409&&data?.code==='unreserved_superseded_revision'?'unreserved_superseded_revision':undefined;
    throw new ApiError(typeof data?.detail === "string" ? data.detail : `请求失败（${response.status}）`, response.status, proof);
  }
  return data as T;
}

function post<T>(path: string, data: unknown, signal?: AbortSignal) {
  return request<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data), signal });
}

export const api = {
  health: (signal?: AbortSignal) => request<{creation_mode:'mock'|'acestep'|'gemini'|'missing_key', capabilities?: {band_settings?:boolean, performance_settings?:boolean}}>('/health', {signal,cache:'no-store'}),
  suggestTiming: (data:SuggestTimingRequest, signal:AbortSignal) => post<SuggestedTiming>('/studio/suggest-timing',data,signal),
  demo: () => request<DemoPreview>("/demo"),
  writer: (ticket:string,signal:AbortSignal) => request<{gemini:boolean}>("/inspiration/writer-status",
    {headers:{"X-Studio-Pass":ticket},signal,cache:"no-store"}),
  writeSong: (data:SongRequest,ticket:string,signal:AbortSignal) => request<SongSketch>("/inspiration/write-song",{
    method:"POST",headers:{"Content-Type":"application/json",...((data.engine==="claude"||data.engine==="deepseek")?{"X-Arrangement-Pass":ticket.slice(7)}:{"X-Studio-Pass":ticket})},
    body:JSON.stringify(data),signal,cache:"no-store"
  }),
  checkLine: (data:ChangeRequest) => post<CheckedText>("/inspiration/check-line",data),
  playSong: async (data:ListenRequest,signal:AbortSignal) => {
    const response=await fetch("/api/v1/inspiration/play-song",{
      method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data),signal,cache:"no-store"
    });
    if(!response.ok||!response.headers.get("content-type")?.startsWith("audio/wav"))throw new Error("试听失败");
    return response.blob();
  },
  playMelody: async (score: MelodyPlayback, signal: AbortSignal) => {
    const response = await fetch("/api/v1/inspiration/play-melody", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(score), signal, cache: "no-store"
    });
    if (!response.ok || !response.headers.get("content-type")?.startsWith("audio/wav")) {
      throw new ApiError("乐器采样暂不可用", response.status);
    }
    const wav = await response.blob();
    if (wav.size <= 44) throw new Error("琴音文件不完整");
    return wav;
  },
  references: (data: Omit<InspirationInput, "text_fragments" | "reference_title">, signal: AbortSignal, focus="") =>
    post<ReferenceOptions>("/inspiration/reference-options"+(focus?"?focus="+encodeURIComponent(focus):""), data, signal),
  synthesize: (data: FormData, signal?: AbortSignal) => request<PersonaBlueprint>("/inspiration/synthesize", { method: "POST", body: data, signal }),
  analyzeHumming: (file: File, signal?: AbortSignal) => { const data = new FormData(); data.set("humming_audio", file); return request<HummingMetadata>("/inspiration/analyze-humming", { method: "POST", body: data, signal }); },
  project: (id: string, signal?: AbortSignal) => request<ProjectDetail>(`/projects/${encodeURIComponent(id)}`, { signal }),
  generateHooks: (data: HookRequest, signal?: AbortSignal) => post<TaskReceipt>("/studio/generate-hook-demos", data, signal),
  expand: (data: ExpandRequest, signal?: AbortSignal) => post<TaskReceipt>("/studio/expand-full-song", data, signal),
  prepareRecording:(data:PrepareRecordingRequest,signal?:AbortSignal)=>post<TaskReceipt>('/studio/prepare-recording',data,signal),
  mixVocal:(data:FormData,signal?:AbortSignal)=>request<TaskReceipt>('/studio/mix-vocal',{method:'POST',body:data,signal}),
  saveTiming:(data:LyricTimingRequest,signal?:AbortSignal)=>post<ProjectDetail>('/studio/lyric-timing',data,signal),
  exportBundle: (data: ExportRequest,signal?:AbortSignal) => post<ExportResult>("/release/export-bundle", data,signal),
  task: (id: string, signal?: AbortSignal) => request<TaskState>(`/tasks/${encodeURIComponent(id)}`, { signal }),
  lyricAlternatives: (data:LyricRequest,signal?:AbortSignal)=>post<LyricAlternativesResponse>('/studio/lyric-alternatives',data,signal),
  replaceLyric: (data:ReplaceLyricRequest,signal?:AbortSignal)=>post<ProjectDetail>('/studio/replace-lyric',data,signal),
  selectCover: (data:SelectCoverRequest,signal?:AbortSignal)=>post<ProjectDetail>('/studio/select-cover',data,signal),
  redrawCover: (data:RedrawCoverRequest,signal?:AbortSignal)=>post<TaskReceipt>('/studio/redraw-cover',data,signal),
};

export async function waitForTask(id: string, options: { signal?: AbortSignal; onProgress?: (state: TaskState) => void; timeoutMs?: number } = {}) {
  const deadline = Date.now() + (options.timeoutMs ?? 600_000);
  while (Date.now() < deadline) {
    options.signal?.throwIfAborted();
    const task = await api.task(id, options.signal);
    options.onProgress?.(task);
    if (task.status === "COMPLETED") return task.result;
    if (task.status === "FAILED") throw new Error(task.error || "生成失败，请重新尝试");
    await new Promise<void>((resolve, reject) => {
      const cleanup = () => options.signal?.removeEventListener("abort", onAbort);
      const timer = setTimeout(() => { cleanup(); resolve(); }, task.kind==="hooks" ? 250 : 800);
      const onAbort = () => { clearTimeout(timer); cleanup(); reject(options.signal?.reason ?? new Error("已取消等待")); };
      options.signal?.addEventListener("abort", onAbort, { once: true });
      if (options.signal?.aborted) onAbort();
    });
  }
  throw new Error("等待超时；生成可能仍在后台进行，请稍后检查项目");
}
