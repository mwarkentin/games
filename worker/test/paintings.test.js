// Tests for Wet Paint's shared paintings (src/paintings.js), run with:
//   node --disable-warning=ExperimentalWarning --test "worker/test/*.test.js"
// D1 is SQLite with the real migrations, R2 a Map, and the accounts Worker a
// fake that takes each pass once, as the real one does.

import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { beforeEach, mock, test } from 'node:test';

import { FEW, INKS, MANY, MARK, MOST_LINES, MOST_PAINT, MOST_PICTURE, MOST_POINTS, MOST_TITLE, PAINTING_ID, isSignature, readHeading, tidyTitle } from '../../js/wet-paint/painting.js';
import { titleIsKind } from '../../js/war/names.js';
import { MOST_A_DAY, jpegSize, routePaintings } from '../src/paintings.js';

const MIGRATIONS = new URL('../migrations/', import.meta.url);
const ORIGIN = 'https://games.michaelwarkentin.com';
const ACCOUNTS = 'https://account.example';
const HOUR = 60 * 60 * 1000;
const [ANN, BOB] = ['a', 'b'].map((c) => c.repeat(32));

function fakeD1() {
  const db = new DatabaseSync(':memory:');
  for (const file of readdirSync(MIGRATIONS).sort()) db.exec(readFileSync(new URL(file, MIGRATIONS), 'utf8'));
  const statement = (sql, params = []) => ({
    bind: (...values) => statement(sql, values),
    all: async () => ({ results: db.prepare(sql).all(...params) }),
    first: async (column) => {
      const row = db.prepare(sql).get(...params);
      return row ? (column ? row[column] : row) : null;
    },
    run: async () => { db.prepare(sql).run(...params); },
  });
  return { prepare: (sql) => statement(sql), raw: db };
}

function fakeR2() {
  const files = new Map();
  return {
    files, broken: false,
    async put(key, bytes, { httpMetadata }) {
      if (this.broken && key.endsWith('.jpg')) throw new Error('R2 is down');
      files.set(key, { bytes, type: httpMetadata.contentType });
    },
    get: async (key) => (files.has(key) ? { body: files.get(key).bytes, size: files.get(key).bytes.length } : null),
    delete: async (keys) => { for (const key of [keys].flat()) files.delete(key); },
  };
}

let env, clock, passes, accountsUp, asked;
beforeEach(() => {
  env = { DB: fakeD1(), PAINTINGS: fakeR2(), ALLOWED_ORIGINS: ORIGIN, IP_SALT: 'salt', ACCOUNTS_URL: ACCOUNTS };
  clock = Date.UTC(2026, 11, 27, 12);
  passes = new Map();
  accountsUp = true;
  asked = [];
  mock.restoreAll();
  mock.method(globalThis, 'fetch', async (url, { method, headers, body }) => {
    assert.deepEqual([url, method, headers.Origin], [`${ACCOUNTS}/v1/passes/use`, 'POST', ORIGIN]);
    if (!accountsUp) throw new TypeError('no answer');
    const { pass, for: thing } = JSON.parse(body);
    asked.push(pass);
    const who = thing === 'paintings' && passes.get(pass);
    passes.delete(pass);
    return Response.json(who ? { who } : { error: 'that took too long' }, { status: who ? 200 : 410 });
  });
});
const passFor = (who) => {
  const pass = `pass-${crypto.randomUUID()}`;
  passes.set(pass, `who-is-${who}`);
  return pass;
};

const HEADING = { v: 1, size: [22, 28], W: 32, H: 40, alive: 0, drying: 12, gz: true, ranges: Array.from({ length: 24 }, (_, i) => [0, i % 2]) };
function painting(change = {}, rest = 50) {
  const heading = new TextEncoder().encode(typeof change === 'string' ? change : JSON.stringify({ ...HEADING, ...change }));
  const file = new Uint8Array(8 + heading.length + rest);
  const first = new DataView(file.buffer);
  first.setUint32(0, MARK, true);
  first.setUint32(4, heading.length, true);
  file.set(heading, 8);
  return file;
}
// As a browser starts one: its mark, a comment, a table, and the frame's heading.
function jpeg(width = 1200, height = 630, rest = 200) {
  const two = (n) => [n >> 8, n & 255];
  return new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0, 4, 1, 2, 0xff, 0xc4, 0, 3, 9, 0xff, 0xc0, 0, 17, 8, ...two(height), ...two(width), 3, ...Array(rest).fill(7)]);
}

