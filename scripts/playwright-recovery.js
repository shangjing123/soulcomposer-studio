async page => {
  if ((await (await page.request.get(new URL('/api/v1/health',page.url()).href)).json()).mock_mode !== true)
    throw Error('验收脚本只允许在 Mock 模式运行，已停止。');
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const requests = [];
  page.on('request', request => { if (request.method() === 'POST') requests.push(request.url()); });
  await page.getByRole('button',{name:'文字故事',exact:true}).click();
  await page.getByLabel('碎片文字',{exact:true}).fill('   ');
  assert(await page.locator('.creation-bar button').isDisabled(), 'Whitespace cannot activate creation');
  await page.getByRole('button',{name:'完成',exact:true}).click();
  await page.getByRole('button',{name:'试试示例',exact:true}).click();
  await page.getByRole('button',{name:'使用雨夜末班车',exact:true}).click();
  await page.getByRole('button',{name:'参考歌手',exact:true}).click();
  assert(await page.getByLabel('我平时擅长唱谁的歌').inputValue() === '李宗盛', 'Example must populate real fields');
  await page.getByRole('button',{name:'完成',exact:true}).click();
  assert(await page.locator('.creation-bar button').isEnabled(), 'Example must activate creation');
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Mobile homepage overflows');
  let failedOnce = false;
  await page.route('**/api/v1/tasks/*', async route => {
    if (!failedOnce) { failedOnce = true; await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'验收用临时网络中断'})}); }
    else await route.continue();
  });
  await page.locator('.creation-bar button').click();
  await page.getByText('验收用临时网络中断',{exact:true}).waitFor();
  await page.getByRole('button',{name:'检查进度并重试'}).click();
  await page.getByRole('button',{name:'选择版本 B'}).waitFor();
  assert(requests.filter(url=>url.includes('generate-hook-demos')).length === 1, 'Retry duplicated hook generation');
  await page.getByRole('button',{name:'选择版本 B'}).click();
  await page.getByRole('button',{name:'就用这版，展开完整歌曲'}).focus();
  await page.keyboard.press('Tab');
  // Native dialogs may allow one Tab into browser chrome before cycling back.
  if (!await page.evaluate(() => document.querySelector('.hook-dialog').contains(document.activeElement))) await page.keyboard.press('Tab');
  assert(await page.evaluate(() => document.querySelector('.hook-dialog').matches(':modal') && document.querySelector('.hook-dialog').contains(document.activeElement)), 'Focus escaped native modal');
  assert(await page.locator('.hook-dialog').evaluate(e => e.scrollWidth <= e.clientWidth), 'Mobile modal overflows');
  await page.screenshot({path:'output/playwright/phase2-hooks-mobile.png'});
  const submitted = page.waitForResponse(response => response.url().includes('/expand-full-song') && response.status() === 202);
  await page.getByRole('button',{name:'就用这版，展开完整歌曲'}).click();
  await submitted;
  await page.goto('http://127.0.0.1:3000/');
  await page.getByRole('button',{name:'继续上次创作 →'}).click();
  await page.waitForURL('**/studio/**',{timeout:120000});
  await page.getByRole('button',{name:'进入录音室'}).waitFor();
  assert(requests.filter(url=>url.includes('expand-full-song')).length === 1, 'Refresh duplicated full expansion');
  assert(await page.getByText('来自版本 B',{exact:false}).count() === 1, 'Selected B lost during recovery');
  assert(errors.length === 0, `Runtime errors: ${errors.join(',')}`);
  await page.goto('http://127.0.0.1:3000/studio/proj_does_not_exist');
  await page.getByText('未找到项目',{exact:true}).waitFor();
  await page.goto('http://127.0.0.1:3000/');
}
