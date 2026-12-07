// Tests for the leaderboard Worker, run with:
//   node --disable-warning=ExperimentalWarning --test "worker/test/*.test.js"
// The Worker talks to D1 through a small stand-in backed by node:sqlite,
// loaded with the real migrations, so the SQL runs against real SQLite.

import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { beforeEach, describe, test } from 'node:test';

import { fogDailyFleet, fogFleetCells } from '../../js/fogbound/core.js';
import { handle, rateLimit, validate } from '../src/leaderboard.js';

const MIGRATIONS = new URL('../migrations/', import.meta.url);
const ORIGIN = 'https://games.michaelwarkentin.com';
const NOW = Date.UTC(2026, 9, 29, 12);
const BOARD = 'game=funnels-and-buckets&difficulty=classic&mode=normal';

// The parts of the D1 API the Worker uses: prepare().bind().all()/first()/run().
// Every query run is logged, so tests can check its plan.
function fakeD1() {
  const db = new DatabaseSync(':memory:');
  for (const file of readdirSync(MIGRATIONS).sort()) db.exec(readFileSync(new URL(file, MIGRATIONS), 'utf8'));
  const log = [];
  const statement = (sql, params = []) => ({
    bind: (...values) => statement(sql, values),
    all: async () => { log.push({ sql, params }); return { results: db.prepare(sql).all(...params) }; },
    first: async (column) => {
      log.push({ sql, params });
      const row = db.prepare(sql).get(...params);
      if (!row) return null;
      return column ? row[column] : row;
    },
    run: async () => {
      const result = db.prepare(sql).run(...params);
      return { success: true, meta: { changes: result.changes, last_row_id: Number(result.lastInsertRowid) } };
    },
  });
  return { prepare: (sql) => statement(sql), raw: db, log };
}

let env;
let clock;
beforeEach(() => {
  env = { DB: fakeD1(), ALLOWED_ORIGINS: `${ORIGIN},http://localhost:8000`, IP_SALT: 'test-salt' };
  clock = NOW;
});

function entry(overrides = {}) {
  return {
    game: 'funnels-and-buckets', difficulty: 'classic', mode: 'normal', initials: 'ABC',
    score: 150, level: 2, popped: 12, seconds: 90, ...overrides,
  };
}

function request(method, path, { body, origin = ORIGIN, ip = '203.0.113.7' } = {}) {
  const headers = { 'CF-Connecting-IP': ip };
  if (origin) headers.Origin = origin;
  if (body !== undefined) headers['Content-Type'] = 'text/plain;charset=UTF-8';
  const init = { method, headers };
  if (body !== undefined) init.body = typeof body === 'string' ? body : JSON.stringify(body);
  return handle(new Request(`https://leaderboard.test${path}`, init), env, clock++);
}

const save = (body, options) => request('POST', '/v1/scores', { body, ...options });
const view = (query, options) => request('GET', `/v1/scores?${query}`, options);
const createGroup = (name, options) => request('POST', '/v1/groups', { body: { name }, ...options });

async function newGroup(name = 'Family') {
  const response = await createGroup(name);
  assert.equal(response.status, 201);
  return (await response.json()).code;
}

const DAY = 24 * 60 * 60 * 1000;

// Puts scores straight into the table, saved at a given time.
function seed(rows) {
  const insert = env.DB.raw.prepare(
    `INSERT INTO scores (entry, game, scope, difficulty, mode, initials, score, level, created_at)
     VALUES (?, 'funnels-and-buckets', ?, ?, ?, ?, ?, 2, ?)`,
  );
  rows.forEach((r, i) => insert.run(`seed-${i}`, r.scope ?? '*', r.difficulty ?? 'classic', r.mode ?? 'normal',
    r.initials ?? 'AAA', r.score, r.at ?? NOW - 1000));
}

async function initials(query) {
  return (await (await view(query)).json()).scores.map((s) => s.initials);
}

