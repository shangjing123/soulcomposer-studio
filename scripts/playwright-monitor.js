async page => {
  const health = await page.request.get(new URL('/api/v1/health',page.url()).href);
  if (!health.ok() || (await health.json()).mock_mode !== true) throw Error('仅在演示项目验收试听');
  const secure = await page.evaluate(()=>isSecureContext);
  await page.setViewportSize({width:390,height:844});
  const pitch = page.getByLabel('升降调',{exact:true});
  await page.locator('.wave-surface[data-ready=true],.listening-desk [role=alert]').first().waitFor();
  if (await page.locator('.wave-surface[data-ready=true]').count()!==2) throw Error('双轨加载失败');
  if (await pitch.isEnabled()!==secure) throw Error('移调能力与 Chrome 安全上下文不匹配');
  const mode = page.getByRole('button',{name:'纯伴奏模式',exact:true});
  await mode.click();
  await page.getByRole('button',{name:'播放歌曲',exact:true}).click();
  await page.waitForFunction(()=>Number(document.querySelector('[aria-label="播放位置"]').value)>.3);
  await page.getByRole('button',{name:'暂停播放',exact:true}).click();
  if (await mode.getAttribute('aria-pressed')!=='true') throw Error('伴奏模式未生效');
  if (await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth)) throw Error('手机页面横向溢出');
  return {secure,tracks:2,width:390,played:true,pitch:await pitch.isEnabled()};
}
