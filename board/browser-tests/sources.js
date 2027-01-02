// Run from board/ with run_local.sh going, on an empty board: mkdir -p local/shots; node browser-tests/sources.js
// A source is added, gets parts by a list of chapters, is filtered, and its compiling piece waits until every part is indexed.
const S='local/shots/',B='http://127.0.0.1:8130/kalam/checklist/';const { chromium } = require('playwright');
const check=(ok,what)=>{if(!ok)throw new Error(what);console.log('ok',what)};
(async()=>{const b=await chromium.launch({channel:'chrome'});
const p=await(await b.newContext({viewport:{width:390,height:844},deviceScaleFactor:2})).newPage();p.setDefaultTimeout(8000);p.on('pageerror',e=>console.log('ERR',e.message));
const wide=async(what)=>check(!await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),`${what} is not wider than the screen`);
const small=async(what)=>{const low=await p.locator('button:visible, summary:visible, .links a:visible, select:visible, input:visible').evaluateAll(all=>all.filter(e=>e.getBoundingClientRect().height<43.5).map(e=>(e.textContent||e.id||e.name)+' '+e.getBoundingClientRect().height));if(low.length)console.log(low);check(!low.length,`${what}: every control is 44px high`)};
await p.goto(B);await p.waitForSelector('#lists details');
const [q]=await Promise.all([p.waitForEvent('popup'),p.click('#in')]);await q.waitForLoadState();await q.getByText('ali@example.com',{exact:true}).click();await p.waitForSelector('#add-source:not([hidden])');
await p.click('#add-source');await p.fill('#source [name=title]','<b>Made-up book</b>');await p.fill('#source [name=author]','A made-up writer');await small('the source form');await p.screenshot({path:S+'s-1-form.png'});await p.click('#source button[type=submit]');
const card=p.locator('.src',{hasText:'Made-up book'});await card.waitFor();check(await card.locator('h3').textContent()==='<b>Made-up book</b>','text from people is shown as text');
await card.getByRole('button',{name:'Add parts'}).click();await p.fill('#parts [name=names]',Array.from({length:10},(_,n)=>`Chapter ${n+1}`).join('\n'));await p.click('#parts button[type=submit]');
await card.getByText('Show 11 parts').waitFor();check((await card.textContent()).includes('0 of 10 parts indexed'),'the compiling piece is not counted');
const first=card.locator('.item').first();await first.locator('> summary').click();await first.getByRole('button',{name:'I will do this'}).click();await card.locator('.person').waitFor();
check((await card.textContent()).includes('With Test Ali')&&(await card.textContent()).includes('On Chapter 1'),'who has which part is on the card');
check(await card.locator('.pill').first().textContent()==='In progress','a taken part puts the source in progress');
await card.locator('.pchips button',{hasText:'Taken 1'}).click();check(await card.locator('.item').count()<=2,'the parts can be narrowed');await card.locator('.pchips button',{hasText:'All'}).click();
const whole=card.locator('.item.whole');await whole.locator('> summary').click();check((await whole.textContent()).includes('waits for the other parts'),'the compiling piece waits');
await whole.getByRole('button',{name:'I will do this'}).click();await p.waitForFunction(()=>document.getElementById('message').textContent.includes('waits'));console.log('ok the server refuses to start it');
await small('a card with a part open');await wide('a card with a part open');await p.screenshot({path:S+'s-2-card.png'});
await p.locator('#statuses button',{hasText:'Pending'}).count();await p.locator('#types button',{hasText:'Books 1'}).click();check(await p.locator('.src').count()===1,'the type filter');
await p.fill('#search','chapter 7');await card.locator('.item',{hasText:'Chapter 7'}).waitFor();console.log('ok the search finds a part');await p.fill('#search','');
const id=await card.getAttribute('id');const no=await card.locator('.item').nth(2).getAttribute('id');
await p.goto(B+'#'+no);await p.reload();await p.waitForSelector(`#${no}[open]`);console.log('ok an address of a part opens it');
await p.goto(B+'#'+id);await p.reload();await p.waitForSelector(`#${id} .parts-box[open]`);console.log('ok an address of a source opens its parts');
await p.click('#out');await p.waitForSelector('#in:not([hidden])');await p.waitForSelector('.src');
check(!(await p.locator('#lists').innerText()).match(/Test Ali|Nobody yet/),'visitors see no names');await wide('the board for visitors');await p.screenshot({path:S+'s-3-out.png'});
await b.close()})().catch(e=>{console.log('FAIL',e.message);process.exit(1)})