describe('validate', () => {
  test('accepts a plausible Funnels & Buckets game', () => {
    assert.equal(validate(entry()), null);
    assert.equal(validate(entry({ difficulty: 'starter', mode: 'easy', level: 1, popped: 29 })), null);
    assert.equal(validate(entry({ groups: ['AB2C'], public: false })), null);
  });

  test('rejects bad games, filters, initials and groups', () => {
    assert.equal(validate(entry({ game: 'pong' })), 'unknown game');
    assert.equal(validate(entry({ difficulty: 'hard' })), 'unknown difficulty');
    assert.equal(validate(entry({ mode: 'fast' })), 'unknown mode');
    assert.equal(validate(entry({ initials: 'abc' })), 'initials must be three letters A-Z');
    assert.equal(validate(entry({ initials: 'WTF' })), 'pick different initials');
    assert.equal(validate(entry({ groups: ['AB0C'] })), 'groups must be up to 5 group codes');
    assert.equal(validate(entry({ groups: ['AAAA', 'BBBB', 'CCCC', 'DDDD', 'EEEE', 'FFFF'] })), 'groups must be up to 5 group codes');
    assert.equal(validate(entry({ public: false })), 'save to the public board or at least one group');
  });

  test('rejects scores the game could not produce', () => {
    assert.equal(validate(entry({ score: 0 })), 'score must be a positive whole number');
    assert.equal(validate(entry({ score: 12 * 60 + 1 })), 'score is too high for the bubbles popped');
    assert.equal(validate(entry({ popped: 400, level: 41, score: 4000, seconds: 60 })), 'too many bubbles popped for the time played');
    assert.equal(validate(entry({ level: 5 })), 'level does not match bubbles popped');
    assert.equal(validate(entry({ mode: 'easy', level: 2 })), 'level does not match bubbles popped');
  });

  test('checks Doodle Chomp games against chomps, level and time', () => {
    // Explorer chomps score 15 plus 2 per level after the first; levels 1 and 2
    // cleared add 75, plus up to 50 each for perfect pages: 450 to 650 here.
    const chomp = (overrides) => entry({
      game: 'doodle-chomp', difficulty: 'explorer', mode: 'multiples', popped: undefined,
      score: 520, level: 3, chomps: 25, seconds: 60, ...overrides,
    });
    assert.equal(validate(chomp()), null);
    assert.equal(validate(chomp({ score: 450 })), null);
    assert.equal(validate(chomp({ score: 650 })), null);
    assert.equal(validate(chomp({ mode: 'kinder', difficulty: 'starter', level: 2, chomps: 10, score: 175 })), null);
    assert.equal(validate(chomp({ level: 1, chomps: 1, score: 15, seconds: 1 })), null);

    assert.equal(validate(chomp({ score: 449 })), 'score does not match chomps and level');
    assert.equal(validate(chomp({ score: 651 })), 'score does not match chomps and level');
    assert.equal(validate(chomp({ chomps: 19 })), 'too few chomps to reach this level');
    assert.equal(validate(chomp({ seconds: 4 })), 'too many chomps for the time played');
    assert.equal(validate(chomp({ chomps: undefined })), 'chomps must be a positive whole number');
    assert.equal(validate(chomp({ mode: 'kinder' })), 'kindergarten games are filed as starter');
    assert.equal(validate(chomp({ mode: 'easy' })), 'unknown mode');
    assert.equal(validate(chomp({ difficulty: 'classic' })), 'unknown difficulty');
  });

  test('checks Air Traffic Controller shifts against aircraft handled and sweeps', () => {
    // A clean Trainee shift (8 aircraft, 120 sweeps) ended 80 sweeps in: 40
    // sweeps to spare, 600 seconds.
    const shift = (overrides) => entry({
      game: 'air-traffic-controller', difficulty: 'trainee', mode: 'steady', popped: undefined, seconds: undefined,
      score: 80600, level: 8, sweeps: 80, ...overrides,
    });
    assert.equal(validate(shift()), null);
    assert.equal(validate(shift({ score: 50000, level: 5, sweeps: 44 })), null);  // lost with 5 handled
    assert.equal(validate(shift({ sweeps: 120, score: 80000 })), null);           // clean on the last sweep
    assert.equal(validate(shift({ difficulty: 'expert', mode: 'rush', level: 26, sweeps: 30, score: 260000 + 70 * 15 })), null);

    assert.equal(validate(shift({ score: 80615 })), 'score does not match aircraft handled and time');
    assert.equal(validate(shift({ score: 50600, level: 5 })), 'score does not match aircraft handled and time');
    assert.equal(validate(shift({ sweeps: 29, score: 80000 + 91 * 15 })), 'shift finished too quickly');
    assert.equal(validate(shift({ sweeps: 121 })), 'sweeps must fit in the shift');
    assert.equal(validate(shift({ sweeps: undefined })), 'sweeps must fit in the shift');
    assert.equal(validate(shift({ level: 9, score: 90000 })), 'more aircraft handled than the shift has');
    assert.equal(validate(shift({ mode: 'normal' })), 'unknown mode');
  });
});

