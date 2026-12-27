// Players across devices. The games name a player by a random token kept in
// localStorage (`games.player`; see "Who a player is" in SURVEY.md), which
// lives on one device. A link carries it to another: the first device asks
// for a one-time code, shows it (as a code, a link and a QR code), and the
// other device redeems it for the token and a few settings, and is then the
// same player. See "One player, several devices" in SURVEY.md.
//
//   POST /v1/link                   {token, carry} → 201 {code, expires}; any older unused code of theirs stops working
//   POST /v1/link/<code>/status     {token} → {state}: waiting, used or gone (gone to anyone who didn't make it)
//   POST /v1/link/<code>            {} → {token, carry}, once; then 404
//
// carry: {initials, guilds: [{code, name, tag}], labels: {code: text}, muted: [ids], mutedAs: {id: [initials, at]}, emotes, badge, card}
//   guilds: up to GUILDS_MAX, in the player's order (an older game's single `guild` is a list of one,
//     and the answer names the first as `guild` too, for an older game to read)
//   labels: the player's own names for their guilds ("Work"), seen only on their own devices
//   mutedAs: who each muted player was when muted, and when, for the game's Muted list
//   badge: the badge the player shows others, [id, sig] (achievements.js), or null
//   card: the player's card of badges and when they began, signed (achievements.js), or null
//
// A code is eight characters from the groups' alphabet (850 billion codes),
// good for LINK_MS and for one use. Making codes and trying them are each
// limited per address, so guessing one is hopeless. The token only ever
// travels in a request's body, never in an address.
//
// Linked devices then keep in step through a Player, a Durable Object per
// player id ("Syncing linked devices" in SURVEY.md): field notes, supernovas
// seen and the settings a link carries. Only a link, a recovery code or an
// account starts one, so a player with none of them keeps everything in their
// browser.
//
//   POST /v1/player/sync    {token, epoch, since, finds, novas, marks, best, settings, settingsAt}
//                           → {epoch, at, finds, novas, marks, best?, settings?, settingsAt?} | {off: true}
//   POST /v1/player/forget  {token} → {off: true}: everything kept for syncing goes,
//                           and the recovery code with it
//   POST /v1/player/keep    {token, on} → {ok}: whether a passkey account names this player
//                           ("A passkey account" in SURVEY.md), so what's kept outlasts the clear-out
//
// marks: achievements earned, [[id, at, from, sig?]] (from 1 if worked out from
// notes older than achievements, sig a badge signature from achievements.js);
// best: the longest streak. See "Storage and sync" in ACHIEVEMENTS.md.
//
// A recovery code brings a player back on any device, with no other device
// to hand ("A recovery code" in SURVEY.md). Saving one also keeps their notes
// in a Player, out of reach of the half-yearly clear-out.
//
//   POST /v1/recovery         {token} → 201 {code, made}: a new code; any older one stops working
//   POST /v1/recovery/use     {code} → {token, made}, or 404: made says when the code was, for the device it brings back
//   POST /v1/recovery/remove  {token} → {ok}

import { BADGE, BADGE_SIG, CARD, RECEIPT } from './achievements.js';
import { HttpError, INITIALS, answered, corsHeaders, hashIp, hex, initialsOrNone, json, mustPost, randomCode, randomHex, rateLimit, readBody } from './leaderboard.js';
import { goodName } from './survey-guild.js';
import { GUILD_CODE, GUILD_TAG, GUILDS_MAX, PID, playerId, tokenIn } from './survey-social.js';

export const LINK_MS = 10 * 60000;        // a code lasts this long
export const LINK_CODE = /^[A-HJKMNP-Z2-9]{8}$/;
const MUTED_MAX = 200;
export const LABEL_MAX = 24;              // characters in a guild's private label
const MAX_BODY = 16384;  // a carry with MUTED_MAX mutes, and who they were, is about 10 KB
const LINK_PATH = /^\/v1\/link(?:\/([^/]{1,16})(\/status)?)?$/;

// Who a muted player was when muted, and when: [initials ('' for none), ms].
const goodMutedAs = (v) => Array.isArray(v) && v.length === 2 && initialsOrNone(v[0])
  && Number.isInteger(v[1]) && v[1] >= 0 && v[1] <= 1e15;

