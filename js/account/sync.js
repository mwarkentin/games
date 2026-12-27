// Signing in with a passkey, and keeping what a game has saved in step on every
// device signed in to the same account. War and Fogbound use it, and Wet Paint
// for the signing in alone (its shared paintings are the account's); Letterfield
// has more to bring along, and does its own (js/account/passkeys.js is the
// part they share).
//
// Each device keeps one item for each game in the account, holding only what
// that device did: its own wins, its own games. Nobody else writes it. So two
// devices played apart have nothing to disagree about, and a game adds them up
// to show them: wins on a phone and on a laptop count together, however late
// either hears of the other. What the other devices did is kept here too, so
// the sums show offline, and stay if the device signs out.
//
// An item's id is the game and a random name for the device, <game>_<device>.
// Ids aren't sealed, so they say nothing else.

import { K_ACCOUNT, forgetAccount, openItem, passkeys, passkeysWork, readAccount, retriable, sealItem, writeAccount } from './passkeys.js';

const K_DEVICE = 'games.device';   // this device's name, for every game
const SOON_MS = 3000;              // after a change, so a run of them goes together
const RETRY_MS = 60000;            // after one that didn't get through
const AGAIN_MS = 15000;            // coming back to the page asks again, if it's been this long
const MOST_BYTES = 6000;           // an item's box holds 8,192 letters, about 6,100 bytes sealed

const read = (key) => { try { return JSON.parse(localStorage.getItem(key)); } catch { return null; } };
const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; } };

// Whether something is small enough to be kept in the account.
export const fits = (value) => new TextEncoder().encode(JSON.stringify(value)).length <= MOST_BYTES;

// Made the first time it's needed, which is once someone signs in.
function deviceName() {
  let name = read(K_DEVICE);
  if (typeof name !== 'string' || !/^[A-Za-z0-9]{16}$/.test(name)) {
    name = Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, '0')).join('');
    if (!write(K_DEVICE, name)) throw new Error('nothing is kept here');   // so no two devices could be told apart
  }
  return name;
}

/* Keeps a game in step, from start(), with changed() whenever the device has
   done something more, and open() as the card's shown:
     url      the accounts Worker, or '' for none, and then `on` is false
     game     the start of its items' ids
     key      the localStorage key for what the other devices did
     machine  the page's own machine(), for the two here: account and sync
     mine()   what this device has done, or null for nothing yet
     others(list)  called with what each other device did, whenever it changes
     mend(mine)    called with this device's own item, if the account's copy
                   isn't what was last sent: storage that was cleared or copied
     box      the element the card is drawn in, with what it `brings` (words)
     keepUrl  Letterfield's /v1/player/keep, told when the account is deleted
     moved()  called when signing in or out, or syncing, changes
     soon     how long a change waits, for tests */
