// Leaderboard API logic: routing, validation and SQL for the D1 database.
// src/index.js wraps it as the Worker; tests import it directly.
//
//   GET  /v1/scores?game=&scope=&difficulty=&mode=&since=   top 10 for one view
//   POST /v1/scores                                         save a finished game
//   POST /v1/groups                                  create a private group
//   GET  /v1/groups/<code>                           look up a group to join
//
// A scope is '*' for the public board or a group's four-character code;
// difficulty and mode can be 'all'; since (epoch milliseconds, within the
// last 32 days) narrows a view to scores saved from then on, so the page can
// ask for "today" or "this week" in its own time zone. POST bodies are JSON sent as text/plain,
// which keeps the request "simple" so browsers skip the CORS preflight. Only
// origins in ALLOWED_ORIGINS get a response the browser will read, and only
// they may write.

import { FOG, fogBoard, fogDailyFleet, fogFire } from '../../js/fogbound/core.js';
import { nameIsKind } from '../../js/war/names.js';

const TOP = 10;            // scores returned per view
const RANK_LIMIT = 1000;   // ranks past this are reported as null, to cap rows read
const DAY_MS = 24 * 60 * 60 * 1000;
const MAX_SINCE_MS = 32 * DAY_MS;   // a month, in any time zone
const MAX_GROUPS = 5;      // groups one score can be saved to
const MAX_BODY_BYTES = 2048;
const HOUR = 60 * 60 * 1000;
const LIMITS = {
  score: { max: 10, windowMs: 10 * 60 * 1000 },  // saves per IP address
  group: { max: 5, windowMs: HOUR },             // new groups per IP address
  room: { max: 20, windowMs: HOUR },             // new War and Fogbound rooms per IP address (see war.js, fogbound.js)
  guild: { max: 5, windowMs: HOUR },             // new Letterfield guilds per IP address (see survey-guild.js)
  guildJoin: { max: 20, windowMs: HOUR },        // guilds joined per IP address
  link: { max: 10, windowMs: HOUR },             // codes made to link another device (see players.js)
  linkTry: { max: 20, windowMs: HOUR },          // codes tried, right or wrong
  keep: { max: 10, windowMs: HOUR },             // players a passkey account names (see players.js)
  badges: { max: 30, windowMs: HOUR },           // Letterfield badges asked for (see achievements.js)
  painting: { max: 12, windowMs: HOUR },         // Wet Paint paintings shared (see paintings.js)
};

