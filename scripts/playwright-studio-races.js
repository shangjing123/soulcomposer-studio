async page => {
  if ((await (await page.request.get(new URL('/api/v1/health',page.url()).href)).json()).mock_mode !== true)
    throw Error('验收脚本只允许在 Mock 模式运行，已停止。');
  const assert=(ok,message)=>{if(!ok)throw new Error(message);};
  await page.reload();await page.getByRole('button',{name:'换词：有人把故事轻轻念',exact:true}).waitFor();
  const before=await page.locator('.studio-cover').getAttribute('src');
  // A rejected redraw must retain the visible selection and permit another attempt.
  await page.route('**/studio/redraw-cover',r=>r.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'验收注入：封面服务暂时不可用'})}));
  await page.getByRole('button',{name:'按这个氛围重绘'}).click();
  await page.getByRole('alert').filter({hasText:'封面服务暂时不可用'}).waitFor();
  assert(await page.locator('.studio-cover').getAttribute('src')===before,'Failed redraw discarded original');
  assert(await page.getByRole('button',{name:'按这个氛围重绘'}).isEnabled(),'Failed redraw left editor locked');
  await page.unroute('**/studio/redraw-cover');
  let release,arrived=false;
  const gate=new Promise(r=>{release=r;});
  await page.route('**/studio/lyric-alternatives',async route=>{
    if(route.request().postDataJSON().line_id==='v1_2') {arrived=true;await gate;}
    try{await route.continue();}catch{/* Dialog abort is expected. */}
  });
  await page.getByRole('button',{name:'换词：有人把故事轻轻念',exact:true}).click();
  await page.getByText('正在核对替选句的读音…',{exact:true}).waitFor();
  assert(arrived,'Delayed request did not reach route');
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'换词：把心事留给了明天',exact:true}).click();
  release();
  const dialog=page.getByRole('dialog');
  await dialog.getByRole('group',{name:'声调一致替选句'}).getByRole('button').nth(2).waitFor();
  assert(await dialog.locator('.rewrite-original').innerText()==='把心事留给了明天','Old request changed current line');
  const options=await dialog.locator('.rewrite-option strong').allTextContents();
  assert(options.every(s=>s.includes('留给了明天')),'Old request replaced new suggestions');
  await page.keyboard.press('Escape');await page.unroute('**/studio/lyric-alternatives');
  await page.reload();await page.getByRole('button',{name:'播放歌曲',exact:true}).waitFor();
  return {redrawFailurePreservesArtwork:true,lateSuggestionsIgnored:true};
}
