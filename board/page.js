// The board page. Text from people is only ever set as text, never as HTML.
import { initializeApp } from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js';
import { getAuth, connectAuthEmulator, GoogleAuthProvider, onAuthStateChanged, signInWithPopup, signOut } from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js';

const KINDS = ['Question', 'Verse or narration', 'Argument', 'Book', 'Article or blog', 'Video', 'Other collection', 'Piece of work'];
const TYPES = { Book: 'Books', Channel: 'Channels', Blog: 'Blogs', Site: 'Sites', Videos: 'Videos', Paper: 'Papers', Writer: 'Writers' };
const STATES = { progress: 'In progress', indexed: 'Indexed', pending: 'Pending' }; // in the order of the page
const SHOW = { mine: (p) => p.mine || p.my_work, sent: (p) => p.by === data.you, check: (p) => p.status === 'Needs checking', removed: (p) => p.removed };
const PARTS = { all: ['All', () => true], free: ['Free', (p) => p.status === 'Open' && !p.holder && !p.waits], taken: ['Taken', (p) => p.holder || p.status === 'In progress'], indexed: ['Indexed', (p) => ['Needs checking', 'Done'].includes(p.status)] };
const READS = { Open: 'Pending', Later: 'Pending, not to be started yet', 'In progress': 'In progress', 'Needs checking': 'Indexed, not checked yet', Done: 'Indexed, checked' }; // the words of a status for the reader
const VIEWS = { attacks: ['sources that attack', (g) => g.stance], scholars: ['books', (g) => g.type === 'Book' && !g.stance], platforms: ['other platforms', (g) => g.type !== 'Book' && !g.stance] };
const MARKS = { G1: 'quran', G2: 'ahlul-bait', S: 'scholars', P: 'platforms', A: 'attacks', O: 'others' }; // addresses such as #quran open a source or group. G1 and G2 are the Holy Quran and Al-Ihtijaaj
const MANY_PARTS = 8; // a longer list of parts gets filters
const FORCED_PARTS = 20; // a search opens a source's parts only when no more than this match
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
let typed = 'all';
let stated = 'all';
let view = ''; // set by an address such as #attacks, when there is no group of that name
let acted = ''; // the item a button was just pressed on: it stays in view, also when it no longer fits the filters
let editing = null; // the piece in the form, or null for a new one
const anchor = (key) => MARKS[key] ?? key.toLowerCase(); // the address of a source or group on the page
const open = new Set(); // items by number, and sources and groups as "g:KEY", that the person opened
const drafts = new Map(); // comments being written, kept when the list is drawn again
const past = new Map(); // what happened, by piece, once it was asked for
const picked = new Map(); // which parts of a source are shown, by its key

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
  if (!data.you) {
    if (!box.childElementCount) box.append(el('p', { textContent: 'Nothing more is written here.' }));
    return box;
  }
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