const PUBLIC = '*';
// No 0/O or 1/I/L, so a code read aloud or off a screen can't be mistyped.
export const CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';
// A random code of `length` characters from CODE_ALPHABET.
export const randomCode = (length) => [...crypto.getRandomValues(new Uint8Array(length))].map((b) => CODE_ALPHABET[b % CODE_ALPHABET.length]).join('');
// Bytes (an ArrayBuffer or a typed array) as hex, and `length` random bytes as hex.
export const hex = (bytes) => [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, '0')).join('');
export const randomHex = (length) => hex(crypto.getRandomValues(new Uint8Array(length)));
export const CODE = /^[A-HJKMNP-Z2-9]{4}$/;
const GROUP_NAME = /^[\p{L}\p{N}][\p{L}\p{N} '&.,!-]{0,23}$/u;
export const INITIALS = /^[A-Z]{3}$/;
// Initials nobody gets to show: a top 10 and Letterfield's list of everyone
// surveying put them in front of every player, so the list covers the
// common obscenities and slurs that three letters can spell, and no more:
// every combination left out is also someone's real initials.
export const BLOCKED_INITIALS = new Set([
  'ASS', 'CUM', 'DIC', 'DIK', 'FAG', 'FCK', 'FUC', 'FUK', 'KKK', 'NIG', 'SEX', 'SHT', 'TIT', 'WTF', 'XXX',
  'CNT', 'COC', 'COK', 'DIX', 'FAP', 'FGT', 'FKU', 'FUQ', 'JAP', 'JIZ', 'KYS', 'NGA', 'NGR', 'PNS', 'TWT', 'VAG', 'WOP',
]);
// Initials, or '' for someone unsigned; and initials anyone may show.
export const initialsOrNone = (v) => v === '' || (typeof v === 'string' && INITIALS.test(v));
export const allowedInitials = (v) => typeof v === 'string' && INITIALS.test(v) && !BLOCKED_INITIALS.has(v);

export const isInt = (value, min, max) => Number.isInteger(value) && value >= min && value <= max;
// The UTC date of a time, as YYYY-MM-DD.
const utcDay = (ms) => new Date(ms).toISOString().slice(0, 10);

// Each game lists the values of its two filters, difficulty and mode, and a
// plausibility check for a finished game, which is also given the time. A
// determined cheater can still fake consistent numbers; the checks stop
// casual tampering such as editing only the score. A game whose scores
// belong to a time other than the moment they arrive says so with filedAt().
export const GAMES = {
  'funnels-and-buckets': {
    difficulties: ['starter', 'classic', 'challenge'],
    modes: ['normal', 'easy'],
    check({ mode, score, level, popped, seconds }) {
      if (!isInt(popped, 1, 100000)) return 'popped must be a positive whole number';
      if (!isInt(seconds, 1, 6 * 60 * 60)) return 'seconds must be between 1 and 21600';
      // The most a pop scores is 20 points (divide), tripled while the sponge is out.
      if (score > popped * 60) return 'score is too high for the bubbles popped';
      if (popped > seconds * 3 + 5) return 'too many bubbles popped for the time played';
      const perLevel = mode === 'easy' ? 30 : 10;
      if (level !== 1 + Math.floor(popped / perLevel)) return 'level does not match bubbles popped';
      return null;
    },
  },
  'doodle-chomp': {
    difficulties: ['starter', 'explorer', 'expert'],
    modes: ['multiples', 'factors', 'primes', 'equals', 'compare', 'mix', 'kinder'],
    check({ difficulty, mode, score, level, chomps, seconds }) {
      if (!isInt(chomps, 1, 100000)) return 'chomps must be a positive whole number';
      if (!isInt(seconds, 1, 6 * 60 * 60)) return 'seconds must be between 1 and 21600';
      if (mode === 'kinder' && difficulty !== 'starter') return 'kindergarten games are filed as starter';
      // A page starts with at least 10 numbers to chomp (7 on kindergarten's
      // smaller page), and a level ends once they're all chomped. Ink blots can
      // drip more onto a page, so there's no upper limit.
      const cleared = level - 1;
      if (chomps < cleared * (mode === 'kinder' ? 7 : 10)) return 'too few chomps to reach this level';
      // A chomp on level n scores 5 × (2 + difficulty) + 2 × (n - 1). Clearing
      // level n adds 25 × n, plus 50 for a page with no wrong chomps.
      const base = 5 * (2 + this.difficulties.indexOf(difficulty));
      const bonuses = (25 * level * cleared) / 2;
      const least = chomps * base + bonuses;
      const most = chomps * (base + 2 * cleared) + bonuses + 50 * cleared;
      if (score < least || score > most) return 'score does not match chomps and level';
      if (chomps > seconds * 4 + 5) return 'too many chomps for the time played';
      return null;
    },
  },
  // A shift is ranked by aircraft handled, then, for a clean shift, by the
  // time left over: score = handled × 10000 + seconds to spare, and level
  // carries the number handled. The mode is the slowest radar sweep used.
  'air-traffic-controller': {
    difficulties: ['trainee', 'easy', 'average', 'hard', 'expert'],
    modes: ['calm', 'steady', 'rush'],
    shifts: { trainee: [30, 8], easy: [70, 26], average: [50, 26], hard: [35, 26], expert: [25, 26] },  // minutes, aircraft
    check({ difficulty, score, level: handled, sweeps }) {
      const [minutes, aircraft] = this.shifts[difficulty];
      // Each radar sweep is 15 seconds of game time.
      if (!isInt(sweeps, 1, minutes * 4)) return 'sweeps must fit in the shift';
      if (handled > aircraft) return 'more aircraft handled than the shift has';
      const clean = handled === aircraft;
      // Aircraft check in throughout the shift's first (minutes - 15) minutes,
      // so a clean shift can't end in under half that.
      if (clean && sweeps < (minutes - 15) * 2) return 'shift finished too quickly';
      if (score !== handled * 10000 + (clean ? (minutes * 4 - sweeps) * 15 : 0)) {
        return 'score does not match aircraft handled and time';
      }
      return null;
    },
  },
  // Fogbound's daily fleet: everyone hunts the same fleet on one UTC day
  // (fogDailyFleet), nobody fires back, and the fewest shots wins. So
  // score = 101 - shots, from 84 for a hunt that never missed (17 shots) down
  // to 1 for one that fired at every square, and level carries the shots,
  // which is what the page shows. The page sends the day and its shots in
  // order, and the hunt is played again here.
  fogbound: {
    difficulties: ['daily'],
    modes: ['hunt'],
    check({ score, level: count, day, shots }, now) {
      // Today's fleet, or yesterday's for a hunt that finished just after midnight.
      if (day !== utcDay(now) && day !== utcDay(now - DAY_MS)) return 'day must be today or yesterday (UTC), as YYYY-MM-DD';
      if (!Array.isArray(shots) || shots.length > FOG.CELLS) return 'shots must be the squares fired at, in order';
      const board = fogBoard(fogDailyFleet(day));
      let sunk = false;
      for (const cell of shots) {
        if (sunk) return 'shots fired after the fleet was sunk';
        const shot = fogFire(board, cell);
        if (!shot) return 'each shot must be a square of the grid, fired at once';
        sunk = shot.lost;
      }
      if (!sunk) return 'the fleet is still afloat';
      if (count !== shots.length) return 'level must be the number of shots';
      if (score !== 101 - count) return 'score does not match the shots';
      return null;
    },
    // A hunt is filed on its fleet's own day, so one that finished just
    // after midnight stays off the next day's board.
    filedAt: ({ day }, now) => Math.min(now, Date.parse(day) + DAY_MS - 1),
  },
};

export class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export function corsHeaders(request, env) {
  const origin = request.headers.get('Origin');
  const allowed = (env.ALLOWED_ORIGINS || '').split(',').map((o) => o.trim()).filter(Boolean);
  const headers = { Vary: 'Origin' };
  if (origin && allowed.includes(origin)) {
    headers['Access-Control-Allow-Origin'] = origin;
    headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS';
    headers['Access-Control-Allow-Headers'] = 'Content-Type';
    headers['Access-Control-Max-Age'] = '86400';
  }
  return headers;
}

export function json(body, status, headers) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...headers },
  });
}

