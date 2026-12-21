/** Phase-one acceptance. Uses an isolated server and locally synthesised non-song phrases. */
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs"), path=require("node:path");
const root=path.resolve(__dirname,"../..");
const pw=require("node:module").createRequire(fs.realpathSync(path.join(root,".tools/node_modules/@playwright/cli/package.json")))("playwright-core");
const base=process.env.MELODY_URL;
const out=path.join(root,"output/playwright/mode1-step1");
const which=process.env.MIC_BROWSER||"chromium";
const mapping=process.env.MELODY_MAP;
fs.mkdirSync(out,{recursive:true});

function makeClip(flat=false, pad=0) {
  const rate=44100, seconds=10+pad, wav=Buffer.alloc(44+seconds*rate*2);
  wav.write("RIFF"); wav.writeUInt32LE(wav.length-8,4); wav.write("WAVEfmt ",8); wav.writeUInt32LE(16,16);
  wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);wav.writeUInt32LE(rate,24);wav.writeUInt32LE(rate*2,28);
  wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);wav.write("data",36);wav.writeUInt32LE(wav.length-44,40);
  [55,57,59,60,62,60,59,57,55,57].forEach((key,i)=>{
    const freq=440*2**(((flat?55:key)-69)/12),stop=Math.round(rate*([3,7].includes(i)?.60:.94));
    for(let j=0;j<stop;j++) {
      const amp=8500*Math.min(1,j/700,(stop-j)/700);
      wav.writeInt16LE(Math.round(amp*Math.sin(2*Math.PI*freq*j/rate)),44+((i+pad)*rate+j)*2);
    }
  });
  return wav;
}

async function open(t,live=false) {
  const file=path.join(out,"input.wav");
  if(live)fs.writeFileSync(file,makeClip(false,3));
  const args=mapping?["--host-resolver-rules=MAP "+mapping]:[];
  if(live)args.push("--use-fake-device-for-media-stream","--use-fake-ui-for-media-stream","--use-file-for-fake-audio-capture="+file);
  const browser=await pw[which].launch(which==="chromium"?{channel:"chrome",args}:{});
  t.after(()=>browser.close());
  const page=await browser.newPage({...pw.devices["iPhone 13"]});
  page.setDefaultTimeout(9000);
  const errors=[],unexpected=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{if(r.method()==="POST"&&!/\/(analyze-humming|reference-options|decode-audio|play-melody)$/.test(new URL(r.url()).pathname))unexpected.push(r.url())});
  await page.addInitScript(()=>{
    window.calls=[];
    const media=navigator.mediaDevices;
    if(media){
      const original=media.getUserMedia.bind(media);
      media.getUserMedia=opts=>{window.calls.push(opts);return original(opts)};
    }
  });
  const response=await page.goto(base);
  assert.equal(response.status(),200);
  assert.match(response.headers()["permissions-policy"],/camera=\(\)/);
  await page.locator(".creation-source").filter({hasText:"旋律分析"}).waitFor();
  assert.equal(await page.locator("dialog[open],video,iframe,input[capture]").count(),0);
  assert.deepEqual(await page.evaluate(()=>[window.scrollY,window.calls.length,window.isSecureContext]),[0,0,true]);
  assert.equal(await page.getByText("生成两版副歌").count(),0);
  const tap=name=>page.getByRole("button",{name,exact:true}).click();
  const finish=()=>{assert.deepEqual(errors,[]);assert.deepEqual(unexpected,[]);assert.equal(page.url(),base)};
  return {page,tap,finish};
}

