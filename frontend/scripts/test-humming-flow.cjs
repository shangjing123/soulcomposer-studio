// Synthetic, non-song phrase. Run against a local demo only, with MOBILE_PREVIEW_URL.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const {createRequire} = require('node:module');
const root = path.resolve(__dirname, '../..');
const pw = createRequire(fs.realpathSync(path.join(root,'.tools/node_modules/@playwright/cli/package.json')))('playwright-core');
const url = process.env.MOBILE_PREVIEW_URL;
const name = process.env.MIC_BROWSER || 'chromium';

function phrase() {
  const rate = 44100;
  const frames = Math.round(rate*60/62);
  const notes = [55,57,59,60,62,60,59,57,55,57];
  const size = frames*notes.length*2;
  const buffer = Buffer.alloc(44+size);
  buffer.write('RIFF'); buffer.writeUInt32LE(size+36,4); buffer.write('WAVEfmt ',8);
  buffer.writeUInt32LE(16,16); buffer.writeUInt16LE(1,20); buffer.writeUInt16LE(1,22);
  buffer.writeUInt32LE(rate,24); buffer.writeUInt32LE(rate*2,28);
  buffer.writeUInt16LE(2,32); buffer.writeUInt16LE(16,34); buffer.write('data',36);
  buffer.writeUInt32LE(size,40);
  notes.forEach((n,i)=>{
    for (let j=0;j<frames;j++) {
      const hz = 440 * 2**((n-69)/12);
      const v = Math.sin(2*Math.PI*hz*j/rate)*Math.min(1,j/1200,(frames-j)/3100);
      buffer.writeInt16LE(Math.round(7600*v),44+2*(frames*i+j));
    }
  });
  return {name:'test.wav',mimeType:'audio/wav',buffer};
}

function fakeMicrophone() {
  const source=phrase().buffer;
  // The mic opens before the count-in. Pad both sides of the phrase.
  const take=Buffer.concat([source.subarray(0,44),Buffer.alloc(3*44100*2),source.subarray(44),Buffer.alloc(4*44100*2)]);
  take.writeUInt32LE(take.length-8,4);
  take.writeUInt32LE(take.length-44,40);
  const file=path.join(root,'output/playwright/live-phrase.wav');
  fs.mkdirSync(path.dirname(file),{recursive:true});
  fs.writeFileSync(file,take);
  return ['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--use-file-for-fake-audio-capture='+file];
}

