// Only replay already-rendered tracks. Never let this check spend credits.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const root=path.resolve(__dirname,'../..')
const pw=require('node:module').createRequire(fs.realpathSync(path.join(root,'.tools/node_modules/@playwright/cli/package.json')))('playwright-core')
const pass=fs.readFileSync(path.join(root,'.data/phone-studio/pass'),'utf8').trim()
const out=path.join(root,'output/playwright/vocal-studio')
const {ids,lyrics}=JSON.parse(fs.readFileSync(path.join(out,'pair.json')))
const origin=process.env.STUDIO_ORIGIN
const browserName=process.env.MIC_BROWSER||'webkit'
;(async()=>{
const browser=await pw[browserName].launch(browserName==='chromium'?{channel:'chrome',args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--use-file-for-fake-audio-capture='+path.join(root,'output/playwright/mode1-step1/input.wav')]}:{})
const page=await browser.newPage({...pw.devices['iPhone 13'],deviceScaleFactor:1})
const errors=[],posts=[],files=[]
page.setDefaultTimeout(12000)
try{
 page.on('pageerror',e=>errors.push(e.message.slice(0,80)))
 await page.route('**/inspiration/**',async route=>{
  const req=route.request(),u=new URL(req.url())
  if(req.method()==='POST'&&u.pathname.endsWith('/vocal-song')){
   const body=req.postDataJSON()
   posts.push(body)
   assert(/^[a-f0-9]{64}$/.test(u.searchParams.get('receipt')))
   const res=await page.request.get(origin+u.pathname+'?id='+ids[body.take],{headers:{'X-Arrangement-Pass':pass}})
   return route.fulfill({response:res})
  }
  if(req.method()==='POST'&&u.pathname.endsWith('/vocal-lyrics')){
   if(req.postDataJSON().mode!=='original')return route.abort()
   const text=req.postDataJSON().story
   if(text!==[lyrics.verse,lyrics.chorus,lyrics.bridge].map(s=>s.join('\n')).join('\n\n'))return route.abort()
  }
  if(req.method()==='POST'&&/write-song|arrangement/.test(u.pathname))return route.abort()
  if(u.searchParams.has('audio'))files.push(u.searchParams.get('audio'))
  return route.continue()
 })
 await page.goto(origin+'/melody#arrange='+pass)
 const tap=name=>page.getByRole('button',{name,exact:true}).first().click()
 const snap=async (label,key)=>{await page.locator(key).screenshot({path:path.join(out,browserName+'-'+label+'.png')})}
 assert.equal(await page.getByRole('dialog').count(),0)
 await tap('参考歌手');await tap('万能青年旅店');await tap('完成')
 await tap('曲风情绪');await tap('温柔摇滚');await tap('完成')
 if(browserName==='chromium'){await tap('哼唱旋律');await tap('开始哼唱');await page.getByLabel('回听我的哼唱').waitFor({timeout:34000});await tap('完成')}
 else{await tap('试试示例');await tap('轻声叙述')}
 await page.getByLabel('参考作品',{exact:true}).selectOption({label:'秦皇岛'})
 await page.waitForTimeout(500);await tap('开始写歌');await tap('我的原词')
 await page.getByLabel('创作素材',{exact:true}).first().fill([lyrics.verse,lyrics.chorus,lyrics.bridge].map(s=>s.join('\n')).join('\n\n'))
 await tap('整理我的歌词')
 await page.getByRole('button',{name:'生成两版演唱'}).waitFor()
 await snap('draft','[aria-label="歌词确认"]')
 await tap('修改歌词')
 const edited=lyrics.verse[0]+'，'
 await page.locator('[aria-label="歌词确认"] label').filter({hasText:'主歌'}).locator('textarea').fill([edited,...lyrics.verse.slice(1)].join('\n'))
 await tap('看词稿')
 assert.equal(posts.length,0)
 await tap('生成两版演唱')
 await page.waitForFunction(()=>document.querySelectorAll('[data-preview]').length===2)
 assert.equal(posts.length,2)
 assert.deepEqual(posts.map(b=>b.take).sort(),['A','B'])
 assert(posts.every(b=>b.lyrics.chorus.join()==lyrics.chorus.join()&&b.lyrics.verse[0]===edited))
 assert(files.every(t=>t==='preview'))
 assert.equal(await page.locator('[data-full]').count(),0)
 for(const side of ['A','B']){
  await tap('试听 '+side+' 版')
  await page.waitForFunction(s=>document.querySelector('[data-preview="'+s+'"]')?.currentTime>.35,side)
  await tap('暂停 '+side+' 版')
 }
 await snap('clips','[aria-label="副歌试听"]')
 await tap('就唱 B 版')
 await page.getByRole('button',{name:'听示范',exact:true}).waitFor()
 await tap('听完整演唱')
 await page.waitForFunction(()=>document.querySelector('[data-full]')?.currentTime>.35)
 await tap('暂停演唱');await tap('纯伴奏');await tap('听完整伴奏')
 await page.waitForFunction(()=>document.querySelector('[data-full]')?.currentTime>.35)
 await tap('暂停伴奏');await tap('听示范');await tap('停止示范');await tap('下一句')
 await snap('rehearse','[aria-label="录唱工作台"]')
 if(browserName==='chromium'){
   await tap('录这一句')
   await page.getByRole('button',{name:'取消录音',exact:true}).waitFor()
   await page.waitForFunction(()=>!!document.querySelector('[data-track=raw]')?.closest('[inert]'))
   await page.getByRole('button',{name:'听我唱',exact:true}).waitFor({timeout:25000})
   await tap('听我唱');await page.waitForTimeout(400);await tap('上一句')
 }
 for(const w of [320,390]){
  await page.setViewportSize({width:w,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
 }
 await page.reload()
 await page.getByRole('button',{name:/回到上次的歌/}).click()
 await page.waitForFunction(()=>document.querySelectorAll('[data-preview]').length===2)
 assert.equal(await page.locator('[data-full]').count(),0)
 assert.deepEqual(errors,[])
 assert.equal(posts.length,2)
 console.log(browserName,'OK',files)
}catch(e){
 console.log(browserName,'FAIL',e.message.replaceAll(pass,'[pass]').slice(0,280),errors,await page.getByRole('alert').allTextContents())
 await page.screenshot({path:path.join(out,browserName+'-failure.png')});process.exitCode=1
}finally{await browser.close()}
})().catch(e=>{console.log(e.name);process.exitCode=1})
