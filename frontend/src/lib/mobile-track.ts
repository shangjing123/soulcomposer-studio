import { Input, BlobSource, MP4, QTFF, WEBM, MATROSKA } from "mediabunny";

// Container metadata is inspected locally, including for files with a misleading extension.
export async function verifyAudioContainer(blob: Blob) {
  const input = new Input({ source: new BlobSource(blob), formats: [QTFF, MP4, WEBM, MATROSKA] });
  try {
    if ((await input.getVideoTracks()).length) throw new Error("检测到视频画面，请选择纯音频录音。");
    if (!await input.getPrimaryAudioTrack()) throw new Error("文件中没有音轨，请重新导出录音。");
  } finally {
    input.dispose();
  }
}
