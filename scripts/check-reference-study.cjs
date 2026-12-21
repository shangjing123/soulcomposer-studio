// Local mobile flow with model endpoints intercepted. No real credentials or music calls.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium, webkit}=require('node:module').createRequire(fs.realpathSync('.tools/node_modules/@playwright/cli/package.json'))('playwright-core');
const base=process.env.STUDIO_ORIGIN||'http://127.0.0.1:13126';
async function verify(engine){
 const browser=await engine.launch(engine===chromium?{channel:'chrome',headless:true}:{headless:true});
 try{
 const page=await browser.newPage({viewport:{width:390,height:844},hasTouch:true,isMobile:true});
 page.setDefaultTimeout(6500);
 const posts=[],queries=[],errors=[];
 const sample=fs.readFileSync('docs/心的距离-千字制作提示词示例.md','utf8').split('## 制作正文')[1].trim();
 const fixture={artist:'陈奕迅',work:'十年',id:'a'.repeat(64),credits:{lyricist:'林夕',composer:'陈小霞',arranger:'陈辉阳'},
    strength:100,production_prompt:sample,character_count:sample.replace(/【[^】]+】/g,'').match(/[\u3400-\u9fff]/g).length,
    ideas:{writing:'用两个日常动作对照今昔',melody:'句末自然回落',climax:'第二次才把长音推开',highlight:'让伴奏在关键句前抽空'},
    sources:['https://y.qq.com/n/ryqq_v2/songDetail/abc','https://www.kkbox.com/tw/tc/song/abc']};
 page.on('pageerror',e=>errors.push(String(e)));
 await page.route('**/api/v1/inspiration/vocal-*',async r=>{
   const url=r.request().url();
   if(url.endsWith('/vocal-account'))return r.fulfill({json:{user:'体验测试',uid:42,claim:false}});
   const body=r.request().postDataJSON();
   if(url.endsWith('/vocal-research')){
    queries.push(body);
    if(body.work==='浮夸')return r.fulfill({status:503,json:{detail:'查找失败'}});
    return r.fulfill({json:{...fixture,...body}});
   }
   if(url.endsWith('/vocal-lyrics')&&body.mode==='original'){
    const rows=body.story.split('\n');
    return r.fulfill({json:{title:'站台',verse:rows.slice(0,-4),chorus:rows.slice(-4),bridge:[]}});
   }
   posts.push(body);
   if(url.endsWith('/vocal-lyrics'))return r.fulfill({json:{title:'雪天',verse:['车铃响起来','又是下雪天'],chorus:['站在街角','谁先开口'],bridge:[]}});
   return r.fulfill({status:503,json:{detail:'测试结束'}});
 });
 await page.goto(base+'/melody#arrange='+'x'.repeat(32),{waitUntil:'networkidle'});
 const btn=name=>page.getByRole('button',{name,exact:true});
 await btn('参考歌手').click();
 await btn('陈奕迅').click();
 assert.equal(await page.getByText(/听感年龄|主唱声部|调整声线|谁来唱/).count(),0);
 await page.getByLabel('参考歌名',{exact:true}).fill('10年');
 assert.equal(queries.length,0);
 await btn('完成').click();
 await page.getByText('陈小霞',{exact:true}).waitFor();
 assert.deepEqual(queries,[{artist:'陈奕迅',work:'十年',strength:100}]);
 await page.getByText('制作方向已就绪',{exact:true}).waitFor();
 await page.getByText(/查看词曲与编排提示/).click();
 assert.equal(await page.getByLabel('两版共同制作提示词').textContent(),fixture.production_prompt);

 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 fs.mkdirSync('output/playwright/reference',{recursive:true});
 // Do not save screenshots from mocked network data.
 await btn('换个示例').click();
 await page.getByRole('button',{name:/轻声叙述/}).click();
 await btn('开始写歌').waitFor({timeout:19000});
 const select=page.getByLabel('参考作品',{exact:true});
 assert.equal(await select.inputValue(),'十年');
 await select.selectOption('浮夸');
 await page.getByText('查找失败',{exact:false}).waitFor();
 await btn('重新撰写').waitFor();
 await select.selectOption('十年');
 await page.getByText('陈小霞',{exact:true}).waitFor();
 await btn('开始写歌').click();
 await btn('我的原词').click();
 await page.getByLabel('创作素材').fill('车铃响起来\n又是下雪天\n你转身回来\n我不敢看你\n站在街角\n谁先开口\n就算天亮');
 await btn('整理我的歌词').click();
 const hook=page.getByLabel('副歌起句');
 assert.equal(await hook.inputValue(),'3');
 await hook.selectOption('4');
 assert.equal(await page.locator('[data-hook="true"] p').textContent(),'站在街角\n谁先开口\n就算天亮');
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await btn('回到素材').click();
 await btn('故事片段').click();
 await page.getByLabel('创作素材').fill('有一年冬天，车铃在雪地里响起来');
 await btn('写一稿歌词').click();
 await btn('发送给 Lyria 4 · 生成两版').click();
 await page.getByText('测试结束',{exact:false}).first().waitFor().catch(()=>{});
 assert.equal(posts.length,3);
 assert.deepEqual(posts.slice(1).map(p=>p.take).sort(),['A','B']);
 assert(posts.every(p=>p.research_id===fixture.id && p.focus==='十年'));
 assert(posts.every(p=>!('voice' in p)&&!('lead' in p)));
 assert(queries.every(q=>Object.keys(q).length===3&&q.strength===100));
 assert.deepEqual(errors,[]);
 console.log(engine.name(),'passed',queries.length,'lookups, shared lyric and A/B study');
 }finally{await browser.close()}
}
(async()=>{await verify(chromium);await verify(webkit)})().catch(err=>{console.error(err);process.exitCode=1})
