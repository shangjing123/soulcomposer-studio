export function hummingDurationError(seconds: number): string | null {
  return !Number.isFinite(seconds) || seconds < 8 || seconds > 15 ? "请录制或上传 8–15 秒的哼唱片段。" : null;
}

export function encodeMonoWav(samples: Float32Array, sampleRate = 44100): ArrayBuffer {
  if (samples.some(s => !Number.isFinite(s))) throw new Error("音频包含无效采样。");
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const text = (offset: number, value: string) => { for (let i = 0; i < value.length; i++) view.setUint8(offset+i, value.charCodeAt(i)); };
  text(0, "RIFF"); view.setUint32(4, 36+samples.length*2, true); text(8, "WAVE"); text(12, "fmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true); view.setUint32(28, sampleRate*2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, samples.length*2, true);
  samples.forEach((s, i) => { const v = Math.min(1, Math.max(-1, s)); view.setInt16(44+i*2, Math.round(v*(v < 0 ? 32768 : 32767)), true); });
  return buffer;
}

const RATE = 44100;
export const AUDIO_TYPES = "audio/mp4,audio/x-m4a,audio/mpeg,audio/wav,audio/x-wav,audio/aac,audio/ogg,audio/webm,audio/flac,.m4a,.wav,.mp3,.flac,.aac,.amr,.ogg,.caf";

export async function verifyAudioFile(file: File) {
  if (/\.(mov|mp4|m4v|mkv|avi|3gp|mpg|mpeg)$/i.test(file.name) ||
      (file.type.startsWith("video/") && !/\.webm$/i.test(file.name))) {
    throw new Error("不支持视频，请选择纯音频录音。");
  }
  const bytes = new Uint8Array(await file.slice(0, 16).arrayBuffer());
  const head = String.fromCharCode(...bytes);
  if (head.slice(4,8) === "ftyp" || head.startsWith("\x1a\x45\xdf\xa3")) {
    const {verifyAudioContainer} = await import("./mobile-track");
    await verifyAudioContainer(file);
    return;
  }
  if (head.startsWith("RIFF") && head.slice(8,12) === "WAVE") return;
  if (/^(ID3|OggS|fLaC|#!AMR|caff)/.test(head) || (bytes[0] === 255 && (bytes[1] & 224) === 224)) return;
  throw new Error("无法识别录音格式，请重新导出为 M4A、MP3 或 WAV。");
}

// Only reached after a separate, explicit choice to send the source for conversion.
export async function convertOnComputer(audio: Blob, signal: AbortSignal) {
  const form = new FormData();
  form.set("audio", audio, "take.audio");
  const result = await fetch("/api/v1/inspiration/decode-audio", {method: "POST", body: form, signal});
  if (!result.ok) {
    const error = await result.json().catch(() => null);
    throw new Error(error?.detail || "转换失败，请导出 M4A 或 WAV 后再试。");
  }
  return result.blob();
}

export class UnsupportedCodec extends Error {}

export async function readHumming(blob: Blob, signal: AbortSignal): Promise<Float32Array> {
  if (!blob.size) throw new Error("录音文件为空，请重新选择。");
  if (blob.size > 20*1024**2) throw new Error("音频不能超过 20 MB，请先截取一段录音。");
  if (blob instanceof File) await verifyAudioFile(blob);
  signal.throwIfAborted();
  const buffer = await blob.arrayBuffer();
  let audio: AudioBuffer;
  try {
    audio = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(buffer);
  } catch {
    throw new UnsupportedCodec("此浏览器无法解码。可换用 M4A 或 WAV，也可以让电脑转换。");
  }
  signal.throwIfAborted();
  if (audio.duration < 8) throw new Error("录音不足 8 秒，请选择 8–15 秒或更长的录音。");
  if (audio.duration > 300) throw new Error("录音超过 5 分钟，请先在录音机里裁短。");
  if (audio.numberOfChannels === 1) return audio.getChannelData(0);
  const samples = new Float32Array(audio.length);
  for (let channel=0; channel<audio.numberOfChannels; channel++) {
    const data = audio.getChannelData(channel);
    for (let i=0; i<data.length; i++) samples[i] += data[i] / audio.numberOfChannels;
  }
  return samples;
}

export function excerptWav(samples: Float32Array, start: number, seconds: number) {
  const frames = Math.round(seconds*RATE);
  const offset = Math.round(start*RATE);
  if (hummingDurationError(seconds) || !Number.isFinite(start) || offset < 0 || offset+frames > samples.length) {
    throw new Error("请在录音范围内选择 8–15 秒。");
  }
  return new File([encodeMonoWav(samples.subarray(offset, offset+frames))], "humming.wav", {type:"audio/wav"});
}
