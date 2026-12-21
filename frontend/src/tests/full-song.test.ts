import test from 'node:test';
import assert from 'node:assert/strict';
import {RATE} from '../lib/recording-core';
import {FRAMES} from '../rehearsal/takes';
import {timeline,seedProject,commit,flatten,coverage,windowAt,undo,projectId} from '../rehearsal/project';

const song={id:'test',frames:120*RATE,offset:39*RATE,
  cues:[['verse',37,40.8],['chorus',40.8,46.7],['chorus',47.29,53.79],
  ['chorus',53.79,60.91],['chorus',60.91,66.83],['bridge',67.69,74],['chorus',81,88]]
    .map(([section,start,end])=>({section:String(section),start:Number(start),end:Number(end),text:'test'}))};
const old={pcm:new Float32Array(FRAMES).fill(.14),lines:[true,true,true,true]};
const spans=timeline(song);
test('seed the first chorus at the exact sample offset without filling other lines or changing v4',()=>{
  const raw=old.pcm.slice();raw[2*RATE]=.2;
  const p=seedProject(spans,song.offset,{...old,pcm:raw});
  assert.deepEqual(coverage(p),[false,true,true,true,true,false,false]);
  const pcm=flatten(p,spans,song.frames);
  assert.equal(pcm[41*RATE],Math.fround(.2));
  assert.equal(pcm[39*RATE],0);
  assert.equal(pcm[68*RATE],0);
  assert.equal(pcm[83*RATE],0);
  assert.equal(raw[0],Math.fround(.14));
  assert.notEqual(projectId('a',1),projectId('a',0));
  assert.notEqual(projectId('a',1),projectId('b',1));
});
test('continuous takes keep the same sample clock, immutable undo and exact punch boundaries',()=>{
  const p=seedProject(spans,song.offset,old);
  const w=windowAt(spans,song.frames,0,0);
  const n=commit(p,spans,w,new Float32Array(w.frames).fill(.12),'verse');
  const last=windowAt(spans,song.frames,5,6);
  const final=commit(n,spans,last,new Float32Array(last.frames).fill(.17),'bridge');
  assert(coverage(final).every(Boolean));
  const before=flatten(final,spans,song.frames);
  assert.equal(before[spans[6].left],Math.fround(.17));
  const one=windowAt(spans,song.frames,3,3);
  const newTake=commit(final,spans,one,new Float32Array(one.frames).fill(.1),'new');
  const after=flatten(newTake,spans,song.frames);
  assert.deepEqual(before.slice(0,spans[3].left-1000),after.slice(0,spans[3].left-1000));
  assert.deepEqual(before.slice(spans[3].right+1000),after.slice(spans[3].right+1000));
  assert.deepEqual(flatten(undo(newTake),spans,song.frames),before);
  assert.throws(()=>commit(final,spans,one,new Float32Array(one.frames),'silent'));
  assert.throws(()=>commit(final,spans,one,new Float32Array(3),'cut'));
});
test('missing or incomplete saved chorus cannot mark a whole song as complete',()=>{
  assert(coverage(seedProject(spans,song.offset)).every(x=>!x));
  const some=seedProject(spans,song.offset,{...old,lines:[false,true,false,true]});
  assert.deepEqual(coverage(some),[false,false,true,false,true,false,false]);
});

import {mixTake} from '../rehearsal/takes';
import {recoverChorus} from '../rehearsal/project';
test('a saved, matching fourth-step WAV can recover the vocal, never use the wrong key or version',()=>{
  const music=[131,177].map(f=>Float32Array.from({length:FRAMES},(_,i)=>.1*Math.sin(i*f/RATE)));
  const take={pcm:Float32Array.from({length:FRAMES},(_,i)=>.15*Math.sin(i*220/RATE)),lines:old.lines};
  const mix=mixTake(take,music);
  const found=recoverChorus(mix,music);
  assert(Math.abs(found.pcm[70]-.127*Math.sqrt(2)*Math.sin(70*220/RATE))<.002);
  assert.throws(()=>recoverChorus(mix,music.slice().reverse()));
});
