async page => {
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  await page.goto('http://127.0.0.1:3000/');
  await page.getByRole('button',{name:'哼唱旋律',exact:true}).click();
  await page.evaluate(() => {
    window.__originalMic = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    window.__lateTracks = [];
    navigator.mediaDevices.getUserMedia = async (...args) => {
      const stream = await window.__originalMic(...args);
      window.__lateTracks = stream.getTracks();
      await new Promise(resolve => { window.__resolvePermission = resolve; });
      return stream;
    };
  });
  await page.getByRole('button',{name:'开始哼唱',exact:true}).click();
  await page.waitForFunction(() => !!window.__resolvePermission);
  await page.getByRole('button',{name:'取消',exact:true}).click();
  await page.evaluate(() => window.__resolvePermission());
  await page.waitForFunction(() => window.__lateTracks.length > 0 && window.__lateTracks.every(t=>t.readyState==='ended'));
  assert(await page.getByLabel('回听我的哼唱').count()===0,'Late permission resurrected canceled recording');
  await page.evaluate(() => { navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('denied','NotAllowedError'); }; });
  await page.getByRole('button',{name:'开始哼唱',exact:true}).click();
  await page.getByText('请在浏览器的网站设置中允许麦克风，然后点「开始哼唱」重试。',{exact:true}).waitFor();
  await page.getByRole('button',{name:'关闭编辑',exact:true}).click();
  await page.getByRole('button',{name:'文字故事',exact:true}).click();
  await page.getByLabel('碎片文字',{exact:true}).fill('今晚，唱一段旧事。');
  await page.getByRole('button',{name:'完成',exact:true}).click();
  await page.getByRole('button',{name:'曲风情绪',exact:true}).click();
  await page.getByRole('button',{name:'城市民谣',exact:true}).click();
  await page.getByRole('button',{name:'完成',exact:true}).click();
  await page.getByRole('button',{name:'哼唱旋律',exact:true}).click();
  assert(await page.locator('.creation-bar button').isEnabled(),'Microphone denial blocks other inspiration categories');
  await page.evaluate(() => {
    navigator.mediaDevices.getUserMedia = window.__originalMic;
    window.__originalDevices = navigator.mediaDevices.enumerateDevices.bind(navigator.mediaDevices);
    navigator.mediaDevices.enumerateDevices = async () => [{kind:'audioinput',deviceId:'default',label:'AirPods Bluetooth',groupId:'test'}];
    window.__micCalls = 0;
    navigator.mediaDevices.getUserMedia = async (...args) => { window.__micCalls++; return window.__originalMic(...args); };
  });
  await page.getByRole('button',{name:'开始哼唱',exact:true}).click();
  await page.getByRole('button',{name:'仍用此麦克风'}).waitFor();
  assert(await page.evaluate(()=>window.__micCalls===0),'Known Bluetooth warning must precede microphone acquisition');
  await page.evaluate(() => { navigator.mediaDevices.getUserMedia=window.__originalMic; navigator.mediaDevices.enumerateDevices=window.__originalDevices; });
}
