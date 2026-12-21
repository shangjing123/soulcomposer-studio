async page => {
  if ((await (await page.request.get(new URL('/api/v1/health',page.url()).href)).json()).mock_mode !== true)
    throw Error('验收脚本只允许在 Mock 模式运行，已停止。');
  const assert=(ok,message)=>{if(!ok)throw new Error(message);};
  await page.reload();await page.getByRole('button',{name:'选择封面 2',exact:true}).waitFor();
  const before=await page.locator('.studio-cover').getAttribute('src');
  await page.route('**/studio/select-cover',r=>r.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:'验收注入保存失败'})}));
  await page.getByRole('button',{name:'选择封面 2',exact:true}).click();
  await page.getByRole('button',{name:'重新载入作品',exact:true}).waitFor();
  await page.unroute('**/studio/select-cover');
  let release,arrived=false,finish;const handled=new Promise(r=>{finish=r;});const gate=new Promise(r=>{release=r;});
  const endpoint='**/api/v1/projects/'+page.url().split('/').pop();
  await page.route(endpoint,async route=>{const response=await route.fetch();arrived=true;await gate;try{await route.fulfill({response});}finally{finish();}});
  try {
    await page.getByRole('button',{name:'重新载入作品',exact:true}).click();
    const deadline=Date.now()+10000;while(!arrived&&Date.now()<deadline)await new Promise(r=>setTimeout(r,20));
    assert(arrived,'Reload did not reach gate');
    assert(await page.getByRole('button',{name:'选择封面 2',exact:true}).isDisabled(),'Reload left mutations enabled: stale GET can overwrite a saved revision');
    assert(await page.getByRole('button',{name:'按这个氛围重绘',exact:true}).isDisabled(),'Reload must own the mutation lock');
    release();await handled;await page.unroute(endpoint);
    await page.waitForFunction(()=>!document.querySelector('[aria-label="选择封面 2"]').disabled);
    assert(await page.locator('.studio-cover').getAttribute('src')===before,'Reload changed selection');
    const response=page.waitForResponse(r=>r.url().includes('/select-cover')&&r.status()===200);
    await page.getByRole('button',{name:'选择封面 2',exact:true}).click();await response;
    await page.waitForFunction(()=>document.querySelector('[aria-label="选择封面 2"]').getAttribute('aria-pressed')==='true');
    return {reloadLocksMutations:true,nextSaveSucceeds:true};
  }finally{release();await handled;await page.unroute(endpoint);}
}