describe('saving scores', () => {
  test('saves to the public board and returns the rank', async () => {
    const response = await save(entry());
    assert.equal(response.status, 201);
    assert.equal(response.headers.get('Access-Control-Allow-Origin'), ORIGIN);
    const body = await response.json();
    assert.match(body.entry, /^[0-9a-f-]{36}$/);
    assert.deepEqual(body.ranks, { '*': 1 });
  });

  test('ranks within the game’s own difficulty and mode, ties behind earlier scores', async () => {
    await save(entry({ initials: 'AAA', score: 100 }), { ip: '1' });
    await save(entry({ initials: 'BBB', score: 300 }), { ip: '2' });
    await save(entry({ initials: 'EZY', score: 500, mode: 'easy', level: 1 }), { ip: '3' });
    const body = await (await save(entry({ initials: 'CCC', score: 100 }), { ip: '4' })).json();
    assert.deepEqual(body.ranks, { '*': 3 });
  });

  test('saves to each group too, or only to groups', async () => {
    const family = await newGroup('Family');
    const friends = await newGroup('Friends');
    const both = await (await save(entry({ initials: 'MOM', groups: [family, friends] }))).json();
    assert.deepEqual(Object.keys(both.ranks).sort(), ['*', family, friends].sort());
    const quiet = await (await save(entry({ initials: 'KID', score: 400, groups: [family], public: false }))).json();
    assert.deepEqual(quiet.ranks, { [family]: 1 });

    assert.deepEqual(await initials(`${BOARD}&scope=*`), ['MOM']);
    assert.deepEqual(await initials(`${BOARD}&scope=${family}`), ['KID', 'MOM']);
    assert.deepEqual(await initials(`${BOARD}&scope=${friends}`), ['MOM']);
  });

  test('keeps each game’s scores apart, while groups work in every game', async () => {
    const family = await newGroup('Family');
    await save(entry({ initials: 'FNB', groups: [family] }));
    const chomp = {
      game: 'doodle-chomp', difficulty: 'explorer', mode: 'multiples', initials: 'DOD',
      score: 520, level: 3, chomps: 25, seconds: 60, groups: [family],
    };
    const body = await (await save(chomp)).json();
    assert.deepEqual(body.ranks, { '*': 1, [family]: 1 });

    assert.deepEqual(await initials(`game=doodle-chomp&scope=${family}`), ['DOD']);
    assert.deepEqual(await initials(`game=funnels-and-buckets&scope=${family}`), ['FNB']);
    assert.deepEqual(await initials('game=doodle-chomp&scope=*&mode=multiples&difficulty=explorer'), ['DOD']);
    assert.deepEqual(await initials('game=doodle-chomp&scope=*&mode=kinder'), []);
  });

  test('rejects groups that do not exist', async () => {
    const response = await save(entry({ groups: ['ZZZZ'] }));
    assert.equal(response.status, 400);
    assert.equal((await response.json()).error, 'unknown group ZZZZ');
  });

  test('keeps every score, and stops counting ranks at 1000', async () => {
    seed(Array.from({ length: 1000 }, (_, i) => ({ score: 200 + i })));   // 200 to 1199
    const low = await (await save(entry({ score: 150 }))).json();
    assert.deepEqual(low.ranks, { '*': null });
    const mid = await (await save(entry({ score: 600 }), { ip: 'other' })).json();
    assert.deepEqual(mid.ranks, { '*': 601 });   // 601 to 1199 are higher, and the earlier 600 ranks first
    assert.equal(env.DB.raw.prepare('SELECT COUNT(*) AS n FROM scores').get().n, 1002);
  });

  test('ranks within a recent period too, when asked', async () => {
    seed([{ score: 500, at: NOW - 10 * DAY }, { score: 400, at: NOW - 10 * DAY }, { score: 350, at: NOW - 3600 }]);
    const body = await (await save(entry({ score: 300, since: NOW - DAY }))).json();
    assert.deepEqual(body.ranks, { '*': 4 });
    assert.deepEqual(body.periodRanks, { '*': 2 });
    const plain = await (await save(entry({ score: 300 }), { ip: 'other' })).json();
    assert.equal('periodRanks' in plain, false);
  });

  test('rejects a since outside the last 32 days', async () => {
    for (const since of [NOW + 2 * DAY, NOW - 33 * DAY, 'yesterday', 1.5]) {
      const response = await save(entry({ since }), { ip: String(since) });
      assert.equal(response.status, 400);
      assert.equal((await response.json()).error, 'since must be a time in the last 32 days, in milliseconds');
    }
  });

  test('rejects invalid scores and bodies without saving', async () => {
    assert.equal((await save(entry({ score: 99999 }))).status, 400);
    assert.equal((await save('not json')).status, 400);
    assert.equal(env.DB.raw.prepare('SELECT COUNT(*) AS n FROM scores').get().n, 0);
  });

  test('refuses pages that are not on the allowed list', async () => {
    const other = await save(entry(), { origin: 'https://example.com' });
    assert.equal(other.status, 403);
    assert.equal(other.headers.get('Access-Control-Allow-Origin'), null);
    assert.equal((await save(entry(), { origin: null })).status, 403);
  });

  test('limits each IP address to 10 saves per 10 minutes', async () => {
    for (let i = 0; i < 10; i++) assert.equal((await save(entry())).status, 201);
    assert.equal((await save(entry())).status, 429);
    assert.equal((await save(entry(), { ip: '198.51.100.1' })).status, 201);
    clock += 10 * 60 * 1000;
    assert.equal((await save(entry())).status, 201);
  });

  test('limits requests sent all at once as it does one at a time', async () => {
    const tries = await Promise.allSettled(Array.from({ length: 15 }, () => rateLimit(env.DB, 'score', 'one-address', clock)));
    assert.deepEqual(tries.map((t) => t.status === 'fulfilled' ? 'ok' : t.reason.status), [...Array(10).fill('ok'), ...Array(5).fill(429)]);
  });

  test('counts an IPv6 address by its /64', async () => {
    for (let i = 0; i < 10; i++) assert.equal((await save(entry(), { ip: `2001:db8:1:2::${i + 1}` })).status, 201);
    assert.equal((await save(entry(), { ip: '2001:db8:1:2:ffff:1:2:3' })).status, 429);
    assert.equal((await save(entry(), { ip: '2001:db8:1:3::1' })).status, 201);
  });

  test('stores a salted hash, not the IP address', async () => {
    await save(entry(), { ip: '203.0.113.7' });
    const row = env.DB.raw.prepare('SELECT ip_hash FROM submissions').get();
    assert.match(row.ip_hash, /^[0-9a-f]{64}$/);
    assert.ok(!row.ip_hash.includes('203.0.113.7'));
  });
});

