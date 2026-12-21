async page => {
  if ((await (await page.request.get('http://127.0.0.1:3000/api/v1/health')).json()).mock_mode !== true)
    throw Error('验收脚本只允许在 Mock 模式运行，已停止。');
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  await page.goto('http://127.0.0.1:3000/');
  await page.getByRole('button',{name:'雨夜末班车',exact:true}).click();
  let committedId, synthCalls = 0;
  await page.route('**/inspiration/synthesize', async route => {
    synthCalls++;
    if (synthCalls === 1) {
      const response = await route.fetch(); committedId = (await response.json()).project_id;
      await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'蓝图响应丢失测试'})});
    } else await route.continue();
  });
  await page.locator('.creation-bar button').click();
  await page.getByText('蓝图响应丢失测试',{exact:true}).waitFor();
  assert(await page.evaluate(() => localStorage.getItem('soulcomposer.last-project')) === committedId, 'Lost synthesis response strands committed project');
  await page.getByRole('button',{name:'检查进度并重试'}).click();
  await page.getByRole('button',{name:'选择版本 A'}).waitFor();
  assert(await page.evaluate(() => localStorage.getItem('soulcomposer.last-project')) === committedId, 'Synthesis retry created a duplicate project');
  await page.goto(`http://127.0.0.1:3000/studio/${committedId}`);
  const resume = page.getByRole('link',{name:'继续选择副歌 →'});
  await resume.waitFor();
  assert((await resume.getAttribute('href')).includes(committedId), 'Unfinished project link loses project identity');
  await page.evaluate(() => localStorage.removeItem('soulcomposer.last-project'));
  await resume.click();
  await page.getByRole('button',{name:'继续上次创作 →'}).click();
  await page.getByRole('button',{name:'选择版本 A'}).click();
  let failed = false;
  await page.route('**/api/v1/tasks/*', async route => {
    if (!failed) { failed=true; await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'展开后轮询中断测试'})}); }
    else await route.continue();
  });
  await page.getByRole('button',{name:'就用这版，展开完整歌曲'}).click();
  await page.getByText('展开后轮询中断测试',{exact:true}).waitFor();
  assert(await page.getByRole('button',{name:'选择版本 B'}).isDisabled(), 'Submitted version must remain locked during ambiguous expansion');
  assert(await page.getByRole('combobox',{name:'为它选一个名字'}).isDisabled(), 'Submitted title must remain locked during ambiguous expansion');
  await page.getByRole('button',{name:'检查进度并重试'}).click();
  await page.waitForURL('**/studio/**',{timeout:120000});
  await page.getByText('来自版本 A',{exact:false}).waitFor();
}