export function keepInStep({ url, game, key, machine, mine, others, mend, box, brings, keepUrl, moved = () => {}, soon = SOON_MS }) {
  const on = !!url && passkeysWork();
  const account = passkeys(url);
  let error = '', note = '';
  let unfinished = null;   // a passkey made here that the account hasn't been told of (account.make)

  // As Letterfield's machine of the same name. asking is whether to delete it.
  const Account = machine('account', {
    out: ['making', 'signing', 'in'],
    making: ['unfinished', 'in', 'out'],
    unfinished: ['finishing', 'out', 'in'],
    finishing: ['in', 'unfinished', 'out'],
    signing: ['in', 'out'],
    in: ['asking', 'out'],
    asking: ['deleting', 'in', 'out'],
    deleting: ['asking', 'out'],
  }, on && readAccount() ? 'in' : 'out', { onMove(to) {
    if (['making', 'finishing', 'signing', 'deleting'].includes(to)) error = note = '';
    if (to !== 'unfinished' && to !== 'finishing') unfinished = null;
    if (to === 'out' && !Sync.is('off')) Sync.go('off');
    if (to === 'in' && Sync.is('off')) Sync.go('idle');
    draw();
    moved();
  } });
  // off while signed out; failed until the next try gets through.
  const Sync = machine('sync', {
    off: ['idle'],
    idle: ['syncing', 'off'],
    syncing: ['idle', 'failed', 'off'],
    failed: ['syncing', 'off'],
  }, Account.is('in') ? 'idle' : 'off', { onMove() { draw(); moved(); } });

  /* ---- Keeping in step ---- */
  // What's kept here of an account: {account, since, at, sent, others}. since is
  // the version last heard, at and sent this device's item as the account has
  // it, and others what each other device did, by its name.
  function keptOf(id) {
    const o = read(key);
    if (o && (id === undefined || o.account === id) && o.others && typeof o.others === 'object') return o;
    return { account: id, since: 0, at: 0, sent: '', others: {} };
  }
  const tellOthers = () => others(Object.values(keptOf().others));

  // heard: whether this page has heard from the account yet. Until it has it
  // sends nothing, in case the account has more of this device than it does
  // itself: a phone set up from an old backup would otherwise write over it.
  let timer = 0, again = false, asked = 0, heard = false;
  function changed() {
    if (Sync.is('off')) return;
    clearTimeout(timer);
    timer = setTimeout(sync, soon);
  }
  async function sync() {
    if (!Sync.can('syncing')) { again = Sync.is('syncing'); return; }
    const session = readAccount();
    if (!session) { leave(); return; }
    clearTimeout(timer);
    timer = 0;
    again = false;
    asked = Date.now();
    Sync.go('syncing');
    const at = Sync.seq;
    let more = false;
    try {
      const ownId = `${game}_${deviceName()}`;
      const kept = keptOf(session.id), own = mine(), text = own ? JSON.stringify(own) : '';
      const items = [];
      if (heard && text && text !== kept.sent) items.push({ id: ownId, at: Math.max(Date.now(), kept.at + 1), box: await sealItem(session, ownId, own) });
      const got = await account.call('sync', { since: kept.since, items }, session.token, document.hidden);
      let news = false, mending = null;
      for (const { id, at: when, box: sealed } of got.items) {
        if (!id.startsWith(`${game}_`)) continue;   // another game's
        if (id === ownId) kept.at = when;
        if (id === ownId && items.length && sealed === items[0].box) { kept.sent = text; continue; }
        // One that can't be read, or that a newer version of the game wrote, is left alone.
        const what = sealed && await openItem(session, id, sealed).catch(() => null);
        if (id === ownId) { mending = what; kept.sent = ''; }
        else if (what && typeof what === 'object') { kept.others[id.slice(game.length + 1)] = what; news = true; }
      }
      if (Sync.seq !== at || readAccount()?.token !== session.token) return;   // signed out, or in as another, while it was out
      write(key, { ...kept, since: got.at });
      if (mending && typeof mending === 'object') { mend(mending); more = true; }
      if (news || kept.since === 0) tellOthers();
      more ||= !heard && !!text && text !== kept.sent;
      heard = true;
      Sync.go('idle');
    } catch (e) {
      if (Sync.seq !== at) return;
      if (e.status === 401 && readAccount()?.token === session.token) { leave(); return; }
      Sync.go('failed');
      timer = setTimeout(sync, RETRY_MS);
      return;
    }
    if (more) await sync(); else if (again) changed();
  }

  /* ---- Signing in and out ---- */
  // The account has gone, or this device was signed out of it from somewhere else.
  function leave() {
    forgetAccount();
    if (!Account.is('in', 'asking', 'deleting')) return;
    note = 'You’re signed out on this device. Its games are still here.';
    Account.go('out');
  }
  // Letterfield still has its part to do, the next time it's opened: ready is false.
  async function begin(proved) {
    writeAccount(await account.keep(proved));
    if (!readAccount()) throw new Error('This browser isn’t keeping anything, so it can’t stay signed in.');
    heard = false;
    note = 'You’re signed in.';
    Account.go('in');
    await sync();
  }
  function failed(e, to) {
    error = e.message;
    Account.go(to);
  }
  const canFinish = (e) => !!unfinished && retriable(e);
  async function create() {
    if (!Account.is('out')) return;
    Account.go('making');
    try {
      unfinished = await account.make();
      if (unfinished.secret) await begin(await account.tell(unfinished, unfinished.secret)); else Account.go('unfinished');
    } catch (e) {
      failed(e, canFinish(e) ? 'unfinished' : 'out');
    }
  }
  async function finish() {
    if (!Account.is('unfinished')) return;
    Account.go('finishing');
    try {
      const secret = await account.finish(unfinished);
      if (!secret) throw Object.assign(new Error('This passkey can’t keep your games. Delete it, then try again with another app, like Apple’s or Google’s passwords.'), { final: true });
      await begin(await account.tell(unfinished, secret));
    } catch (e) {
      failed(e, canFinish(e) ? 'unfinished' : 'out');
    }
  }
  async function signIn() {
    if (!Account.is('out')) return;
    Account.go('signing');
    let session = '';
    try {
      const proved = await account.prove();
      session = proved.token;
      if (!proved.key) throw new Error('That passkey can’t open your account here. Try another of yours.');
      await begin(proved);
    } catch (e) {
      if (session) account.signOut(session);
      failed(e, 'out');
    }
  }
  function signOut() {
    if (!Account.is('in')) return;
    const session = readAccount();
    forgetAccount();
    if (session) account.signOut(session.token);
    note = 'You’re signed out, here and in the other games. Everything on this device is still here.';
    Account.go('out');
  }
  // Deleting it needs the passkey, so nobody can with only a phone left open.
  async function remove() {
    if (!Account.is('asking')) return;
    Account.go('deleting');
    const at = Account.seq, had = readAccount();
    let session = '';
    try {
      const { id, token } = await account.prove();
      session = token;
      if (!had || id !== had.id) throw new Error('That passkey is for another account.');
      await account.call('forget', { what: 'account' }, token);
      forgetAccount();   // every session went with it
      const player = had.ready && localStorage.getItem('games.player');
      if (player && keepUrl) fetch(keepUrl, { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: JSON.stringify({ token: player, on: false }) }).catch(() => {});
      if (Account.seq !== at) return;
      note = 'Your account is deleted. Everything on this device is still here.';
      Account.go('out');
    } catch (e) {
      if (session) account.signOut(session);
      if (Account.seq === at) failed(e, 'asking');
    }
  }

  /* ---- The card ---- */
  const link = (href, text) => `<a href="${href}" target="_blank" rel="noopener">${text}</a>`;
  const HOW = link('https://tools.michaelwarkentin.com/passkeys', 'How passkeys work');
  const button = (act, text, kind = '') => `<button type="button" class="btn${kind}" data-act="${act}"${Account.is('making', 'finishing', 'signing', 'deleting') ? ' disabled' : ''}>${text}</button>`;
  function card() {
    if (Account.is('unfinished', 'finishing')) {
      return ['<p>Use your passkey once more to finish setting it up.</p>',
        button('finish', Account.is('finishing') ? 'Finishing…' : 'Finish setting up', ' primary')];
    }
    if (Account.is('asking', 'deleting')) {
      return ['<p><b>Delete your account?</b> It goes from every device, game and site, with anything Letterfield and Road trip weather keep in it, and any paintings you’ve shared from Wet Paint while signed in stop being shared. Each device keeps what it has. Your passkey confirms it.</p>',
        button('delete-yes', Account.is('deleting') ? 'Deleting…' : 'Delete it') + button('delete-no', 'Keep it', ' primary')];
    }
    if (Account.is('in')) {
      return [`<p>This account keeps ${brings} in step on every device you sign in on. ${HOW}</p><p role="status" data-how></p>`
        + `<p>${link(`${url}/`, 'Manage your account')} to save a recovery code, in case you ever lose your passkey, and to see everywhere you’re signed in.</p>`,
      button('sign-out', 'Sign out') + button('delete', 'Delete account')];
    }
    return [`<p>An account keeps ${brings} in step on all your devices. It takes a passkey, and no name, email or password. ${HOW}</p>`
      + '<p>It’s one account for every game here and Road trip weather, so if you have one, sign in. Letterfield then plays as your account’s surveyor on this device, with field notes from both.</p>'
      + `<p>Lost your passkey? ${link(`${url}/`, 'Use your recovery code')}.</p>`,
    button('sign-in', Account.is('signing') ? 'Signing in…' : 'Sign in', ' primary') + button('create', Account.is('making') ? 'Creating…' : 'Create an account')];
  }
  let drawn = '', lost = '';   // lost: the button that had the focus, while there's nothing to give it back to
  function draw() {
    if (!on) return;
    const [text, buttons] = card();
    const html = (note ? `<p class="account-note" role="status" tabindex="-1">${note}</p>` : '') + text
      + (error ? `<p class="account-error" role="alert" tabindex="-1">${error}</p>` : '') + `<div class="account-acts">${buttons}</div>`;
    if (html !== drawn) {
      drawn = html;
      // The button pressed goes as the card's drawn again. Its replacement takes
      // the focus, once it isn't disabled, or else what there is to say.
      const had = document.activeElement;
      if (box.contains(had)) lost = had.dataset.act || 'none';
      box.innerHTML = html;
      const free = document.activeElement === document.body && !box.closest('[hidden]');
      const next = lost && free && (box.querySelector(`[data-act="${lost}"]:not(:disabled)`) || box.querySelector(Account.is('asking') ? '[data-act="delete-no"]' : '.account-error, .account-note')
        || box.querySelector('button:not(:disabled)'));
      if (next) next.focus({ preventScroll: true });
      if (next || !free) lost = '';
    }
    const how = box.querySelector('[data-how]'), said = Sync.is('failed') ? 'Couldn’t reach your account just now. It will try again.' : Sync.is('syncing') ? 'Syncing…' : 'Up to date.';
    if (how && how.textContent !== said) how.textContent = said;
  }
  const ACTS = {
    'sign-in': signIn, create, finish, 'sign-out': signOut, 'delete-yes': remove,
    delete() { note = ''; if (Account.is('in')) Account.go('asking'); },
    'delete-no'() { error = ''; if (Account.is('asking')) Account.go('in'); },
  };

  function start() {
    if (!on) return;
    box.addEventListener('click', (e) => ACTS[e.target.closest('[data-act]')?.dataset.act]?.());
    // Another tab signed in or out, or heard from the other devices.
    window.addEventListener('storage', (e) => {
      if (e.key === key) tellOthers();
      if (e.key !== K_ACCOUNT) return;
      const session = readAccount();
      if (session && Account.is('out', 'unfinished')) { Account.go('in'); sync(); }
      else if (!session && Account.is('in', 'asking', 'deleting')) Account.go('out');
    });
    document.addEventListener('visibilitychange', () => {
      // Leaving: what's waiting to be sent goes now.
      if (document.hidden ? timer && JSON.stringify(mine()) !== keptOf(readAccount()?.id).sent : Date.now() - asked > AGAIN_MS) sync();
    });
    draw();
    tellOthers();
    // Once the page has finished starting.
    if (Account.is('in')) setTimeout(sync, 0);
  }
  return { on, start, signedIn: () => Account.is('in', 'asking', 'deleting'), changed, sync, open() { note = error = ''; draw(); if (Sync.is('failed')) sync(); } };
}