async function send(method, path, { body, origin = ORIGIN, ip = '203.0.113.7', headers = {} } = {}) {
  const request = new Request(`https://api.example/v1/paintings${path}`, {
    method, body, headers: { 'CF-Connecting-IP': ip, ...(origin && { Origin: origin }), ...headers },
  });
  const response = await routePaintings(request, env, clock);
  const type = response.headers.get('Content-Type') ?? '';
  return { status: response.status, headers: response.headers, ...(type.includes('json') ? await response.json() : { bytes: new Uint8Array(await response.arrayBuffer()) }) };
}
async function share({ token = ANN, pass, paint = painting(), picture = jpeg(), length, ...options } = {}) {
  const form = new FormData();
  if (token) form.set('token', token);
  if (pass) form.set('pass', pass);
  if (paint) form.set('paint', new Blob([paint]), 'paint');
  if (picture) form.set('picture', new Blob([picture]), 'picture');
  // Node doesn't say how long a form is, as a browser does.
  const long = length === undefined ? (await new Response(form).arrayBuffer()).byteLength : length;
  return send('POST', '', { body: form, headers: long === null ? {} : { 'Content-Length': String(long) }, ...options });
}
const ask = (what, body, options) => send('POST', `/${what}`, { body: JSON.stringify(body), ...options });
const mine = async (body) => (await ask('mine', body)).paintings.map(({ id }) => id);

test('shares a painting, and hands it to anyone with its id', async () => {
  const paint = painting({}, 300), picture = jpeg();
  const made = await share({ paint, picture });
  assert.deepEqual([made.status, made.paintings, made.most], [201, [{ id: made.id, made: clock, title: '' }], FEW]);
  assert.match(made.id, PAINTING_ID);

  const theirs = await send('GET', `/${made.id}`, { ip: '198.51.100.9' });
  assert.equal(theirs.status, 200);
  assert.deepEqual(theirs.bytes, paint);
  assert.equal(theirs.headers.get('Access-Control-Allow-Origin'), ORIGIN);
  assert.equal(theirs.headers.get('Cache-Control'), 'public, max-age=300');
  // A crawler sends no origin, and may only want to know it's there.
  const seen = await send('GET', `/${made.id}.jpg`, { origin: null });
  assert.deepEqual([seen.status, seen.headers.get('Content-Type'), seen.headers.get('X-Content-Type-Options')], [200, 'image/jpeg', 'nosniff']);
  assert.deepEqual(seen.bytes, picture);
  const head = await send('HEAD', `/${made.id}.jpg`, { origin: null });
  assert.deepEqual([head.status, head.headers.get('Content-Length'), head.bytes.length], [200, String(picture.length), 0]);

  assert.deepEqual(await ask('mine', { token: ANN }).then(({ paintings, most }) => ({ paintings, most })), { paintings: [{ id: made.id, made: clock, title: '' }], most: FEW });
  assert.deepEqual(await mine({ token: BOB }), []);
  // The token itself is kept nowhere.
  assert.ok(!JSON.stringify(env.DB.raw.prepare('SELECT * FROM paintings').all()).includes(ANN));
});

test('a title goes with it, and a signature', async () => {
  const signature = { ink: 'gold', lines: [[10, 20, 300, 340], [500, 100]] };
  const paint = painting({ title: 'Night Watch, “after” Rembrandt 🌙', signature });
  const { id, paintings } = await share({ paint });
  assert.equal(paintings[0].title, 'Night Watch, “after” Rembrandt 🌙');
  assert.deepEqual((await ask('mine', { token: ANN })).paintings, paintings);
  assert.deepEqual((await send('GET', `/${id}`)).bytes, paint);
  const asked = await send('GET', `/${id}.json`, { origin: null });
  assert.deepEqual([asked.status, asked.title, asked.headers.get('Cache-Control')], [200, paintings[0].title, 'public, max-age=300']);
  assert.equal((await send('GET', `/${(await share()).id}.json`)).title, '');
  await ask('remove', { token: ANN, id });
  assert.equal((await send('GET', `/${id}.json`)).status, 404);
});

