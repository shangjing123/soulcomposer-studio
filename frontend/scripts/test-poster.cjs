// Run with MOBILE_PREVIEW_URL pointing at a local demo server. No generation requests.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const root=path.resolve(__dirname,'../..');
const pw=require('node:module').createRequire(fs.realpathSync(path.join(root,'.tools/node_modules/@playwright/cli/package.json')))('playwright-core');
const url=process.env.MOBILE_PREVIEW_URL;
const engine=process.env.MIC_BROWSER || 'chromium';

test('poster shortcuts, sample playback and desk share one draft', {skip:!url}, async t=>{
  const browser=await pw[engine].launch(engine==='chromium'?{channel:'chrome'}:{});
  t.after(()=>browser.close());
  const p=await browser.newPage({...pw.devices["iPhone 13"],deviceScaleFactor:1});
  const errors=[];
  p.on('pageerror',err=>errors.push(err.message));
  const tap=name=>p.getByRole('button',{name,exact:true}).click({timeout:8000});
  await p.goto(url);
  await p.locator('.creation-source').filter({hasText:'本地演示'}).waitFor();
  await p.evaluate(()=>document.fonts.ready);
  assert.ok(await p.locator('.song-portrait').evaluate(img=>img.naturalWidth>1000));
  for(const width of [320,768,1280,390]) {
    await p.setViewportSize({width,height:844});
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const missed=await p.locator('.studio-poster button').evaluateAll(buttons=>buttons.filter(button=>{
      const {width,height,x,y}=button.getBoundingClientRect();
      if(!width || !height) return false;
      return !button.contains(document.elementFromPoint(x+width/2,y+height/2));
    }).map(button=>button.ariaLabel||button.innerText));
    assert.deepEqual(missed,[], 'blocked poster controls at width '+width);
  }
  await p.locator('.sample-player audio').evaluate(audio=>audio.muted=true);
  await tap('播放示例 雨夜末班车');
  await p.waitForFunction(()=>document.querySelector('.sample-player audio').currentTime>0);
  await tap('暂停示例 雨夜末班车');
  await tap('下一首示例');
  await p.getByRole('button',{name:'播放示例 离乡的路'}).waitFor();
  await tap('录入哼唱旋律');
  await p.getByRole('dialog',{name:'哼唱旋律'}).waitFor();
  await tap('完成');
  await tap('选择参考歌手');await tap('陈奕迅');await tap('完成');
  await tap('编辑曲风情绪');await tap('温柔摇滚');await tap('完成');
  await tap('编辑文字故事');await tap('完成');
  await tap('编辑副歌编曲');await tap('完成');
  await tap('查看创作设置');
  await p.waitForFunction(()=>document.activeElement.id==='ideas' && document.getElementById('ideas').getBoundingClientRect().top<innerHeight*0.6);
  assert.equal(await p.locator('.sleeve.recorded').count(),2);
  assert.ok(await p.locator('.creation-bar button').isEnabled());
  assert.deepEqual(errors,[]);
});