const goodBadge = (b) => Array.isArray(b) && b.length === 2 && typeof b[0] === 'string' && BADGE.test(b[0]) && typeof b[1] === 'string' && BADGE_SIG.test(b[1]);
const goodGuild = (g) => !!g && typeof g.code === 'string' && GUILD_CODE.test(g.code) && goodName(g.name) && typeof g.tag === 'string' && GUILD_TAG.test(g.tag);
const isMap = (v) => !!v && typeof v === 'object' && !Array.isArray(v);

// A guild's private label as the player typed it, tidied: control characters
// out, spaces run together, at most LABEL_MAX characters. Empty means none.
export function cleanLabel(v) {
  if (typeof v !== 'string') return '';
  // biome-ignore lint/suspicious/noControlCharactersInRegex: taking control characters out is the point
  return [...v.replace(/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]/g, '').replace(/\s+/g, ' ').trim()].slice(0, LABEL_MAX).join('').trim();
}

// The settings a link carries, checked and in a fixed shape, or null. An
// older game's `listed` (from when surveyors could keep off the list) is
// dropped, mutedAs keeps only the players in muted, and labels only the
// guilds in guilds.
export function cleanCarry(c) {
  if (!c || typeof c !== 'object') return null;
  const { initials = '', guild = null, labels = {}, muted = [], mutedAs = {}, emotes = true, badge = null, card = null } = c;
  const guilds = c.guilds ?? (guild === null ? [] : [guild]);
  if (!initialsOrNone(initials)) return null;
  if (!Array.isArray(guilds) || guilds.length > GUILDS_MAX || !guilds.every(goodGuild)) return null;
  if (!isMap(labels) || Object.keys(labels).length > 4 * GUILDS_MAX) return null;
  if (!Array.isArray(muted) || muted.length > MUTED_MAX || !muted.every((p) => typeof p === 'string' && PID.test(p))) return null;
  if (!isMap(mutedAs)) return null;
  const as = Object.entries(mutedAs);
  if (as.length > MUTED_MAX || !as.every(([p, v]) => PID.test(p) && goodMutedAs(v))) return null;
  if (typeof emotes !== 'boolean') return null;
  const shown = goodBadge(badge) ? [badge[0], badge[1]] : null;
  const kept = [...new Map(guilds.map((g) => [g.code, { code: g.code, name: [...g.name], tag: g.tag }])).values()];
  const named = Object.fromEntries(kept.flatMap((g) => { const l = cleanLabel(labels[g.code]); return l ? [[g.code, l]] : []; }));
  return {
    initials, guilds: kept, guild: kept[0] ?? null, labels: named, muted,
    mutedAs: Object.fromEntries(as.filter(([p]) => muted.includes(p)).map(([p, v]) => [p, [v[0], v[1]]])), emotes, badge: shown,
    card: typeof card === 'string' && CARD.test(card) ? card : null,
  };
}

