// The board page. Text from people is only ever set as text, never as HTML.
import { initializeApp } from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js';
import { getAuth, connectAuthEmulator, GoogleAuthProvider, onAuthStateChanged, signInWithPopup, signOut } from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js';

const KINDS = ['Question', 'Verse or narration', 'Argument', 'Book', 'Article or blog', 'Video', 'Other collection', 'Piece of work'];
const CHIPS = {
  all: ['All', () => true],
  mine: ['Picked up by me', (p) => p.mine || p.my_work],
  sent: ['Submitted by me', (p) => p.by === data.you],
  open: ['Open', (p) => p.status === 'Open'],
  progress: ['In progress', (p) => p.status === 'In progress'],
  check: ['To check', (p) => p.status === 'Needs checking'],
  added: ['Added later', (p) => p.no.startsWith('N')],
  done: ['Done', (p) => p.status === 'Done'],
  removed: ['Removed', (p) => p.removed],
};
const MY = ['mine', 'sent']; // only for people who are signed in
const MARKS = { G1: 'quran', G2: 'ahlul-bait', S: 'scholars', P: 'platforms', A: 'attacks', O: 'others' }; // addresses such as #quran open a section. G1 and G2 are the Holy Quran and Al-Ihtijaaj
const DID = {
  take: 'took it', comment: '', note: '', give_back: 'gave it back', ready: 'sent it for checking', checked: 'checked it: done', reopen: 'opened it again', later: 'kept it for later',
  add: 'added it', edit: 'changed it', restore: 'put back an earlier version', remove: 'removed it', bring_back: 'brought it back', start: 'From the roadmap',
};
const WAIT = 15000;

const $ = (id) => document.getElementById(id);
const config = await (await fetch('api/config', { signal: AbortSignal.timeout(WAIT) })).json();
const auth = getAuth(initializeApp(config.firebase));
if (config.emulator) connectAuthEmulator(auth, config.emulator, { disableWarnings: true });

let data = null;
let chip = 'all';
let acted = ''; // the item a button was just pressed on: it stays in view, also when it no longer fits the filters
let editing = null; // the piece in the form, or null for a new one
const anchor = (key) => MARKS[key] ?? key.toLowerCase(); // the address of a group on the page
// What an address such as #quran, #g1 or #q3 opens
function pointed() {
  const name = location.hash.slice(1);
  const key = Object.keys(MARKS).find((k) => MARKS[k] === name) ?? (/^g\d+$/i.test(name) ? name.toUpperCase() : '');
  return key ? `section ${key}` : name.toUpperCase();
}
const open = new Set([pointed()].filter(Boolean)); // rows and sections the person opened
const drafts = new Map(); // comments being written, kept when the list is drawn again
const past = new Map(); // what happened, by piece, once it was asked for

// As in the site's own search: Imamah finds Imaamah.
const fold = (s) => s.toLowerCase().normalize('NFKD').replace(/[\u0300-\u036f\u064b-\u0670\u0640]/g, '').replace(/['’‘ʿʾ]/g, '').replace(/aa/g, 'a').replace(/ee/g, 'i').replace(/oo/g, 'u').replace(/e/g, 'i').replace(/o/g, 'u').replace(/th/g, 's').replace(/dh/g, 'z');

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter(Boolean));
  return node;
}

const button = (text, action, className = '') => {
  const node = el('button', { type: 'button', textContent: text, className });
  node.addEventListener('click', () => action(node));
  return node;
};
const say = (text) => { $('message').textContent = text; };
const who = (s) => (s.agent ? `${s.name} (by agent)` : s.name);
const day = (at) => new Date(at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });

async function call(path, body, method = body ? 'POST' : 'GET') {
  const token = await auth.currentUser.getIdToken();
  const response = await fetch(`api/${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}`, ...(body && { 'Content-Type': body instanceof File ? 'application/octet-stream' : 'application/json' }) },
    body: body instanceof File ? body : body && JSON.stringify(body),
    signal: AbortSignal.timeout(WAIT),
  });
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof answer.detail === 'string' ? answer.detail : 'That did not work. Try again.');
  return answer;
}