// A part's text without the name of its source, which the card shows already
function short(piece, source) {
  const title = source?.title ?? '';
  const rest = [`${title}: `, `${title}, `].find((start) => title && piece.what.startsWith(start));
  const text = rest ? piece.what.slice(rest.length) : piece.what;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function row(piece, source) {
  const holder = piece.holder && `, ${piece.status === 'Needs checking' ? 'being checked by' : 'with'} ${piece.mine ? 'you' : piece.holder}`;
  const extra = [piece.changed && 'changed after it was checked', piece.new && !source && 'new, not yet checked', piece.kind !== 'Piece of work' && piece.kind, piece.by && !source && `by ${piece.by}`, piece.files && `${piece.files} ${piece.files === 1 ? 'file' : 'files'}`, piece.comments && `${piece.comments} ${piece.comments === 1 ? 'comment' : 'comments'}`].filter(Boolean).join(' · ');
  const reads = piece.waits ? 'Pending, waits for the other parts' : READS[piece.status];
  const state = el('small', {}, el('em', { textContent: piece.removed ? 'Removed' : reads }), holder, extra && ` · ${extra}`);
  const node = el('details', { className: piece.whole ? 'item whole' : 'item', id: piece.no.toLowerCase() }, el('summary', {}, el('b', { textContent: piece.no }), el('span', { textContent: short(piece, source) }), state));
  return foldable(piece.no, node, () => inside(piece));
}

const textOf = (p) => fold([p.no, p.what, p.attack, p.where, p.link, p.kind, p.by, p.holder, p.done_by].filter(Boolean).join(' '));
const searched = () => fold($('search').value).split(/\s+/).filter(Boolean);
const has = (text, words) => words.every((w) => text.includes(w));

// The pieces of one source or group that the search and "Show" leave; `all` when the source itself matched the search
function matching(pieces, words, all) {
  const show = $('show').value;
  return pieces.filter((p) => (show === 'removed' || !p.removed) && (!show || SHOW[show](p)) && (all || has(textOf(p), words) || p.no === acted));
}

// What each source and group shows now
function shownGroups() {
  const words = searched();
  const show = $('show').value;
  const inside = Map.groupBy(data.pieces, (p) => p.section);
  return data.groups.map((group) => {
    const every = inside.get(group.key) ?? [];
    const named = words.length > 0 && has(fold([group.title, group.author, group.about, group.type, group.stance].join(' ')), words);
    const pieces = matching(every, words, !words.length || named);
    const kept = every.some((p) => p.no === acted);
    const fits = !group.removed && (pieces.length > 0 || kept || (!show && (!words.length || named)));
    return { group, every, pieces, fits };
  });
}

function sourceFits({ group, every, fits }) {
  if (!group.type || !fits) return false;
  if (every.some((p) => p.no === acted)) return true;
  return (typed === 'all' || group.type === typed) && (stated === 'all' || group.state.status === stated) && (!view || VIEWS[view][1](group));
}

function choices(select, names) {
  const before = select.value;
  select.replaceChildren(...names.map(([value, name]) => new Option(name, value)));
  if (names.some(([value]) => value === before)) select.value = before;
}

const titles = () => data.groups.filter((g) => !g.removed).map((g) => [g.key, g.title]);

function chips(box, names, counts, current, choose) {
  box.replaceChildren(...Object.entries(names).filter(([key]) => key === 'all' || key === current || counts.get(key)).map(([key, name]) => {
    const node = button(`${name} ${counts.get(key) ?? 0}`, () => { choose(key); acted = ''; draw(); box.querySelector('[aria-pressed=true]').focus(); });
    node.setAttribute('aria-pressed', String(key === current));
    return node;
  }));
}

function drawFinder() {
  const sources = data.groups.filter((g) => g.type && !g.removed);
  const count = (of) => new Map([['all', sources.length], ...[...Map.groupBy(sources, of)].map(([key, list]) => [key, list.length])]);
  chips($('types'), { all: 'All', ...TYPES }, count((g) => g.type), typed, (key) => { typed = key; });
  chips($('statuses'), { all: 'Any', pending: STATES.pending, ...STATES }, count((g) => g.state.status), stated, (key) => { stated = key; });
  $('show-label').hidden = !data.you;
  if (!data.you) $('show').value = '';
}

const badge = (name) => el('div', { className: 'person' }, el('i', { ariaHidden: 'true', textContent: name.split(/\s+/).map((w) => w[0]).join('').slice(0, 3) }), `With ${name}`);

// Everyone who has a part now, with their parts. Only for people who are signed in.
function peopleOf(source, pieces) {
  if (!data.you) return [];
  const held = Map.groupBy(pieces.filter((p) => p.holder && !p.removed), (p) => p.holder);
  if (!held.size) return source.state.status === 'indexed' ? [] : [el('p', { className: 'about', textContent: 'Nobody yet' })];
  const label = (p) => (short(p, source).length > 30 ? p.no : short(p, source));
  return [...held].sort(([a], [b]) => a.localeCompare(b)).flatMap(([name, list]) => {
    const more = list.length > 4 ? ` and ${list.length - 4} more` : '';
    return [badge(name), el('p', { className: 'about', textContent: `On ${list.slice(0, 4).map(label).join(', ')}${more}` })];
  });
}

function progressOf({ parts, indexed, compiling, status }) {
  if (compiling) return `All parts indexed, compiling is ${compiling === 'open' ? 'open' : 'under way'}`;
  if (!parts) return 'No parts yet';
  if (parts > 1) return `${indexed} of ${parts} parts indexed`;
  if (indexed) return 'Indexed';
  return status === 'progress' ? 'In progress' : 'Nothing indexed yet';
}

function meter(state) {
  if (!state.parts) return null;
  const bar = el('i');
  bar.style.width = `${Math.round((100 * state.indexed) / state.parts)}%`;
  return el('span', { className: 'meter', ariaHidden: 'true' }, bar);
}

// The parts of a source, drawn only when they are opened; a long list can be narrowed
function partsOf(source, pieces) {
  const show = picked.get(source.key) ?? 'all';
  const long = pieces.length > MANY_PARTS;
  const filters = long && el('div', { className: 'chips pchips', role: 'group', ariaLabel: 'Which parts' });
  const list = el('div');
  const fill = () => {
    const now = picked.get(source.key) ?? 'all';
    const counts = new Map(Object.entries(PARTS).map(([key, [, test]]) => [key, pieces.filter(test).length]));
    if (filters) {
      chips(filters, Object.fromEntries(Object.entries(PARTS).map(([key, [name]]) => [key, name])), counts, now, (key) => picked.set(source.key, key));
    }
    const test = long ? PARTS[now][1] : PARTS.all[1];
    list.replaceChildren(...pieces.filter((p) => test(p) || p.no === acted || open.has(p.no)).map((p) => row(p, source)));
  };
  picked.set(source.key, show);
  fill();
  return el('div', {}, filters, list, data.you && aboutSource(source));
}

function aboutSource(source) {
  const empty = !data.pieces.some((p) => p.section === source.key && !p.removed);
  return el('div', { className: 'steps' }, button('Add parts', () => addParts(source)), button('Change the source', () => editSource(source), 'plain'),
    empty && button('Remove the source', (b) => send('', `groups/${source.key}/remove`, {}, b), 'plain'), source.by && el('small', { textContent: `Source added by ${source.by}` }));
}

const linkTo = (link, text) => safeLink(link) && el('a', { href: link, textContent: text, rel: 'noopener nofollow' });

function card({ group, every, pieces }) {
  const { state } = group;
  const pill = `${STATES[state.status]}${state.status === 'indexed' ? `, ${state.checked ? 'checked' : 'not checked yet'}` : ''}`;
  const key = `g:${group.key}`;
  const narrowed = searched().length > 0 || Boolean($('show').value);
  const parts = pieces.filter((p) => !p.removed || $('show').value === 'removed');
  const few = narrowed && parts.length > 0 && parts.length <= FORCED_PARTS && parts.length < every.length;
  const label = parts.length ? `Show ${parts.length} ${parts.length === 1 ? 'part' : 'parts'}` : 'Add parts';
  const box = (data.you || parts.length > 0) && foldable(key, el('details', { className: 'parts-box' }, el('summary', { textContent: label })), () => partsOf(group, parts), few);
  return el('article', { className: 'src', id: anchor(group.key) },
    el('div', { className: 'row1' }, el('span', { className: 'type', textContent: group.type }), el('span', { className: `pill ${state.status}`, textContent: pill })),
    el('h3', { textContent: group.title }),
    group.author && el('p', { className: 'sub', textContent: group.author }),
    group.about && el('p', { className: 'about clip', textContent: group.about }),
    ...peopleOf(group, every),
    group.stance && el('div', {}, el('span', { className: 'tag', textContent: group.stance })),
    el('p', { className: 'about', textContent: progressOf(state) }), meter(state),
    el('div', { className: 'links' }, linkTo(group.link, 'Open the research page'), linkTo(group.book_link, 'In Key Books')),
    box);
}

// A group that is no source, such as the topics: one folded list
function groupList({ group, pieces }, narrowed) {
  const node = el('details', { className: 'group', id: anchor(group.key) }, el('summary', {}, group.title, el('small', { textContent: ` ${pieces.length}` })));
  const few = narrowed && pieces.length <= FORCED_PARTS;
  foldable(`g:${group.key}`, node, () => el('div', {}, ...pieces.map((p) => row(p)), data.you && aboutGroup(group)), few);
  const plus = data.you && button('+', () => edit(null, group.key), 'plus');
  if (plus) Object.assign(plus, { title: 'Add an item here', ariaLabel: `Add an item to: ${group.title}` });
  return el('div', { className: 'with-plus' }, node, plus);
}

function draw() {
  $('who').textContent = data.you ? data.you : 'Taking part is by invitation.';
  $('add-source').hidden = !data.you;
  if (data.you && $('disconnect')) {
    $('connected').textContent = data.agents ? `Connected now: ${data.agents}.` : 'No agent is connected now.';
    $('disconnect').hidden = !data.agents;
    $('take-part-open').textContent = data.agents ? 'Your agent and the rules' : 'Connect your agent';
  }
  $('board').hidden = false;
  drawFinder();
  const all = shownGroups();
  const sources = all.filter(sourceFits);
  const narrowed = typed !== 'all' || stated !== 'all' || view !== '' || Boolean($('search').value || $('show').value);
  const plain = typed === 'all' && stated === 'all' && !view;
  const others = all.filter(({ group, every, pieces, fits }) => !group.type && fits && (plain || every.some((p) => p.no === acted)) && (pieces.length > 0 || (!narrowed && data.you && every.length > 0)));
  const total = data.groups.filter((g) => g.type && !g.removed).length;
  $('count').textContent = narrowed ? `${sources.length} of ${total} sources shown${view ? `: ${VIEWS[view][0]}` : ''}` : '';
  if (view) $('count').append(' ', button('Show all', () => { view = ''; draw(); }, 'plain'));
  const sections = Object.entries(STATES).map(([status, title]) => {
    const cards = sources.filter((s) => s.group.state.status === status).map(card);
    return cards.length > 0 && el('section', {}, el('h2', { textContent: title }), el('div', { className: 'srcs' }, ...cards));
  });
  const rest = others.length > 0 && el('div', { className: 'closed' }, ...others.map((g) => groupList(g, narrowed)));
  $('lists').replaceChildren(...[...sections, rest].filter(Boolean));
  if (!sources.length && !others.length) $('lists').append(el('p', { textContent: 'Nothing matches. Try another word, or clear the filters.' }));
}

// Under the items of a group
function aboutGroup(group) {
  const empty = !data.pieces.some((p) => p.section === group.key && !p.removed);
  return el('div', { className: 'steps' }, group.by && el('small', { textContent: `Group added by ${group.by}` }), button('Rename this group', () => nameGroup(group), 'plain'), empty && button('Remove this group', (b) => send('', `groups/${group.key}/remove`, {}, b), 'plain'));
}

// Send a dialog's form, then show what it made or changed
function submits(form, dialog, problem, action) {
  $(form).addEventListener('submit', async (event) => {
    event.preventDefault();
    const save = event.submitter;
    save.disabled = true;
    try {
      const target = await action(event.target);
      past.clear();
      $(dialog).close();
      draw();
      $(target)?.scrollIntoView();
    } catch (error) {
      $(problem).textContent = error.message;
    }
    save.disabled = false;
  });
}

function unfilter() {
  typed = 'all';
  stated = 'all';
  view = '';
  $('search').value = '';
  $('show').value = '';
}

let naming = null; // the group in the small form
function nameGroup(group) {
  naming = group;
  $('group-name').value = group.title;
  $('group-problem').textContent = '';
  $('group').showModal();
}

submits('group-fields', 'group', 'group-problem', async () => {
  data = await call(`groups/${naming.key}`, { title: $('group-name').value }, 'PUT');
  open.add(`g:${naming.key}`);
  return anchor(naming.key);
});

let sourcing = null; // the source in the form, or null for a new one
function editSource(source) {
  sourcing = source;
  const form = $('source-fields');
  choices(form.elements.type, Object.keys(TYPES).map((t) => [t, t]));
  form.reset();
  if (source) for (const name of ['title', 'type', 'author', 'about', 'stance', 'link', 'book_link']) form.elements[name].value = source[name];
  volumesShown();
  $('source-title').textContent = source ? 'Change the source' : 'Add a source';
  $('source-problem').textContent = '';
  $('source').showModal();
}

function volumesShown() {
  const form = $('source-fields');
  $('volumes').hidden = Boolean(sourcing) || form.elements.type.value !== 'Book';
  form.elements.volumes.disabled = $('volumes').hidden;
}

submits('source-fields', 'source', 'source-problem', async (form) => {
  const text = Object.fromEntries(new FormData(form));
  if (text.volumes !== undefined) text.volumes = Number(text.volumes || 0);
  data = await (sourcing ? call(`sources/${sourcing.key}`, text, 'PUT') : call('sources', text));
  const key = sourcing?.key ?? data.added;
  if (!sourcing) unfilter();
  open.add(`g:${key}`);
  return anchor(key);
});

let parting = null; // the source that gets new parts
function addParts(source) {
  parting = source;
  $('parts-fields').reset();
  chooseHow();
  $('parts-title').textContent = `Add parts to ${source.title}`;
  $('parts-problem').textContent = '';
  $('parts').showModal();
}

function chooseHow() {
  const range = $('how-parts').value === 'range';
  $('by-range').disabled = !range;
  $('by-list').disabled = range;
}

submits('parts-fields', 'parts', 'parts-problem', async (form) => {
  const given = Object.fromEntries(new FormData(form));
  const body = given.names === undefined
    ? { word: given.word, first: Number(given.first), last: Number(given.last) }
    : { names: given.names.split('\n').map((n) => n.trim()).filter(Boolean) };
  data = await call(`sources/${parting.key}/parts`, body);
  open.add(`g:${parting.key}`);
  picked.set(parting.key, 'all');
  return anchor(parting.key);
});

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
  else form.section.value = group || 'O';
  if (data.members) form.submitted_by.value = piece?.by ?? data.you;
  $('form-title').textContent = piece ? `Change ${piece.no}` : 'Add an item';
  $('problem').textContent = '';
  $('form').showModal();
}

