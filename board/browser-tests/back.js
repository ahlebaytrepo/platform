// Run from board/ with run_local.sh going: mkdir -p local/shots; node browser-tests/NAME.js
const S='local/shots/',B='http://127.0.0.1:8130/kalam/checklist/';const { chromium } = require('playwright');
(async()=>{const b=await chromium.launch({channel:'chrome'});
const go=async(email)=>{const p=await(await b.newContext({viewport:{width:375,height:812},deviceScaleFactor:2})).newPage();p.setDefaultTimeout(8000);p.on('pageerror',e=>console.log('ERR',e.message));await p.goto(B);await p.waitForSelector('#lists details');const [q]=await Promise.all([p.waitForEvent('popup'),p.click('#in')]);await q.waitForLoadState();await q.getByText(email,{exact:true}).click();await p.waitForSelector('#take-part-open:not([hidden])');await p.fill('#search','sin');await p.click('#q5 > summary');await p.waitForSelector('#q5 input[type=file]',{state:'attached'});return p};
const has=(p,t)=>p.waitForFunction(t=>document.getElementById('q5').textContent.includes(t),t);
const a=await go('ali@example.com');await a.fill('#q5 textarea','Only a test');await a.locator('#q5').getByText('Add comment').click();await has(a,'Only a test');await has(a,'Take back this comment');
const h=await go('hasan@example.com');await has(h,'Only a test');console.log('other sees button:',await h.locator('#q5').getByText('Take back this comment').count());
await h.fill('#q5 textarea','Seen, thank you');await h.locator('#q5').getByText('Add comment').click();await has(h,'Seen, thank you');
await a.locator('#q5').getByText('Take back this comment').click();await has(a,'Comment taken back');const t=await a.locator('#q5').innerText();console.log('text gone:',!t.includes('Only a test'),/1 comment\b/.test(t));await a.locator('#q5').evaluate(n=>n.scrollIntoView());await a.screenshot({path:S+'b1.png'});
if(await a.evaluate(()=>document.documentElement.scrollWidth>innerWidth))console.log('WIDER');await b.close()})().catch(e=>{console.log('FAIL',e.message);process.exit(1)})
