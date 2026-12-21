async page => {
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const base = new URL(page.url());
  const mobile = base.searchParams.has('phase4-lan');
  const pid = base.pathname.split('/').pop();
  const folder = 'output/playwright/phase4';
  const fixture = name => folder + '/fixtures/' + name + '.wav';
  const get = async path => {
    const response = await page.request.get(new URL('/api/v1' + path,base).href);
    check(response.ok(), 'API GET failed: ' + path + ' ' + response.status());
    return response.json();
  };
  const project = () => get('/projects/' + pid);
  const button = name => page.getByRole('button', {name, exact:true});
  const room = page.locator('dialog[open]');
  const mix = button('制作录唱成品');
  const retry = button('恢复原请求并检查进度');
  const upload = async name => {
    await room.locator('input[type=file]:enabled').waitFor();
    await room.getByLabel('上传干声文件').setInputFiles(fixture(name));
  };
  const release = page.locator('.release-panel');
  const issue = button('校验并生成发行包');
  const requestMatch = req => req.method() === 'POST' && req.url().endsWith('/mix-vocal');
  const errors = [], conflicts = [], injected = [];
  let intendedConflict;
  page.on('response', response => { if(response.status()===409) conflicts.push(response); });
  page.on('console', message => { if(message.type()==='error') errors.push({text:message.text(),url:message.location().url}); });
  const before = await project();
  check(before.full_assets.duration_sec === 180 && before.recording_backing.pitch_semitones === 2, 'project not at production duration or missing prepared backing');

  async function openFull() {
    await button('进入录音室').click();
    await room.getByRole('button',{name:/^完整单曲/}).click();
  }
  async function audition() {
    await button('试听干声').click();
    return room.getByLabel('干声试听').evaluate(async audio => {
      const samples = await (await fetch(audio.src)).arrayBuffer();
      const hash = async (first,last) => {
        const bytes = samples.slice(44+first*2,44+last*2);
        return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),n=>n.toString(16).padStart(2,'0')).join('');
      };
      const frames = (samples.byteLength-44)/2;
      return {frames, replaced:await hash(44100,29*44100), untouched:await hash(30*44100+441,frames)};
    });
  }

  const evidence = {};
  if (mobile) {
    await page.setViewportSize({width:390,height:844});
    const unavailable = await page.evaluate(() => {
      Object.defineProperty(AudioContext.prototype,'audioWorklet',{get:()=>undefined,configurable:true});
      return {insecure:!window.isSecureContext,randomUUID:!crypto.randomUUID,workletExplicitlyDisabled:true};
    });
    check(unavailable.insecure && unavailable.randomUUID, 'LAN test requires a real insecure context without randomUUID');
    evidence.unavailable = unavailable;
  }
  await openFull();
  if (mobile) {
    await room.getByText(/此地址无法使用麦克风/).waitFor();
    check(!await button('开始录音').isEnabled(), 'LAN HTTP offered microphone capture');
    const layout = await page.evaluate(() => {
      const dialog = document.querySelector('dialog[open]');
      return {pageWidth:document.documentElement.scrollWidth, dialogWidth:dialog.clientWidth, scrollWidth:dialog.scrollWidth};
    });
    check(layout.pageWidth===390 && layout.dialogWidth===layout.scrollWidth, 'phone room clips horizontally: '+JSON.stringify(layout));
    await page.keyboard.press('Tab');
    check(await page.evaluate(() => {
      const el = document.activeElement, style = getComputedStyle(el);
      return el.matches(':focus-visible') && el.closest('dialog') &&
        ((style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0) || style.boxShadow !== 'none');
    }), 'no visible phone keyboard focus');
    await page.screenshot({path:folder+'/phone-room.png'});
    await upload('vocal-180');
    await room.getByText(/已录 6 \/ 6 段/).waitFor();
    await mix.click();
    await room.getByRole('region',{name:'录唱成品'}).waitFor({timeout:120000});
    evidence.layout = layout;
  } else {
    const range = room.getByRole('combobox',{name:/^录制范围/});
    await range.selectOption('0');
    await upload('retake-30');
    await room.getByText(/已录 1 \/ 6 段/).waitFor();
    check(!await mix.isEnabled(), 'incomplete retake can be submitted');

    await range.selectOption('-1');
    await upload('silence-180');
    await room.getByText(/已录 6 \/ 6 段/).waitFor();
    await mix.click();
    await room.getByRole('alert').filter({hasText:'静音'}).waitFor({timeout:120000});
    check(await mix.isEnabled() && await button('试听干声').isEnabled(), 'failed DSP removed the take or blocked retry');
    check((await project()).editor_revision === before.editor_revision, 'failed DSP advanced revision');
    evidence.failedDspRetainedTake = true;

    await upload('vocal-180');
    await room.getByText(/本次干声已就位/).waitFor();
    const original = await audition();
    await range.selectOption('0');
    await upload('retake-30');
    await room.getByText(/本次干声已就位/).waitFor();
    await range.selectOption('-1');
    const assembled = await audition();
    check(assembled.frames === 7938000 && assembled.replaced !== original.replaced && assembled.untouched === original.untouched, 'retake altered samples outside its seam');
    await page.reload();
    await openFull();
    await room.getByText(/已恢复此调性与录音窗口的草稿/).waitFor();
    const restored = await audition();
    check(restored.untouched === assembled.untouched && restored.replaced === assembled.replaced, 'retake changed during reload');
    evidence.retake={original,assembled,restored};

    const cover = before.full_assets.cover_candidates[1];
    const update = await page.request.post(new URL('/api/v1/studio/select-cover',base).href, {
      data:{project_id:pid,expected_revision:before.editor_revision,selected_cover_url:cover}
    });
    check(update.ok(), 'could not advance the real project revision');
    const stalePost=page.waitForRequest(requestMatch);
    await mix.click();
    const staleRequest=await stalePost;
    intendedConflict=await staleRequest.response();
    check(intendedConflict?.status()===409 && (await intendedConflict.json()).code==='unreserved_superseded_revision',
      'intentional stale recording request did not receive its definitive conflict');
    await room.getByRole('alert').filter({hasText:/更新|载入|版本/}).waitFor();
    await button('结束已拒绝的提交，返回编辑').click();
    await room.getByText(/已结束被拒绝的提交/).waitFor();
    check(await mix.isEnabled(), 'definite stale request did not return to editing');
    const refreshed = await audition();
    check(refreshed.replaced === assembled.replaced && refreshed.untouched === assembled.untouched, 'cover-only revision discarded dry take');
    injected.push('409 unreserved_superseded_revision');

    const traceMix = () => {
      const fetchRequest = window.fetch.bind(window);
      window.fetch = async (input, options) => {
        if (!String(input).endsWith('/mix-vocal') || !(options?.body instanceof FormData)) {
          return fetchRequest(input,options);
        }
        const form=options.body, body=await form.get('raw_vocal_audio').arrayBuffer();
        const sha=await crypto.subtle.digest('SHA-256',body);
        const response=await fetchRequest(input,options);
        const receipt=await response.clone().json();
        const log=JSON.parse(sessionStorage.getItem('phase4-mix-trace') || '[]');
        log.push({status:response.status,receipt,bytes:body.byteLength,
          hash:Array.from(new Uint8Array(sha),n=>n.toString(16).padStart(2,'0')).join(''),
          fields:Object.fromEntries([...form].filter(([k])=>k!=='raw_vocal_audio'))});
        sessionStorage.setItem('phase4-mix-trace',JSON.stringify(log));
        // Forward the original browser request to the genuine server, then
        // discard the first reply before the recording client can read it.
        if(log.length===1) throw new TypeError('验收注入：提交回复丢失');
        return response;
      };
    };
    await page.addInitScript(traceMix);
    await page.evaluate(traceMix);
    const trace = () => page.evaluate(() => JSON.parse(sessionStorage.getItem('phase4-mix-trace') || '[]'));
    await mix.click();
    await room.getByRole('alert').waitFor();
    const [first] = await trace();
    check(first?.status===202 && first.receipt.task_id, 'lost response injection did not forward a genuine API job');
    injected.push('client response discarded after real server 202');
    await page.reload();
    await openFull();
    const receipt = page.waitForResponse(res => requestMatch(res.request()));
    await retry.click();
    const replayed = await receipt;
    check(replayed.status()===202 && (await replayed.json()).task_id===first.receipt.task_id, 'replay created a second task');
    await room.getByRole('region',{name:'录唱成品'}).waitFor({timeout:120000});
    const [,second]=await trace();
    check(first.hash===second.hash && first.bytes===second.bytes &&
      JSON.stringify(first.fields)===JSON.stringify(second.fields), 'replay changed request UUID, WAV bytes or options');
    evidence.replay={task:first.receipt.task_id,request:first.fields.request_id,bytes:second.bytes,hash:second.hash,opts:second.fields};
  }

  const mixed = await project(), full = mixed.human_recording;
  check(full?.duration_sec === 180 && full.processing.key === before.recording_backing.key &&
    full.backing_url === before.recording_backing.instrumental_url &&
    full.source_instrumental_url === before.full_assets.instrumental_url &&
    mixed.chorus_recording?.master_url === before.chorus_recording?.master_url,
    'full mix changed key, source, duration, or the existing chorus');
  check(mixed.editor_revision === before.editor_revision+(mobile?1:2), 'duplicate work or unexpected revision');
  check(!mixed.lyric_timing_confirmed && !mixed.bundle_download_url, 'new take retained old timing review or ZIP');
  if (mobile) check(full.master_url !== before.human_master_url && before.lyric_timing_confirmed, 'LAN replacement did not refresh the reviewed performance');
  await button('关闭录音室').click();
  await release.locator(':scope > summary').click();
  const reviewAudio = release.getByLabel('校时试听');
  check(await reviewAudio.getAttribute('src') === full.master_url, 'timing desk uses wrong master');
  await reviewAudio.evaluate(a=>a.play());
  await page.waitForFunction(() => document.querySelector('[aria-label="校时试听"]').currentTime > .2);
  await reviewAudio.evaluate(a=>a.pause());
  for(const [label,value] of Object.entries({
    '作品标题': mobile?'夜晚的来信 · 复核版':'夜晚的来信 · 录唱验收',
    '演唱者':'验收测试音源','作词者':'规则模板演示','作曲署名':'Mock 编曲'
  })) await release.getByLabel(label).fill(value);
  check(!await issue.isEnabled(), 'human ZIP enabled before timing review');
  const firstStamp=mobile?.321:.123;
  await release.getByLabel('第 1 句开始秒数').fill(String(firstStamp));
  const saved = page.waitForResponse(r=>r.url().endsWith('/lyric-timing')&&r.request().method()==='POST');
  await button('已逐句核对，确认时间').click();
  const reviewed = await saved;
  check(reviewed.ok() && (await reviewed.json()).timeline[0].start_time_sec===firstStamp, 'manual millisecond not saved exactly');
  await issue.click();
  const link=release.getByRole('link',{name:/下载已校验 ZIP/});
  await link.waitFor({timeout:120000});
  const zipUrl=await link.getAttribute('href');
  const event=page.waitForEvent('download');
  await link.click();
  const zipPath=folder+(mobile?'/release-revised.zip':'/release-initial.zip');
  await (await event).saveAs(zipPath);
  const released=await project();
  check(released.bundle_download_url===zipUrl && zipUrl!==before.bundle_download_url, 'verified ZIP is old or missing');
  await release.locator(':scope > summary').evaluate(e=>e.scrollIntoView({block:'start'}));
  if(mobile) {
    const widths=await release.evaluate(e=>({panel:e.clientWidth,scroll:e.scrollWidth,page:document.documentElement.scrollWidth}));
    check(widths.panel===widths.scroll && widths.page===390, 'phone release clips horizontally: '+JSON.stringify(widths));
    evidence.releaseWidths=widths;
  }
  await page.screenshot({path:folder+(mobile?'/phone-release.png':'/desktop-release.png')});
  if(mobile) {
    await link.scrollIntoViewIfNeeded();
    await page.screenshot({path:folder+'/phone-download.png'});
  }
  await release.getByLabel('第 1 句开始秒数').fill('0.456');
  check(await link.count()===0 && !await issue.isEnabled(), 'uncommitted timing exposed a prior validated ZIP');

  check(mobile?conflicts.length===0:conflicts.length===1&&conflicts[0].request()===intendedConflict.request(),
    'unexpected 409 response count or request');
  const unexpected=errors.slice();
  if(intendedConflict){
    const i=unexpected.findIndex(e=>e.url===intendedConflict.url()&&
      e.text==='Failed to load resource: the server responded with a status of 409 (Conflict)');
    if(i>=0)unexpected.splice(i,1);
  }
  const consoleErrors=errors.map(e=>e.text);
  const pageErrors = (await page.pageErrors()).map(String);
  check(unexpected.length===0 && pageErrors.length===0, 'unexpected browser errors: '+JSON.stringify({unexpected,pageErrors}));
  return {...evidence,project:pid,full,cover:released.selected_cover_url,
    timings:released.timeline.map(t=>t.start_time_sec),zipPath,zipUrl,consoleErrors,injected,pageErrors};
}
