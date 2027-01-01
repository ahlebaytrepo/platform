const form = document.getElementById('filter');
const fold = s => s.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f\u064b-\u0670\u0640]/g, '').replace(/[أإآ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي')
  .replace(/['’‘ʿʾ]/g, '').replace(/aa/g, 'a').replace(/ee/g, 'i').replace(/oo/g, 'u').replace(/e/g, 'i').replace(/o/g, 'u').replace(/ay/g, 'ai').replace(/dh/g, 'z').replace(/th/g, 's').replace(/q/g, 'k');  // Imamah finds Imaamah, Kathir finds Katheer, Hadith finds Hadees
const items = [...document.querySelectorAll('[data-school]')].map(e => ({ e, text: fold(e.textContent + ' ' + (e.closest('.group')?.dataset.in ?? '')) }));
const run = () => {
  const words = fold(form.q.value).split(/\s+/).filter(Boolean);
  const school = form.school.value;
  const key = form.key.checked;
  const on = words.length > 0 || school !== '' || key;
  let n = 0;
  for (const { e, text } of items) {
    const ok = words.every(w => text.includes(w)) && (!school || e.dataset.school === school) && (!key || 'key' in e.dataset);
    e.hidden = !ok;
    n += ok;
  }
  for (const g of document.querySelectorAll('.group')) if (g.querySelector('[data-school]')) g.hidden = !g.querySelector('[data-school]:not([hidden])');
  for (const p of document.querySelectorAll('.chapter > .prose')) p.hidden = on;
  form.querySelector('output').textContent = on ? `${n} of ${items.length} shown` : '';
};
form.addEventListener('input', run);
form.q.addEventListener('input', () => { run(); form.scrollIntoView(); });  // it stands in the strip at the top, outside the form
form.addEventListener('submit', e => e.preventDefault());
run();
