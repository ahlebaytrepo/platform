
{
const $=i=>document.getElementById(i);
const fold=s=>s.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f\u064b-\u0670\u0640]/g,'').replace(/[أإآ]/g,'ا').replace(/ة/g,'ه').replace(/ى/g,'ي').replace(/['’‘ʿʾ]/g,'').replace(/aa/g,'a').replace(/ee/g,'i').replace(/oo/g,'u').replace(/e/g,'i').replace(/o/g,'u').replace(/ay/g,'ai').replace(/dh/g,'z').replace(/th/g,'s').replace(/q/g,'k');
const all=[...document.querySelectorAll('.entries article,.names tbody tr')].map(e=>({e,t:fold(e.textContent+' '+(e.closest('.group')?.dataset.in??''))}));
const books=all.filter(({e})=>e.dataset.kind==='book').length,shows=[...document.querySelectorAll('.key button')];
const run=()=>{
  const q=fold($('q').value).split(/\s+/).filter(Boolean),s=$('school').value,h=$('held').value;let n=0,quran=0;
  for(const {e,t} of all){const ok=q.every(w=>t.includes(w))&&(!s||e.dataset.school===s)&&(!h||e.dataset.state.split(' ').includes(h));e.hidden=!ok;if(ok&&e.dataset.kind==='book')n++;if(ok&&e.dataset.kind==='quran')quran++}
  for(const g of document.querySelectorAll('.group'))g.hidden=!g.querySelector('[data-state]:not([hidden])');
  const on=q.length||s||h;
  for(const c of document.querySelectorAll('.chapter')){const has=c.querySelector('.entries');c.hidden=!!on&&(!has||!c.querySelector('[data-state]:not([hidden])'))}
  for(const p of document.querySelectorAll('.chapter>.prose'))p.hidden=!!on;
  for(const b of shows)b.setAttribute('aria-pressed',b.dataset.show===h&&!!h);
  const found=[n&&`${n} of ${books} books`,quran&&`${quran} copies and translations of the Quran`].filter(Boolean).join(', and ');
  $('n').textContent=on?(found||'No entries match. Try a shorter word or another spelling.'):'';
};
$('find').addEventListener('input',run);
$('q').addEventListener('input',()=>{run();$('find').scrollIntoView()});  // it stands in the strip at the top, outside the form
for(const b of shows)b.addEventListener('click',()=>{$('q').value='';$('school').value='';$('held').value=b.dataset.show;run();$('find').scrollIntoView()});
$('find').addEventListener('submit',e=>e.preventDefault());
document.addEventListener('click',e=>{const a=e.target.closest('a[href^="#"]');if(a&&a.hash!=='#find'&&$('n').textContent){$('q').value='';$('school').value='';$('held').value='';run()}});
const menu=$('menu'),links=[...menu.querySelectorAll('a')];
const open=(subs,on)=>{subs.hidden=!on;menu.querySelector(`[aria-controls="${subs.id}"]`).setAttribute('aria-expanded',on)};
for(const b of menu.querySelectorAll('.row button'))b.addEventListener('click',()=>{const subs=$(b.getAttribute('aria-controls'));open(subs,subs.hidden)});
menu.addEventListener('toggle',()=>{
  if(!menu.open)return;
  let here=links[0];
  for(const a of links){const t=$(a.hash.slice(1));if(t.getClientRects().length&&t.getBoundingClientRect().top<=innerHeight/3)here=a}
  for(const a of links)a===here?a.setAttribute('aria-current','location'):a.removeAttribute('aria-current');
  const subs=here.closest('.subs');if(subs)open(subs,true);
  here.scrollIntoView({block:'nearest'});
});
document.addEventListener('click',e=>{if(menu.open&&(!menu.contains(e.target)||e.target.closest('#menu a')))menu.open=false});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&menu.open){menu.open=false;menu.querySelector('summary').focus()}});
}