// The link paths, or null for any other.
export function routeLinks(request, env, now = Date.now()) {
  const url = new URL(request.url);
  const m = url.pathname.match(LINK_PATH);
  if (!m || !env.DB) return null;
  const cors = corsHeaders(request, env);
  return answered(request, cors, async () => {
    mustPost(request, cors);
    const body = await readBody(request, MAX_BODY, {});
    const db = env.DB, address = await hashIp(request, env.IP_SALT);
    if (!m[1]) {
      tokenIn(body);
      const carry = cleanCarry(body.carry ?? {});
      if (!carry) throw new HttpError(400, 'carry is not something a link takes');
      await rateLimit(db, 'link', address, now);
      await db.prepare('DELETE FROM links WHERE expires < ?').bind(now).run();
      // A new code retires any this player made before and nobody used, as a new recovery code does.
      await db.prepare('DELETE FROM links WHERE token = ? AND used = 0').bind(body.token).run();
      for (let attempt = 0; attempt < 8; attempt++) {
        const code = randomCode(8);
        const made = await db.prepare('INSERT INTO links (code, token, carry, expires) VALUES (?, ?, ?, ?) ON CONFLICT (code) DO NOTHING RETURNING code')
          .bind(code, body.token, JSON.stringify(carry), now + LINK_MS).first('code');
        if (made) return json({ code, expires: now + LINK_MS }, 201, cors);
      }
      throw new HttpError(503, 'could not pick a free code, try again');
    }
    const code = m[1].toUpperCase();
    if (m[2]) {
      // Only whoever made the code, who knows the token, hears what became of it.
      const row = LINK_CODE.test(code) && typeof body?.token === 'string'
        ? await db.prepare('SELECT token, expires, used FROM links WHERE code = ?').bind(code).first() : null;
      const state = !row || row.token !== body.token || row.expires < now ? 'gone' : row.used ? 'used' : 'waiting';
      return json({ state }, 200, cors);
    }
    // Every try counts, right or wrong, so codes can't be guessed.
    await rateLimit(db, 'linkTry', address, now);
    // One statement claims it, so two tries at once can't both have it; then what it carried goes.
    const row = LINK_CODE.test(code)
      ? await db.prepare('UPDATE links SET used = 1 WHERE code = ? AND used = 0 AND expires >= ? RETURNING token, carry').bind(code, now).first()
      : null;
    if (!row) throw new HttpError(404, 'no such code, or it has run out');
    // Linked devices keep in step from now on. If the Player can't start, the code isn't spent, so trying again works.
    if (env.PLAYERS) {
      try {
        await playerStub(env, await playerId(row.token)).fetch('https://player/start', { method: 'POST', body: '{}' });
      } catch (e) {
        await db.prepare('UPDATE links SET used = 0 WHERE code = ?').bind(code).run();
        throw e;
      }
    }
    await db.prepare("UPDATE links SET carry = '' WHERE code = ?").bind(code).run();
    return json({ token: row.token, carry: JSON.parse(row.carry) }, 200, cors);
  });
}

/* ---------- Syncing linked devices ---------- */

export const FINDS_MAX = 25000;        // finds kept for one player, as many as the old Claude storage took
export const NOVAS_MAX = 1000;         // supernovas seen
export const SYNC_BATCH = 2000;        // finds (or supernovas) sent up in one sync; more wait for the next
export const SYNC_GAP_MS = 2000;       // one player's syncs, at most this often
export const KEEP_MS = 180 * 86400000; // what nobody has synced for this long is deleted
export const ACCOUNT_KEEP_MS = 400 * 86400000; // or this long, for a player an account names: the account itself goes after a year unused
// What keeps a Player past the clear-out, as bits of meta's `saved`: a recovery
// code, for as long as there is one, and an account.
const BY_CODE = 1, BY_ACCOUNT = 2;
const MAX_SYNC_BODY = 512 * 1024;
const SYNC_PATH = /^\/v1\/player\/(sync|forget|keep)$/;

const playerStub = (env, pid) => env.PLAYERS.get(env.PLAYERS.idFromName(pid));
const int = (v, max) => Number.isInteger(v) && Math.abs(v) < max;

// A find as the game keeps it ({w, x, y, d, t, s, f?, n?, b?, r?}), checked for
// its shape: b is who charted it first when it wasn't this player (initials,
// or ? for someone unsigned), r the sector's receipt for it (achievements.js).
// The game checks it's on the map when it takes it in.
export function cleanFind(o) {
  if (!o || typeof o !== 'object' || typeof o.w !== 'string' || !/^[A-Z]{3,12}$/.test(o.w)) return null;
  const { w, x, y, d, t, s } = o;
  if (!int(x, 1e9) || !int(y, 1e9) || !int(d, 8) || d < 0 || !Number.isFinite(t) || (s !== 0 && s !== 1)) return null;
  const f = o.f === 1 ? 1 : 0, n = f && int(o.n, 1e8) && o.n > 0 ? o.n : 0;
  const b = !f && typeof o.b === 'string' && (INITIALS.test(o.b) || o.b === '?') ? o.b : '';
  const r = typeof o.r === 'string' && RECEIPT.test(o.r) ? o.r : '';
  return { w, x, y, d, t: Math.round(t), s, ...(f ? { f } : {}), ...(n ? { n } : {}), ...(b ? { b } : {}), ...(r ? { r } : {}) };
}
// What two copies of a find know, together: charted first only ever comes on,
// and so does who charted it otherwise, until it's this player's; a receipt,
// once there, stays. Null when the second adds nothing.
export function mergedFind(was, f) {
  const out = { ...was };
  let changed = false;
  if (f.f && !was.f) { out.f = 1; delete out.b; if (f.n) out.n = f.n; changed = true; }
  else if (f.b && !was.b && !was.f) { out.b = f.b; changed = true; }
  if (f.r && !was.r) { out.r = f.r; changed = true; }
  return changed ? out : null;
}

