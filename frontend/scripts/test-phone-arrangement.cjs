/* Replay a real saved render through the private player without sending a paid POST. */
const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const root=path.resolve(__dirname,"../.."),folder=path.join(root,".data/phone-studio");
const pw=require('node:module').createRequire(fs.realpathSync(path.join(root,'.tools/node_modules/@playwright/cli/package.json')))('playwright-core');
const pass=fs.readFileSync(path.join(folder,"pass"),"utf8").trim();
const id=process.env.TAKE_ID;
assert(/^[0-9a-f]{64}$/.test(id));
const origin=process.env.STUDIO_ORIGIN;
const out=path.join(root,'output/playwright/mode1-step3');
const which=process.env.MIC_BROWSER||'webkit';
(async()=>{
 const browser=await pw[which].launch(which==='chromium'?{channel:'chrome'}:{});
 const page=await browser.newPage({...pw.devices["iPhone 13"],deviceScaleFactor:1});
 page.setDefaultTimeout(13000);
 const errors=[];
 try{
  page.on("pageerror",e=>errors.push(e.name));
  await page.route('**/inspiration/write-song',route=>route.continue({postData:JSON.stringify({...route.request().postDataJSON(),engine:'local'})}));
  await page.route('**/inspiration/arrangement*',async route=>{
   if(route.request().method()==='GET')return route.continue();
   if(route.request().url().endsWith('/change'))return route.abort();
   const saved=await page.request.get(origin+'/api/v1/inspiration/arrangement?id='+id,{headers:{'X-Arrangement-Pass':pass}});
   await route.fulfill({response:saved});
  });
  page.on('response',r=>{if(r.url().includes('audio=1'))console.log(r.status(),r.headers()['content-length'],r.url().slice(-6))})
  await page.goto(origin+'/melody#arrange='+pass);
  const tap=name=>page.getByRole('button',{name,exact:true}).first().click();
  await tap('参考歌手');await tap('万能青年旅店');await tap('完成');
  await tap('试试示例');await tap('轻声叙述');
  await page.getByLabel('参考作品',{exact:true}).selectOption({label:'秦皇岛'});
  await page.waitForTimeout(500);
  await tap('开始写歌');await tap('末班车');await tap('生成词曲手稿');await tap('用这段旋律编曲');
  const audio=page.locator('[data-arrangement]');
  await page.waitForFunction(()=>document.querySelector('[data-arrangement]')?.duration>29.9);
  await tap('试听 30 秒');
  await page.waitForFunction(()=>document.querySelector('[data-arrangement]')?.currentTime>.3);
  await tap('暂停编曲');
  console.log('clip played',await audio.evaluate(a=>a.duration));
  await page.getByText(/^完整音频 · /).click();
  await page.waitForFunction(()=>document.querySelector('[data-arrangement]')?.duration>31);
  assert.equal(await audio.count(),1);await tap('听完整版本');
  await page.waitForFunction(()=>document.querySelector('[data-arrangement]')?.currentTime>.3);
  await tap('暂停编曲');
  console.log('full played',await audio.evaluate(a=>a.duration));
  await tap('这里想改');await tap('暂时收掉鼓');
  await page.getByText('只改这八秒',{exact:true}).waitFor();
  for(const w of [320,390]){await page.setViewportSize({width:w,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))}
  await page.screenshot({path:out+'/'+which+'-change.png'});
  assert.deepEqual(errors,[]);
  console.log('ok',which)
 }catch(e){console.log('audio at failure',await page.locator('[data-arrangement]').evaluateAll(nodes=>nodes.map(a=>[a.duration,a.currentTime,a.paused,a.readyState,a.error?.code])));console.log('failure',e.message.split(pass).join('[redacted]').slice(0,200));await page.screenshot({path:out+'/'+which+'-err.png'});process.exitCode=1}
 finally{await browser.close()}
})().catch(e=>{console.log(e.name);process.exitCode=1})