test('a rude title is turned away, and an ordinary one that hides a rude word isn\'t', async () => {
  for (const title of ['Fuck', 'Big f u c k', 'Sh!t', 'Oh SHIT!!', 'My dumbass-cat']) {
    const { status, error } = await share({ paint: painting({ title }) });
    assert.deepEqual([status, error], [422, 'pick a different title, please'], title);
  }
  assert.equal(env.PAINTINGS.files.size, 0);
  assert.equal(titleIsKind(''), true);
  for (const title of ['Night Watch', 'The Rabbit Chase', 'Mass, hole', 'I am a b c', 'Hello!!', '夕焼け', 'Été à Sète', '🌈', 'Vase & 3 pears']) assert.equal(titleIsKind(title), true, title);
});

test('only whoever shared one can take it back', async () => {
  const { id } = await share();
  const other = await share({ token: BOB });
  assert.equal((await ask('remove', { token: BOB, id })).status, 404);
  assert.equal((await ask('remove', { pass: passFor('bob'), id })).status, 404);
  assert.equal((await send('GET', `/${id}`)).status, 200);
  const removed = await ask('remove', { token: ANN, id });
  assert.deepEqual([removed.status, removed.paintings, removed.most], [200, [], FEW]);
  for (const path of [`/${id}`, `/${id}.jpg`]) {
    const gone = await send('GET', path);
    assert.deepEqual([gone.status, gone.headers.get('Cache-Control')], [404, 'no-store']);
  }
  assert.deepEqual([...env.PAINTINGS.files.keys()], [`${other.id}.paint`, `${other.id}.jpg`]);
  assert.equal((await ask('remove', { token: ANN, id })).status, 404);
});

test('a handful without an account, and more with one', async () => {
  const ids = [];
  for (let i = 0; i < FEW; i++) {
    clock += 1000;
    ids.unshift((await share()).id);
  }
  const full = await share();
  assert.deepEqual([full.status, full.error], [409, `you can have ${FEW} links up at once`]);
  assert.equal(env.PAINTINGS.files.size, FEW * 2);
  assert.equal((await share({ token: BOB })).status, 201); // someone else's don't count

  // Signing in takes them along, with room for more.
  const more = await share({ pass: passFor('ann') });
  assert.deepEqual([more.status, more.most], [201, MANY]);
  assert.deepEqual((await mine({ pass: passFor('ann') })).sort(), [more.id, ...ids].sort());
  assert.deepEqual(await mine({ token: ANN }), []);
  // On another device too, which can take one back.
  assert.equal((await ask('remove', { token: 'c'.repeat(32), pass: passFor('ann'), id: ids[0] })).status, 200);

  const add = env.DB.raw.prepare("INSERT INTO paintings (id, owner, made, bytes) SELECT 'X' || value, 'a:who-is-ann', 1, 1 FROM json_each(?)");
  add.run(JSON.stringify(Array.from({ length: MANY - FEW }, (_, i) => i)));
  assert.equal((await share({ pass: passFor('ann') })).status, 409);
});

test('two sent at once can\'t both have the last place', async () => {
  for (let i = 1; i < FEW; i++) await share();
  const both = await Promise.all([share(), share()]);
  assert.deepEqual(both.map(({ status }) => status).sort(), [201, 409]);
});

test('a pass is good once, and nothing goes ahead without the accounts Worker', async () => {
  const pass = passFor('ann');
  assert.equal((await ask('mine', { pass })).status, 200);
  assert.equal((await ask('mine', { pass })).status, 401);
  for (const bad of ['x', 7, 'has spaces in it, so it is not one']) assert.equal((await ask('mine', { pass: bad })).status, 401);
  assert.equal(asked.length, 2); // it isn't asked about what can't be a pass
  accountsUp = false;
  const { status } = await share({ pass: passFor('ann') });
  assert.equal(status, 503);
  assert.equal(env.PAINTINGS.files.size, 0);
  assert.equal((await share()).status, 201); // which someone who isn't signed in doesn't need
});

