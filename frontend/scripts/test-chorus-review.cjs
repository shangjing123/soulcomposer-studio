const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createRequire}=require('node:module');
const fs=require('node:fs');
const path=require('node:path');
const pw=createRequire(fs.realpathSync(path.resolve(__dirname,'../../.tools/node_modules/@playwright/cli/package.json')))('playwright-core');
const url=process.env.AB_REVIEW_URL;
test('single take plays in place on mobile',{skip:!url},async t=>{
  const browser=await pw.webkit.launch();
  t.after(()=>browser.close());
  const page=await browser.newPage(pw.devices['iPhone 13']);
  page.setDefaultTimeout(6500);
  await page.goto(url,{waitUntil:'domcontentloaded'});
  assert.deepEqual(await page.getByRole('button').allTextContents(),['试听副歌']);
  await page.getByRole('button').click();
  await page.waitForFunction(()=>{const a=document.querySelector('audio');return a.currentTime>.15 && !a.paused && Math.abs(a.duration-30)<.1});
  assert.equal(page.url(),url);
});
