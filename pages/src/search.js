const box = document.getElementById('q');
const out = document.getElementById('results');
const note = document.getElementById('n');
const LIMIT = 40;
const fold = s => s.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f\u064b-\u0670\u0640]/g, '').replace(/[أإآ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي')
  .replace(/['’‘ʿʾ]/g, '').replace(/aa/g, 'a').replace(/ee/g, 'i').replace(/oo/g, 'u').replace(/e/g, 'i').replace(/o/g, 'u').replace(/ay/g, 'ai').replace(/dh/g, 'z').replace(/th/g, 's').replace(/q/g, 'k');  // Imamah finds Imaamah, Kathir finds Katheer, Hadith finds Hadees
let books = null;
let parts = [];  // the sections and their sub-sections

const load = async () => {
  const reply = await fetch('/search.json');
  if (!reply.ok) throw new Error('search list: ' + reply.status);
  const list = await reply.json();
  parts = list.filter(b => b.part).map(b => ({ ...b, name: fold(b.t), within: fold(b.c), all: fold(b.c + ' ' + b.t) }));
  return list.filter(b => !b.part).map(b => ({ ...b, name: fold(b.t + ' ' + b.a), all: fold([b.t, b.a, b.by, b.c, b.s].join(' ')) }));
};

const line = b => {
  const a = document.createElement('a');
  const title = document.createElement('b');
  const by = document.createElement('span');
  a.href = b.u;
  title.textContent = b.t;
  by.textContent = [b.by, b.k && 'Key book'].filter(Boolean).join(' · ');
  a.append(title, by);
  return a;
};

const run = async () => {
  const words = fold(box.value).split(/\s+/).filter(Boolean);
  if (!words.length) { out.replaceChildren(); note.textContent = ''; return; }
  try {
    books ??= await load();
  } catch {
    note.textContent = 'The search did not load. Please reload the page.';
    return;
  }
  const now = fold(box.value).split(/\s+/).filter(Boolean);
  const has = (text, w) => text.includes(w);
  const found = books.filter(b => now.every(w => has(b.all, w)));
  found.sort((x, y) => now.every(w => has(y.name, w)) - now.every(w => has(x.name, w)));
  const places = parts.filter(p => now.every(w => has(p.all, w)) && (now.every(w => has(p.name, w)) || !now.every(w => has(p.within, w))));  // "Maqaatil" brings the section, not each of its sub-sections
  out.replaceChildren(...[...places, ...found.slice(0, LIMIT)].map(line));
  note.textContent = found.length > LIMIT ? `${found.length} books match. The first ${LIMIT} are shown.` : found.length ? `${found.length} ${found.length === 1 ? 'book matches' : 'books match'}.` : 'No book matches. Try a shorter word or another spelling.';
};
box.addEventListener('input', () => { run(); document.getElementById('find').scrollIntoView(); });  // it stands in the strip at the top
document.getElementById('find').addEventListener('submit', e => e.preventDefault());
if (box.value) run();