describe('views', () => {
  beforeEach(async () => {
    await save(entry({ initials: 'CLA', score: 200 }), { ip: '1' });
    await save(entry({ initials: 'STA', score: 300, difficulty: 'starter' }), { ip: '2' });
    await save(entry({ initials: 'EZY', score: 250, mode: 'easy', level: 1 }), { ip: '3' });
    await save(entry({ initials: 'CHA', score: 100, difficulty: 'challenge' }), { ip: '4' });
  });

  test('everything, by default', async () => {
    const body = await (await view('game=funnels-and-buckets')).json();
    assert.equal(body.scope, '*');
    assert.deepEqual(body.scores.map((s) => [s.rank, s.initials, s.difficulty, s.mode]), [
      [1, 'STA', 'starter', 'normal'],
      [2, 'EZY', 'classic', 'easy'],
      [3, 'CLA', 'classic', 'normal'],
      [4, 'CHA', 'challenge', 'normal'],
    ]);
  });

  test('filtered by difficulty, mode or both', async () => {
    assert.deepEqual(await initials('game=funnels-and-buckets&difficulty=classic'), ['EZY', 'CLA']);
    assert.deepEqual(await initials('game=funnels-and-buckets&mode=normal'), ['STA', 'CLA', 'CHA']);
    assert.deepEqual(await initials(BOARD), ['CLA']);
  });

  test('returns at most 10', async () => {
    for (let i = 0; i < 12; i++) await save(entry({ score: 10 + i }), { ip: `x${i}` });
    assert.equal((await (await view('game=funnels-and-buckets')).json()).scores.length, 10);
  });

  test('narrowed to scores saved since a time', async () => {
    seed([{ initials: 'OLD', score: 999, at: NOW - 10 * DAY }, { initials: 'OLE', score: 999, difficulty: 'starter', at: NOW - 10 * DAY }]);
    const since = NOW - DAY;
    const body = await (await view(`game=funnels-and-buckets&since=${since}`)).json();
    assert.equal(body.since, since);
    assert.deepEqual(body.scores.map((s) => s.initials), ['STA', 'EZY', 'CLA', 'CHA']);
    assert.deepEqual(await initials(`game=funnels-and-buckets&difficulty=classic&since=${since}`), ['EZY', 'CLA']);
    assert.deepEqual(await initials(`${BOARD}&since=${since}`), ['CLA']);
    assert.deepEqual(await initials(BOARD), ['OLD', 'CLA']);
    assert.equal((await view(`game=funnels-and-buckets&since=${NOW - 33 * DAY}`)).status, 400);
    assert.equal((await view(`game=funnels-and-buckets&since=${NOW + 2 * DAY}`)).status, 400);
    // A fast clock just past midnight asks for a moment that hasn't come yet: no scores, not an error.
    assert.deepEqual(await initials(`game=funnels-and-buckets&since=${NOW + 60000}`), []);
  });

  test('reads each view through an index, sorting only a period’s scores', async () => {
    const plan = () => {
      const { sql, params } = env.DB.log.findLast((q) => q.sql.includes('FROM scores'));
      return env.DB.raw.prepare(`EXPLAIN QUERY PLAN ${sql}`).all(...params).map((r) => r.detail).join(' | ');
    };
    const cases = [
      [BOARD, 'scores_by_board'],
      ['game=funnels-and-buckets&difficulty=classic', 'scores_by_difficulty'],
      ['game=funnels-and-buckets&mode=easy', 'scores_by_mode'],
      ['game=funnels-and-buckets', 'scores_by_scope'],
    ];
    for (const [query, index] of cases) {
      await view(query);
      assert.match(plan(), new RegExp(`^SEARCH scores USING INDEX ${index} `));
      assert.doesNotMatch(plan(), /TEMP B-TREE/);
    }
    await view(`${BOARD}&since=${NOW - DAY}`);
    assert.match(plan(), /^SEARCH scores USING INDEX scores_by_time \(game=\? AND scope=\? AND created_at>\?\)/);
    // Ranking a new score starts at that score instead of scanning the board.
    await save(entry());
    const rank = env.DB.log.filter((q) => q.sql.includes('COUNT(*) AS n FROM (')).at(-1);
    const detail = env.DB.raw.prepare(`EXPLAIN QUERY PLAN ${rank.sql}`).all(...rank.params).map((r) => r.detail).join(' | ');
    assert.match(detail, /scores_by_board \(game=\? AND scope=\? AND difficulty=\? AND mode=\? AND score>\?\)/);
  });

  test('rejects unknown filters and groups', async () => {
    assert.equal((await view('game=pong')).status, 400);
    assert.equal((await view('game=funnels-and-buckets&difficulty=hard')).status, 400);
    assert.equal((await view('game=funnels-and-buckets&mode=fast')).status, 400);
    assert.equal((await view('game=funnels-and-buckets&scope=ZZZZ')).status, 404);
  });

  test('omits CORS headers for other origins', async () => {
    const response = await view('game=funnels-and-buckets', { origin: 'https://example.com' });
    assert.equal(response.headers.get('Access-Control-Allow-Origin'), null);
  });
});