// Every change ends here: send it, show the new list, or say why not.
async function send(no, path, body, node) {
  node.disabled = true;
  say('');
  try {
    data = await call(path, body, 'POST');
    drafts.delete(no);
  } catch (error) {
    say(error.message);
    data = await call('pieces').catch(() => data);
  }
  past.clear(); // the new list can bring changes by others to any piece that is open
  acted = no;
  draw();
}

function steps(piece) {
  if (piece.removed) return [button('Bring it back', (b) => send(piece.no, `pieces/${piece.no}/bring_back`, {}, b), 'main')];
  const step = (action, text, main) => button(text, (b) => send(piece.no, `pieces/${piece.no}`, { action, note: drafts.get(piece.no) ?? '', version: piece.version, last_file: past.get(piece.no)?.files[0]?.id ?? 0 }, b), main ? 'main' : '');
  const checking = piece.status === 'Needs checking';
  const list = [];
  if (piece.mine) list.push(checking ? step('checked', 'Checked, it is done', true) : step('ready', 'Ready for checking', true), step('give_back', 'Give it back'));
  else if (!piece.holder && (piece.status === 'Open' || (checking && !piece.my_work))) list.push(step('take', checking ? 'I will check this' : 'I will do this', true));
  list.push(step('comment', 'Add comment'), button('Change the text', () => edit(piece)));
  if (piece.status === 'Open') list.push(step('later', 'Keep it for later'));
  if (!piece.mine && piece.status !== 'Open') list.push(step('reopen', 'Open it again'));
  if (!piece.holder || piece.mine) list.push(button('Remove', (b) => send(piece.no, `pieces/${piece.no}/remove`, {}, b)));
  return list;
}

function versionLine(piece, version) {
  const words = [version.what, version.attack && `Attack being responded to: ${version.attack}`, version.where, version.link].filter(Boolean).join(' · ');
  const current = version.id === piece.version;
  return el('div', { className: 'version' },
    el('small', { textContent: version.name ? `${day(version.at)}: ${who(version)} ${DID[version.action]}${version.submitter ? `, submitted by ${version.submitter}` : ''}` : DID[version.action] }), el('p', { textContent: words }),
    !current && button('Put this version back', (b) => send(piece.no, `pieces/${piece.no}/restore/${version.id}`, {}, b), 'plain'));
}

async function fillPast(piece, place) {
  try {
    if (!past.has(piece.no)) past.set(piece.no, await call(`pieces/${piece.no}/history`));
  } catch (error) {
    place.textContent = error.message;
    return;
  }
  const { steps: did, versions, files } = past.get(piece.no);
  const line = (s) => el('p', { className: 'said' }, el('b', { textContent: `${who(s)} ${DID[s.action]} (${day(s.at)})`.replace('  ', ' ') }), s.taken_back ? el('i', { textContent: 'Comment taken back' }) : s.note);
  const talk = did.filter((s) => s.note || s.taken_back).reverse();
  const said = (s) => el('div', {}, line(s), s.mine && s.note && button('Take back this comment', (b) => send(piece.no, `pieces/${piece.no}/comments/${s.id}/take-back`, {}, b), 'plain'));
  place.replaceChildren(
    filesOf(piece, files),
    ...(talk.length ? [el('h3', { textContent: 'Comments' }), ...talk.map(said)] : []),
    el('details', {}, el('summary', { textContent: `History (${did.length + versions.length + files.length})` }),
      ...did.filter((s) => !s.note || DID[s.action]).map(line), ...versions.map((v) => versionLine(piece, v)), ...files.map((f) => fileLine(piece, f))),
  );
}

