async page => {
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  await page.goto('http://127.0.0.1:3000/');
  await page.getByRole('button',{name:'哼唱旋律',exact:true}).click();
  await page.evaluate(() => {
    window.__capturedTracks = [];
    const original = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async (...args) => {
      const stream = await original(...args);
      window.__capturedTracks.push(...stream.getTracks());
      return stream;
    };
  });
  await page.getByRole('button', {name:'开始哼唱',exact:true}).click();
  await page.getByText('准备好，轻轻哼唱').waitFor();
  await page.getByRole('button', {name:'取消',exact:true}).click();
  assert(await page.evaluate(() => window.__capturedTracks.length > 0 && window.__capturedTracks.every(t => t.readyState === 'ended')), 'Countdown cancel must release all tracks');
  assert(await page.locator('.creation-bar button').isDisabled(), 'Cancel cannot activate humming category');
  await page.getByRole('button', {name:'开始哼唱',exact:true}).click();
  await page.getByRole('button', {name:'完成录音'}).waitFor();
  assert(await page.getByRole('button', {name:'完成录音'}).isDisabled(), 'Recording must last at least 8 seconds');
  await page.getByLabel('回听我的哼唱').waitFor({timeout:25000});
  await page.waitForFunction(() => document.querySelector('.humming-preview audio').readyState >= 1);
  const duration = await page.getByLabel('回听我的哼唱').evaluate(e => e.duration);
  assert(duration >= 8 && duration <= 15, `Invalid recording duration ${duration}`);
  assert(await page.evaluate(() => window.__capturedTracks.every(t => t.readyState === 'ended')), 'Auto-stop must release all tracks');
  await page.evaluate(duration => { window.__recordingEvidence = { duration, allTracksEnded: window.__capturedTracks.every(t => t.readyState === 'ended') }; }, duration);
  await page.getByRole('button', {name:'移除片段'}).click();
  const upload = page.getByLabel('上传哼唱音频');
  await upload.setInputFiles('output/playwright/short-humming.wav');
  await page.getByRole('alert').filter({hasText:'8–15 秒'}).waitFor();
  assert(await page.getByLabel('回听我的哼唱').count() === 0, 'Short upload must not create clip');
  await upload.setInputFiles('output/playwright/silent-humming.wav');
  await page.getByRole('button',{name:'使用这段录音',exact:true}).click();
  await page.getByRole('alert').filter({hasText:'静音'}).waitFor();
  await page.getByRole('button',{name:'放弃选段'}).click();
  assert(await page.getByLabel('回听我的哼唱').count() === 0, 'Silent upload must not create clip');
  await upload.setInputFiles('output/playwright/valid-humming.wav');
  await page.getByRole('button',{name:'使用这段录音',exact:true}).click();
  await page.getByLabel('回听我的哼唱').waitFor();
  await page.getByRole('button',{name:'完成',exact:true}).click();
  await page.getByRole('button',{name:'文字故事',exact:true}).click();
  await page.getByLabel('碎片文字',{exact:true}).fill('绿皮火车，没寄出的信。');
  assert(await page.locator('.creation-bar button').isEnabled(), 'Text + validated humming must enable creation');
  await page.screenshot({path:'output/playwright/phase2-humming.png',fullPage:true});
}
