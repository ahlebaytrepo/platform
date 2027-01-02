// Run from board/ with run_local.sh going: node browser-tests/four.js
const S='local/shots/',B='http://127.0.0.1:8130/kalam/checklist/';const { chromium } = require('playwright');
(async()=>{const b=await chromium.launch({channel:'chrome'});
const c=await b.newContext({viewport:{width:375,height:812},deviceScaleFactor:2});const p=await c.newPage();p.setDefaultTimeout(8000);p.on('pageerror',e=>console.log('ERR',e.message));
await p.goto(B);await p.waitForSelector('#lists details');await p.screenshot({path:S+'f-1-closed.png'});
await p.click('#start summary');await p.screenshot({path:S+'f-2-start.png'});await p.click('#start summary');
const [q]=await Promise.all([p.waitForEvent('popup'),p.click('#in')]);await q.waitForLoadState();await q.getByText('ali@example.com',{exact:true}).click();await p.waitForSelector('#take-part-open:not([hidden])');
await p.click('[aria-label^="Add an item to: The arguments of Shia scholars on other"]').catch(async()=>{await p.click('[aria-label^="Add an item to"]')});await p.selectOption('[name=kind]','Video');await p.selectOption('[name=section]','P');await p.fill('[name=what]','Made-up test item: a talk that answers a claim about Ghadeer');await p.fill('[name=attack]','Made-up claim that mawla means only friend, said by a test speaker, minute 3');await p.fill('[name=where]','Minute 12 to 31');await p.screenshot({path:S+'f-3-form.png'});await p.click('#fields button[type=submit]');
await p.waitForSelector('.item[open] .inside');await p.locator('.item[open]').scrollIntoViewIfNeeded();await p.locator('#platforms').evaluate(e=>e.scrollIntoView());await p.screenshot({path:S+'f-4-item.png'});
if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))console.log('WIDER');
console.log((await p.locator('#lists > div > details > summary').allInnerTexts()).join(' | '));
await b.close()})().catch(e=>{console.log('FAIL',e.message);process.exit(1)})
