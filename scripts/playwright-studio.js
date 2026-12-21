async page => {
  if ((await (await page.request.get(new URL('/api/v1/health',page.url()).href)).json()).mock_mode !== true)
    throw Error('验收脚本只允许在 Mock 模式运行，已停止。');
  const assert=(ok,message)=>{if(!ok)throw new Error(message);};
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(20000);
  // Start from the Phase 2 -> Phase 3 project created by the real browser flow.
  const url=page.url();assert(url.includes('/studio/'),'Open a completed project first');
  const id=url.split('/').pop();
  const project=async()=>{const r=await page.request.get(`http://127.0.0.1:3000/api/v1/projects/${id}`);assert(r.ok(),'project read');return r.json();};
  await page.reload();
  await page.getByRole('button',{name:'播放歌曲',exact:true}).waitFor();
  await page.waitForFunction(()=>!document.querySelector('.transport-play').disabled);
  for(const name of ['导唱波形','伴奏波形']) {
    const canvas=page.getByRole('group',{name}).locator('canvas').first();
    await canvas.waitFor({state:'attached'});
    assert(await canvas.evaluate(c=>c.width>100 && c.height>0 && c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(v=>v>0)),`${name} must paint actual samples`);
  }
  const before=await project();
  const first=before.blueprint.lyrics_structured.flatMap(s=>s.lines)[0];
  const stamp=before.timeline.find(t=>t.line_id===first.line_id).start_time_sec;
  await page.getByRole('button',{name:'播放歌曲',exact:true}).click();
  await page.waitForFunction(()=>Number(document.querySelector('input[aria-label="播放位置"]').value)>.5);
  await page.getByRole('button',{name:'定位歌词：'+first.text,exact:true}).click();
  await page.waitForFunction(t=>Number(document.querySelector('input[aria-label="播放位置"]').value)>=t,stamp);
  await page.getByRole('button',{name:'暂停播放',exact:true}).click();
  const pos=Number(await page.getByLabel('播放位置',{exact:true}).inputValue());
  assert(pos>=stamp&&pos<stamp+3,'Lyric seek must use server timestamp');
  await page.getByRole('button',{name:'纯伴奏模式',exact:true}).click();
  assert(await page.locator('.stem-muted').count()===1,'Guide must be muted');
  await page.getByRole('button',{name:'弱导唱提词',exact:true}).click();
  assert(await page.locator('.stem-label').first().innerText().then(s=>s.includes('20%')),'Cue level');
  await page.getByRole('button',{name:'播放歌曲',exact:true}).click();
  for(const key of ['Home','End']) {
    await page.getByLabel('升降调',{exact:true}).focus();await page.keyboard.press(key);
    assert(await page.getByLabel('升降调',{exact:true}).inputValue()===(key==='Home'?'-6':'6'),'Pitch bound');
  }
  assert(await page.getByLabel('播放位置',{exact:true}).getAttribute('max')==='180','Pitch must keep duration');
  assert(Number(await page.getByLabel('播放位置',{exact:true}).inputValue())>=pos,'Pitch must not restart');
  await page.getByRole('button',{name:'回到原调',exact:true}).click();
  await page.getByRole('button',{name:'暂停播放',exact:true}).click();
  await page.getByRole('button',{name:'换词：'+first.text,exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'让这一句，更像你'});
  const choices=dialog.getByRole('group',{name:'声调一致替选句'}).getByRole('button');
  await choices.nth(2).waitFor();assert(await choices.count()===3,'Three certified alternatives');
  // Invalid manual text must leave the original intact and show server rejection.
  await dialog.getByLabel('自定义替换句').fill('风落在旧街的窗前');
  const invalid=page.waitForResponse(r=>r.url().includes('/replace-lyric'));
  await dialog.getByRole('button',{name:'采用这句'}).click();
  assert((await invalid).status()===422,'Invalid tone must fail server validation');
  assert((await project()).blueprint.lyrics_structured.flatMap(s=>s.lines)[0].text===first.text,'Invalid save changed lyric');
  await choices.nth(1).click();
  const replacement=await dialog.getByLabel('自定义替换句').inputValue();
  await dialog.getByRole('button',{name:'采用这句'}).click();await dialog.waitFor({state:'hidden'});
  await page.getByRole('button',{name:'定位歌词：'+replacement,exact:true}).waitFor();
  await page.reload();await page.getByRole('button',{name:'定位歌词：'+replacement,exact:true}).waitFor();
  assert((await project()).editor_revision===before.editor_revision+1,'Persisted revision');
  await page.getByRole('button',{name:'选择封面 2',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('[aria-label="选择封面 2"]').getAttribute('aria-pressed')==='true');
  const selected=(await project()).selected_cover_url;
  await page.getByLabel('换一种画面氛围').selectOption('blue-rain');
  await page.getByRole('button',{name:'按这个氛围重绘'}).click();
  await page.getByRole('button',{name:'选择封面 4',exact:true}).waitFor({timeout:60000});
  const redraw=await project();
  assert(redraw.selected_cover_url===selected,'Redraw discarded selection');
  assert(redraw.full_assets.instrumental_url===before.full_assets.instrumental_url,'Redraw changed audio');
  assert(redraw.blueprint.lyrics_structured.flatMap(s=>s.lines)[0].text===replacement,'Redraw discarded lyric');
  await page.getByRole('button',{name:'选择封面 4',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('[aria-label="选择封面 4"]').getAttribute('aria-pressed')==='true');
  await page.waitForFunction(()=>{const img=document.querySelector('img[alt="当前无文字专辑封面"]');return img.complete&&img.naturalWidth===3000&&img.naturalHeight===3000;});
  await page.reload();await page.getByRole('button',{name:'选择封面 4',exact:true}).waitFor();
  assert(await page.getByRole('button',{name:'选择封面 4',exact:true}).getAttribute('aria-pressed')==='true','Cover refresh persistence');
  // A second real tab retains its revision while the first saves a cover change.
  const tab=await page.context().newPage();await tab.goto(url);
  await tab.getByRole('button',{name:'换词：有人把故事轻轻念',exact:true}).click();
  const staleDialog=tab.getByRole('dialog',{name:'让这一句，更像你'});
  await staleDialog.getByRole('group',{name:'声调一致替选句'}).getByRole('button').first().click();
  await page.getByRole('button',{name:'选择封面 1',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('[aria-label="选择封面 1"]').getAttribute('aria-pressed')==='true');
  const conflict=tab.waitForResponse(r=>r.url().includes('/replace-lyric'));
  await staleDialog.getByRole('button',{name:'采用这句'}).click();assert((await conflict).status()===409,'Stale tab must get conflict');
  assert((await project()).blueprint.lyrics_structured.flatMap(s=>s.lines)[1].text==='有人把故事轻轻念','Stale tab overwrote lyric');
  await tab.keyboard.press('Escape');await staleDialog.waitFor({state:'hidden'});await tab.close();
  await page.screenshot({path:'output/playwright/phase3-desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Mobile horizontal overflow');
  await page.getByRole('button',{name:'换词：有人把故事轻轻念',exact:true}).click();
  await page.getByRole('dialog').waitFor();
  assert(await page.evaluate(()=>document.querySelector('dialog').contains(document.activeElement)),'Dialog must receive keyboard focus');
  await page.screenshot({path:'output/playwright/phase3-mobile-dialog.png',fullPage:true});
  await page.keyboard.press('Escape');await page.getByRole('dialog').waitFor({state:'hidden'});
  await page.screenshot({path:'output/playwright/phase3-mobile.png',fullPage:true});
  await page.setViewportSize({width:1440,height:1050});
  // Fail one stem, then recover without allowing half-loaded playback.
  await page.route('**/instrumental.wav',route=>route.fulfill({status:503,body:'injected acceptance failure'}));
  await page.reload();await page.getByRole('button',{name:'重新加载音轨',exact:true}).waitFor();
  assert(await page.getByRole('button',{name:'播放歌曲',exact:true}).isDisabled(),'Failed stem must block playback');
  await page.unroute('**/instrumental.wav');await page.getByRole('button',{name:'重新加载音轨',exact:true}).click();
  await page.waitForFunction(()=>!document.querySelector('.transport-play').disabled);
  await page.getByRole('button',{name:'播放歌曲',exact:true}).click();
  await page.waitForFunction(()=>Number(document.querySelector('input[aria-label="播放位置"]').value)>.5);
  assert(errors.length===0,`Runtime errors: ${errors.join('; ')}`);
  await page.getByRole('button',{name:'暂停播放',exact:true}).click();
  return {projectId:id,checks:['two real waveforms','transport and lyric seek','three modes','pitch bounds and fixed duration','invalid tone rejected','three alternatives and persistence','cover selection/redraw persistence','stale tab conflict','mobile and keyboard','failed stem retry','no page errors'],pageErrors:errors};
}