submits('fields', 'form', 'problem', async (form) => {
  const text = Object.fromEntries(new FormData(form));
  data = await (editing ? call(`pieces/${editing.no}`, { ...text, version: editing.version }, 'PUT') : call('items', text));
  const no = editing?.no ?? data.added;
  open.add(no);
  open.add(`g:${text.section}`);
  if (!editing) unfilter();
  acted = no;
  return no.toLowerCase();
});

// An address such as #q4, #g1, #quran or #attacks: open what it points to, and give the id to scroll to
function reveal() {
  const name = location.hash.slice(1).toLowerCase();
  view = '';
  if (!name) return '';
  const piece = data.pieces.find((p) => p.no.toLowerCase() === name);
  if (piece) {
    open.add(piece.no);
    open.add(`g:${piece.section}`);
    acted = piece.no;
    return name;
  }
  const group = data.groups.find((g) => !g.removed && (anchor(g.key) === name || g.key.toLowerCase() === name) && (g.type || data.pieces.some((p) => p.section === g.key)));
  if (group) {
    open.add(`g:${group.key}`);
    return anchor(group.key);
  }
  view = name in VIEWS ? name : '';
  return view ? 'lists' : '';
}

function goThere() {
  const target = reveal();
  draw();
  $(target)?.scrollIntoView();
}

// The links to the steps in the introduction, and any address typed while the page is open
addEventListener('hashchange', () => { if (data) goThere(); });
for (const name of ['about', 'take-part']) $(`${name}-open`).addEventListener('click', () => $(name).showModal());
$('about').addEventListener('click', (event) => { if (event.target.closest('a')) $('about').close(); });
document.querySelectorAll('[data-close]').forEach((node) => node.addEventListener('click', () => $(node.dataset.close).close()));
$('add-source').addEventListener('click', () => editSource(null));
$('source-fields').elements.type.addEventListener('change', volumesShown);
$('how-parts').addEventListener('change', chooseHow);
for (const id of ['search', 'show']) $(id).addEventListener('input', () => { acted = ''; draw(); });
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
    goThere();
    await showHowTo().catch((error) => say(error.message));
  } else await look().then(goThere).catch(() => say('The list could not be opened. Try again in a minute.'));
});
