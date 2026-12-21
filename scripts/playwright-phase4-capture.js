async page => {
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  if (page.url() === 'about:blank') {
    const attemptedNetwork = [];
    await page.route(/^https?:/, request => {
      attemptedNetwork.push(request.request().url());
      return request.abort();
    });
    await page.setContent('<input type="file" aria-label="本地分享卡">');
    await page.getByLabel('本地分享卡').setInputFiles('output/playwright/phase4/share.html');
    const objectUrl = await page.getByLabel('本地分享卡').evaluate(el =>
      URL.createObjectURL(el.files[0]));
    await page.goto(objectUrl);
    const audio = page.getByLabel('播放录唱副歌');
    await audio.evaluate(a=>a.play());
    await page.locator('li.active').first().waitFor();
    await page.waitForFunction(() => document.querySelector('audio').currentTime > .2);
    const state = await page.locator('.disc').evaluate(el=>getComputedStyle(el).animationPlayState);
    check(state === 'running' && await audio.evaluate(a=>a.duration) === 30 && !attemptedNetwork.length,
      'downloaded card requires network or failed to play and animate');
    return {duration:30, vinyl:state, attemptedNetwork};
  }
  const button = name => page.getByRole('button', {name, exact: true});
  const room = page.locator('dialog[open]');
  const project = () => page.evaluate(async () => (await fetch('/api/v1/projects/' + location.pathname.split('/').pop())).json());
  const failures = [];
  page.on('console', msg => { if (msg.type() === 'error') failures.push(msg.text()); });
  await page.addInitScript(() => {
    const NativeContext = window.AudioContext;
    const NativeWorklet = window.AudioWorkletNode;
    const start = AudioBufferSourceNode.prototype.start;
    const devices = navigator.mediaDevices;
    const enumerate = devices.enumerateDevices.bind(devices);
    const acquire = devices.getUserMedia.bind(devices);
    const fixture = window.phase4Signal = {phase: 'before', trace: [], tracks: [], contexts: [], starts: [], worklets: []};
    window.AudioContext = class extends NativeContext {
      constructor(options) { super(options); fixture.contexts.push(this); }
    };
    window.AudioWorkletNode = class extends NativeWorklet {
      constructor(ctx, name, options) {
        super(ctx, name, options);
        fixture.worklets.push({phase: fixture.phase, ...options.processorOptions});
      }
    };
    devices.enumerateDevices = async () => {
      fixture.trace.push([fixture.phase, 'enumerate']);
      const known = fixture.phase === 'before' || (fixture.phase === 'after' && fixture.permissionCalled);
      return (await enumerate()).map(d => ({
        kind: d.kind, deviceId: d.deviceId, groupId: d.groupId,
        label: d.kind === 'audioinput' ? (known ? 'Bluetooth HFP fixture' : '') : d.label
      }));
    };
    devices.getUserMedia = async constraints => {
      fixture.trace.push([fixture.phase, 'acquire']);
      fixture.permissionCalled = true;
      if (fixture.phase === 'denied') throw new DOMException('fixture permission denied', 'NotAllowedError');
      const real = await acquire(constraints);
      const settings = real.getAudioTracks()[0].getSettings();
      real.getTracks().forEach(track => track.stop());
      const ctx = fixture.contexts.at(-1);
      const destination = ctx.createMediaStreamDestination();
      const track = destination.stream.getAudioTracks()[0];
      track.getSettings = () => settings;
      fixture.tracks.push(track);
      const generator = ctx.createOscillator(), gain = ctx.createGain();
      generator.frequency.value = 220;
      gain.gain.value = fixture.phase === 'capture' ? .2 : .003;
      generator.connect(gain).connect(destination);
      generator.start();
      if (fixture.phase.startsWith('echo')) fixture.echo = {ctx, destination};
      if (fixture.phase === 'late') await new Promise(resolve => { fixture.release = resolve; });
      return destination.stream;
    };
    AudioBufferSourceNode.prototype.start = function (...args) {
      if (this.buffer) fixture.starts.push({phase: fixture.phase, frames: this.buffer.length, args});
      // A controlled acoustic path: route each actual speaker probe into the
      // capture stream 73 ms later at lower level. The app estimates the delay.
      if (fixture.phase.startsWith('echo') && this.context === fixture.echo?.ctx && this.buffer?.length === 1103) {
        const delayed = this.context.createBufferSource(), attenuation = this.context.createGain();
        const copy = this.context.createBuffer(1, this.buffer.length, this.context.sampleRate);
        copy.copyToChannel(this.buffer.getChannelData(0), 0);
        delayed.buffer = copy;
        attenuation.gain.value = .6;
        delayed.connect(attenuation).connect(fixture.echo.destination);
        start.call(delayed, args[0] + (fixture.phase === 'echo' ? .073 : 0));
      }
      return start.apply(this, args);
    };
  });
  await page.reload();
  await button('进入录音室').click();
  const change = phase => page.evaluate(value => { window.phase4Signal.phase = value; window.phase4Signal.permissionCalled = false; }, phase);
  const ended = () => page.evaluate(() => window.phase4Signal.tracks.map(t => t.readyState));
  await button('开始录音').click();
  await button('了解风险，继续使用').waitFor();
  const early = await page.evaluate(() => window.phase4Signal.trace.filter(([phase]) => phase === 'before'));
  check(early.some(([,event]) => event === 'enumerate') && early.every(([,event]) => event !== 'acquire'), 'Bluetooth label reached permission without consent');
  await button('了解风险，继续使用').click();
  await page.getByText('已接受蓝牙录音风险。', {exact:true}).waitFor();
  await button('开始录音').click();
  await page.getByText(/伴奏播放中，麦克风已开启/).waitFor();
  await page.getByRole('button', {name:/取消录音/}).click();
  await page.waitForFunction(() => window.phase4Signal.tracks[0]?.readyState === 'ended' && window.phase4Signal.contexts.at(-1)?.state === 'closed');
  const beforeTrace = await page.evaluate(() => window.phase4Signal.trace.filter(([phase]) => phase === 'before').map(([,event])=>event));
  check(beforeTrace.indexOf('enumerate') < beforeTrace.indexOf('acquire'), 'enumeration did not precede permission');

  // Reset the earlier Bluetooth bypass before testing the other permission paths.
  await page.getByRole('combobox', {name:/^麦克风/}).selectOption({index:1});
  await page.getByRole('combobox', {name:/^麦克风/}).selectOption('');
  await change('after');
  await button('开始录音').click();
  await button('了解风险，继续使用').waitFor();
  check((await ended()).at(-1) === 'ended', 'post-permission Bluetooth stream leaked');
  await button('改用其他麦克风').click();
  await change('denied');
  await button('开始录音').click();
  await room.getByRole('alert').waitFor();
  check(await button('开始录音').isEnabled(), 'permission denial left room locked');
  await page.getByText(/设备类型未知，授权后将重新检查/).waitFor();

  await change('late');
  await button('开始录音').click();
  await page.waitForFunction(() => !!window.phase4Signal.release);
  await button('关闭录音室').click();
  await page.evaluate(() => window.phase4Signal.release());
  await page.waitForFunction(() => window.phase4Signal.tracks.every(t => t.readyState === 'ended') && window.phase4Signal.contexts.at(-1).state === 'closed');
  await button('进入录音室').click();
  await room.locator('input[type=file]:enabled').waitFor();
  await room.getByLabel('上传干声文件').setInputFiles('output/playwright/phase4/fixtures/vocal-30.wav');
  await room.getByText(/已录 1 \/ 1 段/).waitFor();
  await room.getByRole('combobox', {name:/^录音升降调/}).selectOption('2');
  check(!await button('制作录唱成品').isEnabled(), 'new key could submit the preceding draft');
  await button('准备所选调性伴奏').click();
  await page.waitForFunction(() => document.querySelector('.score-heading')?.textContent.includes('+2 半音'), null, {timeout:65000});
  await room.getByText(/已录 0 \/ 1 段/).waitFor();
  const prepared = await project();
  check(prepared.recording_backing.pitch_semitones === 2 && prepared.recording_backing.instrumental_url !== prepared.full_assets.instrumental_url, 'prepared backing did not change');

  const calibration = room.locator('summary').filter({hasText:'录音延迟'});
  await calibration.click();
  await change('quiet');
  await button('测量回环延迟').click();
  await room.getByText(/未找到三个一致的回声/).waitFor();
  check((await calibration.textContent()).includes('未校准'), 'constant low signal became a successful calibration');
  const offset = async () => Number((await calibration.textContent()).match(/([+-]?\d+) ms/)[1]);
  // The browser's MediaStream bridge adds its own buffering. Measure that
  // independently in the control run before adding the fixed test delay.
  await change('echo-control');
  await button('测量回环延迟').click();
  await room.getByText(/三次回声一致，已采用实测延迟/).waitFor();
  const control = await offset();
  await change('echo');
  await button('测量回环延迟').click();
  await room.getByText(/三次回声一致，已采用实测延迟/).waitFor();
  const measured = await offset();
  check(Math.abs((measured - control) - 73) <= 6, `known 73 ms shift measured as ${measured-control} ms (${measured} minus ${control})`);
  await calibration.click();
  await page.screenshot({path:'output/playwright/phase4/desktop-room.png'});

  await change('capture');
  await button('开始录音').click();
  await room.getByText(/已录 1 \/ 1 段/).waitFor({timeout:65000});
  await button('试听干声').click();
  const pcm = await room.getByLabel('干声试听').evaluate(async audio => {
    const wav = new DataView(await (await fetch(audio.src)).arrayBuffer());
    let squares = 0, peak = 0, cycles = 0, previous = 0;
    for (let i = 44; i < wav.byteLength; i += 2) {
      const x = wav.getInt16(i, true)/32768;
      squares += x*x;
      peak = Math.max(peak, Math.abs(x));
      if (x > 0 && previous <= 0) cycles++;
      previous = x;
    }
    const frames = (wav.byteLength-44)/2, rate = wav.getUint32(24,true);
    return {frames, rate, rms: Math.sqrt(squares/frames), peak, hz: cycles*rate/frames};
  });
  check(pcm.frames === 1323000 && pcm.rate === 44100 && pcm.rms > .12 && Math.abs(pcm.hz - 220) < 2, JSON.stringify(pcm));
  const timing = await page.evaluate(() => ({
    audio:window.phase4Signal.starts.filter(e => e.phase === 'capture'),
    worklet:window.phase4Signal.worklets.find(e => e.phase === 'capture'),
    tracks:window.phase4Signal.tracks.map(t=>t.readyState),
    contexts:window.phase4Signal.contexts.map(c=>c.state)
  }));
  const schedule = timing.audio.find(t => t.frames === 7938000).args;
  check(Math.abs(schedule[0] - (timing.worklet.startFrame/44100+2)) < .00001, 'count-in and backing clock drifted');
  check(schedule[1] === prepared.recording_window.chorus_30s.start_sec && schedule[2] === 30, 'backing played wrong prepared window');
  check(timing.worklet.endFrame-timing.worklet.startFrame === 32*44100+Math.ceil(measured*44100/1000), 'capture did not retain the positive calibration tail');
  check(timing.tracks.every(s => s === 'ended') && timing.contexts.at(-1) === 'closed', 'automatic stop left open audio resources');

  await page.reload();
  await button('进入录音室').click();
  await room.getByText(/已恢复此调性与录音窗口的草稿/).waitFor();
  const submission = page.waitForResponse(res => res.request().method() === 'POST' && res.url().endsWith('/mix-vocal'));
  await button('制作录唱成品').click();
  check((await submission).status() === 202, 'recorded draft did not reach the backend');
  await room.getByRole('region', {name:'录唱成品'}).waitFor({timeout:120000});
  const after = await project(), chorus = after.chorus_recording;
  check(chorus.calibration_source === 'loopback' && chorus.calibration_offset_ms === measured &&
    chorus.latency_offset_ms === 0 && chorus.pitch_semitones === 2, 'recording calibration or key provenance changed on submit');
  check(chorus.duration_sec === 30 && chorus.processing.key === prepared.recording_backing.key &&
    chorus.backing_url === prepared.recording_backing.instrumental_url && after.human_master_url === null,
    'chorus processing used a different key, source, or full master pointer');
  const resultAudio = room.getByLabel('播放录唱成品');
  await resultAudio.evaluate(a => a.play());
  await page.waitForFunction(() => document.querySelector('[aria-label="播放录唱成品"]').currentTime > .2);
  await page.screenshot({path:'output/playwright/phase4/desktop-result.png'});
  await button('预览动态分享卡').click();
  const card = page.frameLocator('iframe[title="动态分享卡预览"]');
  const shareAudio = card.getByLabel('播放录唱副歌');
  const vinyl = card.locator('.disc');
  check(await vinyl.evaluate(el => getComputedStyle(el).animationPlayState) === 'paused', 'share card animates before playback');
  check(await resultAudio.evaluate(a => a.paused), 'opening card left result playing');
  await shareAudio.evaluate(a => a.play());
  await card.locator('li.active').first().waitFor();
  check(await vinyl.evaluate(el => getComputedStyle(el).animationPlayState) === 'running', 'share card vinyl does not animate with audio');
  await shareAudio.evaluate(a => a.pause());
  check(await vinyl.evaluate(el => getComputedStyle(el).animationPlayState) === 'paused', 'share card vinyl does not stop when paused');
  const download = page.waitForEvent('download');
  await room.getByRole('link', {name:'下载动态分享卡 HTML'}).click();
  await (await download).saveAs('output/playwright/phase4/share.html');
  check(failures.length === 0, 'browser console errors: ' + JSON.stringify(failures));
  const pageErrors = (await page.pageErrors()).map(String);
  check(pageErrors.length === 0, 'page errors: ' + JSON.stringify(pageErrors));
  return {project: after.project_id, beforeTrace, deniedRecovered:true, lateCleanup:timing.tracks, measured, bridgeControl:control, inducedDelay:73, quietRejected:true, pcm, timing, chorus, pageErrors, consoleErrors:failures};
}
