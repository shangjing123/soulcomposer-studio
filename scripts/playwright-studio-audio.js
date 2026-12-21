async page => {
  const id=page.url().split('/').pop();
  const response=await page.request.get('http://127.0.0.1:3000/api/v1/projects/'+id);
  if(!response.ok())throw new Error('Cannot load acceptance project');
  const project=await response.json();
  await page.addScriptTag({path:'output/playwright/phase3-dsp-check.js'});
  const dsp=await page.evaluate(()=>window.studioDspCheck());
  await page.addScriptTag({path:'output/playwright/phase3-audio-lifecycle.js'});
  const urls=[project.full_assets.guide_vocal_url,project.full_assets.instrumental_url];
  const delayed=await page.evaluate(urls=>window.studioLifecycle(urls,'delayed-module'),urls);
  const lifecycle=await page.evaluate(urls=>window.studioLifecycle(urls),urls);
  return {dsp,delayed,lifecycle};
}