describe('groups', () => {
  test('creating one returns a readable four-character code', async () => {
    const response = await createGroup('  The   Warkentins ');
    assert.equal(response.status, 201);
    const body = await response.json();
    assert.match(body.code, /^[A-HJKMNP-Z2-9]{4}$/);
    assert.equal(body.name, 'The Warkentins');
  });

  test('looking one up by code', async () => {
    const code = await newGroup('Friends');
    const found = await request('GET', `/v1/groups/${code}`);
    assert.equal(found.status, 200);
    assert.deepEqual(await found.json(), { code, name: 'Friends' });
    assert.equal((await request('GET', '/v1/groups/ZZZZ')).status, 404);
    assert.equal((await request('GET', '/v1/groups/nope')).status, 404);
  });

  test('names must be short and plain', async () => {
    assert.equal((await createGroup('')).status, 400);
    assert.equal((await createGroup('x'.repeat(25))).status, 400);
    assert.equal((await createGroup('<script>')).status, 400);
    assert.equal((await createGroup('Ünïcode & Friends')).status, 201);
  });

  test('names with rude words in them are turned away', async () => {
    for (const name of ['Fuck Off', 'Sh1t Heads', 'Big Ass Class']) {
      const response = await createGroup(name);
      assert.equal(response.status, 400, name);
      assert.equal((await response.json()).error, 'pick a different name, please');
    }
    assert.equal((await createGroup("Mrs. Cassidy's class")).status, 201);
    assert.equal((await createGroup('Room 12 Hancock')).status, 201);
  });

  test('only allowed pages can create groups, five an hour per IP address', async () => {
    assert.equal((await createGroup('Nope', { origin: 'https://example.com' })).status, 403);
    for (let i = 0; i < 5; i++) assert.equal((await createGroup(`Group ${i}`)).status, 201);
    assert.equal((await createGroup('One more')).status, 429);
  });
});

