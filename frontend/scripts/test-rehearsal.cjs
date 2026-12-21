// Run only against the read-only local chorus server. No model requests.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')
const root=path.resolve(__dirname,'../..')
const pw=require('node:module').createRequire(fs.realpathSync(path.join(root,'.tools/node_modules/@playwright/cli/package.json')))('playwright-core')
const dir=path.join(root,'output/rehearsal'), url=fs.readFileSync(path.join(dir,'url'),'utf8')
const engine=process.argv[2]||'chromium'
;(async()=>{
const browser=await pw[engine].launch(engine==='chromium'?{channel:'chrome',args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--use-file-for-fake-audio-capture='+path.join(root,'output/playwright/mode1-step1/input.wav')]}:{})
const page=await browser.newPage({...pw.devices['iPhone 13'],deviceScaleFactor:1,acceptDownloads:true})
const logs=[],unexpected=[]
const snap=k=>page.screenshot({path:path.join(dir,engine+'-'+k+'.png'),fullPage:true})
const button=name=>page.getByRole('button',{name,exact:true})
const tap=async name=>button(name).click()
const text=s=>page.getByText(s,{exact:true})
const loaded=async()=>page.locator('button.primary:enabled').waitFor()
page.setDefaultTimeout(12000)
page.on('pageerror',e=>logs.push(e.message))
page.on('console',msg=>{if(msg.type()==='error')logs.push(msg.text().slice(0,120))})
page.on('request',r=>{if(!['GET','HEAD'].includes(r.method())||!['blob:',new URL(url).protocol].includes(new URL(r.url()).protocol)||new URL(r.url()).origin!==new URL(url).origin)unexpected.push(r.method())})
await page.addInitScript(()=>{
  window.mic=0
  const media=navigator.mediaDevices
  if(!media)return
  const open=media.getUserMedia.bind(media)
  media.getUserMedia=(opts)=>{window.mic++;if(opts.video)throw Error('Unexpected video');return open(opts)}
})
try{
 await page.goto(url); await loaded()
 assert.equal(await page.evaluate(()=>window.mic),0)
 assert.equal(await page.evaluate(()=>window.isSecureContext),true)
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
 await snap('home')
 if(engine==='chromium'){
  await tap('录 30 秒副歌')
  await page.locator('.live').filter({hasText:/录音中/}).waitFor()
  await snap('sing')
  console.log('Recording 30 s on mobile viewport')
  await page.getByText('保存 30 秒 WAV').waitFor({timeout:41000})
  assert.equal(await page.evaluate(()=>window.mic),1)
  await snap('ready')
  const [dl]=await Promise.all([page.waitForEvent('download'),page.getByText('保存 30 秒 WAV').click()])
  await dl.saveAs(path.join(dir,'test-mix.wav'))
  await tap('听我唱的');await page.locator('.played').first().waitFor();await tap('停止回听')
  await page.locator('.switch button').nth(1).click();await loaded()
  assert.equal(await text('听我唱的').count(),0)
  await page.locator('.switch button').first().click();await loaded()
  await page.getByText('保存 30 秒 WAV').waitFor()
  await page.reload();await loaded();await page.getByText('保存 30 秒 WAV').waitFor()
  await tap('调音 · 原调');await tap('降半音');await loaded()
  assert.equal(await text('听我唱的').count(),0)
  await tap('升半音');await loaded();await tap('完成调音')
  await page.getByText('保存 30 秒 WAV').waitFor()
  await page.locator('.lyric').nth(1).click();await tap('重录这句')
  await page.locator('.live').filter({hasText:/录音中/}).waitFor()
  await page.getByText('切换上一遍').waitFor({timeout:16000})
  await tap('切换上一遍');await page.getByText('保存 30 秒 WAV').waitFor()
  const [undo]=await Promise.all([page.waitForEvent('download'),page.getByText('保存 30 秒 WAV').click()])
  await undo.saveAs(path.join(dir,'test-undo.wav'))
  assert.deepEqual(fs.readFileSync(path.join(dir,'test-mix.wav')),fs.readFileSync(path.join(dir,'test-undo.wav')))
  console.log('A full, playback, download, A/B isolation, refresh, pitch, punch-in and undo passed')
 }else{
  await tap('听这一句');await page.locator('.played').first().waitFor();await tap('停止示范')
  await page.locator('.switch button').nth(1).click();await loaded()
  await tap('调音 · 原调');await tap('升半音');await loaded();await tap('完成调音')
  await tap('纯伴奏');await tap('听副歌');await page.locator('.played').first().waitFor()
  await snap('key');await tap('停止');await tap('听整首')
  await page.waitForFunction(()=>document.querySelector('audio').currentTime>0.1)
  await page.locator('.switch button').last().click()
  await page.setViewportSize({width:320,height:640})
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
  await snap('small');assert.equal(await page.evaluate(()=>window.mic),0)
  console.log('WebKit iPhone preview, sentence, B shifted bed, full song, 320px layout passed')
  await page.evaluate(()=>{
    // Never open a hardware microphone on the developer machine.
    window.tracks=[]
    window.contexts=[]
    window.fakeMic=navigator.mediaDevices
    Object.defineProperty(navigator,'mediaDevices',{value:window.fakeMic})
    window.fakeMic.getUserMedia=async opts=>{
      const audio=new AudioContext({sampleRate:44100})
      window.contexts.push(audio)
      const o=audio.createOscillator(),g=audio.createGain()
      o.frequency.value=262;g.gain.value=.13;o.connect(g);o.start()
      if(opts.video) throw Error('video input requested')
      window.mic++
      const destination=audio.createMediaStreamDestination()
      g.connect(destination)
      await audio.resume()
      window.tracks.push(...destination.stream.getTracks())
      return destination.stream
    }
  })
  await tap('录 30 秒副歌')
  await page.locator('.live').filter({hasText:/准备 ·/}).or(page.getByRole('alert')).first().waitFor()
  if(await page.getByRole('alert').count())throw Error('No countdown '+JSON.stringify(await page.evaluate(()=>[window.mic,window.tracks.length,window.contexts.map(c=>c.state)])))
  await tap('取消本次录音')
  assert(await page.evaluate(()=>window.tracks.length>0 && window.tracks.every(t=>t.readyState==='ended')))
  await tap('录 30 秒副歌')
  await page.locator('.live').filter({hasText:/录音中/}).waitFor()
  await page.getByText('保存 30 秒 WAV').waitFor({timeout:41000})
  await snap('recorded')
  assert(await page.evaluate(()=>window.tracks.every(t=>t.readyState==='ended')))
  await tap('听我唱的');await page.locator('.played').first().waitFor();await tap('停止回听')
  await page.reload()
  await page.getByText('保存 30 秒 WAV').waitFor()
  assert.equal(await page.locator('.switch button').nth(1).getAttribute('aria-pressed'),'true')
  await button('调音 · +1 半音').waitFor()
  const data=await page.getByText('保存 30 秒 WAV').evaluate(a=>[a.protocol,a.download])
  assert.equal(data[0],'blob:');assert(data[1].includes('B版-+1'))
  console.log('WebKit synthetic input B +1, cancelled count-in, 30 s capture, release, playback and refresh passed')
 }
 assert.deepEqual(logs,[]);assert.deepEqual(unexpected,[])
}catch(e){
 console.log('errors',logs,unexpected)
 console.log((await page.locator('body').innerText()).slice(0,500));await snap('failure');throw e
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
