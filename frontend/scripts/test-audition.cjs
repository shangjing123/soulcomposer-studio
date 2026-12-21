const test = require('node:test');
const assert = require('node:assert/strict');
const openHookPage = require('./offline-hook-page.cjs');

test('instrumental scores follow live positions, seek lines and keep time across A/B',async t=>{
  const {page,action,state,errors}=await openHookPage(t,'acestep');
  const score=page.locator('.hook-lyrics');
  await action('播放试听版本 B').waitFor();
  assert.equal(await score.getAttribute('data-take-id'),'ver_b');
  assert.equal(await score.locator('.cue-line').count(),4);
  const b=page.getByLabel('试听版本 B',{exact:true});
  const a=page.getByLabel('试听版本 A',{exact:true});
  const hit=await action('播放试听版本 B').boundingBox();
  assert.ok(hit.width>=44 && hit.height>=44);
  await score.locator('.cue-line').nth(1).click();
  await score.locator('[data-line-id="line1"][aria-current="true"]').waitFor();
  assert.ok(await b.evaluate(el=>!el.paused && el.currentTime>=9 && el.currentTime<10));
  state.phase='complete';
  await action('同位置切换到 A').waitFor();
  assert.equal(await score.getAttribute('data-take-id'),'ver_b');
  await b.evaluate(el=>{el.currentTime=14.5});
  await action('同位置切换到 A').click();
  await page.locator('.hook-lyrics[data-take-id="ver_a"] [data-line-id="line2"][aria-current="true"]').waitFor();
  assert.ok(await b.evaluate(el=>el.paused));
  assert.ok(await a.evaluate(el=>!el.paused && el.currentTime>=14.5 && el.currentTime<16));
  await action('播放试听版本 B').click();
  await page.locator('.hook-lyrics[data-take-id="ver_b"] [data-line-id="line1"][aria-current="true"]').waitFor();
  await score.locator('[data-line-id="line2"][aria-current="true"]').waitFor();
  await score.locator('.cue-line').last().click();
  await score.locator('[data-line-id="line3"][aria-current="true"]').waitFor();
  assert.ok(await b.evaluate(el=>el.currentTime>=23));
  await page.waitForFunction(()=>document.querySelector('.cue-sheet').scrollTop>0);
  assert.ok(await page.locator('.hook-dialog').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  await action('改词再编').click();
  await page.locator('#text-fragments').waitFor();
  assert.match(await page.locator('#text-fragments').inputValue(), /路边的灯渐渐亮了\n你问我还想去哪里/);
  assert.deepEqual(errors,[]);
});

test('legacy projects offer rearrangement without inventing vocal status or timing',async t=>{
  const {page,action,errors}=await openHookPage(t,'acestep','historical');
  await action('按原设置重新编曲').waitFor();
  assert.match(await page.locator('.history-hook').innerText(),/历史试听/);
  assert.doesNotMatch(await page.locator('.hook-dialog').innerText(),/器乐编曲/);
  assert.equal(await page.locator('.cue-line').count(),0);
  assert.equal(await page.locator('.cue-text').count(),4);
  await action('按原设置重新编曲').click();
  await page.locator('.mix-sheet').waitFor();
  assert.equal(await page.getByLabel('调性',{exact:true}).inputValue(),'C Major');
  assert.deepEqual(errors,[]);
});

for(const engine of ['lyria','acestep']) test(engine+' ignores obsolete first-pass vocals and displays only scored music',async t=>{
  const {page,state,mediaRequests,errors}=await openHookPage(t,engine,'audition');
  await page.locator('.generation-status progress[value="20"]').waitFor();
  assert.equal(await page.locator('.hook-dialog audio').count(),0);
  assert.doesNotMatch(await page.locator('.hook-dialog').innerText(),/试唱|咬字|演唱/);
  assert.doesNotMatch(await page.locator('body').innerText(),/0\.08 美元/);
  state.phase='complete';
  await page.getByRole('button',{name:/选版与编辑/}).click();
  await page.locator('.hook-option').first().waitFor();
  assert.ok(mediaRequests.every(path=>!path.includes('audition')));
  assert.equal(await page.locator('.hook-option audio').count(),2);
  assert.deepEqual(errors,[]);
});