// Fogbound's daily fleet: the page sends the day and its shots in order, and
// the hunt is played again here. NOW is noon on 29 October 2026 (UTC).
describe('Fogbound’s daily hunt', () => {
  const TODAY = '2026-10-29', YESTERDAY = '2026-10-28', TOMORROW = '2026-10-30';
  const hull = (day) => fogFleetCells(fogDailyFleet(day)).flat();
  const water = (day) => Array.from({ length: 100 }, (_, cell) => cell).filter((cell) => !hull(day).includes(cell));
  // A hunt that sinks a day's fleet after missing a few times, as the page sends it.
  function hunt(overrides = {}, { day = TODAY, misses = 3 } = {}) {
    const shots = [...water(day).slice(0, misses), ...hull(day)];
    return {
      game: 'fogbound', difficulty: 'daily', mode: 'hunt', initials: 'ABC',
      day, shots, level: shots.length, score: 101 - shots.length, ...overrides,
    };
  }
  const counted = (shots) => ({ shots, level: shots.length, score: 101 - shots.length });
  const DAY_RULE = 'day must be today or yesterday (UTC), as YYYY-MM-DD';

  test('a day’s fleet is the same wherever it’s worked out, and each day has its own', () => {
    // The page and the Worker must agree on this one, so it's kept here: a
    // change to how fleets are made shows up as a change to it.
    assert.deepEqual(fogDailyFleet('2026-12-06'), [[2, 0, 1], [5, 1, 0], [4, 6, 1], [7, 6, 1], [8, 3, 0]]);
    assert.deepEqual(fogDailyFleet(TODAY), fogDailyFleet(TODAY));
    assert.notDeepEqual(fogDailyFleet(TODAY), fogDailyFleet(YESTERDAY));
    const year = new Set(Array.from({ length: 365 }, (_, i) => JSON.stringify(fogDailyFleet(new Date(NOW + i * DAY).toISOString().slice(0, 10)))));
    assert.equal(year.size, 365);
    for (const fleet of year) assert.ok(fogFleetCells(JSON.parse(fleet)));
  });

  test('accepts a hunt whose last shot sinks the last ship of the day’s fleet', () => {
    assert.equal(validate(hunt(), NOW), null);
    assert.equal(validate(hunt({}, { misses: 0 }), NOW), null);    // 17 shots, never a miss
    assert.equal(validate(hunt({}, { misses: 83 }), NOW), null);   // every square of the grid
    assert.equal(hunt({}, { misses: 83 }).score, 1);
    assert.equal(validate(hunt({}, { day: YESTERDAY }), NOW), null);   // finished just after midnight
    assert.equal(validate(hunt({ groups: ['AB2C'], public: false }), NOW), null);
  });

  test('rejects a hunt of some other fleet', () => {
    // Yesterday's fleet, hunted well, isn't today's.
    assert.equal(validate(hunt({ day: TODAY }, { day: YESTERDAY, misses: 0 }), NOW), 'the fleet is still afloat');
    assert.equal(validate(hunt(counted(hunt().shots.slice(0, -1))), NOW), 'the fleet is still afloat');
    assert.equal(validate(hunt({ shots: [] }), NOW), 'the fleet is still afloat');
  });

  test('rejects a square fired at twice, or one off the grid', () => {
    const twice = 'each shot must be a square of the grid, fired at once';
    const [first, ...rest] = hunt().shots;
    assert.equal(validate(hunt(counted([first, first, ...rest])), NOW), twice);
    for (const bad of [100, -1, 4.5, '7', null]) assert.equal(validate(hunt(counted([bad, first, ...rest])), NOW), twice, String(bad));
  });

  test('rejects shots fired after the fleet was sunk', () => {
    const late = [...hunt().shots, water(TODAY).at(-1)];
    assert.equal(validate(hunt(counted(late)), NOW), 'shots fired after the fleet was sunk');
  });

  test('rejects a count or a score that doesn’t match the shots', () => {
    const { shots } = hunt();
    assert.equal(validate(hunt({ level: shots.length - 1 }), NOW), 'level must be the number of shots');
    assert.equal(validate(hunt({ level: 17, score: 84 }), NOW), 'level must be the number of shots');
    assert.equal(validate(hunt({ score: 84 }), NOW), 'score does not match the shots');
    assert.equal(validate(hunt({ shots: 'all of them' }), NOW), 'shots must be the squares fired at, in order');
    assert.equal(validate(hunt({ shots: undefined }), NOW), 'shots must be the squares fired at, in order');
    assert.equal(validate(hunt({ shots: Array.from({ length: 101 }, (_, cell) => cell) }), NOW), 'shots must be the squares fired at, in order');
  });

  test('rejects a day that isn’t today or yesterday, by the Worker’s clock in UTC', () => {
    assert.equal(validate(hunt({}, { day: '2026-10-27' }), NOW), DAY_RULE);   // stale: its own fleet, hunted fairly
    assert.equal(validate(hunt({}, { day: TOMORROW }), NOW), DAY_RULE);
    for (const day of [undefined, 20261029, 'today', '2026-10-29T12:00:00Z', '29/10/2026']) {
      assert.equal(validate(hunt({ day }), NOW), DAY_RULE, String(day));
    }
    // The day turns at midnight UTC, wherever the player is.
    const justBefore = Date.UTC(2026, 9, 29, 23, 59, 59), justAfter = Date.UTC(2026, 9, 30, 0, 0, 1);
    assert.equal(validate(hunt({}, { day: TOMORROW }), justBefore), DAY_RULE);
    assert.equal(validate(hunt({}, { day: TOMORROW }), justAfter), null);
    assert.equal(validate(hunt(), justAfter), null);
    assert.equal(validate(hunt({}, { day: YESTERDAY }), justAfter), DAY_RULE);
    assert.equal(validate(hunt({ difficulty: 'captain' }), NOW), 'unknown difficulty');
    assert.equal(validate(hunt({ mode: 'battle' }), NOW), 'unknown mode');
  });

  test('ranks the fewest shots first, ties to whoever sank it first, and shows the shots', async () => {
    assert.deepEqual((await (await save(hunt({ initials: 'SLO' }, { misses: 30 }), { ip: '1' })).json()).ranks, { '*': 1 });
    assert.deepEqual((await (await save(hunt({ initials: 'ACE' }, { misses: 1 }), { ip: '2' })).json()).ranks, { '*': 1 });
    assert.deepEqual((await (await save(hunt({ initials: 'TIE' }, { misses: 1 }), { ip: '3' })).json()).ranks, { '*': 2 });
    const { scores } = await (await view(`game=fogbound&since=${Date.UTC(2026, 9, 29)}`)).json();
    assert.deepEqual(scores.map((s) => [s.rank, s.initials, s.level]), [[1, 'ACE', 18], [2, 'TIE', 18], [3, 'SLO', 47]]);
    const refused = await save(hunt({ level: 17, score: 84 }), { ip: '4' });
    assert.equal(refused.status, 400);
    assert.equal((await refused.json()).error, 'level must be the number of shots');
  });

  test('files a hunt on its fleet’s own day, even one that finishes just after midnight', async () => {
    const today = Date.UTC(2026, 9, 29), tomorrow = Date.UTC(2026, 9, 30);
    await save(hunt({ initials: 'ERL' }, { misses: 2 }), { ip: '1' });   // at noon, 19 shots
    clock = tomorrow + 5 * 60 * 1000;                                    // five past midnight
    const late = await (await save(hunt({ initials: 'LAT', since: today }, { misses: 2 }), { ip: '2' })).json();
    const next = await (await save(hunt({ initials: 'NEW', since: tomorrow }, { day: TOMORROW, misses: 9 }), { ip: '3' })).json();
    // The late hunt ties with the early one, behind it, on the day it belongs to.
    assert.deepEqual([late.ranks, late.periodRanks], [{ '*': 2 }, { '*': 2 }]);
    assert.deepEqual(next.periodRanks, { '*': 1 });
    assert.deepEqual(await initials(`game=fogbound&since=${tomorrow}`), ['NEW']);
    assert.deepEqual(await initials(`game=fogbound&since=${today}`), ['ERL', 'LAT', 'NEW']);
    const at = env.DB.raw.prepare("SELECT created_at FROM scores WHERE initials = 'LAT'").get().created_at;
    assert.equal(at, tomorrow - 1);
    // Other games' scores are filed when they arrive, as ever.
    await save(entry({ initials: 'FNB' }), { ip: '4' });
    assert.ok(env.DB.raw.prepare("SELECT created_at FROM scores WHERE initials = 'FNB'").get().created_at > tomorrow);
  });
});

test('answers CORS preflight and unknown paths', async () => {
  const preflight = await request('OPTIONS', '/v1/scores');
  assert.equal(preflight.status, 204);
  assert.equal(preflight.headers.get('Access-Control-Allow-Methods'), 'GET, POST, OPTIONS');
  assert.equal((await request('GET', '/')).status, 404);
  assert.equal((await request('DELETE', '/v1/scores')).status, 404);
});
