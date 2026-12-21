// Exercise the real UI with offline task responses. Never launch the paid API.
const path = require('node:path');
const fs = require('node:fs');
const {createRequire} = require('node:module');
const {build} = require('esbuild');
const front = path.resolve(__dirname,'..');
const pw = createRequire(fs.realpathSync(path.join(front,'../.tools/node_modules/@playwright/cli/package.json')))('playwright-core');

async function bundle() {
  const output = await build({
    absWorkingDir:front, bundle:true, write:false, jsx:'automatic', outdir:'out', loader:{'.css':'local-css'},
    define:{'process.env.NODE_ENV':'"production"'},
    stdin:{loader:'tsx',resolveDir:front,contents:`
      import {createRoot} from 'react-dom/client';
      import {InspirationGrid} from './src/components/inspiration/InspirationGrid';
      createRoot(document.getElementById('root')).render(<InspirationGrid />);
    `},
    plugins:[{name:'no-router', setup(b) {
      b.onResolve({filter:/^next\/navigation$/},()=>({path:'router',namespace:'fake'}));
      b.onLoad({filter:/.*/,namespace:'fake'},()=>({contents:'export function useRouter(){return {}}'}));
    }}],
  });
  return output.outputFiles.find(f=>f.path.endsWith('.js')).text;
}

function silentWave() {
  const bytes = 8000*2*30;
  const wav = Buffer.alloc(44+bytes);
  wav.write('RIFF'); wav.writeUInt32LE(36+bytes,4); wav.write('WAVEfmt ',8); wav.writeUInt32LE(16,16);
  wav.writeUInt16LE(1,20); wav.writeUInt16LE(1,22); wav.writeUInt32LE(8000,24); wav.writeUInt32LE(16000,28);
  wav.writeUInt16LE(2,32); wav.writeUInt16LE(16,34); wav.write('data',36); wav.writeUInt32LE(bytes,40);
  return wav;
}

module.exports = async function openHookPage(t,engine,phase='partial',options={}) {
  const code = await bundle();
  const browser = process.env.MIC_BROWSER==='webkit' ? await pw.webkit.launch() : await pw.chromium.launch({channel:'chrome'});
  t.after(()=>browser.close());
  const page = await browser.newPage({...pw.devices['iPhone 13'],deviceScaleFactor:1});
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on('pageerror',e=>errors.push(e.message));
  const pid='proj_'+'a'.repeat(32), tid='task_'+'b'.repeat(32);
  const lines=['路边的灯渐渐亮了','你问我还想去哪里','等一班回家的夜车','等你再喊我的名字'].map((text,i)=>({line_id:'line'+i,text}));
  const pair=['ver_a','ver_b'].map((version_id,i)=>({version_id,label:'label '+version_id,duration_sec:30,
    ...phase==='historical'?{}:{instrumental:true,arrangement_source:options.sources?.[i],
      chords:Array.from({length:12},(_,n)=>['C','Am','F','G'][n%4]),
      lyric_cues:lines.map(({line_id,text},j)=>({
        line_id,start_sec:j*7+i*2,end_sec:j*7+7+i*2,
        onsets_sec:Array.from(text,(_,k)=>j*7+i*2+k*.7)}))},
    hook_audio_url:'/media/'+pid+'/'+tid+'/hook_'+version_id+'.wav'}));
  const bp = {song_title_candidates:['风'], lyrics_structured:[{section_type:'Chorus',lines}],
    direction:{genre:'温柔摇滚',band:{key:'C Major',bpm:93,a:{parts:['piano'],playing:'intimate'},b:{parts:['electric','drums'],playing:'live'}}},
    persona_diagnosis:{recommended_key:'C Major',recommended_bpm:93,vocal_coaching_tips:[]}};
  const state = {phase};
  const audition = {version_id:'ver_b',label:'试唱片段',duration_sec:30, hook_audio_url:'/media/'+pid+'/'+tid+'/audition.wav'};
  const mediaRequests = [], posts=[];
  await page.route('**/*',route=>{
    const complete=state.phase==='complete'||state.phase==='historical';
    const req=route.request();
    const url=new URL(req.url());
    if(url.pathname.includes('/media/')) mediaRequests.push(url.pathname);
    if(req.method()!=='GET') {
      posts.push(url.pathname);
      if(options.allowGeneration && url.pathname.endsWith('/studio/generate-hook-demos')){
        state.phase='complete';
        return route.fulfill({json:{task_id:tid}});
      }
      errors.push('Unexpected '+req.method()); return route.abort();
    }
    if(req.resourceType()==='document')return route.fulfill({contentType:'text/html',
      body:'<!DOCTYPE html><meta name="viewport" content="width=device-width, initial-scale=1"><main id="root" class="listening-room"></main>'});
    if(url.pathname.endsWith('/health'))return route.fulfill({json:{
      creation_mode:options.service ?? (engine==='lyria'?'gemini':'acestep'),
      capabilities:{performance_settings:true,cloud_arrangement:options.cloud}}});
    if(url.pathname.endsWith('/projects/'+pid))return route.fulfill({json:{project_id:pid,blueprint:bp,inspiration:{genre:'温柔摇滚',text_fragments:'回家的路'},mock_mode:engine==='acestep',
      music_engine:engine,active_task:complete||state.phase==='draft'?null:tid,hook_versions:complete?pair:[]}});
    if(url.pathname.endsWith('/tasks/'+tid)){
      const failed=state.phase==='failed';
      const staged=state.phase==='audition'||failed;
      const result=staged ? {audition}
        : {hook_versions:complete?pair:[pair[1]]};
      return route.fulfill({json:{task_id:tid,project_id:pid,kind:'hooks',
        status:complete?'COMPLETED':failed?'FAILED':'RUNNING',progress:complete?100:staged?20:55,
        result,error:failed?'副歌未通过检查':null}});
    }
    if(url.pathname.endsWith('.wav')){
      const wav=silentWave();
      const range=req.headers().range?.match(/^bytes=(\d+)-(\d*)$/);
      if(!range)return route.fulfill({contentType:'audio/wav',body:wav});
      const start=Number(range[1]),end=Math.min(wav.length-1,Number(range[2]||wav.length-1));
      return route.fulfill({status:206,headers:{'Accept-Ranges':'bytes',
        'Content-Range':`bytes ${start}-${end}/${wav.length}`},contentType:'audio/wav',body:wav.subarray(start,end+1)});
    }
    return route.fulfill({status:204});
  });
  await page.goto('https://offline.invalid/?resume='+pid);
  const styles=['globals','phase2','studio','recording','listening','poster'].map(base=>
    fs.readFileSync(path.join(front,'src/app',base+'.css'),'utf8')).join('\n');
  await page.addStyleTag({content:'button{background:none;border:0} h1,h2,h3,p{margin:0}'+styles});
  await page.addScriptTag({content:code});
  if(!options.stayHome) await page.getByRole('button',{name:/继续上次创作/}).click();
  const action=name=>page.getByRole('button',{name,exact:true});
  if(!options.stayHome && !options.buttonsOnly && ['partial','complete'].includes(phase))
    await action('选版与编辑 →').click();
  return {page,action,state,errors,mediaRequests,posts};
};