export const MARKS_MAX = 200;          // achievements kept for one player (the catalog has 39)
// An achievement earned, as a sync carries it: [id, at, from, sig?], checked.
export function cleanMark(m, now) {
  if (!Array.isArray(m) || typeof m[0] !== 'string' || !BADGE.test(m[0]) || !Number.isInteger(m[1]) || m[1] <= 0 || m[1] > now + 86400000) return null;
  const sig = typeof m[3] === 'string' && BADGE_SIG.test(m[3]) ? m[3] : '';
  return [m[0], m[1], m[2] === 1 ? 1 : 0, ...(sig ? [sig] : [])];
}
// Two records of one achievement: the earlier time, "earned in play" (0) over
// "from your notes" (1), and a signature once there is one. Null when the
// second adds nothing.
export function mergedMark(was, m) {
  const out = [m[0], Math.min(was[1], m[1]), was[2] && m[2] ? 1 : 0, ...(was[3] || m[3] ? [was[3] || m[3]] : [])];
  return out.join() === was.join() ? null : out;
}
export const findKey = (f) => `${f.w}@${f.x},${f.y},${f.d}`;

// A supernova seen, as the game keeps it ({rx, ry, t, w, x, y, d, by, mine, solo}).
export function cleanNova(o) {
  if (!o || typeof o !== 'object' || typeof o.w !== 'string' || !/^[A-Z]{3,12}$/.test(o.w)) return null;
  const n = { rx: o.rx, ry: o.ry, t: o.t, w: o.w, x: o.x, y: o.y, d: o.d, by: typeof o.by === 'string' && INITIALS.test(o.by) ? o.by : '', mine: o.mine === true, solo: o.solo === true };
  return [n.rx, n.ry, n.x, n.y].every((v) => int(v, 1e9)) && int(n.t, 1e15) && int(n.d, 8) && n.d >= 0 ? n : null;
}

// One player's notes, kept for their linked devices. Each row has the
// version it last changed in; a device asks for what changed since the
// version it last heard, so a sync carries only what's new. The epoch is
// made when syncing starts, so a device that last heard from an earlier
// start (before a "forget") starts over rather than trusting its version.
// Empty storage is "off": never started, or forgotten.
export class Player {
  constructor(ctx, env) {
    this.ctx = ctx;
    this.sql = ctx.storage.sql;
    this.now = () => Date.now();
  }

  meta() {
    if (!this.sql.exec("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'meta'").toArray().length) return null;
    return this.sql.exec('SELECT v, epoch, settings, settings_at, synced, kept, saved FROM meta WHERE id = 0').toArray()[0] ?? null;
  }

  start() {
    if (this.meta()) return;
    this.sql.exec('CREATE TABLE IF NOT EXISTS finds (k TEXT PRIMARY KEY, body TEXT NOT NULL, v INTEGER NOT NULL) WITHOUT ROWID');
    this.sql.exec('CREATE INDEX IF NOT EXISTS finds_v ON finds (v)');
    this.sql.exec('CREATE TABLE IF NOT EXISTS novas (k TEXT PRIMARY KEY, body TEXT NOT NULL, v INTEGER NOT NULL) WITHOUT ROWID');
    this.sql.exec('CREATE INDEX IF NOT EXISTS novas_v ON novas (v)');
    this.sql.exec('CREATE TABLE IF NOT EXISTS meta (id INTEGER PRIMARY KEY, v INTEGER NOT NULL, epoch TEXT NOT NULL, settings TEXT, settings_at INTEGER NOT NULL, synced INTEGER NOT NULL, kept INTEGER NOT NULL, saved INTEGER NOT NULL DEFAULT 0)');
    const epoch = randomHex(4);
    this.sql.exec('INSERT INTO meta (id, v, epoch, settings, settings_at, synced, kept) VALUES (0, 0, ?, NULL, 0, ?, 0)', epoch, this.now());
  }

