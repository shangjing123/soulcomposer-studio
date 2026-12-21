/** Second gate. Only use the local fixture writer in automation. */
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs"),path=require("node:path");
const root=path.resolve(__dirname,"../..");
const pw=require("node:module").createRequire(fs.realpathSync(path.join(root,".tools/node_modules/@playwright/cli/package.json")))("playwright-core");
const base=process.env.MELODY_URL,which=process.env.MIC_BROWSER||"chromium";
const out=path.join(root,"output/playwright/mode1-step2");
fs.mkdirSync(out,{recursive:true});

async function open(t){
 const browser=await pw[which].launch(which==="chromium"?{channel:"chrome"}:{});
 t.after(()=>browser.close());
 const page=await browser.newPage({...pw.devices["iPhone 13"]});
 page.setDefaultTimeout(11500);
 const errors=[],writes=[],plays=[];
 page.on("pageerror",e=>errors.push(e.message));
 page.on("request",r=>{
   if(r.method()!=="POST")return;
   if(!r.url().startsWith(new URL(base).origin+"/api/v1/inspiration/"))errors.push("unexpected POST");
   if(r.url().endsWith("/write-song"))writes.push(r.postDataJSON());
   if(r.url().endsWith("/play-song"))plays.push(r.postDataJSON());
 });
 await page.route("**/write-song",route=>route.request().postDataJSON().engine==="local"?route.continue():route.abort());
 await page.goto(base);
 const tap=name=>page.getByRole("button",{name,exact:true}).click();
 assert.equal(await page.locator("dialog[open],video,iframe").count(),0);
 await tap("试试示例");await tap("轻声叙述");await tap("开始写歌");
 const box=page.getByRole("region",{name:"词曲手稿"});
 await box.getByLabel("创作素材").waitFor();
 assert.equal(writes.length,0);
 const finish=()=>{assert.deepEqual(errors,[]);assert.ok(writes.every(r=>r.engine==="local"));assert.ok(plays.every(p=>!("story" in p)))};
 return {page,box,tap,finish,writes,plays};
}

test("story, live lyric cues, chorus seek, constrained edits, local sheet download",{skip:!base},async t=>{
 const {page,box,tap,finish,writes,plays}=await open(t);
 await tap("末班车");await tap("生成词曲手稿");
 await box.getByRole("heading",{name:"一杯别加糖"}).waitFor();
 const rows=box.locator("[data-lyric]");
 assert.equal(await rows.count(),8);
 const before=await rows.first().getAttribute("data-lyric");
 await tap("听全段");
 await page.waitForFunction(()=>document.querySelector("audio[data-song]")?.currentTime>.35);
 assert.equal(await page.evaluate(()=>[...document.querySelectorAll("audio")].filter(a=>!a.paused).length),1);
 await tap("从副歌听");
 await page.waitForFunction(()=>document.querySelector("audio[data-song]")?.currentTime>9);
 await box.locator('[data-lyric][aria-current=true] [data-singing=true]').first().waitFor();
 await tap("暂停手稿");
 await page.screenshot({path:path.join(out,"score-"+which+".png")});
 await tap("修改第1句");await box.getByLabel("替换歌词").fill("改");
 await tap("保存这一句");await box.getByText(/须保持原句/).waitFor();
 assert.equal(await rows.first().getAttribute("data-lyric"),before);
 const suggestion=box.locator("button[data-alternative]").first();
 assert.ok(await suggestion.count());
 const chosen=await suggestion.innerText();await suggestion.click();await tap("保存这一句");
 await page.waitForFunction(s=>document.querySelector('[data-lyric]')?.dataset.lyric===s,chosen);
 assert.notEqual(chosen,before);
 assert.equal(writes.length,1);assert.equal(plays.length,1);
 for(const w of [320,390,1280]){
  await page.setViewportSize({width:w,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }
 const [download]=await Promise.all([page.waitForEvent("download"),tap("保存手稿")]);
 const saved=JSON.parse(fs.readFileSync(await download.path(),"utf8"));
 assert.equal(saved.lyrics[0].text,chosen);
 assert.equal(saved.plan.lines.length,8);
 assert.doesNotMatch(JSON.stringify(saved),/pitch_contour|audio_url|waveform_peaks|X-Studio-Pass/);
 await tap("外婆的橘子");await tap("重新写一稿");
 await box.getByRole("heading",{name:"多出来的那一瓣"}).waitFor();
 assert.equal(writes.length,2);finish();
});

test("original lyrics priority, error recovery and same-page preview",{skip:!base},async t=>{
 const {page,box,tap,finish,writes}=await open(t);
 await tap("我的原词");
 const lines=["窗前又落雨","你留下那盏灯","回家的路有多长","别替我关上"];
 await box.getByLabel("创作素材").fill(lines.join("\n"));
 await page.route("**/play-song",r=>r.abort(),{times:1});
 await tap("生成词曲手稿");
 await tap("重试试听");
 await box.getByRole("button",{name:"听全段",exact:true}).waitFor();
 await tap("试听第5句");
 await page.waitForFunction(()=>document.querySelector("audio[data-song]")?.currentTime>9);
 const actual=await box.locator("[data-lyric]").evaluateAll(rows=>rows.slice(4).map(el=>el.dataset.lyric));
 assert.deepEqual(actual,lines);assert.equal(writes.length,1);
 await tap("听原声");
 await page.waitForFunction(()=>document.querySelector("audio[data-song]")?.paused);
 finish();
});
