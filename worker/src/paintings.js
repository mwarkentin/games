// Paintings people share from Wet Paint (wet-paint.html): a link opens a copy
// of one, still wet, for someone else to carry on with.
//
//   POST /v1/paintings          {token, pass, paint, picture} → {id, paintings, most}
//       Shares one, as a form: the packed painting (js/wet-paint/painting.js)
//       and a 1200×630 JPEG of it, for link previews.
//   GET  /v1/paintings/<id>     the packed painting
//   GET  /v1/paintings/<id>.jpg its picture
//   GET  /v1/paintings/<id>.json what it's called → {title}, empty if it has none
//   POST /v1/paintings/mine     {token, pass}     → {paintings: [{id, made, title}], most}
//   POST /v1/paintings/remove   {token, pass, id} → {paintings, most}
//   POST /v1/paintings/forget   {pass}            → {}   all an account has shared
//
// Whose a painting is: the browser's that shared it, by a random token it made
// and keeps (`token`), or an account's, by a one-time pass the page got from
// the accounts Worker (`pass`; see "Passes" in accounts/README.md in
// mwarkentin/tools). Either way only a hash is kept. A browser can have a
// handful of links up at once (FEW), and an account a lot more (MANY). What a
// browser shared before it signed in goes to the account when it does.
//
// Links are unlisted: nothing here lists anyone's paintings but their own, and
// nobody can guess an id.

import { FEW, MANY, MOST_PAINT, MOST_PICTURE, PAINTING_ID, PICTURE, readHeading } from '../../js/wet-paint/painting.js';
import { titleIsKind } from '../../js/war/names.js';
import { HttpError, answered, corsHeaders, hashIp, hex, json, mustPost, randomCode, rateLimit, readBody } from './leaderboard.js';

const DAY_MS = 24 * 60 * 60 * 1000;
export const MOST_A_DAY = 500;     // shared by everyone together, so nobody can fill the bucket
const TOKEN = /^[0-9a-f]{32}$/;
const PASS = /^[A-Za-z0-9_-]{16,64}$/;
const KINDS = { paint: ['.paint', 'application/octet-stream'], picture: ['.jpg', 'image/jpeg'] };
const keysOf = (id) => Object.values(KINDS).map(([end]) => id + end);

// Who a pass is for, from the accounts Worker, which takes each pass once. Its
// answer is a name for this account that's good here and nowhere else.
async function whoIs(request, env, pass) {
  if (typeof pass !== 'string' || !PASS.test(pass)) throw new HttpError(401, 'sign in again');
  let status = 0, who;
  try {
    const response = await fetch(`${env.ACCOUNTS_URL}/v1/passes/use`, {
      method: 'POST',
      // It answers only our own pages, so it's told which one is asking.
      headers: { 'Content-Type': 'application/json', Origin: request.headers.get('Origin') },
      body: JSON.stringify({ pass, for: 'paintings' }),
      signal: AbortSignal.timeout(8000),
    });
    ({ status } = response);
    if (response.ok) ({ who } = await response.json());
  } catch (error) {
    console.error({ paintings: 'accounts unreachable', error: String(error) });
  }
  if (typeof who === 'string' && who) return `a:${who}`;
  if (status === 410) throw new HttpError(401, 'sign in again');
  if (status) console.error({ paintings: 'accounts refused a pass', status });
  throw new HttpError(503, 'accounts can\'t be reached, try again in a moment');
}

// Whose paintings a request is about, and how many links they can have up.
async function ownerOf(request, env, { token, pass }) {
  const browser = typeof token === 'string' && TOKEN.test(token)
    ? `b:${hex(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(`paintings:${token}`)))}` : null;
  if (!pass) {
    if (!browser) throw new HttpError(400, 'expected a token');
    return { owner: browser, most: FEW };
  }
  const owner = await whoIs(request, env, pass);
  if (browser) await env.DB.prepare('UPDATE paintings SET owner = ? WHERE owner = ?').bind(owner, browser).run();
  return { owner, most: MANY };
}

// The size a JPEG says it is, [width, height], or null if it isn't one.
export function jpegSize(bytes) {
  if (bytes[0] !== 0xff || bytes[1] !== 0xd8) return null;
  const at16 = (i) => (bytes[i] << 8) | bytes[i + 1];
  for (let i = 2; i + 9 < bytes.length && bytes[i] === 0xff; i += 2 + at16(i + 2)) {
    const kind = bytes[i + 1];
    // A frame's heading, among those from C0 to CF that aren't tables.
    if (kind >= 0xc0 && kind <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(kind)) return [at16(i + 7), at16(i + 5)];
    if (at16(i + 2) < 2) return null;
  }
  return null;
}