// Answers through `answer`, sending an HttpError it throws back as {error}.
// OPTIONS gets the CORS preflight.
export async function answered(request, cors, answer) {
  try {
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    return await answer();
  } catch (error) {
    if (error instanceof HttpError) return json({ error: error.message }, error.status, cors);
    throw error;
  }
}

// Only POSTs, and only from allowed origins.
export function mustPost(request, cors) {
  if (request.method !== 'POST') throw new HttpError(405, 'method not allowed');
  if (!cors['Access-Control-Allow-Origin']) throw new HttpError(403, 'origin not allowed');
}

// Cloudflare's cache, where there is one.
export function edgeCache() {
  try { return globalThis.caches?.default ?? null; } catch { return null; }
}

// A JSON body of at most `max` characters. `empty`, if given, is what an
// empty body reads as; otherwise an empty body isn't JSON.
export async function readBody(request, max = MAX_BODY_BYTES, empty = undefined) {
  const text = await request.text();
  if (text.length > max) throw new HttpError(413, 'body too large');
  if (!text && empty !== undefined) return empty;
  try { return JSON.parse(text); } catch { throw new HttpError(400, 'body must be JSON'); }
}

// The part of an IP address that names one household or device: all of an
// IPv4 address, or the /64 network of an IPv6 one, since a device can pick
// any address in its /64 and change it at will.
export function addressOf(ip) {
  if (!ip.includes(':')) return ip;
  const [head, tail] = ip.toLowerCase().split('::');
  const before = head ? head.split(':') : [];
  const after = tail === undefined ? [] : tail ? tail.split(':') : [];
  const groups = tail === undefined ? before : [...before, ...Array(Math.max(0, 8 - before.length - after.length)).fill('0'), ...after];
  const prefix = groups.slice(0, 4).map((g) => parseInt(g, 16));
  return prefix.length === 4 && prefix.every((g) => g >= 0 && g <= 0xffff) ? `${prefix.map((g) => g.toString(16)).join(':')}::/64` : ip;
}