  async forget() {
    await this.ctx.storage.deleteAlarm();
    await this.ctx.storage.deleteAll();
  }

  async sync(body) {
    const m = this.meta(), now = this.now();
    if (!m) return [{ off: true }, 200];
    if (now - m.synced < SYNC_GAP_MS) return [{ error: 'too soon' }, 429];
    const finds = Array.isArray(body.finds) ? body.finds : [], novas = Array.isArray(body.novas) ? body.novas : [];
    if (finds.length > SYNC_BATCH || novas.length > SYNC_BATCH) return [{ error: 'too many at once' }, 413];
    const since = body.epoch === m.epoch && Number.isInteger(body.since) && body.since >= 0 && body.since <= m.v ? body.since : 0;
    const v = m.v + 1;
    // What this sync merged into a row already here is sent back, though it's
    // at this sync's version: the other copy knew things this device didn't.
    let wrote = false, count = null;
    const merged = new Set();
    for (const o of finds) {
      const f = cleanFind(o);
      if (!f) continue;
      const k = findKey(f), had = this.sql.exec('SELECT body FROM finds WHERE k = ?', k).toArray()[0];
      if (had) {
        const both = mergedFind(JSON.parse(had.body), f);
        if (both) { this.sql.exec('UPDATE finds SET body = ?, v = ? WHERE k = ?', JSON.stringify(both), v, k); wrote = true; if (['f', 'n', 'b', 'r'].some((p) => both[p] !== f[p])) merged.add(k); }
        continue;
      }
      count ??= this.sql.exec('SELECT COUNT(*) AS n FROM finds').one().n;
      if (count >= FINDS_MAX) continue;
      this.sql.exec('INSERT INTO finds (k, body, v) VALUES (?, ?, ?)', k, JSON.stringify(f), v);
      count++;
      wrote = true;
    }
    let novaCount = null;
    for (const o of novas) {
      const n = cleanNova(o);
      if (!n) continue;
      novaCount ??= this.sql.exec('SELECT COUNT(*) AS n FROM novas').one().n;
      if (novaCount >= NOVAS_MAX) break;
      if (this.sql.exec('INSERT INTO novas (k, body, v) VALUES (?, ?, ?) ON CONFLICT (k) DO NOTHING RETURNING k', `${n.rx},${n.ry}`, JSON.stringify(n), v).toArray().length) { novaCount++; wrote = true; }
    }
    // Achievements: each kept once, merged; the longest streak only goes up (as the row '~best').
    this.sql.exec('CREATE TABLE IF NOT EXISTS marks (id TEXT PRIMARY KEY, body TEXT NOT NULL, v INTEGER NOT NULL) WITHOUT ROWID');
    const marks = Array.isArray(body.marks) ? body.marks.slice(0, MARKS_MAX) : [];
    let markCount = null;
    for (const o of marks) {
      const mk = cleanMark(o, now);
      if (!mk) continue;
      const had = this.sql.exec('SELECT body FROM marks WHERE id = ?', mk[0]).toArray()[0];
      if (had) {
        const both = mergedMark(JSON.parse(had.body), mk);
        if (both) { this.sql.exec('UPDATE marks SET body = ?, v = ? WHERE id = ?', JSON.stringify(both), v, mk[0]); wrote = true; if (both.join() !== mk.join()) merged.add(`~mark:${mk[0]}`); }
        continue;
      }
      markCount ??= this.sql.exec("SELECT COUNT(*) AS n FROM marks WHERE id != '~best'").one().n;
      if (markCount >= MARKS_MAX) continue;
      this.sql.exec('INSERT INTO marks (id, body, v) VALUES (?, ?, ?)', mk[0], JSON.stringify(mk), v);
      markCount++;
      wrote = true;
    }
    if (Number.isInteger(body.best) && body.best > 0 && body.best < 1e5) {
      const had = this.sql.exec("SELECT body FROM marks WHERE id = '~best'").toArray()[0];
      if (!had || JSON.parse(had.body) < body.best) {
        this.sql.exec("INSERT INTO marks (id, body, v) VALUES ('~best', ?, ?) ON CONFLICT (id) DO UPDATE SET body = excluded.body, v = excluded.v", JSON.stringify(body.best), v);
        wrote = true;
      }
    }
    // Settings: whichever device changed them last.
    const settings = body.settings === undefined ? null : cleanCarry(body.settings);
    let settingsAt = m.settings_at, kept = m.settings;
    if (settings && int(body.settingsAt, 1e15) && body.settingsAt > m.settings_at) { settingsAt = body.settingsAt; kept = JSON.stringify(settings); }
    const at = wrote ? v : m.v;
    const keep = now - m.kept > 86400000;  // put off the clear-out, once a day at most
    this.sql.exec('UPDATE meta SET v = ?, settings = ?, settings_at = ?, synced = ?, kept = ? WHERE id = 0', at, kept, settingsAt, now, keep ? now : m.kept);
    if (keep) await this.ctx.storage.setAlarm(now + KEEP_MS);
    const rows = (table) => this.sql.exec(`SELECT k, body, v FROM ${table} WHERE v > ? ORDER BY v`, since).toArray()
      .filter((r) => r.v !== v || merged.has(r.k)).map((r) => JSON.parse(r.body));
    const theirs = int(body.settingsAt, 1e15) ? body.settingsAt : 0;
    const markRows = this.sql.exec('SELECT id, body, v FROM marks WHERE v > ? ORDER BY v', since).toArray()
      .filter((r) => r.v !== v || merged.has(`~mark:${r.id}`));
    const best = markRows.find((r) => r.id === '~best');
    return [{
      epoch: m.epoch, at, finds: rows('finds'), novas: rows('novas'),
      marks: markRows.filter((r) => r.id !== '~best').map((r) => JSON.parse(r.body)), ...(best ? { best: JSON.parse(best.body) } : {}),
      ...(kept && settingsAt > theirs ? { settings: JSON.parse(kept), settingsAt } : {}),
    }, 200];
  }

