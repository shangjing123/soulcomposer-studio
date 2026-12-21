// New, isolated browser contexts. No access to personal browser storage or music services.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const root=path.resolve(__dirname,'../..')
const pw=require('node:module').createRequire(fs.realpathSync(path.join(root,'.tools/node_modules/@playwright/cli/package.json')))('playwright-core')
const dir=path.join(root,'output/rehearsal')
const url=fs.readFileSync(path.join(dir,process.env.STAGE_URL||'url'),'utf8')
const engine=process.argv[2]||'chromium',wk=engine==='webkit'
;(async()=>{
const browser=await pw[engine].launch(wk?{}:{channel:'chrome',args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--use-file-for-fake-audio-capture='+path.join(root,'output/playwright/mode1-step1/input.wav')]})
const page=await browser.newPage({...pw.devices['iPhone 13'],deviceScaleFactor:1,acceptDownloads:true})
const errors=[],posts=[]
const snap=k=>page.screenshot({path:path.join(dir,engine+'-full-'+k+'.png'),fullPage:true})
const button=name=>page.getByRole('button',{name,exact:true})
const tap=async name=>button(name).click()
const text=s=>page.getByText(s,{exact:true})
page.setDefaultTimeout(14000)
page.on('pageerror',e=>errors.push(e.message))
page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,130))})
page.on('request',r=>{if(r.method()==='POST')posts.push(new URL(r.url()).pathname.split('/').slice(-3).join('/'))})
await page.addInitScript(wk=>{
  const media=navigator.mediaDevices
  window.calls=0;window.tracks=[]
  window.testMedia=media
  const open=media.getUserMedia.bind(media)
  Object.defineProperty(navigator,'mediaDevices',{value:media})
  media.getUserMedia=async opts=>{
    if(opts.video)throw Error('Unexpected camera request')
    window.calls++
    let stream
    if(wk){
      const c=new AudioContext({sampleRate:44100}), o=c.createOscillator(), g=c.createGain(), dest=c.createMediaStreamDestination()
      o.frequency.value=449;g.gain.value=.12;o.connect(g);g.connect(dest);o.start();await c.resume()
      window.fakeContext=c;stream=dest.stream
    }else stream=await open(opts)
    window.tracks.push(...stream.getTracks());return stream
  }
},wk)
try{
 await page.goto(url)
 await page.locator('button.primary:enabled').waitFor()
 if(wk){
  await page.locator('.switch button').nth(1).click()
  await tap('调音 · 原调');await tap('升半音');await tap('完成调音')
 }
 if(process.env.FAST==='1'){
  await page.evaluate(async wk=>{
    const t=(await (await fetch('./song.json')).json()).songs[wk?'B':'A']
    const db=await new Promise((res,rej)=>{const q=indexedDB.open('soul-chorus-takes',1);q.onsuccess=()=>res(q.result);q.onerror=rej})
    const tx=db.transaction('takes','readwrite')
    const pcm=Float32Array.from({length:44100*30},(_,i)=>.11*Math.sin(i*2*Math.PI*449/44100))
    tx.objectStore('takes').put({current:{pcm,lines:[true,true,true,true]}},'chorus-v1/'+t.id+'/'+(wk?1:0))
    await new Promise((res,rej)=>{tx.oncomplete=res;tx.onabort=rej})
    db.close()
  },wk)
  await page.goto(url+'?stage=5')
 }else{
  await tap('录 30 秒副歌')
  await page.getByText('保存 30 秒 WAV').waitFor({timeout:52000})
  await page.locator('.continueFull').click()
 }
 await text('已沿用你录的第一遍副歌').waitFor();await text('4 / 16 句').waitFor()
 assert.equal(await page.evaluate(()=>window.calls),0)
 await snap('resume')
 console.log(engine,'restored original chorus')
 await page.locator('.parts button').nth(1).click();await tap('听我唱的')
 await page.locator('.eyebrow').filter({hasText:'我的演唱'}).waitFor()
 await tap('停止')
 await page.locator('.parts button').first().click()
 if(wk){
  await page.setViewportSize({width:320,height:680});await snap('narrow')
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
 }
 for(const [name,count] of [['主歌',10],['桥段',12],['最后的副歌',16]]){
  await tap('录'+name)
  await page.locator('.live').filter({hasText:'录音中'}).waitFor({timeout:45000})
  await snap('sing'+count)
  await text(count+' / 16 句').waitFor({timeout:46000})
  await page.locator('.transport .primary:enabled').waitFor()
  assert(await page.evaluate(()=>window.tracks.every(t=>t.readyState==='ended')))
  console.log(engine,name,'recorded',count)
  if(count===10){
    await page.reload();await text('10 / 16 句').waitFor()
  }else if(count===12)await tap('接着录最后的副歌 →')
 }
 await snap('complete')
 assert.deepEqual(posts,[])
 await tap('制作成品')
 await text('听听你的单曲').waitFor({timeout:75000})
 assert.deepEqual(posts,['produce/'+(wk?'B/1':'A/0')])
 await snap('master')
 await page.locator('.production audio').evaluate(a=>a.play())
 await page.waitForFunction(()=>document.querySelector('.production audio').currentTime>.35)
 for(const stem of ['修音人声','原始干声','成品']){
   await tap(stem);await page.waitForFunction(()=>document.querySelector('.production audio').currentTime>.35)
 }
 await tap('保留这版')
 await page.reload();await text('已保留这版').waitFor()
 assert.equal(await page.evaluate(()=>window.calls),0)
 const [dl]=await Promise.all([page.waitForEvent('download'),page.getByText('下载母带 WAV').click()])
 await dl.saveAs(path.join(dir,engine+'-full-master.wav'))
 await page.locator('.parts button').first().click()
 await page.locator('.lyric').first().click()
 await tap('重录这句');await page.locator('.live').filter({hasText:'准备'}).waitFor();await tap('取消本次录音')
 await text('已保留这版').waitFor()
 assert.equal(await page.locator('[role="alert"]').count(),0)
 assert.deepEqual(errors,[])
 console.log(engine,'full production, stem comparison, keep, refresh, download and cancel passed')
}catch(e){
 console.error(errors,posts)
 console.error((await page.locator('body').innerText()).slice(0,680))
 await snap('failure');throw e
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