// The address every per-address limit counts, salted and hashed: an IPv6
// address by its /64, as the survey's limits count it.
export function hashIp(request, salt) {
  return hashAddress(addressOf(request.headers.get('CF-Connecting-IP') || 'unknown'), salt);
}

// A salted SHA-256 of an address, so no IP address is ever stored as it is.
export async function hashAddress(address, salt) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(`${salt || ''}:${address}`));
  return hex(digest);
}

export async function rateLimit(db, kind, ipHash, now) {
  const { max, windowMs } = LIMITS[kind];
  await db.prepare('DELETE FROM submissions WHERE created_at < ?').bind(now - HOUR).run();
  // One statement counts and takes the turn, so requests sent at once can't all count before any takes one.
  const took = await db
    .prepare('INSERT INTO submissions (kind, ip_hash, created_at) SELECT ?, ?, ? WHERE (SELECT COUNT(*) FROM submissions WHERE kind = ? AND ip_hash = ? AND created_at >= ?) < ? RETURNING 1 AS ok')
    .bind(kind, ipHash, now, kind, ipHash, now - windowMs, max)
    .first('ok');
  if (!took) throw new HttpError(429, 'too many requests, try again in a few minutes');
}

// Whether a rate limiter binding (wrangler.toml) lets `key` go ahead. Without
// the binding or a key, or if it fails, yes: the other limits still hold.
export async function underLimit(limiter, key) {
  if (!limiter || !key) return true;
  try { return (await limiter.limit({ key })).success !== false; } catch { return true; }
}

// Returns an error message for a bad score, or null when it's valid.
export function validate(entry, now = Date.now()) {
  if (!entry || typeof entry !== 'object') return 'body must be a JSON object';
  const game = GAMES[entry.game];
  if (!game) return 'unknown game';
  if (!game.difficulties.includes(entry.difficulty)) return 'unknown difficulty';
  if (!game.modes.includes(entry.mode)) return 'unknown mode';
  if (typeof entry.initials !== 'string' || !INITIALS.test(entry.initials)) return 'initials must be three letters A-Z';
  if (BLOCKED_INITIALS.has(entry.initials)) return 'pick different initials';
  if (!isInt(entry.score, 1, 10000000)) return 'score must be a positive whole number';
  if (!isInt(entry.level, 1, 10000)) return 'level must be a positive whole number';
  const groups = entry.groups ?? [];
  if (!Array.isArray(groups) || groups.length > MAX_GROUPS || !groups.every((c) => typeof c === 'string' && CODE.test(c))) {
    return `groups must be up to ${MAX_GROUPS} group codes`;
  }
  if (entry.public === false && !groups.length) return 'save to the public board or at least one group';
  return game.check(entry, now);
}

