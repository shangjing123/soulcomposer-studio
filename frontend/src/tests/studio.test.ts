import test from 'node:test';
import assert from 'node:assert/strict';
import { modeGains, clampPitch, clampTime, waveformPeaks, currentLine, formatClock } from '../lib/studio-utils';

test('monitor modes preserve instrumental while reducing guide', () => {
  assert.deepEqual(modeGains('full'), [1,1]);
  assert.deepEqual(modeGains('instrumental'), [0,1]);
  assert.deepEqual(modeGains('cue'), [.2,1]);
  assert.equal(clampPitch(-9), -6); assert.equal(clampPitch(8), 6); assert.equal(clampPitch(2.2), 2);
  assert.equal(clampPitch(NaN), 0); assert.equal(clampTime(-1,180), 0); assert.equal(clampTime(200,180),180);
  assert.equal(formatClock(72.9), '1:12');
});

test('peaks are sampled from audio and line selection respects gaps and ends', () => {
  assert.deepEqual(waveformPeaks(new Float32Array([0,.25,-.8,0,0,.4]),3).map(n=>Math.round(n*100)),[25,-80,40]);
  const lines=[{line_id:'a',start_time_sec:5,end_time_sec:10},{line_id:'b',start_time_sec:15,end_time_sec:20}];
  assert.equal(currentLine(lines,3), null); assert.equal(currentLine(lines,9), 'a'); assert.equal(currentLine(lines,11), null);
  assert.equal(currentLine(lines,15), 'b'); assert.equal(currentLine(lines,20), null);
});