  // Whether a recovery code is saved for this player, or an account names
  // them: the clear-out leaves the first be, and gives the second longer.
  async save(on, by = BY_CODE) {
    // Only a link, a recovery code or an account starts a Player: taking one away from a Player that isn't there leaves it so.
    if (!this.meta()) { if (!on) return; this.start(); }
    const had = this.meta().saved, saved = on ? had | by : had & ~by;
    this.sql.exec('UPDATE meta SET saved = ? WHERE id = 0', saved);
    if (!(saved & BY_CODE)) await this.ctx.storage.setAlarm(this.now() + this.keepFor(saved));
  }
  keepFor(saved) { return saved & BY_ACCOUNT ? ACCOUNT_KEEP_MS : KEEP_MS; }

  async alarm() {
    const m = this.meta();
    if (m && m.saved & BY_CODE) return;  // a saved recovery code keeps it; removing the code sets the alarm again
    if (!m || this.now() - m.synced >= this.keepFor(m.saved)) return this.forget();
    await this.ctx.storage.setAlarm(m.synced + this.keepFor(m.saved));
  }

  async fetch(request) {
    const { pathname } = new URL(request.url);
    let body = {};
    try { body = await request.json(); } catch { return Response.json({ error: 'bad request' }, { status: 400 }); }
    if (pathname === '/start') { this.start(); return Response.json({ ok: true }); }
    if (pathname === '/save') { await this.save(body.on === true); return Response.json({ ok: true }); }
    if (pathname === '/keep') { await this.save(body.on === true, BY_ACCOUNT); return Response.json({ ok: true }); }
    if (pathname === '/forget') { await this.forget(); return Response.json({ off: true }); }
    if (pathname === '/sync') { const [out, status] = await this.sync(body); return Response.json(out, { status }); }
    return Response.json({ error: 'not found' }, { status: 404 });
  }
}