// Reads the optional since parameter: null for all time. A day ahead is
// allowed, for a device whose clock runs fast just after midnight.
function readSince(value, now) {
  if (value === undefined || value === null || value === '') return null;
  const since = Number(value);
  if (!Number.isInteger(since) || since > now + DAY_MS || since < now - MAX_SINCE_MS) {
    throw new HttpError(400, 'since must be a time in the last 32 days, in milliseconds');
  }
  return since;
}

// Every score is kept, so each view shape reads through its own index: the
// top of a board, a view narrowed by one filter or neither, or a recent
// period's scores (then sorted, as a period holds few rows).
function indexFor({ difficulty, mode, since }) {
  if (since !== null) return 'scores_by_time';
  if (difficulty !== 'all' && mode !== 'all') return 'scores_by_board';
  if (difficulty !== 'all') return 'scores_by_difficulty';
  if (mode !== 'all') return 'scores_by_mode';
  return 'scores_by_scope';
}

async function groupExists(db, code) {
  return (await db.prepare('SELECT 1 AS ok FROM groups WHERE code = ?').bind(code).first('ok')) === 1;
}

// The top 10 for one scope, optionally narrowed to one difficulty and mode,
// and to scores saved since a given time.
async function readView(db, url, now) {
  const p = url.searchParams;
  const game = GAMES[p.get('game')];
  const scope = p.get('scope') || PUBLIC;
  const difficulty = p.get('difficulty') || 'all';
  const mode = p.get('mode') || 'all';
  if (!game) throw new HttpError(400, 'unknown game');
  if (difficulty !== 'all' && !game.difficulties.includes(difficulty)) throw new HttpError(400, 'unknown difficulty');
  if (mode !== 'all' && !game.modes.includes(mode)) throw new HttpError(400, 'unknown mode');
  const since = readSince(p.get('since'), now);
  if (scope !== PUBLIC && !(CODE.test(scope) && (await groupExists(db, scope)))) throw new HttpError(404, 'unknown group');

  const where = ['game = ?', 'scope = ?'];
  const params = [p.get('game'), scope];
  if (difficulty !== 'all') { where.push('difficulty = ?'); params.push(difficulty); }
  if (mode !== 'all') { where.push('mode = ?'); params.push(mode); }
  if (since !== null) { where.push('created_at >= ?'); params.push(since); }
  const { results } = await db
    .prepare(
      `SELECT entry, initials, score, level, difficulty, mode, created_at FROM scores
       INDEXED BY ${indexFor({ difficulty, mode, since })}
       WHERE ${where.join(' AND ')}
       ORDER BY score DESC, created_at ASC, id ASC LIMIT ?`,
    )
    .bind(...params, TOP)
    .all();
  return {
    game: p.get('game'), scope, difficulty, mode, since,
    scores: results.map((row, i) => ({
      rank: i + 1, entry: row.entry, initials: row.initials, score: row.score, level: row.level,
      difficulty: row.difficulty, mode: row.mode, at: row.created_at,
    })),
  };
}

// A new score's place on its own board (difficulty and mode), all time or
// since a given time. Ties go to whoever got there first, so it ranks below
// equal scores filed before it (`at` is when it's filed). score >= ? lets
// the index start at this score rather than scan the board, and counting
// stops at RANK_LIMIT, so a low score on a big board doesn't read every row
// above it.
async function rankOf(db, { game, scope, difficulty, mode, score }, at, since) {
  const recent = since === null ? '' : 'AND created_at >= ?';
  const above = await db
    .prepare(
      `SELECT COUNT(*) AS n FROM (
         SELECT 1 FROM scores INDEXED BY ${since === null ? 'scores_by_board' : 'scores_by_time'}
         WHERE game = ? AND scope = ? AND difficulty = ? AND mode = ? ${recent}
         AND score >= ? AND NOT (score = ? AND created_at >= ?) LIMIT ${RANK_LIMIT})`,
    )
    .bind(game, scope, difficulty, mode, ...(since === null ? [] : [since]), score, score, at)
    .first('n');
  return above >= RANK_LIMIT ? null : above + 1;
}

