// Focused browser regressions. Uses the same installed Chrome/Playwright as the
// repository CLI, an ephemeral localhost origin and the real recording component.
const {test,before,after}=require('node:test');
const assert=require('node:assert/strict');
const http=require('node:http');
const path=require('node:path');
const {createRequire}=require('node:module');
const {createHash}=require('node:crypto');
const esbuild=require('esbuild');
const {chromium}=createRequire(require('node:fs').realpathSync(path.resolve(__dirname,'../../.tools/node_modules/@playwright/cli/package.json')))('playwright-core');
let browser,server,url,wave;
before(async()=>{
  const frontend=path.resolve(__dirname,'..');
  const {outputFiles}=await esbuild.build({absWorkingDir:frontend,bundle:true,minify:true,write:false,jsx:'automatic',define:{'process.env.NODE_ENV':'"production"'},stdin:{loader:'tsx',resolveDir:frontend,contents:`
    import {createRoot} from 'react-dom/client';
    import {useState} from 'react';
    import {RecordingRoom} from './src/components/studio/RecordingRoom';
    import {ReleasePanel} from './src/components/studio/ReleasePanel';
    import {draftIdentity} from './src/lib/recording-core';
    import {defaultInput,roomStore} from './src/lib/recording-storage';
    const project={project_id:'fixture',editor_revision:4,selected_title:'Fixture',blueprint:{lyrics_structured:[],song_title_candidates:['Fixture']},timeline:[],full_assets:{duration_sec:3},recording_window:{full_song:{start_sec:0,duration_sec:3},chorus_30s:null},recording_backing:{key:'G major',pitch_semitones:0,version_id:'ver_a',source_instrumental_url:'/bed',instrumental_url:'/bed'}};
    const identity=draftIdentity({project:'fixture',native:'/bed',bed:'/bed',version:'ver_a',pitch:0,key:'G major',mode:'full_song',start:0,duration:3,lyrics:[]});
    const params=new URLSearchParams(location.search);window.store=roomStore;window.project=project;
    function Desk(){const [value,set]=useState(project);return <RecordingRoom project={value} onClose={()=>{}} onProject={next=>{if(next.project_id)set(next);}}/>;}
    const master={record_mode:'chorus_30s',master_url:'/bed',processed_vocal_url:'/bed',key:'G major',duration_sec:3,metrics:{sample_rate:44100,subtype:'PCM_24',integrated_lufs:-14,true_peak_dbtp:-1},pitch_correction_strength:.35,processing:{corrected_regions:0}};
    const withTiming={...project,human_recording:master,lyric_timing_confirmed:true,lyric_timing_source:'manual',timeline:[{line_id:'first',start_time_sec:.1}],full_assets:{...project.full_assets,cover_candidates:['/cover']},blueprint:{...project.blueprint,persona_diagnosis:{recommended_key:'G major'},lyrics_structured:[{lines:[{line_id:'first',text:'First line'}]}]}};
    function Release(){const [value,set]=useState(withTiming);return <ReleasePanel project={value} busy={false} onAudio={()=>{}} mutate={async fn=>set(await fn(new AbortController().signal))}/>;}
    (async()=>{if(params.has('seed'))await roomStore.put('draft:fixture:full_song',{identity,revision:4,settings:params.has('file')?defaultInput():{...defaultInput(),device:params.get('device')||'',hardware:'known-input',source:'manual',offset:10},parts:[new Float32Array(3*44100).fill(Number(params.get('seed')))]});
    if(params.has('result')){project.recording_window.chorus_30s={start_sec:0,duration_sec:3};project.chorus_recording=master;project.share_card_url='/card';}
    if(params.has('published'))withTiming.bundle_download_url='/published.zip';
    withTiming.mock_mode=!params.has('gemini');
    if(params.has('release')){withTiming.full_assets.full_mix_url='/reference';withTiming.guide_timeline=withTiming.timeline;window.project=withTiming;}
    createRoot(document.querySelector('main')).render(params.has('release')?<Release/>:<Desk/>);})();
  `}});
  wave=Buffer.alloc(44+44100*3*2);
  wave.write('RIFF');wave.writeUInt32LE(wave.length-8,4);wave.write('WAVEfmt ',8);wave.writeUInt32LE(16,16);
  wave.writeUInt16LE(1,20);wave.writeUInt16LE(1,22);wave.writeUInt32LE(44100,24);wave.writeUInt32LE(88200,28);
  wave.writeUInt16LE(2,32);wave.writeUInt16LE(16,34);wave.write('data',36);wave.writeUInt32LE(wave.length-44,40);
  for(let i=44;i<wave.length;i+=2)wave.writeInt16LE(Math.round(1000*Math.sin(2*Math.PI*200*(i-44)/88200)),i);
  server=http.createServer((req,res)=>{if(req.url==='/app.js'){res.setHeader('Content-Type','application/javascript');res.end(outputFiles[0].contents);}else if(req.url==='/bed'){res.setHeader('Content-Type','audio/wav');res.end(wave);}else if(req.url==='/card'){res.end('<audio src="/bed" controls></audio>');}else{res.setHeader('Content-Type','text/html; charset=utf-8');res.end('<!doctype html><main></main><script src="/app.js"></script>');}});
  await new Promise(r=>server.listen(0,'127.0.0.1',r));url='http://127.0.0.1:'+server.address().port;
  browser=await chromium.launch({channel:'chrome',headless:true});
});
after(async()=>{await browser?.close();await new Promise(r=>server?server.close(r):r());});
function mix(p){return p.getByRole('button',{name:'制作录唱成品',exact:true});}
test('switch to reference master sends only the guide for timing',async()=>{
  const ctx=await browser.newContext();
  try{
    const p=await ctx.newPage(),requests=[];
    await p.route('**/api/v1/studio/suggest-timing',async r=>{
      requests.push(r.request().postDataJSON().track);
      await r.fulfill({json:{timings:[{line_id:'first',start_sec:.321}]}});
    });
    await p.goto(url+'/?release&published&gemini');
    await p.locator('.release-panel > summary').click();
    await p.getByLabel('发行母带').selectOption('reference');
    await p.getByRole('button',{name:'用 Gemini 预填歌词时间'}).click();
    await until(()=>requests.length===1);
    assert.deepEqual(requests,['guide']);
    assert.equal(await p.getByLabel('校时试听').getAttribute('src'),'/reference');
    assert.equal(await p.getByText(/分离的导唱/).count(),1);
  }finally{await ctx.close();}
});
test('Gemini timing is opt-in and cannot silently replace an approved release',async()=>{
  const ctx=await browser.newContext();
  try{
    const p=await ctx.newPage(),requests=[];
    await p.route('**/api/v1/studio/suggest-timing',async r=>{
      requests.push(r.request().postDataJSON());
      await r.fulfill({json:{timings:[{line_id:'first',start_sec:.321}]}});
    });
    await p.goto(url+'/?release&published&gemini');
    await p.locator('.release-panel > summary').click();
    const button=p.getByRole('button',{name:'用 Gemini 预填歌词时间'});
    assert.equal(requests.length,0);
    assert.equal(await button.count(),1);
    await button.click();
    await until(async()=>await p.getByLabel('第 1 句开始秒数').inputValue()==='0.321');
    assert.deepEqual(requests,[{project_id:'fixture',expected_revision:4,track:'human'}]);
    assert.equal(await p.locator('a[href="/published.zip"]').count(),0);
    assert.equal(await p.getByRole('button',{name:'校验并生成发行包'}).isDisabled(),true);
    assert.equal(await button.isDisabled(),true);
  }finally{await ctx.close();}
});
async function draft(p){return p.evaluate(async()=>{const d=await window.store.get('draft:fixture:full_song');return {samples:d.parts.filter(Boolean).map(x=>x.length),offset:d.settings.offset};});}
async function pending(p){return p.evaluate(async()=>{const v=await window.store.get('pending:fixture');if(!v)return null;const buf=await v.file.arrayBuffer();return {id:v.id,task:v.task,options:v.options,hash:Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',buf))).map(x=>x.toString(16).padStart(2,'0')).join('')};});}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(check){for(let i=0;i<250;i++){if(await check())return;await sleep(20);}throw Error('condition not reached');}
test('device change during decoder await cannot republish the old take with new settings',async()=>{
  const ctx=await browser.newContext();try{
    const p=await ctx.newPage();await p.goto(url+'/?seed=.25');await until(()=>mix(p).isEnabled());
    await p.evaluate(()=>{AudioContext.prototype.decodeAudioData=function(){window.decodeStarted=true;return new Promise(resolve=>{
      window.finishDecode=()=>resolve(this.createBuffer(1,4*44100,44100));
    });};});
    await p.getByLabel('上传干声文件').setInputFiles({name:'delayed.wav',mimeType:'audio/wav',buffer:wave});
    await p.waitForFunction(()=>window.decodeStarted);await p.evaluate(()=>navigator.mediaDevices.dispatchEvent(new Event('devicechange')));
    await until(async()=>(await draft(p)).offset===0);
    await p.evaluate(()=>window.finishDecode());await until(()=>p.getByLabel('上传干声文件').isEnabled());
    assert.deepEqual(await draft(p),{samples:[],offset:0});assert.equal(await mix(p).isEnabled(),false);
  }finally{await ctx.close();}
});
test('recording room allows only one preview to play',async()=>{
  const ctx=await browser.newContext();try{
    const p=await ctx.newPage();
    await p.goto(url+'/?result&seed=.25&file');
    await p.getByRole('button',{name:/^完整单曲/}).click();
    await p.getByRole('button',{name:'试听伴奏'}).click();
    const backing=p.locator('.room-score audio');
    await until(()=>backing.evaluate(a=>!a.paused));
    await p.getByRole('button',{name:'试听干声'}).click();
    await p.getByLabel('干声试听').evaluate(async a=>{
      const started=new Promise(resolve=>a.addEventListener('play',resolve,{once:true}));
      await a.play();
      await started;
    });
    assert.equal(await backing.evaluate(a=>a.paused),true);
    assert.equal(await p.getByLabel('干声试听').evaluate(a=>a.paused),false);

    await p.getByRole('button',{name:'30 秒副歌'}).click();
    await p.getByRole('button',{name:'预览动态分享卡'}).click();
    const card=p.frameLocator('iframe[title="动态分享卡预览"]');
    await card.locator('audio').evaluate(a=>a.play());
    await p.getByRole('button',{name:'试听伴奏'}).click();
    await until(async()=>!await p.getByTitle('动态分享卡预览').count());
    assert.equal(await backing.evaluate(a=>a.paused),false);
  }finally{await ctx.close();}
});
test('unsaved timing hides the preceding release ZIP and blocks regenerating it',async()=>{
  const ctx=await browser.newContext();try{
    const p=await ctx.newPage();
    await p.route('**/api/v1/release/export-bundle',r=>r.fulfill({json:{checklist_verified:true,bundle_download_url:'/old.zip',file_size_mb:1}}));
    await p.route('**/api/v1/projects/fixture',async r=>r.fulfill({json:{...await p.evaluate(()=>window.project),bundle_download_url:'/old.zip'}}));
    await p.goto(url+'/?release');
    await p.locator('.release-panel summary').first().click();
    for(const label of ['演唱者','作词者','作曲署名'])await p.getByLabel(label).fill('Fixture');
    const issue=p.getByRole('button',{name:'校验并生成发行包'});
    await issue.click();
    const link=p.getByRole('link',{name:/下载已校验 ZIP/});await link.waitFor();
    await p.getByLabel('第 1 句开始秒数').fill('0.2');
    assert.equal(await link.count(),0);
    assert.equal(await issue.isEnabled(),false);
    assert.equal(await p.getByLabel('发行母带').isDisabled(),true);
    await p.getByRole('button',{name:'撤销未保存的校时'}).click();
    await p.getByLabel('发行母带').selectOption('reference');
    assert.equal(await link.count(),0);
    assert.equal(await p.getByLabel('第 1 句开始秒数').inputValue(),'0.1');
  }finally{await ctx.close();}
});
test('server invalidation removes the recovered previous release',async()=>{
  const ctx=await browser.newContext();try{
    const p=await ctx.newPage();await p.goto(url+'/?release&published');
    await p.locator('.release-panel > summary').click();
    const previous=p.getByRole('link',{name:/上次已校验发行包/});
    assert.equal(await previous.count(),1);assert.equal(await previous.getAttribute('href'),'/published.zip');
    await p.route('**/api/v1/studio/lyric-timing',async r=>r.fulfill({json:{...await p.evaluate(()=>window.project),editor_revision:5,lyric_timing_confirmed:false,bundle_download_url:null}}));
    await p.getByRole('button',{name:'保存时间草稿'}).click();
    await p.getByText(/为人工草稿，待确认/).waitFor();assert.equal(await previous.count(),0);
  }finally{await ctx.close();}
});
test('two tabs preserve original UUID and WAV across lost receipt, reload and late cleanup',async()=>{
  const ctx=await browser.newContext();const release=[];try{
    const a=await ctx.newPage(),b=await ctx.newPage(),posts=[];
    for(const p of [a,b])await p.route('**/api/v1/studio/mix-vocal',async route=>{
      const request=route.request(),form=await new Response(request.postDataBuffer(),{headers:{'Content-Type':request.headers()['content-type']}}).formData();
      const file=form.get('raw_vocal_audio');const hash=createHash('sha256').update(Buffer.from(await file.arrayBuffer())).digest('hex');
      let end;const answer=new Promise(r=>end=r);release.push(()=>end(null));
      posts.push({id:form.get('request_id'),hash,end});
      const response=await answer;if(response===null)await route.abort().catch(()=>{});else await route.fulfill({status:response.status,contentType:'application/json',body:JSON.stringify(response.body)}).catch(()=>{});
    });
    await b.route('**/api/v1/tasks/task-first',r=>r.fulfill({json:{status:'COMPLETED',progress:100,result:{}}}));
    await b.route('**/api/v1/projects/fixture',r=>r.fulfill({json:{}}));
    await a.goto(url+'/?seed=.2');await until(()=>mix(a).isEnabled());
    await b.goto(url+'/?seed=.6');await until(()=>mix(b).isEnabled());
    await mix(a).click();await until(()=>posts.length===1);const first=await pending(a);
    await mix(b).click();
    await until(async()=>posts.length>1||await b.getByRole('button',{name:'恢复原请求并检查进度'}).isEnabled());
    assert.equal((await pending(b)).id,first.id);assert.equal(posts.length,1);
    // While the first POST response is missing, a newly loaded tab must still
    // see exactly the winning bytes/options despite the second tab's draft.
    await b.reload();const retry=b.getByRole('button',{name:'恢复原请求并检查进度'});await retry.click();await until(()=>posts.length===2);
    assert.deepEqual([posts[1].id,posts[1].hash],[first.id,first.hash]);assert.equal((await pending(b)).options.calibration_offset_ms,10);
    posts[1].end({status:202,body:{task_id:'task-first'}});await until(async()=>await pending(b)===null);
    await until(()=>mix(b).isEnabled());await mix(b).click();await until(()=>posts.length===3);const newer=await pending(b);
    assert.notEqual(newer.id,first.id);assert.notEqual(newer.hash,first.hash);
    // A delayed response for the old attempt arrives after the newer claim.
    posts[0].end({status:422,body:{detail:'delayed terminal response'}});await a.getByText('delayed terminal response').waitFor();
    assert.deepEqual(await pending(b),newer);
    await b.evaluate(async id=>window.store.rejectedPost('pending:fixture',id,1,'unreserved_superseded_revision'),first.id);
    assert.equal(await b.getByRole('button',{name:'结束已拒绝的提交，返回编辑'}).count(),0);
    await b.evaluate(async id=>window.store.setPendingTask('pending:fixture',id,'obsolete-task'),first.id);
    assert.deepEqual(await pending(b),newer);
  }finally{release.forEach(f=>f());await ctx.close();}
});
for(const marked of [false,true])test(`late ${marked?'superseded proof':'busy reply'} after a same-UUID replay loses its response preserves the original body`,async()=>{
  const ctx=await browser.newContext();let finish;try{
    const a=await ctx.newPage(),b=await ctx.newPage();let posted=false;
    await a.route('**/api/v1/studio/mix-vocal',async route=>{posted=true;await new Promise(r=>finish=r);await route.fulfill({status:409,json:{detail:'controlled conflict',...(marked?{code:'unreserved_superseded_revision'}:{})}}).catch(()=>{});});
    await a.goto(url+'/?seed=.3');await mix(a).click();await until(()=>posted);const first=await pending(a);
    await b.goto(url);await b.route('**/api/v1/studio/mix-vocal',r=>r.abort('connectionreset'));
    await b.getByRole('button',{name:'恢复原请求并检查进度'}).click();await b.locator('dialog [role=alert]').waitFor();
    finish();await a.getByText('controlled conflict').waitFor();assert.deepEqual(await pending(a),first);
    await b.reload();await b.getByRole('button',{name:'恢复原请求并检查进度'}).waitFor();assert.deepEqual(await pending(b),first);
    assert.equal(await b.getByRole('button',{name:'结束已拒绝的提交，返回编辑'}).count(),0);
  }finally{finish?.();await ctx.close();}
});
for(const marked of [false,true])test(`late ${marked?'superseded proof':'validation rejection'} cannot erase a known task receipt for the same UUID`,async()=>{
  const ctx=await browser.newContext();let finish;try{
    const a=await ctx.newPage(),b=await ctx.newPage();let posted=false;
    await a.route('**/api/v1/studio/mix-vocal',async r=>{posted=true;await new Promise(done=>finish=done);await r.fulfill({status:marked?409:422,json:{detail:'old rejection',...(marked?{code:'unreserved_superseded_revision'}:{})}}).catch(()=>{});});
    await ctx.route('**/api/v1/tasks/task-known',r=>r.fulfill({json:{status:'RUNNING',progress:91}}));
    await b.route('**/api/v1/studio/mix-vocal',r=>r.fulfill({status:202,json:{task_id:'task-known'}}));
    await a.goto(url+'/?seed=.3');await mix(a).click();await until(()=>posted);
    await b.goto(url);await b.getByRole('button',{name:'恢复原请求并检查进度'}).click();await b.getByText(/91%/).waitFor();const known=await pending(b);
    finish();await until(async()=>await a.locator('dialog [role=alert]').count()||await a.getByText(/91%/).count());
    assert.deepEqual(await pending(b),known);assert.equal(known.task,'task-known');
  }finally{finish?.();await ctx.close();}
});
test('an unrelated device change during replacement decode retains a completed file-only take',async()=>{
  const ctx=await browser.newContext();try{
    const p=await ctx.newPage();await p.goto(url+'/?seed=.25&file');await until(()=>mix(p).isEnabled());
    await p.evaluate(()=>{AudioContext.prototype.decodeAudioData=function(){window.decodeStarted=true;return new Promise(resolve=>{
      const replacement=this.createBuffer(1,3*44100,44100);replacement.getChannelData(0).fill(.8);
      window.finishDecode=()=>resolve(replacement);
    });};});
    await p.getByLabel('上传干声文件').setInputFiles({name:'replacement.wav',mimeType:'audio/wav',buffer:wave});
    await p.waitForFunction(()=>window.decodeStarted);await p.evaluate(()=>{navigator.mediaDevices.dispatchEvent(new Event('devicechange'));window.finishDecode();});
    await until(()=>p.getByLabel('上传干声文件').isEnabled());assert.deepEqual(await draft(p),{samples:[132300],offset:0});
    const sample=await p.evaluate(async()=>(await window.store.get('draft:fixture:full_song')).parts[0][0]);assert.equal(sample,.25);
    assert.equal(await mix(p).isEnabled(),true);
  }finally{await ctx.close();}
});
test('the newest device list clears a removed exact input after two overlapping devicechange events',async()=>{
  const ctx=await browser.newContext();try{
    const p=await ctx.newPage();await p.addInitScript(()=>{
      window.deviceLists=[];window.gate=false;
      navigator.mediaDevices.enumerateDevices=()=>window.gate?new Promise(r=>window.deviceLists.push(r)):Promise.resolve([{kind:'audioinput',deviceId:'removed-id',label:'local mic'}]);
    });
    await p.goto(url+'/?seed=.3&device=removed-id');await until(()=>mix(p).isEnabled());
    await p.evaluate(()=>{window.gate=true;navigator.mediaDevices.dispatchEvent(new Event('devicechange'));navigator.mediaDevices.dispatchEvent(new Event('devicechange'));});
    await p.waitForFunction(()=>window.deviceLists.length===2);
    await p.evaluate(()=>{window.deviceLists[1]([{kind:'audioinput',deviceId:'survivor',label:'other'}]);window.deviceLists[0]([{kind:'audioinput',deviceId:'removed-id',label:'stale'}]);});
    const picker=p.getByRole('combobox',{name:/^麦克风/});await until(async()=>await picker.locator('option[value="survivor"]').count());
    assert.equal(await picker.inputValue(),'');assert.equal(await p.evaluate(async()=>(await window.store.get('draft:fixture:full_song')).settings.device),'');
  }finally{await ctx.close();}
});
test('a confirmed rejection can be released explicitly, but a new replay blocks a stale release',async()=>{
  const ctx=await browser.newContext();let finish;try{
    const a=await ctx.newPage(),b=await ctx.newPage();let replay=false,hold=true;
    await a.route('**/api/v1/studio/mix-vocal',r=>r.fulfill({status:409,json:{detail:'revision changed'}}));
    await ctx.route('**/api/v1/projects/fixture',r=>r.fulfill({json:{}}));
    await b.route('**/api/v1/studio/mix-vocal',async r=>{replay=true;if(hold)await new Promise(done=>finish=done);await r.fulfill({status:409,json:{detail:'revision changed'}}).catch(()=>{});});
    await a.goto(url+'/?seed=.3');await mix(a).click();const abandon=a.getByRole('button',{name:'结束已拒绝的提交，返回编辑'});
    await a.getByText('revision changed').waitFor();assert.equal(await abandon.count(),1);const first=await pending(a);
    await b.goto(url);await b.getByRole('button',{name:'恢复原请求并检查进度'}).click();await until(()=>replay);
    await abandon.click();await until(async()=>!(await abandon.count()));assert.deepEqual(await pending(b),first);
    hold=false;finish();await b.getByText('revision changed').waitFor();await b.getByRole('button',{name:'结束已拒绝的提交，返回编辑'}).click();
    await until(async()=>await pending(a)===null);await until(()=>mix(b).isEnabled());
  }finally{finish?.();await ctx.close();}
});
test('lost POST followed by definitive unreserved superseded revision can be released after reload',async()=>{
  const ctx=await browser.newContext();try{
    const p=await ctx.newPage(),requests=[];let revision=4;
    await p.route('**/api/v1/studio/mix-vocal',async r=>{
      const req=r.request(),form=await new Response(req.postDataBuffer(),{headers:{'Content-Type':req.headers()['content-type']}}).formData();
      requests.push({id:form.get('request_id'),revision:Number(form.get('expected_revision')),hash:createHash('sha256').update(Buffer.from(await form.get('raw_vocal_audio').arrayBuffer())).digest('hex')});
      if(requests.length===1)return r.abort('connectionreset');
      if(requests.at(-1).revision<revision)return r.fulfill({status:409,json:{detail:'recording revision superseded',code:'unreserved_superseded_revision'}});
      return r.abort('connectionreset');
    });
    await p.route('**/api/v1/projects/fixture',async r=>r.fulfill({json:{...await p.evaluate(()=>window.project),editor_revision:revision}}));
    await p.goto(url+'/?seed=.4');await mix(p).click();await p.locator('dialog [role=alert]').waitFor();
    const original=await pending(p);revision=5; // cover changed after a lost POST
    const retry=p.getByRole('button',{name:'恢复原请求并检查进度'});
    await retry.click();await p.getByText('recording revision superseded').waitFor();
    assert.deepEqual(requests[1],requests[0]);assert.equal(requests[1].revision,4);assert.deepEqual(await pending(p),original);
    await p.reload();await retry.waitFor();
    const release=p.getByRole('button',{name:'结束已拒绝的提交，返回编辑'});assert.equal(await release.count(),1);
    await release.click();await until(()=>mix(p).isEnabled());assert.equal(await pending(p),null);
    await mix(p).click();await until(()=>requests.length===3);
    assert.notEqual(requests[2].id,requests[0].id);assert.equal(requests[2].revision,5);assert.equal(requests[2].hash,original.hash);
  }finally{await ctx.close();}
});
