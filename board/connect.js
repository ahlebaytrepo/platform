// The page where a person lets an agent use the board for them.
import { initializeApp } from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js';
import { getAuth, connectAuthEmulator, GoogleAuthProvider, onAuthStateChanged, signInWithPopup, signOut } from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js';

const WAIT = 15000;
const $ = (id) => document.getElementById(id);
const ask = new URLSearchParams(location.search).get('ask') ?? '';
const config = await (await fetch('api/config', { signal: AbortSignal.timeout(WAIT) })).json();
const auth = getAuth(initializeApp(config.firebase));
if (config.emulator) connectAuthEmulator(auth, config.emulator, { disableWarnings: true });

async function call(path, body) {
  const response = await fetch(`api/agents/${path}`, {
    method: body ? 'POST' : 'GET',
    headers: { Authorization: `Bearer ${await auth.currentUser.getIdToken()}`, ...(body && { 'Content-Type': 'application/json' }) },
    body: body && JSON.stringify(body),
    signal: AbortSignal.timeout(WAIT),
  });
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof answer.detail === 'string' ? answer.detail : 'That did not work. Try again.');
  return answer;
}

async function reply(allow) {
  $('allow').disabled = $('refuse').disabled = true;
  try {
    location.replace((await call('answer', { ask, allow })).go);
    $('ask').hidden = true;
    $('message').textContent = allow ? 'Connected. You can go back to your AI app.' : 'Not connected.';
  } catch (error) {
    $('message').textContent = error.message;
  }
}

$('in').addEventListener('click', () => signInWithPopup(auth, new GoogleAuthProvider()).catch(() => { $('message').textContent = 'Sign-in was not finished. Try again.'; }));
$('other').addEventListener('click', () => signOut(auth));
$('allow').addEventListener('click', () => reply(true));
$('refuse').addEventListener('click', () => reply(false));

onAuthStateChanged(auth, async (user) => {
  $('in-box').hidden = Boolean(user);
  $('ask').hidden = true;
  $('message').textContent = '';
  if (!user) return;
  try {
    const asks = await call(`asks/${encodeURIComponent(ask)}`);
    $('you').textContent = asks.you;
    $('place').textContent = `${asks.app} (${asks.goes_to})`;
    $('ask').hidden = false;
  } catch (error) {
    $('message').textContent = error.message;
    $('in-box').hidden = false;
  }
});
