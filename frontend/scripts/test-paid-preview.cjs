const test = require('node:test');
const assert = require('node:assert/strict');
const openHookPage = require('./offline-hook-page.cjs');

for (const engine of ['lyria','acestep']) test(engine+' B preview keeps B instrumentation, selection and playhead when A arrives',async t=>{
  const {page,action,state,errors}=await openHookPage(t,engine);
  await action('播放试听版本 B').waitFor();
  assert.equal(await action('播放试听版本 A').count(),0);
  assert.equal(await action('选择版本 B').isDisabled(),true);
  assert.match(await page.locator('.hook-title').innerText(),/label ver_b[\s\S]*电吉他.*架子鼓/);
  assert.match(await page.locator('.generation-status').innerText(),/B 版可以先听/);
  await action('播放试听版本 B').click();
  const b=page.getByLabel('试听版本 B',{exact:true});
  await page.waitForFunction(()=>document.querySelector('[aria-label="试听版本 B"]').currentTime>.2);
  const before=await b.evaluate(a=>a.currentTime);
  state.phase='complete';
  await action('同位置切换到 A').waitFor();
  assert.ok(await b.evaluate(a=>!a.paused && a.currentTime>0));
  await action('同位置切换到 A').click();
  assert.ok(await b.evaluate(a=>a.paused));
  const a=page.getByLabel('试听版本 A',{exact:true});
  await page.waitForFunction(()=>document.querySelector('[aria-label="试听版本 A"]').readyState>=2);
  assert.ok(await a.evaluate((a,t)=>!a.paused && a.currentTime>=t,before));
  await action('选择版本 B').click();
  assert.equal(await page.locator('.hook-option.chosen .side-letter').innerText(),'B');
  assert.deepEqual(errors,[]);
});
