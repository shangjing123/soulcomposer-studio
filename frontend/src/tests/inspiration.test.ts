import { test } from "node:test";
import assert from "node:assert/strict";
import { activeCategoryCount, emptyDraft, EXAMPLES, imageryWords } from "../lib/inspiration";
import { encodeMonoWav, hummingDurationError, excerptWav, verifyAudioFile } from "../lib/audio-processing";
import { isBluetoothLabel } from "../lib/device-audio-check";

test("categories count meaningful values rather than artist fields", () => {
  assert.equal(activeCategoryCount(emptyDraft(), false), 0);
  const value = { ...emptyDraft(), expression_artist: "李宗盛", timbre_artist: "莫文蔚", text_fragments: "  " };
  assert.equal(activeCategoryCount(value, false), 1);
  assert.equal(activeCategoryCount({ ...value, genre: "城市民谣" }, false), 2);
  assert.equal(activeCategoryCount({ ...value, moods: [" "] }, false), 1);
  assert.equal(activeCategoryCount({ ...value, text_fragments: "夜晚" }, true), 3);
});
test("three examples can activate creation and preserve exact imagery", () => {
  assert.equal(EXAMPLES.length, 3);
  for (const e of EXAMPLES) assert.ok(activeCategoryCount(e.draft, false) >= 2);
  assert.deepEqual(imageryWords("末班车，没寄出的信。末班车"), ["末班车", "没寄出的信"]);
});
test("WAV encoder writes actual mono PCM with clipping", () => {
  const buffer = encodeMonoWav(new Float32Array([-2, 0, 2]), 44100);
  const view = new DataView(buffer);
  assert.equal(new TextDecoder().decode(buffer.slice(0, 4)), "RIFF");
  assert.equal(view.getUint32(24, true), 44100);
  assert.equal(view.getUint16(22, true), 1);
  assert.equal(view.getUint16(34, true), 16);
  assert.equal(view.getInt16(44, true), -32768);
  assert.equal(view.getInt16(48, true), 32767);
  assert.throws(() => encodeMonoWav(new Float32Array([NaN])));
});
test("humming length and hardware hints have explicit boundaries", () => {
  for (const length of [8, 10, 15]) assert.equal(hummingDurationError(length), null);
  for (const length of [0, 7.99, 15.01, NaN]) assert.ok(hummingDurationError(length));
  assert.equal(isBluetoothLabel("AirPods Pro"), true);
  assert.equal(isBluetoothLabel("USB microphone"), false);
  assert.equal(isBluetoothLabel(""), false);
});
test("only the chosen frames are encoded, without original metadata", async ()=>{
  const rate=44100;
  const input=new Float32Array(20*rate).fill(-1);
  input.fill(.5,10*rate);
  const file=excerptWav(input,10,10);
  assert.equal(file.type,"audio/wav");
  assert.equal(file.name,"humming.wav");
  assert.equal(file.size,44+10*rate*2);
  const view=new DataView(await file.arrayBuffer());
  assert.equal(view.getInt16(44,true),16384);
  assert.equal(view.getInt16(file.size-2,true),16384);
  await verifyAudioFile(file);
  for(const [start,length] of [[0,7],[0,16],[-1,8],[8,13],[NaN,8]]) {
    assert.throws(()=>excerptWav(input,start,length));
  }
});
test("file import rejects movies and arbitrary bytes before upload",async ()=>{
  await assert.rejects(verifyAudioFile(new File(["x"],"a.MOV")),/视频/);
  await assert.rejects(verifyAudioFile(new File(["x"],"a.wav",{type:"video/mp4"})),/视频/);
  await assert.rejects(verifyAudioFile(new File(["junk"],"a.m4a")),/无法识别/);
});
