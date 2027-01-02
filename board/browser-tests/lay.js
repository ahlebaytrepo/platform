// Run from board/ with run_local.sh going: mkdir -p local/shots; node browser-tests/NAME.js
const S='local/shots/',B='http://127.0.0.1:8130/kalam/checklist/';const { chromium } = require('playwright');
(async()=>{const b=await chromium.launch({channel:'chrome'});
for(const [n,w,h] of [['m',375,812],['d',1200,800]]){const c=await b.newContext({viewport:{width:w,height:h},deviceScaleFactor:2,permissions:['clipboard-read','clipboard-write']});const p=await c.newPage();p.setDefaultTimeout(8000);p.on('pageerror',e=>console.log('ERR',e.message));
await p.goto(B);await p.waitForSelector('#lists details');await p.screenshot({path:S+`l-${n}-out.png`});console.log(n,'first section at',Math.round(await p.locator('#lists details').first().evaluate(e=>e.getBoundingClientRect().top)),'search at',Math.round(await p.locator('#search').evaluate(e=>e.getBoundingClientRect().top)));
await p.click('#about-open');await p.screenshot({path:S+`l-${n}-about.png`});await p.click('#about a[href="#scholars"]');await p.waitForTimeout(300);console.log('about closed',!await p.locator('#about').isVisible(),'scholars open',await p.locator('#scholars').evaluate(e=>e.open));
const [q]=await Promise.all([p.waitForEvent('popup'),p.click('#in')]);await q.waitForLoadState();await q.getByText('ali@example.com',{exact:true}).click();await p.waitForSelector('#take-part-open:not([hidden])');await p.evaluate(()=>scrollTo(0,0));await p.screenshot({path:S+`l-${n}-in.png`});
await p.click('#take-part-open');await p.locator('[data-copy=message-for-agent]').click();console.log('copied:',await p.evaluate(()=>navigator.clipboard.readText()));await p.screenshot({path:S+`l-${n}-agent.png`});await p.locator('#take-part .shut button').click();
if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth))console.log('WIDER');
await p.click('#out');await p.waitForSelector('#in:not([hidden])');console.log('after sign out, text left:',(await p.locator('#take-part-text').innerHTML()).length);
await p.goto(B+'#attacks');await p.reload();await p.waitForSelector('#attacks[open]');console.log('link to a section opens it')}
await b.close()})().catch(e=>{console.log('FAIL',e.message);process.exit(1)})