test('forgets all an account has shared, and nobody else\'s', async () => {
  await share({ pass: passFor('ann') });
  await share({ pass: passFor('ann'), token: null });
  const kept = await share({ token: BOB });
  assert.equal((await ask('forget', { token: BOB })).status, 401); // an account's alone
  assert.equal((await ask('forget', { pass: passFor('ann') })).status, 200);
  assert.deepEqual([...env.PAINTINGS.files.keys()], [`${kept.id}.paint`, `${kept.id}.jpg`]);
  assert.equal((await ask('forget', { pass: passFor('ann') })).status, 200); // with nothing left to
});

test('takes nothing but a painting and its picture', async () => {
  const bad = [
    { paint: null }, { picture: null }, { token: null }, { token: 'short' },
    { paint: new Uint8Array(100) }, { paint: painting('not json') }, { paint: painting('null') }, { paint: painting({ v: 2 }) },
    { paint: painting({ W: 2048, H: 2048 }) }, { paint: painting({ size: [79, 79] }) }, { paint: painting({ ranges: [[0, 1]] }) }, { paint: painting({ ranges: 7 }) },
    { paint: painting({ title: 7 }) }, { paint: painting({ title: ' Sunset' }) }, { paint: painting({ title: 'x'.repeat(MOST_TITLE + 1) }) },
    { paint: painting({ title: 'Sun\nset' }) }, { paint: painting({ signature: null }) }, { paint: painting({ signature: { ink: 'black', lines: [] } }) },
    { picture: jpeg(1200, 631) }, { picture: jpeg(630, 1200) }, { picture: painting() },
    { picture: new TextEncoder().encode('<svg onload="alert(1)">') },
  ];
  for (const each of bad) assert.equal((await share(each)).status, 400, JSON.stringify(Object.keys(each)));
  assert.equal((await share({ length: null })).status, 411);
  assert.equal((await share({ length: MOST_PAINT * 2 })).status, 413);
  assert.equal((await share({ paint: painting({}, MOST_PAINT) })).status, 413);
  assert.equal((await share({ picture: jpeg(1200, 630, MOST_PICTURE) })).status, 413);
  assert.equal((await send('POST', '', { body: 'hello', headers: { 'Content-Length': '5' } })).status, 400);
  assert.equal(env.PAINTINGS.files.size, 0);
  assert.equal(env.DB.raw.prepare('SELECT COUNT(*) AS n FROM paintings').get().n, 0);
});

test('answers only our own pages, and only what it knows', async () => {
  assert.equal((await share({ origin: 'https://evil.example' })).status, 403);
  assert.equal((await share({ origin: null })).status, 403);
  assert.equal((await ask('mine', { token: ANN }, { origin: 'https://evil.example' })).status, 403);
  assert.equal((await send('GET', '/mine')).status, 405);
  assert.equal((await send('POST', '/ABCDEFGHJKMN', { body: '{}' })).status, 405);
  for (const path of ['/ABCDEFGHJKMN', '/abcdefghjkmn', '/ABCDEFGHJKMN.paint', '/ABCDEFGHJKMN.jpg.jpg', '/ABCDEFGHJKMN.json', '/constructor', '/../scores']) {
    assert.ok([404, undefined].includes((await send('GET', path).catch(() => ({}))).status), path);
  }
  assert.equal((await ask('constructor', {})).status, 404);
  assert.equal((await ask('mine', null)).status, 400);
  assert.equal(routePaintings(new Request('https://api.example/v1/scores'), env, clock), null);
  delete env.PAINTINGS;
  assert.equal((await ask('forget', { pass: passFor('ann') })).status, 404); // as before there were any
});

test('slows down an address, and stops for the day when everyone has shared a lot', async () => {
  const codes = [];
  for (let i = 0; i < 13; i++) codes.push((await share({ token: String(i % 10).repeat(32) })).status);
  assert.deepEqual([codes.slice(0, 12).every((s) => s === 201), codes[12]], [true, 429]);
  assert.equal((await share({ token: BOB, ip: '198.51.100.9' })).status, 201);
  clock += HOUR + 1;
  assert.equal((await share({ token: ANN })).status, 201);

  env.DB.raw.prepare("INSERT INTO paintings (id, owner, made, bytes) SELECT 'X' || value, 'b:x' || value, ?, 1 FROM json_each(?)").run(clock, JSON.stringify(Array.from({ length: MOST_A_DAY }, (_, i) => i)));
  assert.equal((await share({ token: ANN })).status, 503);
  clock += 25 * HOUR;
  assert.equal((await share({ token: ANN })).status, 201);
});