// The server takes no other links. This looks again before one becomes something to press.
const safeLink = (link) => /^(https?:\/\/[^\s\\]+|\/[^/\s\\][^\s\\]*)$/.test(link ?? '');

const size = (bytes) => (bytes < 1000 ? `${bytes} bytes` : `${Math.round(bytes / 1000).toLocaleString('en')} KB`);

async function saveFile(piece, file, node) {
  node.disabled = true;
  say('');
  try {
    const token = await auth.currentUser.getIdToken();
    const response = await fetch(`api/pieces/${piece.no}/files/${file.id}`, { headers: { Authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(WAIT) });
    if (!response.ok) throw new Error('The file could not be opened. Try again.');
    const address = URL.createObjectURL(new Blob([await response.text()], { type: 'text/plain' }));
    el('a', { href: address, download: file.file }).click();
    setTimeout(() => URL.revokeObjectURL(address), 60000);
  } catch (error) {
    say(error.message);
  }
  node.disabled = false;
}

function filesOf(piece, files) {
  const now = files.filter((f) => f.current && f.size);
  const pick = el('input', { type: 'file', accept: '.md,.csv,.txt', hidden: true });
  const add = button('Add a file', () => pick.click());
  pick.addEventListener('change', () => { if (pick.files[0]) send(piece.no, `pieces/${piece.no}/files?name=${encodeURIComponent(pick.files[0].name)}`, pick.files[0], add); });
  return el('div', {}, now.length > 0 && el('h3', { textContent: 'Files' }), ...now.map((f) => el('div', { className: 'version' },
    el('p', { textContent: f.file }), el('small', { textContent: `${who(f)}, ${day(f.at)}, ${size(f.size)}` }),
    el('div', { className: 'steps' }, button('Download', (b) => saveFile(piece, f, b)), !piece.removed && button('Take it away', (b) => send(piece.no, `pieces/${piece.no}/files/${f.id}/withdraw`, {}, b), 'plain')))),
  !piece.removed && el('div', { className: 'steps' }, add, pick));
}

function fileLine(piece, file) {
  return el('div', { className: 'version' }, el('small', { textContent: `${day(file.at)}: ${who(file)} ${file.size ? 'added a file' : 'took a file away'}` }), el('p', { textContent: file.file }),
    file.size && button('Download', (b) => saveFile(piece, file, b), 'plain'));
}

function inside(piece) {
  const isLink = safeLink(piece.link) && el('a', { href: piece.link, textContent: piece.link.startsWith('/') ? 'Open the page' : piece.link, rel: 'noopener nofollow' });
  const facts = [piece.by && `Submitted by ${piece.by}`, piece.changed_by && piece.changed_by !== piece.by && `last changed by ${piece.changed_by}`, piece.done_by && `work by ${piece.done_by}`].filter(Boolean).join(', ');
  const box = el('div', { className: 'inside' }, piece.attack && el('p', { textContent: `Attack being responded to: ${piece.attack}` }), piece.where && el('p', { textContent: piece.where }), isLink && el('p', {}, isLink), facts && el('p', {}, el('small', { textContent: facts })));
  if (!data.you) return box;
  const talk = el('div');
  fillPast(piece, talk);
  const note = el('textarea', { rows: 2, maxLength: 2000, placeholder: 'A comment, a question or what to do next', value: drafts.get(piece.no) ?? '' });
  note.setAttribute('aria-label', `Comment on ${piece.no}`);
  note.addEventListener('input', () => drafts.set(piece.no, note.value));
  box.append(talk, ...(piece.removed ? [] : [el('p', {}, note)]), el('div', { className: 'steps' }, ...steps(piece)));
  return box;
}

// A row draws its inside only when it is opened, so a long list stays light.
function foldable(key, node, fill, forced = false) {
  node.open = forced || open.has(key);
  let filled = false;
  const show = () => {
    if (node.open && !filled) { filled = true; node.append(fill()); }
  };
  node.addEventListener('toggle', () => {
    if (!forced) open[node.open ? 'add' : 'delete'](key);
    show();
  });
  show();
  return node;
}

function row(piece) {
  const holder = piece.holder && `, ${piece.status === 'Needs checking' ? 'being checked by' : 'with'} ${piece.mine ? 'you' : piece.holder}`;
  const extra = [piece.changed && 'changed after it was checked', piece.new && 'new, not yet checked', piece.kind !== 'Piece of work' && piece.kind, piece.by && `by ${piece.by}`, piece.files && `${piece.files} ${piece.files === 1 ? 'file' : 'files'}`, piece.comments && `${piece.comments} ${piece.comments === 1 ? 'comment' : 'comments'}`].filter(Boolean).join(' · ');
  const state = el('small', {}, el('em', { textContent: piece.removed ? 'Removed' : piece.status }), holder, extra && ` · ${extra}`);
  const node = el('details', { className: 'item', id: piece.no.toLowerCase() }, el('summary', {}, el('b', { textContent: piece.no }), el('span', { textContent: piece.what }), state));
  return foldable(piece.no, node, () => inside(piece));
}

function wanted() {
  const words = fold($('q').value).split(/\s+/).filter(Boolean);
  const text = (p) => fold([p.no, p.what, p.attack, p.where, p.link, p.kind, p.by, p.holder, p.done_by].filter(Boolean).join(' '));
  return (p) => (chip === 'removed' || !p.removed) && CHIPS[chip][1](p)
    && (!$('section').value || p.section === $('section').value) && (!$('kind').value || p.kind === $('kind').value)
    && (!$('by').value || p.by === $('by').value) && (!$('with').value || [p.holder, p.done_by].includes($('with').value))
    && words.every((w) => text(p).includes(w));
}

function choices(select, names, all) {
  const before = select.value;
  select.replaceChildren(...(all ? [new Option(all, '')] : []), ...names.map(([value, name]) => new Option(name, value)));
  if (names.some(([value]) => value === before)) select.value = before;
}

const titles = () => data.groups.filter((g) => !g.removed).map((g) => [g.key, g.title]);

function drawFinder() {
  const same = (names) => [...new Set(names.filter(Boolean))].sort().map((n) => [n, n]);
  choices($('section'), titles(), 'All groups');
  choices($('kind'), KINDS.map((k) => [k, k]), 'All kinds');
  choices($('by'), same(data.pieces.map((p) => p.by)), 'Anyone');
  choices($('with'), same(data.pieces.flatMap((p) => [p.holder, p.done_by])), 'Anyone');
  document.querySelectorAll('.people').forEach((node) => { node.hidden = !data.you; });
  const shown = Object.entries(CHIPS).map(([key, [name, test]]) => [key, name, data.pieces.filter((p) => (key === 'removed' || !p.removed) && test(p)).length]);
  $('chips').replaceChildren(...shown.filter(([key, , n]) => (MY.includes(key) ? data.you : n || key === chip || key === 'all')).map(([key, name, n]) => {
    const node = button(`${name} ${n}`, () => { chip = key; acted = ''; draw(); $('chips').querySelector('[aria-pressed=true]').focus(); });
    node.setAttribute('aria-pressed', String(key === chip));
    return node;
  }));
}

function draw() {
  $('who').textContent = data.you ? data.you : 'Taking part is by invitation.';
  $('add').hidden = !data.you;
  if (data.you && $('disconnect')) {
    $('connected').textContent = data.agents ? `Connected now: ${data.agents}.` : 'No agent is connected now.';
    $('disconnect').hidden = !data.agents;
    $('take-part-open').textContent = data.agents ? 'Your agent and the rules' : 'Connect your agent';
  }
  $('board').hidden = false;
  if (!data.you && MY.includes(chip)) chip = 'all';
  drawFinder();
  const fits = wanted();
  const found = data.pieces.filter((p) => fits(p) || (p.no === acted && (chip === 'removed' || !p.removed)));
  const narrowed = chip !== 'all' || ['q', 'section', 'kind', 'by', 'with'].some((id) => $(id).value);
  $('count').textContent = narrowed ? `${found.length} of ${data.pieces.filter((p) => !p.removed).length} shown` : '';
  const added = (g) => /^G\d+$/.test(g.key); // groups that people added, such as a book to index, come first
  const ordered = [...data.groups.filter(added), ...data.groups.filter((g) => !added(g))];
  const groups = ordered.map((g) => [g, found.filter((p) => p.section === g.key)]).filter(([g, list]) => list.length || (!narrowed && !g.removed));
  $('add-group').hidden = !data.you || narrowed;
  $('lists').replaceChildren(...groups.map(([group, list]) => {
    const { key, title } = group;
    const openNow = list.filter((p) => p.status === 'Open').length;
    const node = el('details', { className: 'group', id: anchor(key) }, el('summary', {}, title, el('small', { textContent: ` ${list.length}${openNow ? `, ${openNow} open` : ''}` })));
    foldable(`section ${key}`, node, () => el('div', {}, ...list.map(row), data.you && !group.removed && aboutGroup(group)), narrowed || list.some((p) => open.has(p.no)));
    const plus = data.you && !group.removed && button('+', () => edit(null, key), 'plus');
    if (plus) Object.assign(plus, { title: 'Add an item here', ariaLabel: `Add an item to: ${title}` });
    return el('div', { className: 'with-plus' }, node, plus);
  }));
  if (!groups.length) $('lists').append(el('p', { textContent: 'Nothing matches. Try another word, or clear the filters.' }));
}

// Under the items of a group
function aboutGroup(group) {
  const empty = !data.pieces.some((p) => p.section === group.key && !p.removed);
  return el('div', { className: 'steps' }, group.by && el('small', { textContent: `Group added by ${group.by}` }), button('Rename this group', () => nameGroup(group), 'plain'), empty && button('Remove this group', (b) => send('', `groups/${group.key}/remove`, {}, b), 'plain'));
}

let naming = null; // the group in the small form, or null for a new one
function nameGroup(group) {
  naming = group;
  $('group-title').textContent = group ? 'Rename the group' : 'Add a group';
  $('group-name').value = group?.title ?? '';
  $('group-problem').textContent = '';
  $('group').showModal();
}

$('group-fields').addEventListener('submit', async (event) => {
  event.preventDefault();
  const save = event.submitter;
  const title = $('group-name').value;
  save.disabled = true;
  try {
    data = await (naming ? call(`groups/${naming.key}`, { title }, 'PUT') : call('groups', { title }));
    const key = naming?.key ?? data.added;
    open.add(`section ${key}`);
    $('group').close();
    draw();
    $(anchor(key))?.scrollIntoView();
  } catch (error) {
    $('group-problem').textContent = error.message;
  }
  save.disabled = false;
});
$('group-cancel').addEventListener('click', () => $('group').close());
$('add-group').addEventListener('click', () => nameGroup(null));

function edit(piece, group) {
  editing = piece;
  const form = $('fields');
  choices(form.kind, KINDS.filter((k) => k !== 'Piece of work' || piece?.kind === k).map((k) => [k, k]));
  const own = data.groups.find((g) => g.removed && g.key === piece?.section); // a removed group whose item was brought back
  choices(form.section, [...titles(), ...(own ? [[own.key, own.title]] : [])]);
  $('submitter').hidden = !data.members;
  choices(form.submitted_by, (data.members ?? ['']).map((n) => [n, n]));
  form.reset();
  if (piece) for (const name of ['kind', 'section', 'what', 'attack', 'where', 'link']) form.elements[name].value = piece[name];
  else form.section.value = group || $('section').value || 'O';
  if (data.members) form.submitted_by.value = piece?.by ?? data.you;
  $('form-title').textContent = piece ? `Change ${piece.no}` : 'Add an item';
  $('problem').textContent = '';
  $('form').showModal();
}

$('fields').addEventListener('submit', async (event) => {
  event.preventDefault();
  const save = event.submitter;
  const text = Object.fromEntries(new FormData(event.target));
  save.disabled = true;
  try {
    data = await (editing ? call(`pieces/${editing.no}`, { ...text, version: editing.version }, 'PUT') : call('items', text));
    const no = editing?.no ?? data.added;
    past.clear();
    open.add(no);
    if (!editing) { chip = 'all'; ['q', 'section', 'kind', 'by', 'with'].forEach((id) => { $(id).value = ''; }); }
    $('form').close();
    draw();
    $(no.toLowerCase())?.scrollIntoView();
  } catch (error) {
    $('problem').textContent = error.message;
  }
  save.disabled = false;
});
// The links to the three layers in the introduction, and any address typed while the page is open
addEventListener('hashchange', () => {
  open.add(pointed());
  if (data) draw();
  $(location.hash.slice(1))?.scrollIntoView();
});
for (const name of ['about', 'take-part']) $(`${name}-open`).addEventListener('click', () => $(name).showModal());
$('about').addEventListener('click', (event) => { if (event.target.closest('a')) $('about').close(); });
$('cancel').addEventListener('click', () => $('form').close());
$('add').addEventListener('click', () => edit(null));
for (const id of ['q', 'section', 'kind', 'by', 'with']) $(id).addEventListener('input', () => { acted = ''; draw(); });
$('in').addEventListener('click', () => signInWithPopup(auth, new GoogleAuthProvider()).catch(() => say('Sign-in was not finished. Try again.')));
$('out').addEventListener('click', () => signOut(auth));

function copies(node) {
  node.addEventListener('click', async () => {
    const from = $(node.dataset.copy);
    try {
      await navigator.clipboard.writeText(from.textContent);
      node.textContent = 'Copied';
    } catch {
      getSelection().selectAllChildren(from); // no clipboard here: leave the text marked, ready to copy by hand
      node.textContent = 'Press copy';
    }
    setTimeout(() => { node.textContent = 'Copy'; }, 2000);
  });
}
$('start-link').textContent = new URL('agent', location.href.split('#')[0]).href;
copies($('start-copy'));

// How to take part comes from the server only for people on the list. It is our own page, not text from people.
async function showHowTo() {
  const { text, skill } = await call('take-part');
  $('take-part-text').innerHTML = text;
  $('address').textContent = new URL('mcp', location.href.split('#')[0]).href;
  $('agent-link').textContent = new URL('agent', location.href.split('#')[0]).href;
  $('skill').href = skill;
  $('take-part').querySelectorAll('[data-copy]').forEach(copies);
  $('disconnect').addEventListener('click', (event) => send('', 'agents/disconnect', {}, event.target).then(() => { event.target.disabled = false; }));
  $('take-part-open').hidden = false;
  draw();
}

// Anyone may look: the same list, without names.
async function look() {
  const road = await (await fetch('roadmap.json', { signal: AbortSignal.timeout(WAIT) })).json();
  data = { you: null, groups: road.groups, pieces: road.pieces.map((p) => ({ kind: 'Piece of work', link: '', attack: '', ...p })) };
  draw();
}

onAuthStateChanged(auth, async (user) => {
  say('');
  past.clear();
  $('take-part-open').hidden = true;
  $('take-part').close();
  $('take-part-text').replaceChildren();
  $('in').hidden = Boolean(user);
  $('out').hidden = !user;
  try {
    data = user ? await call('pieces') : null;
  } catch (error) {
    data = null;
    say(error.message);
  }
  if (data) {
    draw();
    await showHowTo().catch((error) => say(error.message));
  } else await look().catch(() => say('The list could not be opened. Try again in a minute.'));
  $(location.hash.slice(1))?.scrollIntoView();
});