test("poster → examples → compare notes → singer/genre change → flat take, no generation",{skip:!base},async t=>{
  const {page,tap,finish}=await open(t);
  await page.screenshot({path:path.join(out,"home-"+which+".png")});
  await tap("试试示例");await tap("轻声叙述");
  await page.getByText("陈奕迅《十年》",{exact:true}).waitFor();
  await page.getByText(/未接入原曲比对库/).waitFor();
  const score=page.getByRole("region",{name:"旋律对照"});
  const originalGraph=()=>score.locator("svg [data-midi]").evaluateAll(rects=>rects.map(r=>
    ["data-midi","x","y","width"].map(k=>r.getAttribute(k))));
  const graph=await originalGraph();
  assert.equal(graph.length,10);
  await tap("听原声");
  await page.waitForFunction(()=>document.querySelector('[data-track="raw"]').currentTime>.3);
  await tap("听旋律");
  await page.waitForFunction(()=>document.querySelector('[data-track="notes"]').currentTime>.5);
  assert.deepEqual(await score.locator("audio").evaluateAll(rows=>rows.map(a=>[a.duration,a.paused])),[[10,true],[10,false]]);
  assert.ok(await score.locator("svg [data-articulation=passing]").count()>=1);
  assert.ok(await score.locator("svg [data-link]").count()>=7);
  await tap("暂停旋律");
  await page.screenshot({path:path.join(out,"match-"+which+".png")});
  await tap("听原声");
  await page.getByRole("button",{name:"暂停原声"}).waitFor();
  assert.deepEqual(await originalGraph(),graph);
  assert.equal(await score.locator("svg [data-link]").count(),0);
  await tap("暂停原声");
  const manual=page.getByRole("combobox",{name:"参考作品"});
  await manual.selectOption("浮夸");
  await page.getByText("陈奕迅《浮夸》",{exact:true}).waitFor();
  assert.match(await manual.innerText(),/自动.*十年/);
  assert.equal(await score.locator("svg [data-midi]").count(),10);
  await tap("参考歌手");await tap("赵雷");await tap("完成");
  await page.getByText("赵雷《成都》",{exact:true}).waitFor();
  assert.equal(await manual.inputValue(),"");
  await tap("曲风情绪");await tap("温柔摇滚");await tap("完成");
  await page.getByText(/清音电吉他与渐强鼓组/).first().waitFor();
  for(const width of [320,390,1280]) {
    await page.setViewportSize({width,height:844});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  }
  await page.setViewportSize({width:390,height:844});
  await tap("哼唱旋律");
  await page.locator('input[type=file]').setInputFiles({name:"test.wav",mimeType:"audio/wav",buffer:makeClip(true)});
  await tap("使用这段录音");await page.getByLabel("回听我的哼唱").waitFor();await tap("完成");
  await page.getByText(/音高变化不足/).first().waitFor();
  assert.equal(await score.getByRole("button",{name:"听旋律"}).count(),0);
  assert.equal(await page.getByText("赵雷《成都》").count(),0);
  assert.equal(await page.evaluate(()=>window.calls.length),0);
  finish();
});

test("explicit microphone start, auto-stop, real analysis, no other requests",{skip:!base||which!=="chromium"},async t=>{
  const {page,tap,finish}=await open(t,true);
  await tap("参考歌手");await tap("陈奕迅");await tap("完成");
  await tap("曲风情绪");await tap("流行抒情");await tap("完成");
  await tap("哼唱旋律");
  assert.equal(await page.evaluate(()=>window.calls.length),0);
  await tap("开始哼唱");
  await page.getByLabel("回听我的哼唱").waitFor({timeout:31000});
  assert.deepEqual(await page.evaluate(()=>window.calls.map(x=>!!x.video)),[false]);
  await tap("完成");
  await page.getByRole("button",{name:"听旋律"}).waitFor();
  await page.getByText("陈奕迅《十年》",{exact:true}).waitFor();
  await page.screenshot({path:path.join(out,"mic.png")});
  finish();
});

