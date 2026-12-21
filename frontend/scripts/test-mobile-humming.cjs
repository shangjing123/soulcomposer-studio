// Run scripts/prepare_browser_fixtures.py first. No real mic or generation requests.
const {test, before, after} = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const {createRequire} = require('node:module');
const root = path.resolve(__dirname, '../..');
const {chromium, webkit} = createRequire(fs.realpathSync(path.join(root,'.tools/node_modules/@playwright/cli/package.json')))('playwright-core');
const preview = process.env.MOBILE_PREVIEW_URL;
const direct = process.env.MIC_PREVIEW_URL || 'http://127.0.0.1:3001/';
const files = path.join(root, 'output/playwright');
let browser;
before(async () => {
  browser = process.env.MIC_BROWSER === 'webkit' ? await webkit.launch() : await chromium.launch({channel:'chrome',headless:true,
    // Chromium's default synthetic beeps contain <0.5 s of sound per take.
    args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',
      '--use-file-for-fake-audio-capture='+path.join(files,'valid-humming.wav')]});
});
after(async () => browser?.close());

async function openCard(t, url, ua) {
  const page = await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,userAgent:ua});
  t.after(()=>page.close());
  const sent = [], requests=[];
  let allowConversion=false;
  const errors = [];
  page.on('pageerror', e=>errors.push(e.message));
  await page.route('**/api/v1/**', route=>{
    const req = route.request();
    if (req.method() === 'POST') {
      requests.push(req.url());
      if (req.url().endsWith('/inspiration/decode-audio') && allowConversion) return route.continue();
      if (!req.url().endsWith('/inspiration/analyze-humming')) return route.abort();
      sent.push(req.postDataBuffer());
    }
    return route.continue();
  });
  // WebKit's intercepted multipart data can contain only the form boundaries.
  // Inspect the actual file submitted by the page as well as counting requests.
  await page.addInitScript(()=>{
    const original = window.fetch;
    window.__takes = [];
    window.fetch = async function(url, init) {
      if (init?.body instanceof FormData && String(url).endsWith('/inspiration/analyze-humming')) {
        const f = init.body.get('humming_audio');
        const head = new DataView(await f.slice(0,44).arrayBuffer());
        window.__takes.push([f.name, f.type, head.getUint32(0), head.getUint16(22,true), head.getUint32(24,true)]);
      }
      return original.call(this, url, init);
    };
  });
  page.setDefaultTimeout(18000);
  await page.goto(url);
  assert.equal((await (await page.request.get(new URL('/api/v1/health', url).href)).json()).mock_mode,true);
  await page.locator('.creation-source').filter({hasText:/本地演示|器乐编曲/}).waitFor();
  const tap=name=>page.getByRole("button",{name,exact:true}).click();
  await tap("文字故事");
  await page.getByLabel('碎片文字',{exact:true}).fill('巷子尽头那盏灯');
  await tap("完成");await tap("哼唱旋律");
  const card = page.getByRole('region',{name:'哼一段旋律'});
  await card.scrollIntoViewIfNeeded();
  const play = card.getByLabel('回听我的哼唱');
  const check = async () => {
    await play.waitFor({timeout:17000});
    await page.waitForFunction(()=>document.querySelector('.humming-preview audio')?.readyState>=1);
    const duration=await play.evaluate(e=>e.duration);
    assert.ok(duration>=8 && duration<=15);
    assert.equal(sent.length,1);
    assert.deepEqual(await page.evaluate(()=>window.__takes),[['humming.wav','audio/wav',0x52494646,1,44100]]);
    if(process.env.MIC_BROWSER!=='webkit') {
      assert.ok(sent[0].includes(Buffer.from('humming.wav')) && sent[0].includes(Buffer.from('RIFF')));
    }
    assert.ok(!sent[0]?.includes(Buffer.from('Content-Type: video/')));
    assert.ok(await page.locator('.creation-bar button').isEnabled());
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
    return duration;
  };
  return {page,card,play,check,requests,allow:()=>{ allowConversion=true }};
}
const iPhone='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile Safari/604.1';
test('a normal scan and the previous voice QR both land on the poster without a permission prompt',async t=>{
  const page = await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,userAgent:iPhone});
  t.after(()=>page.close());
  await page.addInitScript(()=>{
    window.micCalls=0;
    if(navigator.mediaDevices)navigator.mediaDevices.getUserMedia=async()=>{window.micCalls++;throw Error('unexpected microphone')};
  });
  for (const suffix of ['/', '/?v=voice#humming']) {
    await page.goto(new URL(suffix,direct).href);
    await page.locator('.creation-source').filter({hasText:/本地演示|器乐编曲/}).waitFor();
    assert.equal(await page.locator('dialog[open]').count(),0);
    assert.equal(await page.evaluate(()=>window.scrollY),0);
    assert.ok(await page.getByRole('button',{name:'开始创作'}).isVisible());
    await page.getByRole('button',{name:'哼唱旋律',exact:true}).click();
    assert.equal(await page.evaluate(()=>window.micCalls),0);
    assert.ok(await page.getByRole('button',{name:'开始哼唱'}).isVisible());
    assert.equal(await page.getByRole('button',{name:'完成',exact:true}).count(),0);
  }
});
async function importMemo(page,name) {
  const [choice]=await Promise.all([page.waitForEvent('filechooser'),
    page.getByRole('button',{name:'导入录音',exact:true}).click()]);
  const input=choice.element();
  assert.equal(await input.getAttribute('capture'),null);
  assert.doesNotMatch(await input.getAttribute('accept'),/video|\.mov|\.mp4/);
  await choice.setFiles(path.join(files,name));
}
test('iPhone imports an M4A without camera, previews locally, sends only the selected audio',{skip:!preview},async t=>{
  const {page,card,check,requests}=await openCard(t,preview,iPhone);
  assert.equal(await page.locator('input[capture], input[accept*="video"]').count(),0);
  assert.equal(await card.getByText(/录视频|使用视频/).count(),0);
  assert.match((await page.request.get(preview)).headers()['permissions-policy']??'',/camera=\(\)/);
  await page.screenshot({path:path.join(files,'import-'+process.env.MIC_BROWSER+'.png')});
  await importMemo(page,'memo.m4a');
  const sample=card.getByLabel('试听选段');
  await sample.waitFor();
  await card.getByRole('slider',{name:'选段时长'}).fill('10');
  await card.getByRole('slider',{name:'选段起点'}).fill('10');
  await page.waitForFunction(()=>document.querySelector('audio[aria-label="试听选段"]')?.duration===10);
  await sample.evaluate(el=>{el.muted=true;return el.play()});
  await page.waitForFunction(()=>document.querySelector('audio[aria-label="试听选段"]').currentTime>.05);
  await sample.evaluate(el=>el.pause());
  assert.ok(await page.locator('.creation-bar button').isDisabled());
  assert.equal(requests.length,0);
  await page.screenshot({path:path.join(files,'excerpt-'+process.env.MIC_BROWSER+'.png')});
  await card.getByRole('button',{name:'使用这段录音'}).click();
  assert.equal(await check(),10);
  assert.match(await card.innerText(),/33[0-2] Hz|329 Hz/);
  assert.equal(requests.length,1);
  await page.screenshot({path:path.join(files,'imported-'+process.env.MIC_BROWSER+'.png')});
});
test('Android imports MP3 and keeps the confirmed take on short or video replacements',{skip:!preview},async t=>{
  const {page,card,check,requests}=await openCard(t,preview,'Mozilla/5.0 (Linux; Android 14) Chrome/132.0.0.0 Mobile Safari/537.36');
  assert.equal(await page.locator('input[capture]').count(),0);
  await importMemo(page,'memo.mp3');
  await card.getByRole('button',{name:'使用这段录音'}).click();
  await check();
  await card.getByLabel('上传哼唱音频').setInputFiles(path.join(files,'short-humming.wav'));
  await card.getByRole('alert').filter({hasText:'8–15 秒'}).waitFor();
  await card.getByLabel('上传哼唱音频').setInputFiles(path.join(files,'disguised.m4a'));
  await card.getByRole('alert').filter({hasText:'视频'}).waitFor();
  assert.equal(requests.length,1);
  assert.equal(await card.getByLabel('回听我的哼唱').count(),1);
  await card.getByRole('button',{name:'沿用上一段'}).click();
  assert.ok(await page.locator('.creation-bar button').isEnabled());
});
test('local WAV preview can be discarded or reselected without permissions or upload', {skip:!preview},async t=>{
  const {page,card,requests}=await openCard(t,direct,iPhone);
  await page.evaluate(()=>{navigator.mediaDevices.getUserMedia=()=>{window.micCalled=true;throw Error('unexpected permission request')}});
  for(let i=0;i<2;i++){
    await importMemo(page,'valid-humming.wav');
    await card.getByLabel('试听选段').waitFor();
    await card.getByRole('button',{name:'放弃选段'}).click();
    assert.equal(await card.getByLabel('试听选段').count(),0);
  }
  assert.equal(await page.evaluate(()=>!!window.micCalled),false);
  assert.equal(requests.length,0);
});
test('a failed local decoder requires explicit transfer consent before desktop conversion',{skip:!preview},async t=>{
  const {page,card,requests,check,allow}=await openCard(t,preview,iPhone);
  await page.evaluate(()=>{
    const original=OfflineAudioContext.prototype.decodeAudioData;
    OfflineAudioContext.prototype.decodeAudioData=function() {
      OfflineAudioContext.prototype.decodeAudioData=original;
      return Promise.reject(new Error('Unsupported codec'));
    };
  });
  await importMemo(page,'memo.m4a');
  const agree=card.getByRole('button',{name:'同意发送原文件并转换'});
  await agree.waitFor();
  assert.equal(requests.length,0);
  allow();await agree.click();
  await card.getByLabel('试听选段').waitFor();
  assert.equal(requests.length,1);
  assert.ok(requests[0].endsWith('/inspiration/decode-audio'));
  await card.getByRole('button',{name:'使用这段录音'}).click();
  assert.equal(await check(),15);
});
test('secure mobile records and recognizes in place without a file picker or second submit',async t=>{
  const {page,card,check} = await openCard(t,direct,'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1');
  assert.equal(await page.evaluate(()=>isSecureContext),true);
  const originalURL = page.url();
  let pickers=0;
  page.on('filechooser',()=>pickers++);
  await page.evaluate(useTone=>{
    const gum = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia=async constraints=>{
      if(constraints.video!==false)throw Error('video enabled');
      if(useTone){
        // WebKit has no Chromium fake microphone flags. Feed a known tone
        // into a real MediaStream without touching the device microphone.
        const ctx=window.toneContext=new AudioContext({sampleRate:44100});
        const dest=ctx.createMediaStreamDestination(), osc=ctx.createOscillator();
        osc.frequency.value=330;osc.connect(dest);osc.start();await ctx.resume();
        window.tracks=dest.stream.getTracks();return dest.stream;
      }
      const stream=await gum(constraints);window.tracks=stream.getTracks();return stream;
    };
  },process.env.MIC_BROWSER==='webkit');
  assert.equal(await card.locator('.capture-actions button').first().innerText(),'开始哼唱');
  await card.getByRole('button',{name:'开始哼唱',exact:true}).click();
  await card.getByText('准备好，轻轻哼唱').waitFor();
  await card.getByLabel('实时音量').waitFor();
  assert.ok(await card.getByRole('button',{name:'完成录音'}).isDisabled());
  await card.getByRole('button',{name:'完成录音'}).click({timeout:15000});
  await check();
  if(process.env.MIC_BROWSER==='webkit'){
    assert.match(await card.innerText(),/33[0-2] Hz|329 Hz/);
    await page.evaluate(()=>window.toneContext.close());
  } else assert.match(await card.innerText(),/22[01] Hz|219 Hz/);
  assert.equal(pickers,0);
  assert.equal(page.url(),originalURL);
  assert.equal(await page.evaluate(()=>window.tracks.every(track=>track.readyState==='ended')),true);
});