// The sync paths, or null for any other. The token names the player, so
// only their own devices reach their notes.
export function routePlayers(request, env, now = Date.now()) {
  const m = new URL(request.url).pathname.match(SYNC_PATH);
  if (!m || !env.PLAYERS) return null;
  const cors = corsHeaders(request, env);
  return answered(request, cors, async () => {
    mustPost(request, cors);
    const body = await readBody(request, MAX_SYNC_BODY);
    tokenIn(body);
    const { token, ...rest } = body;
    const pid = await playerId(token);
    // This can start a Player, as making a recovery code can, so it's limited per address as that is.
    if (m[1] === 'keep' && env.DB) await rateLimit(env.DB, 'keep', await hashIp(request, env.IP_SALT), now);
    // Stopping everywhere takes the recovery code too: there'd be nothing kept for it to bring back.
    if (m[1] === 'forget' && env.DB) await env.DB.prepare('DELETE FROM recovery WHERE pid = ?').bind(pid).run();
    const res = await playerStub(env, pid).fetch(`https://player/${m[1]}`, { method: 'POST', body: JSON.stringify(rest) });
    return json(await res.json(), res.status, cors);
  });
}

/* ---------- Recovery codes ---------- */

export const RECOVERY_CODE = /^[A-HJKMNP-Z2-9]{20}$/;  // 31^20, about 99 bits
const RECOVERY_PATH = /^\/v1\/recovery(?:\/(use|remove))?$/;

// A code's row id and the key its token is sealed with, both from its SHA-512.
export async function recoveryKeys(code) {
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-512', new TextEncoder().encode(`games-recovery:${code}`)));
  const key = await crypto.subtle.importKey('raw', digest.slice(32), 'AES-GCM', false, ['encrypt', 'decrypt']);
  return { id: hex(digest.slice(0, 16)), key };
}

async function seal(key, token) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const sealed = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, new TextEncoder().encode(token)));
  return btoa(String.fromCharCode(...iv, ...sealed));
}

async function unseal(key, box) {
  const bytes = Uint8Array.from(atob(box), (c) => c.charCodeAt(0));
  return new TextDecoder().decode(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: bytes.slice(0, 12) }, key, bytes.slice(12)));
}

// The recovery paths, or null for any other.
export function routeRecovery(request, env, now = Date.now()) {
  const m = new URL(request.url).pathname.match(RECOVERY_PATH);
  if (!m || !env.DB || !env.PLAYERS) return null;
  const cors = corsHeaders(request, env);
  return answered(request, cors, async () => {
    mustPost(request, cors);
    const body = await readBody(request, MAX_BODY, {});
    const db = env.DB, address = await hashIp(request, env.IP_SALT);
    if (m[1] === 'use') {
      // Every try counts, with link codes', right or wrong.
      await rateLimit(db, 'linkTry', address, now);
      const code = typeof body?.code === 'string' ? body.code.toUpperCase().replace(/[^A-Z0-9]/g, '') : '';
      if (!RECOVERY_CODE.test(code)) throw new HttpError(404, 'no such code');
      const { id, key } = await recoveryKeys(code);
      const row = await db.prepare('SELECT pid, box, made FROM recovery WHERE id = ?').bind(id).first();
      if (!row) throw new HttpError(404, 'no such code');
      const token = await unseal(key, row.box);
      await playerStub(env, row.pid).fetch('https://player/save', { method: 'POST', body: '{"on":true}' });
      return json({ token, made: row.made }, 200, cors);
    }
    const pid = await playerId(tokenIn(body));
    if (m[1] === 'remove') {
      await db.prepare('DELETE FROM recovery WHERE pid = ?').bind(pid).run();
      await playerStub(env, pid).fetch('https://player/save', { method: 'POST', body: '{"on":false}' });
      return json({ ok: true }, 200, cors);
    }
    await rateLimit(db, 'recovery', address, now);
    const code = randomCode(20);
    const { id, key } = await recoveryKeys(code);
    // One code a player: a new one replaces the old.
    await db.prepare('DELETE FROM recovery WHERE pid = ?').bind(pid).run();
    await db.prepare('INSERT INTO recovery (id, pid, box, made) VALUES (?, ?, ?, ?)').bind(id, pid, await seal(key, body.token), now).run();
    await playerStub(env, pid).fetch('https://player/save', { method: 'POST', body: '{"on":true}' });
    return json({ code, made: now }, 201, cors);
  });
}