async function saveScore(request, env, now) {
  const entry = await readBody(request);
  const problem = validate(entry, now);
  if (problem) throw new HttpError(400, problem);
  const since = readSince(entry.since, now);
  const db = env.DB;
  const groups = [...new Set(entry.groups ?? [])];
  for (const code of groups) {
    if (!(await groupExists(db, code))) throw new HttpError(400, `unknown group ${code}`);
  }
  await rateLimit(db, 'score', await hashIp(request, env.IP_SALT), now);

  const { game, difficulty, mode, initials, score, level } = entry;
  const id = crypto.randomUUID();
  // When the score counts from: now, unless the game files it elsewhere.
  const at = GAMES[game].filedAt?.(entry, now) ?? now;
  const scopes = [...(entry.public === false ? [] : [PUBLIC]), ...groups];
  const ranks = {}, periodRanks = {};
  for (const scope of scopes) {
    await db
      .prepare(
        `INSERT INTO scores (entry, game, scope, difficulty, mode, initials, score, level, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(id, game, scope, difficulty, mode, initials, score, level, at)
      .run();
    const row = { game, scope, difficulty, mode, score };
    ranks[scope] = await rankOf(db, row, at, null);
    if (since !== null) periodRanks[scope] = await rankOf(db, row, at, since);
  }
  return since === null ? { entry: id, ranks } : { entry: id, ranks, periodRanks };
}

async function createGroup(request, env, now) {
  const body = await readBody(request);
  const name = typeof body?.name === 'string' ? body.name.trim().replace(/\s+/g, ' ') : '';
  if (!GROUP_NAME.test(name)) throw new HttpError(400, 'name must be 1-24 letters, numbers or spaces');
  if (!nameIsKind(name)) throw new HttpError(400, 'pick a different name, please');
  const db = env.DB;
  await rateLimit(db, 'group', await hashIp(request, env.IP_SALT), now);
  for (let attempt = 0; attempt < 8; attempt++) {
    const code = randomCode(4);
    const created = await db
      .prepare('INSERT INTO groups (code, name, created_at) VALUES (?, ?, ?) ON CONFLICT (code) DO NOTHING RETURNING code')
      .bind(code, name, now)
      .first('code');
    if (created) return { code, name };
  }
  throw new HttpError(503, 'could not pick a free group code, try again');
}

async function readGroup(db, code) {
  const row = CODE.test(code)
    ? await db.prepare('SELECT code, name FROM groups WHERE code = ?').bind(code).first()
    : null;
  if (!row) throw new HttpError(404, 'unknown group');
  return { code: row.code, name: row.name };
}

export async function handle(request, env, now = Date.now()) {
  const url = new URL(request.url);
  const cors = corsHeaders(request, env);
  const allowedOrigin = Boolean(cors['Access-Control-Allow-Origin']);
  const { method } = request;
  const groupPath = url.pathname.match(/^\/v1\/groups\/([^/]+)$/);
  try {
    if (method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    if (url.pathname === '/v1/scores' && method === 'GET') return json(await readView(env.DB, url, now), 200, cors);
    if (groupPath && method === 'GET') return json(await readGroup(env.DB, groupPath[1]), 200, cors);
    if ((url.pathname === '/v1/scores' || url.pathname === '/v1/groups') && method === 'POST') {
      if (!allowedOrigin) throw new HttpError(403, 'origin not allowed');
      const result = url.pathname === '/v1/scores' ? await saveScore(request, env, now) : await createGroup(request, env, now);
      return json(result, 201, cors);
    }
    return json({ error: 'not found' }, 404, cors);
  } catch (error) {
    if (error instanceof HttpError) return json({ error: error.message }, error.status, cors);
    throw error;
  }
}
