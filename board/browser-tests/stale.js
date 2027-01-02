// Run from board/ with run_local.sh going: mkdir -p local/shots; node browser-tests/NAME.js
const S='local/shots/',B='http://127.0.0.1:8130/kalam/checklist/';const { chromium } = require('playwright');
(async()=>{const b=await chromium.launch({channel:'chrome'});
const go=async(email)=>{const p=await(await b.newContext({viewport:{width:375,height:812}})).newPage();p.setDefaultTimeout(8000);p.on('pageerror',e=>console.log('ERR',e.message));await p.goto(B);await p.waitForSelector('#lists details');const [q]=await Promise.all([p.waitForEvent('popup'),p.click('#in')]);await q.waitForLoadState();await q.getByText(email,{exact:true}).click();await p.waitForSelector('#take-part-open:not([hidden])');return p};
const open=async(p,n)=>{await p.fill('#search','Allah');await p.waitForSelector('#'+n);if(!await p.locator('#'+n).evaluate(d=>d.open))await p.click(`#${n} > summary`);await p.waitForSelector(`#${n} input[type=file]`,{state:'attached'})};
const has=(p,n,t)=>p.waitForFunction(([n,t])=>document.getElementById(n)?.textContent.includes(t),[n,t]);
const a=await go('ali@example.com'),h=await go('hasan@example.com');
await open(a,'q4');await a.locator('#q4').getByText('I will do this').click();await has(a,'q4','with you');await a.waitForSelector('#q4 input[type=file]',{state:'attached'});await a.setInputFiles('#q4 input[type=file]',{name:'one.md',mimeType:'text/plain',buffer:Buffer.from('1')});await has(a,'q4','one.md');await a.locator('#q4').getByText('Ready for checking').click();await has(a,'q4','not checked yet');
await h.reload();await h.waitForSelector('#take-part-open:not([hidden])');await open(h,'q4');await h.locator('#q4').getByText('I will check this').click();await has(h,'q4','one.md');await open(h,'q5');
await a.waitForSelector('#q4 input[type=file]',{state:'attached'});await a.setInputFiles('#q4 input[type=file]',{name:'two.md',mimeType:'text/plain',buffer:Buffer.from('2')});await has(a,'q4','two.md');
await h.fill('#q5 textarea','A comment elsewhere');await h.locator('#q5').getByText('Add comment').click();await has(h,'q5','A comment elsewhere');await has(h,'q4','two.md');console.log('new file shown after acting elsewhere');
await h.locator('#q4').getByText('Checked, it is done').click();await has(h,'q4','Indexed, checked');console.log('checked');await b.close()})().catch(e=>{console.log('FAIL',e.message);process.exit(1)})