test("failed upload → retry intact → retry metadata → reset without permission or external request",{skip:!base},async t=>{
  const {page,tap,finish}=await open(t);
  let sent=0;
  await page.route("**/inspiration/analyze-humming",r=>{
    sent++;
    return sent===1?r.abort():r.continue();
  });
  await page.route("**/inspiration/reference-options",r=>r.abort(),{times:1});
  await tap("哼唱旋律");
  await page.locator('input[type=file]').setInputFiles({name:"test.wav",mimeType:"audio/wav",buffer:makeClip()});
  await tap("使用这段录音");
  await page.getByText("重试这段录音").waitFor();
  // WebKit can paint the retry button before the local WAV has loaded its metadata.
  const local=page.getByLabel("试听选段");
  await local.evaluate(a=>{a.muted=true;return a.play()});
  await page.waitForFunction(()=>document.querySelector('audio[aria-label="试听选段"]').currentTime>.1);
  assert.equal(await local.evaluate(a=>{a.pause();return a.duration}),10);
  await tap("重试这段录音");await tap("完成");
  await tap("重试分析");await page.getByRole("button",{name:"听旋律"}).waitFor();
  assert.equal(sent,2);
  await tap("重新录入");await tap("移除片段");await tap("关闭编辑");
  assert.equal(await page.locator("[data-track]").count(),0);
  assert.equal(await page.evaluate(()=>window.calls.length),0);
  finish();
});

test("sampled instruments retry, switch at playhead and reuse the same score",{skip:!base},async t=>{
  const {page,tap,finish}=await open(t);
  const calls=[];
  let fail=true;
  await page.route("**/inspiration/play-melody",r=>{
    const score=r.request().postDataJSON();
    calls.push(score);
    if(fail&&score.instrument==="acoustic"){fail=false;return r.abort()}
    return r.continue();
  });
  await tap("试试示例");await tap("向上推进");
  await page.getByText("陈奕迅《孤勇者》",{exact:true}).waitFor();
  const score=page.getByRole("region",{name:"旋律对照"});
  assert.equal(await score.getByRole("button",{name:"木吉他",pressed:true}).count(),1);
  await tap("重试加载琴音");await tap("听旋律");
  await page.waitForFunction(()=>document.querySelector('[data-track="notes"]')?.currentTime>1.1);
  const notes=score.locator('audio[data-track="notes"]');
  const original=await notes.evaluate(a=>a.src);
  await tap("钢琴");
  await page.waitForFunction(old=>{
    const a=document.querySelector('[data-track="notes"]');
    return a&&a.src!==old&&!a.paused&&a.currentTime>1.05;
  },original);
  await tap("暂停旋律");
  const pause=await notes.evaluate(a=>a.currentTime);
  await tap("清音电吉他");await tap("听旋律");
  await page.waitForFunction(prev=>document.querySelector('[data-track="notes"]')?.currentTime>prev, pause);
  await tap("木吉他");
  await page.waitForFunction(old=>{
    const a=document.querySelector('[data-track="notes"]');
    return a?.src===old&&!a.paused;
  },original);
  await tap("听原声");
  await page.getByRole("button",{name:"暂停原声"}).waitFor();
  assert.deepEqual(await score.locator("audio").evaluateAll(rows=>rows.map(a=>[a.duration,a.paused])),[[10,false],[10,true]]);
  assert.deepEqual(calls.map(c=>c.instrument),["piano","acoustic","acoustic","piano","electric"]);
  for(const score of calls.slice(1)){
    assert.deepEqual(score.notes,calls[1].notes);
    assert.deepEqual(Object.keys(score).sort(),["duration_sec","instrument","notes"]);
  }
  assert.deepEqual(calls[1].notes.filter(n=>n.articulation!=="passing").map(n=>n.midi),calls[0].notes.map(n=>n.midi));
  assert.ok(calls[0].notes.every(n=>!n.articulation));
  assert.ok(calls[1].notes.some(n=>n.articulation==="passing"));
  for(const [index,n] of calls[1].notes.entries()){
    if(n.articulation!=="attack")assert.equal(calls[1].notes[index-1].end_sec,n.start_sec);
  }
  assert.equal(await page.evaluate(()=>window.calls.length),0);
  finish();
});
