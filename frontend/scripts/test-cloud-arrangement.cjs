const test=require('node:test');
const assert=require('node:assert/strict');
const openHookPage=require('./offline-hook-page.cjs');

test('opening an unfinished Gemini project never purchases music, even on re-open',async t=>{
  const {page,action,errors,posts}=await openHookPage(t,'lyria','draft',{
    cloud:true,allowGeneration:true,stayHome:true,sources:['lyria-4','lyria-4']});
  const note=page.locator('.service-note');
  await note.waitFor();
  assert.match(await note.innerText(),/Gemini.*Lyria 4.*两版各 0\.10 美元.*文字费用.*共用.*主旋律.*纯器乐参考.*不上传哼唱原声.*不加入歌声/);
  assert.equal(await page.locator('dialog[open]').count(),0);
  assert.equal(await page.locator('audio').evaluateAll(list=>list.filter(a=>!a.paused).length),0);
  await action('继续上次创作 →').click();
  await action('生成两版试听').waitFor();
  assert.match(await page.locator('.hook-dialog').innerText(),/各 0\.10 美元/);
  await action('收起试听窗口').click();
  await action('查看创作蓝图 →').click();
  assert.deepEqual(posts,[]);
  await action('生成两版试听').click();
  await action('选版与编辑 →').click();
  await action('播放试听版本 B').waitFor();
  assert.deepEqual(posts,['/api/v1/studio/generate-hook-demos']);
  assert.deepEqual(errors,[]);
});

test('cloud A and local B retain their actual sources, lyrics and chord across re-open',async t=>{
  const {page,action,errors,posts}=await openHookPage(t,'lyria','complete',{cloud:true,sources:['lyria-4','ace-step']});
  await action('播放试听版本 A').waitFor();
  const sources=page.locator('.arrangement-source');
  assert.deepEqual(await sources.allTextContents(),['云端编曲 · Lyria 4','本机模型 · ACE-Step']);
  const a=page.getByLabel('试听版本 A',{exact:true});
  await page.locator('.cue-line').nth(1).click();
  await page.locator('.cue-line[aria-current=true] mark').waitFor();
  await page.locator('.score-chord').waitFor();
  const at=await a.evaluate(e=>e.currentTime);
  assert.ok(at>=7);
  await action('收起试听窗口').click();
  await page.waitForFunction(()=>document.querySelector('audio[aria-label="试听版本 A"]').paused);
  await action('选版与编辑 →').click();
  assert.ok(await a.evaluate((e,t)=>e.paused && e.currentTime>=t,at));
  await action('同位置切换到 B').click();
  await page.locator('.hook-lyrics[data-take-id=ver_b] .score-chord').waitFor();
  assert.ok(await page.getByLabel('试听版本 B',{exact:true}).evaluate((e,t)=>!e.paused && e.currentTime>=t,at));
  await page.setViewportSize({width:335,height:720});
  assert.ok(await page.locator('.hook-dialog').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  assert.ok(await sources.evaluateAll(list=>list.every(s=>{
    const label=s.getBoundingClientRect();
    const button=s.closest('article').querySelector('.version-choice').getBoundingClientRect();
    return label.right<=button.left || label.top>=button.bottom;
  })));
  await action('暂停试听版本 B').click();
  assert.deepEqual(posts,[]);
  assert.deepEqual(errors,[]);
});

test('legacy capabilities do not promise cloud rendering or infer a source',async t=>{
  const {page,action,posts,errors}=await openHookPage(t,'lyria','complete',{sources:['sample',null]});
  await action('播放试听版本 A').waitFor();
  assert.doesNotMatch(await page.locator('.service-note').innerText(),/Lyria 4|0\.10 美元|纯器乐参考/);
  assert.deepEqual(await page.locator('.arrangement-source').allTextContents(),['本地采样']);
  assert.deepEqual(posts,[]);
  assert.deepEqual(errors,[]);
});

test('saved project from a different mode remains playable with its original source',async t=>{
  const {page,action,errors,posts}=await openHookPage(t,'acestep','complete',{
    service:'gemini',cloud:true,sources:['ace-step','sample']});
  await action('播放试听版本 B').click();
  await action('暂停试听版本 B').waitFor();
  assert.deepEqual(await page.locator('.arrangement-source').allTextContents(),['本机模型 · ACE-Step','本地采样']);
  await action('选择版本 B').click();
  assert.ok(await page.locator('.dialog-bottom button').isDisabled());
  assert.deepEqual(posts,[]);
  assert.deepEqual(errors,[]);
});
