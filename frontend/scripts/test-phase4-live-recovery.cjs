// Read-only browser probes for a published full song. Local drafts are scoped to
// an isolated, disposable browser context. Never mix, export or edit the server project.
const {test, before, after}=require('node:test');
const assert=require('node:assert/strict');
const {createRequire}=require('node:module');
const fs=require('node:fs');
const path=require('node:path');
const {createHash}=require('node:crypto');
const {chromium}=createRequire(fs.realpathSync(path.join(__dirname,'../../.tools/node_modules/@playwright/cli/package.json')))('playwright-core');
const root=path.join(__dirname,'../..'),folder=path.join(root,'output/playwright/phase4');
const pid=JSON.parse(fs.readFileSync(path.join(folder,'capture.json'),'utf8')).project;
const base=process.env.WEB_URL||'http://127.0.0.1:3000';
const project=async()=>{const r=await fetch(base+'/api/v1/projects/'+pid);assert.ok(r.ok);return r.json();};
let browser,initial;
before(async()=>{initial=await project();assert.ok(initial.bundle_download_url);browser=await chromium.launch({channel:'chrome',headless:true});});
after(async()=>{await browser?.close();const current=await project();assert.equal(current.editor_revision,initial.editor_revision);assert.equal(current.bundle_download_url,initial.bundle_download_url);});
async function open(){
  const ctx=await browser.newContext();
  await ctx.route('**/api/**',r=>r.request().method()==='GET'?r.continue():r.abort());
  const p=await ctx.newPage();p.setDefaultTimeout(10000);
  await p.goto(base+'/studio/'+pid);return {ctx,p};
}
test('reload recovers the persisted validated ZIP with unchanged bytes',async()=>{
  const {ctx,p}=await open();try{
    await p.reload();await p.locator('.release-panel > summary').click();
    const link=p.getByRole('link',{name:/上次已校验发行包/});
    assert.equal(await link.count(),1);assert.equal(await link.getAttribute('href'),initial.bundle_download_url);
    const transfer=p.waitForEvent('download');await link.click();
    const stream=await (await transfer).createReadStream(),hash=createHash('sha256');
    for await(const chunk of stream)hash.update(chunk);
    const actual=hash.digest('hex');
    const expected=createHash('sha256').update(fs.readFileSync(path.join(folder,'release-revised.zip'))).digest('hex');
    assert.equal(actual,expected);
    await p.getByLabel('演唱者').fill('未保存的署名');assert.equal(await link.count(),0);
    await p.reload();await p.locator('.release-panel > summary').click();assert.equal(await link.count(),1);
    await p.getByLabel('第 1 句开始秒数').fill('.456');assert.equal(await link.count(),0);
    assert.equal(await p.getByRole('button',{name:'校验并生成发行包'}).isEnabled(),false);
    console.log('published ZIP SHA-256',actual);
  }finally{await ctx.close();}
});
test('first microphone retake preserves imported segments across cancel, failure and success',async()=>{
  const {ctx,p}=await open();try{
    await p.evaluate(()=>{
      // Controlled system input. RecordingRoom still acquires the stream,
      // schedules the real backing and captures PCM through its real worklet.
      const fixture=window.micFixture={contexts:[]};
      navigator.mediaDevices.enumerateDevices=async()=>[{kind:'audioinput',deviceId:'wired',label:'Wired mic'}];
      navigator.mediaDevices.getUserMedia=async()=>{
        const audio=new AudioContext({sampleRate:44100}),out=audio.createMediaStreamDestination();
        const tone=audio.createOscillator(),gain=audio.createGain();tone.frequency.value=392;gain.gain.value=.1;
        tone.connect(gain).connect(out);tone.start();fixture.contexts.push(audio);await audio.resume();return out.stream;
      };
    });
    await p.getByRole('button',{name:'进入录音室'}).click();const room=p.locator('dialog[open]');
    const upload=async file=>{
      await room.getByLabel('上传干声文件').setInputFiles(path.join(folder,'fixtures',file+'.wav'));
      await room.getByText(/本次干声已就位/).waitFor();
    };
    async function snapshot(mode){
      return p.evaluate(async key=>{
        const open=indexedDB.open('soulcomposer.recordings.v1');
        const db=await new Promise((ok,no)=>{open.onsuccess=()=>ok(open.result);open.onerror=no;});
        try{
          const req=db.transaction('room').objectStore('room').get(key);
          const draft=await new Promise((ok,no)=>{req.onsuccess=()=>ok(req.result);req.onerror=no;});
          if(!draft)return null;
          return {hardware:draft.settings.hardware,parts:await Promise.all(draft.parts.map(async x=>x&&({
            frames:x.length,rms:Math.sqrt(x.subarray(44100,88200).reduce((sum,v)=>sum+v*v,0)/44100),hash:Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',x)),n=>n.toString(16).padStart(2,'0')).join('')
          })))};
        }finally{db.close();}
      },'draft:'+pid+':'+mode);
    }
    await upload('vocal-30');const chorus=await snapshot('chorus_30s');
    await room.getByRole('button',{name:/^完整单曲/}).click();await upload('vocal-180');
    const original=await snapshot('full_song');assert.equal(original.parts.length,6);assert.equal(original.hardware,'');
    const range=room.getByRole('combobox',{name:/录制范围/}),mix=room.getByRole('button',{name:'制作录唱成品'});
    await range.selectOption('2');
    const record=room.getByRole('button',{name:'开始录音'}),cancel=room.getByRole('button',{name:/取消录音/});
    await record.click();await p.waitForFunction(()=>document.querySelector('.room-messages')?.textContent.includes('预备')||document.querySelector('dialog [role=alert]'));
    if(await cancel.isVisible())await cancel.click();
    assert.deepEqual(await snapshot('full_song'),original,'cancel changed completed file draft');
    await room.getByText(/已取消本次操作/).waitFor();
    assert.deepEqual(await snapshot('chorus_30s'),chorus);assert.ok(await mix.isEnabled());
    // Select an explicit input for the first time and force a backing-read failure after acquisition.
    await room.getByRole('combobox',{name:/^麦克风/}).selectOption('wired');
    await p.route('**'+initial.recording_backing.instrumental_url,r=>r.fulfill({status:503,body:'test'}),{times:1});
    await record.click();await room.getByText(/无法读取当前调性的伴奏/).waitFor();
    assert.deepEqual(await snapshot('full_song'),original);assert.deepEqual(await snapshot('chorus_30s'),chorus);
    await record.click();await room.getByText(/本次干声已就位/).waitFor({timeout:65000});
    const retake=await snapshot('full_song');assert.ok(retake.hardware);assert.ok(await mix.isEnabled());
    assert.equal(retake.parts.length,6);assert.equal(retake.parts[2].frames,30*44100+441);
    assert.notEqual(retake.parts[2].hash,original.parts[2].hash);
    assert.ok(Math.abs(retake.parts[2].rms-.1/Math.sqrt(2))<.001,'retake did not capture the controlled mic tone');
    for(const i of [0,1,3,4,5])assert.deepEqual(retake.parts[i],original.parts[i]);
    assert.deepEqual(await snapshot('chorus_30s'),chorus);
    await p.reload();await p.getByRole('button',{name:'进入录音室'}).click();
    await room.getByRole('button',{name:/^完整单曲/}).click();await room.getByText(/已恢复此调性/).waitFor();
    assert.deepEqual(await snapshot('full_song'),retake);assert.ok(await mix.isEnabled());
    await p.evaluate(()=>navigator.mediaDevices.dispatchEvent(new Event('devicechange')));
    await room.getByText(/设备发生变化，请重新校准/).waitFor();
    assert.deepEqual((await snapshot('full_song')).parts,[]);assert.equal(await mix.isEnabled(),false);
    assert.deepEqual(await snapshot('chorus_30s'),chorus);
    console.log('retake RMS',retake.parts[2].rms,'frames',retake.parts.map(x=>x.frames),'segment 3 SHA-256',retake.parts[2].hash);
  }finally{await ctx.close();}
});