async function share(request, env, now) {
  const long = Number(request.headers.get('Content-Length') || NaN);
  if (!(long > 0)) throw new HttpError(411, 'expected a length');
  if (long > MOST_PAINT + MOST_PICTURE + 4096) throw new HttpError(413, 'that painting is too big to share');
  const form = await request.formData().catch(() => { throw new HttpError(400, 'expected a form'); });
  const read = async (name) => {
    const file = form.get(name);
    if (!file || typeof file === 'string') throw new HttpError(400, `expected a ${name}`);
    return new Uint8Array(await file.arrayBuffer());
  };
  const paint = await read('paint'), picture = await read('picture');
  if (paint.length > MOST_PAINT || picture.length > MOST_PICTURE) throw new HttpError(413, 'that painting is too big to share');
  const heading = readHeading(paint);
  if (!heading) throw new HttpError(400, 'that isn\'t a painting');
  if (String(jpegSize(picture)) !== String(PICTURE)) throw new HttpError(400, 'that isn\'t a picture of one');
  const { title = '' } = heading.it;
  if (!titleIsKind(title)) throw new HttpError(422, 'pick a different title, please');

  const db = env.DB;
  await rateLimit(db, 'painting', await hashIp(request, env.IP_SALT), now);
  const today = await db.prepare('SELECT COUNT(*) AS n FROM paintings WHERE made > ?').bind(now - DAY_MS).first('n');
  if (today >= MOST_A_DAY) {
    console.error({ paintings: 'day full', today });
    throw new HttpError(503, 'too many paintings have been shared today, try again tomorrow');
  }
  const { owner, most } = await ownerOf(request, env, { token: form.get('token'), pass: form.get('pass') });
  const id = randomCode(12);
  // One statement counts and takes the place, so two sent at once can't both have the last one.
  const took = await db
    .prepare('INSERT INTO paintings (id, owner, made, bytes, title) SELECT ?1, ?2, ?3, ?4, ?5 WHERE (SELECT COUNT(*) FROM paintings WHERE owner = ?2) < ?6 RETURNING id')
    .bind(id, owner, now, paint.length + picture.length, title, most)
    .first('id');
  if (!took) throw new HttpError(409, `you can have ${most} links up at once`);
  try {
    await Promise.all(Object.entries({ paint, picture }).map(([name, bytes]) => {
      const [end, contentType] = KINDS[name];
      return env.PAINTINGS.put(id + end, bytes, { httpMetadata: { contentType } });
    }));
  } catch (error) {
    await db.prepare('DELETE FROM paintings WHERE id = ?').bind(id).run();
    await env.PAINTINGS.delete(keysOf(id)).catch(() => {});
    throw error;
  }
  return { id, ...await listOf(env, { owner, most }) };
}

const SHOWN = { 'Cache-Control': 'public, max-age=300' };
// What one's called, for link previews (share/src/app.js).
async function called(env, id, cors) {
  const row = await env.DB.prepare('SELECT title FROM paintings WHERE id = ?').bind(id).first();
  if (!row) throw new HttpError(404, 'no such painting');
  return json({ title: row.title }, 200, { ...cors, ...SHOWN });
}

// The paint or the picture. The row says whether the link still works, so
// taking that away is enough to stop it, give or take what a browser has kept.
async function show(request, env, id, name, cors) {
  const [end, contentType] = KINDS[name];
  const row = await env.DB.prepare('SELECT 1 AS ok FROM paintings WHERE id = ?').bind(id).first('ok');
  const object = row && await env.PAINTINGS.get(id + end);
  if (!object) throw new HttpError(404, 'no such painting');
  return new Response(request.method === 'HEAD' ? null : object.body, {
    headers: {
      ...cors, 'Content-Type': contentType, 'Content-Length': String(object.size), ...SHOWN,
      // It's a stranger's file, so it's never anything but what it says here.
      'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': 'default-src \'none\'; sandbox',
    },
  });
}

// Every answer to someone about their own has them all, the newest first.
async function listOf(env, { owner, most }) {
  const { results } = await env.DB.prepare('SELECT id, made, title FROM paintings WHERE owner = ? ORDER BY made DESC, id').bind(owner).all();
  return { paintings: results.map(({ id, made, title }) => ({ id, made, title })), most };
}
const mine = async (request, env, body) => listOf(env, await ownerOf(request, env, body));

// The files go before the rows, so if it stops halfway it can be tried again.
async function removeAll(env, ids) {
  if (!ids.length) return;
  await env.PAINTINGS.delete(ids.flatMap(keysOf));
  await env.DB.prepare('DELETE FROM paintings WHERE id IN (SELECT value FROM json_each(?))').bind(JSON.stringify(ids)).run();
}

async function remove(request, env, body) {
  if (typeof body.id !== 'string' || !PAINTING_ID.test(body.id)) throw new HttpError(400, 'expected a painting');
  const whose = await ownerOf(request, env, body);
  const found = await env.DB.prepare('SELECT id FROM paintings WHERE id = ? AND owner = ?').bind(body.id, whose.owner).first('id');
  if (!found) throw new HttpError(404, 'no such painting');
  await removeAll(env, [found]);
  return listOf(env, whose);
}

async function forget(request, env, body) {
  const owner = await whoIs(request, env, body.pass);
  const { results } = await env.DB.prepare('SELECT id FROM paintings WHERE owner = ?').bind(owner).all();
  await removeAll(env, results.map(({ id }) => id));
  return {};
}

const ASKS = { mine, remove, forget };

export function routePaintings(request, env, now = Date.now()) {
  const { pathname } = new URL(request.url);
  if (!/^\/v1\/paintings(\/|$)/.test(pathname)) return null;
  const cors = corsHeaders(request, env);
  return answered(request, cors, async () => {
    const what = pathname.slice('/v1/paintings/'.length);
    if (!env.PAINTINGS) throw new HttpError(404, 'not found');
    if (!what) {
      mustPost(request, cors);
      return json(await share(request, env, now), 201, cors);
    }
    const [id, end] = what.split('.');
    if (PAINTING_ID.test(id) && [undefined, 'jpg', 'json'].includes(end)) {
      if (!['GET', 'HEAD'].includes(request.method)) throw new HttpError(405, 'method not allowed');
      return end === 'json' ? called(env, id, cors) : show(request, env, id, end ? 'picture' : 'paint', cors);
    }
    if (!Object.hasOwn(ASKS, what)) throw new HttpError(404, 'not found');
    mustPost(request, cors);
    const body = await readBody(request);
    if (!body || typeof body !== 'object') throw new HttpError(400, 'expected a JSON object');
    return json(await ASKS[what](request, env, body), 200, cors);
  });
}