test('a painting that can\'t be stored leaves nothing behind', async () => {
  env.PAINTINGS.broken = true;
  await assert.rejects(share(), /R2 is down/);
  assert.equal(env.PAINTINGS.files.size, 0);
  assert.deepEqual(await mine({ token: ANN }), []);
});

test('reads a heading and a JPEG for what they are', () => {
  const { it, start, length } = readHeading(painting());
  assert.deepEqual([it.W, it.H, start, length], [32, 40, painting({}, 0).length, 12 * 32 * 40 * 2]);
  const long = painting();
  new DataView(long.buffer).setUint32(4, 1e9, true);
  assert.equal(readHeading(long), null);
  // From the middle of a bigger buffer, as a file read from storage can be.
  const wide = new Uint8Array(painting().length + 9);
  wide.set(painting(), 9);
  assert.ok(readHeading(wide.subarray(9)));
  assert.deepEqual(jpegSize(jpeg(640, 480)), [640, 480]);
  for (const bytes of [[], [0xff], [0xff, 0xd8], [0xff, 0xd8, 0xff, 0xe0, 0, 0, 0, 0, 0, 0, 0, 0, 0]]) assert.equal(jpegSize(new Uint8Array(bytes)), null);
});

test('tidies a title', () => {
  for (const [text, title] of [
    ['  Sun \n\t set ', 'Sun set'], ['', ''], ['\u202egnp.exe\u2066', 'gnp.exe'], ['a\u0000b', 'a b'], ['Cafe\u0301', 'Café'],
    ['👩‍👩‍👧 at home', '👩‍👩‍👧 at home'], [`${'x'.repeat(MOST_TITLE - 1)} yes`, 'x'.repeat(MOST_TITLE - 1)], ['🌈'.repeat(50), '🌈'.repeat(MOST_TITLE)],
  ]) {
    assert.equal(tidyTitle(text), title);
    assert.equal(tidyTitle(title), title); // or what's kept couldn't be opened
  }
});

test('knows a signature, and there\'s always room for one', () => {
  const lines = [[0, 0, 900, 360], [7, 7]];
  assert.ok(INKS.every((ink) => isSignature({ ink, lines })));
  for (const bad of [
    undefined, 'Ann', {}, { ink: 'black' }, { lines }, { ink: 'plaid', lines }, { ink: 'black', lines: 'x' }, { ink: 'black', lines: [[]] },
    { ink: 'black', lines: [[1]] }, { ink: 'black', lines: [[1, 2, 3]] }, { ink: 'black', lines: [[901, 0]] }, { ink: 'black', lines: [[0, 361]] },
    { ink: 'black', lines: [[-1, 0]] }, { ink: 'black', lines: [[1.5, 0]] }, { ink: 'black', lines: [['1', 0]] },
    { ink: 'black', lines: Array(MOST_LINES + 1).fill([1, 1]) }, { ink: 'black', lines: [Array((MOST_POINTS + 1) * 2).fill(1)] },
  ]) assert.ok(!isSignature(bad), JSON.stringify(bad)?.slice(0, 60));
  // The longest there can be, with the longest title and ranges, is still a heading that can be read.
  const most = {
    title: '"'.repeat(MOST_TITLE), ranges: Array(24).fill([-1.2345678901234566e-7, 1234.5678901234567]),
    signature: { ink: 'black', lines: [...Array(MOST_LINES - 1).fill([888, 333]), Array(MOST_POINTS - MOST_LINES + 1).fill([888, 333]).flat()] },
  };
  assert.ok(isSignature(most.signature));
  assert.equal(readHeading(painting(most)).it.signature.lines.length, MOST_LINES);
  assert.ok(readHeading(painting({ ...most, title: '🌈'.repeat(MOST_TITLE) })));
});