const live=process.env.MIC_LIVE==='1';
test(live?'live recording auto-stops, matches a reference and plays both hooks':
  'failed upload blocks silent omission, retry matches within artist, two 30s takes play',
  {skip:!url || (live && name!=='chromium')}, async t=>{
  const browser = await pw[name].launch(name==='chromium' ? {channel:'chrome',args:live?fakeMicrophone():[]} : {});
  t.after(()=>browser.close());
  const page = await browser.newPage({...pw.devices['iPhone 13']});
  page.setDefaultTimeout(18000);
  const errors = [];
  page.on('pageerror',e=>errors.push(e.message));
  const info=await (await page.request.get(new URL('/api/v1/health',url).href)).json();
  assert.equal(info.mock_mode,true);
  const localEngine=info.creation_mode==="acestep";
  await page.goto(url);
  await page.locator('.creation-source').filter({hasText:/本地演示|器乐编曲/}).waitFor();
  const press = label=>page.getByRole('button',{name:label,exact:true}).click();
  await press("参考歌手");await press('陈奕迅');await press("完成");
  await press("曲风情绪");await press('温柔摇滚');await press("完成");
  const bar = page.getByRole('region',{name:'创作基调'});
  const select = page.getByRole('combobox',{name:'参考作品'});
  await select.waitFor();
  assert.match(await bar.innerText(),/录一段/);
  const create = page.locator('.creation-bar button');
  if(live) {
    let choosers=0;
    page.on('filechooser',()=>choosers++);
    await press('录入哼唱旋律');
    await press('开始哼唱');
    await page.getByLabel('实时音量').waitFor();
    const response=await page.waitForResponse(r=>r.url().endsWith('/analyze-humming'),{timeout:30000});
    const result=await response.json();
    assert.equal(choosers,0);
    assert.equal(result.duration_sec,15);
    assert.ok(result.pitch_contour_hz.filter(Boolean).length>100);
  } else {
    await page.route('**/inspiration/analyze-humming',route=>route.abort(),{times:1});
    await press('哼唱旋律');
    const file = process.env.MEMO_FILE || phrase();
    const pick = page.waitForEvent('filechooser');
    await press("导入录音");
    await (await pick).setFiles(file);
    await page.getByLabel("试听选段").waitFor();
    assert.ok(await create.isDisabled());
    await press("使用这段录音");
    await page.getByText('重试这段录音').waitFor();
    assert.ok(await create.isDisabled());
    await press('重试这段录音');
  }
  await page.getByLabel('回听我的哼唱').waitFor();
  await press('完成');
  await bar.getByText('陈奕迅《十年》').waitFor();
  await select.selectOption('孤勇者');
  await bar.getByText('陈奕迅《孤勇者》').waitFor();
  await select.selectOption('');
  await bar.getByText('陈奕迅《十年》').waitFor();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  const out = path.join(root,'output/mobile');
  fs.mkdirSync(out,{recursive:true});
  await bar.scrollIntoViewIfNeeded();
  await page.screenshot({path:path.join(out,'reference-'+name+'.png')});
  const submitted = page.waitForResponse(r=>r.url().endsWith('/inspiration/synthesize'));
  await create.click();
  const bp = await (await submitted).json();
  assert.equal(bp.direction.reference_title,'十年');
  assert.equal(bp.direction.from_humming,true);
  assert.equal(bp.direction.genre,'温柔摇滚');
  assert.doesNotMatch(bp.music_generation_prompt,/陈奕迅|十年/);
  await page.getByRole('button',{name:/选版与编辑/}).click({timeout:localEngine?360000:50000});
  await page.locator('.heard-direction').filter({hasText:'参考《十年》'}).waitFor();
  for(const id of ['A','B']) {
    const audio = page.getByLabel('试听版本 '+id,{exact:true});
    await page.getByRole("button",{name:"播放试听版本 "+id}).waitFor({timeout:localEngine?360000:50000});
    await audio.evaluate(a=>{a.muted=true});
    await press("播放试听版本 "+id);
    await page.waitForFunction(id=>document.querySelector('[aria-label="试听版本 '+id+'"]').currentTime>.12,id);
    assert.equal(await audio.evaluate(a=>{a.pause();return a.duration}),30);
  }
  await page.screenshot({path:path.join(out,'audition-'+name+'.png')});
  const score=page.locator('.hook-lyrics[data-take-id="ver_b"]');
  await score.waitFor();
  assert.equal(await score.locator('.cue-line').count(),bp.lyrics_structured.find(s=>s.section_type==="Chorus").lines.length);
  assert.doesNotMatch(await page.locator('.hook-dialog').innerText(),/首遍试唱|核对咬字|历史试听/);
  assert.ok(await page.getByRole("button",{name:"改词再编"}).isEnabled());
  if(process.env.MIC_EXPAND==='1') {
    await press('选择版本 A');
    await page.getByRole('button',{name:/就用这版/}).click();
    await page.waitForURL('**/studio/**',{timeout:localEngine?480000:120000});
    const project = await (await page.request.get(new URL('/api/v1/projects/'+bp.project_id,url).href)).json();
    assert.equal(project.full_assets.version_id,'ver_a');
    assert.deepEqual(project.blueprint.direction,bp.direction);
    assert.equal(project.full_assets.duration_sec,localEngine?150:180);
  }
  assert.deepEqual(errors,[]);
});
