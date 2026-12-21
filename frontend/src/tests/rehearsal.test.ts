import test from 'node:test';
import assert from 'node:assert/strict';
import { RATE } from '../lib/recording-core';
import { windowFor, replaceTake, mixTake, encodeStereo, FRAMES, draftId } from '../rehearsal/takes';

const cues = [{text:'a',start:1.8,end:7.7},{text:'b',start:8.3,end:14.8},
              {text:'c',start:14.8,end:21.9},{text:'d',start:21.9,end:28}];
const whole=windowFor(cues, null);
test('whole and punch-in capture preserve adjacent phrases and keep an unmodified copy',()=>{
  assert.equal(whole.frames,30*RATE);
  const first=replaceTake(undefined,whole,new Float32Array(FRAMES).fill(.13),cues.length);
  const punch=windowFor(cues,1);
  assert.ok(punch.from < 8*RATE);
  const second=replaceTake(first,punch,new Float32Array(punch.frames).fill(.4),cues.length);
  assert.deepEqual(second.lines,[true,true,true,true]);
  assert.deepEqual(second.pcm.subarray(0,8*RATE),first.pcm.subarray(0,8*RATE));
  assert.deepEqual(second.pcm.subarray(14.8*RATE),first.pcm.subarray(14.8*RATE));
  assert.ok(second.pcm[11*RATE]>.39 && first.pcm[11*RATE]<.14);
  assert.throws(()=>replaceTake(first,whole,new Float32Array(FRAMES),cues.length));
  assert.throws(()=>replaceTake(first,punch,new Float32Array(1400).fill(.1),cues.length));
});
test('empty phrases contain music alone, export is stereo 24-bit WAV with exact sample count',()=>{
  const last=windowFor(cues,3);
  const take=replaceTake(undefined,last,new Float32Array(last.frames).fill(.08),cues.length);
  assert.deepEqual(take.lines,[false,false,false,true]);
  const bed=[new Float32Array(FRAMES).fill(.15),new Float32Array(FRAMES).fill(-.15)];
  const mix=mixTake(take,bed);
  assert.equal(mix[0][RATE],-mix[1][RATE]);
  assert.ok(mix[0][RATE*25] > mix[0][RATE]);
  const wav=encodeStereo(mix);
  const view=new DataView(wav);
  assert.equal(view.getUint16(22,true),2);
  assert.equal(view.getUint16(34,true),24);
  assert.equal(view.getUint32(24,true),44100);
  assert.equal(view.getUint32(40,true),30*RATE*6);
  assert.equal(wav.byteLength,44+30*RATE*6);
});
test('different arrangements and transpositions never overwrite each other',()=>{
  assert.equal(new Set(['A','B'].flatMap(k=>[-6,0,6].map(p=>draftId(k,p)))).size,6);
});
