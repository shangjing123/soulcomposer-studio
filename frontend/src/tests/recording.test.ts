import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { alignSamples, assemble, segments, splitTake, draftIdentity, measureDelay, releaseStreamOnCancel, validateTimings, secureUuid } from '../lib/recording-core';
import { encodeMonoWav } from '../lib/audio-processing';

test('positive delay uses recorded tail and negative delay inserts silence after count-in',()=>{
  const raw=Float32Array.of(9,9,1,2,3,4,5,6);
  assert.deepEqual([...alignSamples(raw,2,2,4,1000)],[3,4,5,6]);
  assert.deepEqual([...alignSamples(raw.subarray(2),0,-2,4,1000)],[0,0,1,2]);
  assert.deepEqual([...alignSamples(raw,2,-2,4,1000)],[0,0,1,2]);
});
test('retakes retain frame positions, crossfade the overlapping handle and reject incomplete coverage',()=>{
  const spans=segments(32,10);
  assert.deepEqual(spans,[{start:0,frames:300},{start:300,frames:20}]);
  const source=Float32Array.from({length:320},(_,i)=>i/320);
  const pieces=splitTake(source,spans,3);
  assert.deepEqual(assemble(pieces,spans,3),source);
  assert.throws(()=>assemble([pieces[0]],spans,3));
  const edited=assemble([new Float32Array(303).fill(1),new Float32Array(20)],spans,3);
  assert.ok(edited[300]>edited[301] && edited[301]>edited[302]);assert.equal(edited[303],0);assert.equal(edited.length,320);
});
const identity={project:'a',native:'native.wav',bed:'bed.wav',version:'ver_b',pitch:2,key:'A major',mode:'chorus_30s',start:4,duration:30,lyrics:[['id','hello']]};
test('draft requires the same project, selected recording pitch, native and prepared backing, window and lyric text',()=>{
  for(const changed of [{project:'b'},{native:'other'},{bed:'alt'},{pitch:3},{key:'F major'},{mode:'full_song'},{start:4.001},{duration:29.9},{lyrics:[['id','bye']]}])
    assert.notEqual(draftIdentity(identity),draftIdentity({...identity,...changed}));
});
test('signed delay measurement needs three coherent, audible observations',()=>{
  const rate=8000, clicks=[.1,.43,.81];
  const probe=Float32Array.from({length:128},(_,i)=>Math.sin(i*.4+i*i*.004)*Math.sin(Math.PI*i/128));
  const pcm=new Float32Array(12000);
  for(const t of clicks) probe.forEach((s,i)=>{pcm[Math.round((t+.073)*rate)+i]=-.4*s;});
  const hit=measureDelay(pcm,probe,rate,clicks,.25); assert.ok(hit);assert.equal(hit.offsetMs,73);
  assert.equal(measureDelay(new Float32Array(12000),probe,rate,clicks,.25),null);
  pcm.fill(0,Math.round(.87*rate));assert.equal(measureDelay(pcm,probe,rate,clicks,.25),null);
});
test('mono WAV serializes independent PCM endpoints little-endian and 44100 Hz',()=>{
  const data=new DataView(encodeMonoWav(Float32Array.of(-1,0,.5,1)));
  assert.equal(data.getUint16(22,true),1);assert.equal(data.getUint32(24,true),44100);
  assert.deepEqual([44,46,48,50].map(i=>data.getInt16(i,true)),[-32768,0,16384,32767]);
});
test('late permission and exceptions stop every acquired track',async()=>{
  const ac=new AbortController();let stops=0;const fake={getTracks:()=>[{stop(){stops++;}},{stop(){stops++;}}]};
  let provide!:(s:typeof fake)=>void;
  const late=releaseStreamOnCancel(new Promise<typeof fake>(r=>provide=r),ac.signal,async()=>1);
  ac.abort();provide(fake);await assert.rejects(late);assert.equal(stops,2);
  await assert.rejects(releaseStreamOnCancel(Promise.resolve(fake),new AbortController().signal,async()=>{throw Error('device ended');}));assert.equal(stops,4);
});
test('insecure-LAN UUID uses secure random bytes with RFC version/variant',()=>{
  const uuid=secureUuid({getRandomValues:<T extends ArrayBufferView|null>(a:T)=>{(a as Uint8Array).fill(255);return a;}});
  assert.equal(uuid,'ffffffff-ffff-4fff-bfff-ffffffffffff');
});
test('manual timing is complete, strictly ordered at millisecond precision, before audio end',()=>{
  assert.deepEqual(validateTimings(['a','b'],['0','2.123'],3),[{line_id:'a',start_sec:0},{line_id:'b',start_sec:2.123}]);
  for(const times of [['','1'],['1','1.0004'],['1','3'],['1'],['-1','2']])assert.throws(()=>validateTimings(['a','b'],times,3));
});
test('worklet captures exactly scheduled mono frames, posts done once, never writes mic to output',()=>{
  const packets:{pcm?:Float32Array;done?:boolean}[]=[];
  let processor!:new(o:unknown)=>{process:(i:Float32Array[][],o:Float32Array[][])=>boolean};
  const env={currentFrame:0,AudioWorkletProcessor:class{port={postMessage:(p:typeof packets[number])=>packets.push(p)}},registerProcessor:(_:string,p:typeof processor)=>{processor=p;}};
  runInNewContext(readFileSync('public/worklets/recording-pcm.js','utf8'),env);
  const p=new processor({processorOptions:{startFrame:2,endFrame:6}});
  for(const start of [0,4,8]){env.currentFrame=start;const output=new Float32Array(4);p.process([[Float32Array.of(start,start+1,start+2,start+3)]],[[output]]);assert.deepEqual([...output],[0,0,0,0]);}
  assert.deepEqual(packets.flatMap(p=>p.pcm?[...p.pcm]:[]),[2,3,4,5]);assert.equal(packets.filter(p=>p.done).length,1);
});
import { hardwareKey } from '../lib/recording-audio';
test('reloading the same microphone retains a take across new document-scoped group IDs',()=>{
  const track=(groupId:string,id='mic-1')=>({label:'Built-in input',getSettings:()=>({deviceId:id,groupId,sampleRate:44100,channelCount:1})}) as MediaStreamTrack;
  assert.equal(hardwareKey(track('doc-A')),hardwareKey(track('doc-B')));
  assert.notEqual(hardwareKey(track('doc-A')),hardwareKey(track('doc-B','mic-2')));
});
import { importWindow } from '../lib/recording-audio';
test('file coverage after +5000 ms accepts 35 s or a 250 ms shortfall, rejects 30 s and one frame beyond tolerance',async()=>{
  const rate=44100,target=30*rate;let frames=0;
  const original=Object.getOwnPropertyDescriptor(globalThis,'AudioContext');
  Object.defineProperty(globalThis,'AudioContext',{configurable:true,value:class{
    state='running';async close(){this.state='closed';}
    async decodeAudioData(){const pcm=new Float32Array(frames).fill(.25);return {numberOfChannels:1,length:frames,duration:frames/rate,getChannelData:()=>pcm};}
  }});
  try{
    const upload=()=>importWindow(new File([encodeMonoWav(new Float32Array(1))],'fixture.wav'),target,0,5000,new AbortController().signal);
    frames=30*rate;await assert.rejects(upload());
    frames=35*rate;const exact=await upload();assert.equal(exact.length,target);assert.equal(exact[target-1],.25);
    frames=35*rate-rate/4;const allowed=await upload();assert.equal(allowed[target-rate/4-1],.25);assert.equal(allowed[target-rate/4],0);
    frames--;await assert.rejects(upload());
  }finally{if(original)Object.defineProperty(globalThis,'AudioContext',original);else Reflect.deleteProperty(globalThis,'AudioContext');}
});
