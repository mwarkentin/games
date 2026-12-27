// The games' side of a passkey account: one account across games and tools,
// kept by the accounts Worker (accounts/ in mwarkentin/tools, whose README
// says what it holds). Everything it keeps for the games is sealed here first,
// with a key it never sees. Letterfield keeps its surveyor in one, and War and
// Fogbound keep what they've saved in step through one (sync.js).
//
// Every game shares the origin, so signing in to one signs in to them all.
// What's kept here for that is games.account: {id, token, key, ready, checked}.
// id is the account's, token this device's session, and key the games' own key,
// never the account's, which opens the tools' things too and only passes
// through memory. ready and checked are Letterfield's: ready once the account
// has the player this device is and the notes behind it are kept, and checked
// when Letterfield last heard from it.

import { PRF_INPUT, WRAP, fromBase64url, itemFor, passkeyKey, seal, siteKey, toBase64url, unseal } from './keys.js';

export const K_ACCOUNT = 'games.account';
const SITE = 'games';
const PRF = { prf: { eval: { first: PRF_INPUT } } };

export const passkeysWork = () => !!(window.PublicKeyCredential && window.crypto && crypto.subtle);

export function readAccount() {
  let o = null;
  try { o = JSON.parse(localStorage.getItem(K_ACCOUNT)); } catch { /* storage blocked, or not ours */ }
  return o && [o.id, o.token, o.key].every((v) => typeof v === 'string' && v) ? o : null;
}
export function writeAccount(mine) {
  try { localStorage.setItem(K_ACCOUNT, JSON.stringify(mine)); } catch { /* storage blocked or full */ }
}
export function forgetAccount() {
  try { localStorage.removeItem(K_ACCOUNT); } catch { /* storage blocked */ }
}

// What the account keeps for the games, sealed with their key as it's sent.
export const sealItem = async (mine, id, value) => seal(fromBase64url(mine.key), new TextEncoder().encode(JSON.stringify(value)), itemFor(SITE, id));
export const openItem = async (mine, id, box) => JSON.parse(new TextDecoder().decode(await unseal(fromBase64url(mine.key), box, itemFor(SITE, id))));

function passkeyError(e) {
  if (e.name === 'NotAllowedError') return new Error('The passkey wasn’t used. If you didn’t cancel it, wait half a minute and try again.');
  return e instanceof DOMException ? new Error(`The passkey didn’t work (${e.name}).`) : e;
}
const secretOf = async (cred) => {
  const first = cred.getClientExtensionResults().prf?.results?.first;
  return first ? passkeyKey(first) : null;
};
// What the account is sent of a passkey's answer: never its secret.
const answerOf = (cred, parts) => ({
  id: cred.id, rawId: cred.id, type: cred.type, clientExtensionResults: {},
  response: Object.fromEntries(parts.flatMap((p) => (cred.response[p] ? [[p, toBase64url(cred.response[p])]] : []))),
});
const usePasskey = (options, ids = []) => navigator.credentials.get({
  publicKey: { ...options, allowCredentials: ids.map((id) => ({ type: 'public-key', id: fromBase64url(id) })), userVerification: 'required', extensions: PRF },
}).catch((e) => { throw passkeyError(e); });

// The account at `url`, for one page. Whatever goes wrong is thrown with a
// message to show, and the Worker's status if it answered.
export function passkeys(url) {
  async function call(path, body = {}, token = '', keepalive = false) {
    const ctl = new AbortController(), timer = setTimeout(() => ctl.abort(), 12000);
    let res, data;
    try {
      res = await fetch(`${url}/v1/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(token && { Authorization: `Bearer ${token}` }) }, body: JSON.stringify(body), signal: ctl.signal, keepalive });
      data = await res.json();
    } catch {
      throw new Error('Couldn’t reach your account. Try again in a moment.');
    } finally {
      clearTimeout(timer);
    }
    if (res.ok) return data;
    throw Object.assign(new Error(res.status === 429 ? 'That’s a lot of tries for one network: wait a minute, then try again.' : 'Your account couldn’t do that. Try again in a moment.'), { status: res.status });
  }

  return {
    call,

    // Though the page may be reloading.
    signOut: (token) => call('sign-out', {}, token, true).catch(() => {}),

    // Uses a passkey to open a session: {id, token, key}, key the account's
    // own, or null if this passkey can't open it.
    async prove() {
      const { ceremony, options } = await call('sign-in/start');
      const cred = await usePasskey({ ...options, challenge: fromBase64url(options.challenge) });
      const secret = await secretOf(cred);
      const got = await call('sign-in', { ceremony, credential: answerOf(cred, ['clientDataJSON', 'authenticatorData', 'signature', 'userHandle']) })
        .catch((e) => { throw e.status === 404 ? new Error('There’s no account with that passkey. Try another, or create an account.') : e; });
      const key = got.wrap && secret ? await unseal(secret, got.wrap, WRAP).catch(() => null) : null;
      return { id: got.account, token: got.token, key };
    },

    // What to keep here (writeAccount) of a session just opened.
    keep: async ({ id, token, key }) => ({ id, token, key: toBase64url(await siteKey(key, SITE)), ready: false, checked: 0 }),

    // Makes a passkey the account hasn't been told of yet: {ceremony, answer,
    // key, rpId, secret}. Not every passkey gives its secret as it's made:
    // using it once more does (finish). It goes with the page.
    async make() {
      const { ceremony, options } = await call('passkeys/start');
      const cred = await navigator.credentials.create({
        publicKey: { ...options, challenge: fromBase64url(options.challenge), user: { ...options.user, id: fromBase64url(options.user.id) }, excludeCredentials: [], extensions: PRF },
      }).catch((e) => { throw passkeyError(e); });
      const answer = answerOf(cred, ['clientDataJSON', 'attestationObject']);
      answer.response.transports = cred.response.getTransports ? cred.response.getTransports() : [];
      return { ceremony, answer, key: crypto.getRandomValues(new Uint8Array(32)), rpId: options.rp.id, secret: await secretOf(cred) };
    },
    // Null if it never gives one, so it can't keep anything.
    finish: async ({ answer, rpId }) => secretOf(await usePasskey({ rpId, challenge: crypto.getRandomValues(new Uint8Array(32)) }, [answer.id])),

    // Tells the account of a passkey just made, which makes the account, and
    // gives the session it opens, as prove() does.
    async tell({ ceremony, answer, key }, secret) {
      const made = await call('passkeys', { ceremony, credential: answer, wrap: await seal(secret, key, WRAP) })
        .catch((e) => { throw e.status === 410 ? Object.assign(new Error('That took too long, so the account wasn’t made. Delete the passkey from your passwords, then try again.'), { status: 410 }) : e; });
      return { id: made.account, token: made.token, key };
    },
  };
}

// Whether a passkey that's made can still be told of: only not reaching the
// account, or not using it, leaves that open. `final` marks what can't be.
export const retriable = (e) => !e.final && (!e.status || e.status === 429 || e.status >= 500);
