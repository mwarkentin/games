// The Worker's routes, with the survey, R2, the edge cache and the rate
// limiter faked, and a renderer that only counts.
import assert from 'node:assert/strict';
import { afterEach, beforeEach, describe, mock, test } from 'node:test';

import { DIRS, THEMES, chunk, keyOf, letterAt, regionName, regionTheme } from '../../js/letterfield/world.js';
import { ASK_MS, PAGE_MS, claimOf, forgetTotals, handle, novaOf, stateToken, totalsOf } from '../src/app.js';
import { parseFind } from '../src/card.js';
import { FAR, PLACED, slugOf } from './card.test.js';
import { FIRST_DAY } from '../src/hunt.js';
import { codeOf } from './hunt.test.js';

const SHARE = 'https://share.test';
const SITE = 'https://games.test';
const AT = Date.UTC(2026, 10, 9, 15);
const SLUG = slugOf(PLACED);
const KEY = keyOf(PLACED.w, PLACED.x, PLACED.y, PLACED.d);

function fakeEnv({ claims = new Map(), totals = { charted: 4480, total: 1_119_752, players: 3 }, limited = false } = {}) {
  const asked = { sectors: [], atlas: 0, limits: [] };
  const stored = new Map();
  const env = {
    SITE_URL: SITE,
    IP_SALT: 'salt',
    SECTORS: {
      idFromName: (name) => name,
      get: (name) => ({
        fetch: async (url) => {
          asked.sectors.push([name, url]);
          const key = decodeURIComponent(new URL(url).pathname.slice('/claim/'.length));
          const c = claims.get(key);
          return c ? Response.json(c) : Response.json({ error: 'not charted' }, { status: 404 });
        },
      }),
    },
    ATLAS: {
      idFromName: (name) => name,
      get: () => ({ fetch: async () => { asked.atlas++; return Response.json(totals); } }),
    },
    CARDS: {
      get: async (key) => (stored.has(key) ? { arrayBuffer: async () => stored.get(key) } : null),
      put: async (key, value) => { stored.set(key, value); },
    },
    RENDERS: { limit: async ({ key }) => { asked.limits.push(key); return { success: !limited }; } },
  };
  return { env, asked, stored };
}

function fakeCache() {
  const kept = new Map();
  return { kept, default: { match: async (r) => kept.get(r.url)?.clone(), put: async (r, response) => { kept.set(r.url, response); } } };
}

let renders, waits;
const render = async (svg) => { renders.push(svg); return new Uint8Array([137, 80, 78, 71, renders.length]); };
const ctx = { waitUntil: (p) => waits.push(p) };
async function get(path, env, headers = {}) {
  const response = await handle(new Request(`${SHARE}${path}`, { headers: { 'CF-Connecting-IP': '203.0.113.9', ...headers } }), env, ctx, render);
  await Promise.all(waits);
  return response;
}
const meta = (html, name) => html.match(new RegExp(`<meta (?:property|name)="${name}" content="([^"]*)"`))?.[1]?.replaceAll('&amp;', '&');

beforeEach(() => { renders = []; waits = []; forgetTotals(); delete globalThis.caches; });
afterEach(() => { delete globalThis.caches; mock.timers.reset(); });

describe('the page', () => {
  test('carries the card for a word, and sends people on to the game at it', async () => {
    const { env } = fakeEnv({ claims: new Map([[KEY, { initials: 'ZED', at: AT }]]) });
    const response = await get(`/f/${SLUG}`, env);
    assert.equal(response.status, 200);
    assert.match(response.headers.get('Content-Type'), /^text\/html/);
    const html = await response.text();
    assert.equal(meta(html, 'og:title'), `${PLACED.w} · Letterfield`);
    assert.match(meta(html, 'og:description'), /Charted first by ZED on 9 Nov 2026\.$/);
    // og:url is the share address itself, never the game.
    assert.equal(meta(html, 'og:url'), `${SHARE}/f/${SLUG}`);
    assert.equal(meta(html, 'og:image'), `${SHARE}/f/${SLUG}.png?s=cZED.20766.0.4.w3`);
    assert.equal(meta(html, 'og:image:width'), '1200');
    assert.equal(meta(html, 'twitter:card'), 'summary_large_image');
    const target = `${SITE}/letterfield#${SLUG}`;
    assert.ok(html.includes(`<meta http-equiv="refresh" content="0;url=${target}">`));
    assert.ok(html.includes(`location.replace(${JSON.stringify(target)})`));
    assert.ok(html.includes('<meta name="robots" content="noindex">'));
    assert.equal(renders.length, 0);
  });

  test('a dark share points at the dark card, and still sends people to the same game', async () => {
    const { env } = fakeEnv();
    const html = await (await get(`/f/d/${SLUG}`, env)).text();
    assert.equal(meta(html, 'og:image'), `${SHARE}/f/d/${SLUG}.png?s=o.0.4.w3`);
    assert.equal(meta(html, 'og:url'), `${SHARE}/f/d/${SLUG}`);
    assert.ok(html.includes(`location.replace(${JSON.stringify(`${SITE}/letterfield#${SLUG}`)})`));
  });

  test('a word not on the map still gets a page: the game\'s own card, and the game', async () => {
    const { env } = fakeEnv();
    const response = await get('/f/f-zzzz-1-2-3', env);
    assert.equal(response.status, 200);
    const html = await response.text();
    assert.equal(meta(html, 'og:image'), `${SITE}/previews/letterfield.jpg`);
    assert.ok(html.includes(`location.replace(${JSON.stringify(`${SITE}/letterfield`)})`));
    assert.ok(html.includes('>Open Letterfield</a>'));
  });

  test('says "an" before a theme that starts with a vowel, and keeps its capitals', async () => {
    // The first hidden word, out along the top row of chunks, whose territory's theme starts with a vowel.
    let p = null;
    for (let cx = 0; cx < 400 && !p; cx++) {
      const w = chunk(cx, 0).words[0];
      if (w && /^[AEIOU]/.test(THEMES[w.th].name)) p = w;
    }
    assert.ok(p);
    const html = await (await get(`/f/${slugOf(p)}`, fakeEnv().env)).text();
    assert.ok(meta(html, 'og:description').startsWith(`An ${THEMES[p.th].name} word in `), meta(html, 'og:description'));
  });

  test('calls a word turned up by chance a bonus word, as the card does', async () => {
    // The first bonus word that starts on the top row, read in any direction.
    let slug = null;
    for (let x = 0; x < 400 && !slug; x++) for (let d = 0; d < 8 && !slug; d++) {
      let w = '';
      for (let i = 0; i < 12 && !slug; i++) {
        w += String.fromCharCode(65 + letterAt(x + DIRS[d][0] * i, DIRS[d][1] * i));
        if (parseFind(`f-${w.toLowerCase()}-${x}-0-${d}`)?.s) slug = `f-${w.toLowerCase()}-${x}-0-${d}`;
      }
    }
    assert.ok(slug);
    const html = await (await get(`/f/${slug}`, fakeEnv().env)).text();
    for (const name of ['og:description', 'description']) {
      assert.match(meta(html, name), /^A bonus [A-Z][A-Za-z' ]* word in /);
      assert.doesNotMatch(meta(html, name), /stray/i);
    }
  });

  test('is kept at the edge for a minute', async () => {
    const cache = fakeCache();
    globalThis.caches = cache;
    const { env, asked } = fakeEnv();
    await get(`/f/${SLUG}`, env);
    await get(`/f/${SLUG}?utm=x`, env);
    assert.equal(asked.sectors.length, 1);
    assert.equal(cache.kept.get(`${SHARE}/f/${SLUG}`).headers.get('Cache-Control'), `public, max-age=${PAGE_MS / 1000}`);
  });

  test('answers nothing else', async () => {
    const { env } = fakeEnv();
    assert.equal((await get('/f/', env)).status, 404);
    assert.equal((await get('/x/f-coral-1-2-3', env)).status, 404);
    assert.equal((await get('/f/x/' + SLUG, env)).status, 404);
    assert.equal((await handle(new Request(`${SHARE}/f/${SLUG}`, { method: 'POST' }), env, ctx, render)).status, 405);
    const home = await get('/', env);
    assert.equal(home.status, 302);
    assert.equal(home.headers.get('Location'), `${SITE}/letterfield`);
  });
});

describe('a painting from Wet Paint', () => {
  const ID = 'ABCDEFGHJK23';
  let asked, answer;
  beforeEach(() => {
    asked = [];
    answer = () => Response.json({ title: '' });
    mock.method(globalThis, 'fetch', async (url) => { asked.push(url); return answer(); });
  });
  afterEach(() => mock.restoreAll());

  test('says what it\'s called, if it can find out', async () => {
    const page = async (env = { SITE_URL: SITE, API_URL: 'https://api.test/' }) => (await get(`/p/${ID}`, env)).text();
    answer = () => Response.json({ title: 'Fish & "chips" <b>' });
    const html = await page();
    assert.deepEqual(asked, [`https://api.test/v1/paintings/${ID}.json`]);
    assert.ok(html.includes('<title>Fish &amp; &quot;chips&quot; &lt;b&gt; · Wet Paint</title>'), html);
    assert.ok(!html.includes('<b>'));
    assert.match(meta(html, 'og:description'), /^A painting, still wet\. Open a copy/);
    assert.match(meta(html, 'og:image:alt'), /^“Fish/);
    for (const bad of [
      () => Response.json({ title: '' }), () => Response.json({ title: 7 }), () => Response.json(null), () => new Response('hello'),
      () => Response.json({ error: 'no such painting' }, { status: 404 }), () => { throw new TypeError('no answer'); },
    ]) {
      answer = bad;
      assert.equal(meta(await page(), 'og:title'), 'A painting, still wet · Wet Paint', String(bad));
    }
  });

  test('shows its picture, and sends people on to a copy of it', async () => {
    const response = await get(`/p/${ID}`, { SITE_URL: SITE, API_URL: 'https://api.test/' });
    assert.equal(response.status, 200);
    const html = await response.text();
    assert.equal(meta(html, 'og:title'), 'A painting, still wet · Wet Paint');
    assert.equal(meta(html, 'og:url'), `${SHARE}/p/${ID}`);
    assert.equal(meta(html, 'og:image'), `https://api.test/v1/paintings/${ID}.jpg`);
    assert.equal(meta(html, 'og:image:type'), 'image/jpeg');
    const target = `${SITE}/wet-paint?painting=${ID}`;
    assert.ok(html.includes(`<meta http-equiv="refresh" content="0;url=${target}">`));
    assert.ok(html.includes(`location.replace(${JSON.stringify(target)})`));
    assert.ok(html.includes('<meta name="robots" content="noindex">'));
    assert.equal(renders.length, 0);
    assert.equal(meta(await (await get(`/p/${ID}`, {})).text(), 'og:image'), `https://api.games.michaelwarkentin.com/v1/paintings/${ID}.jpg`);
  });

  test('anything else there gets the game\'s own card, and the game', async () => {
    for (const path of ['/p/', '/p/abcdefghjk23', `/p/${ID}4`, `/p/${ID}.jpg`, `/p/${ID}/`, '/p/"><script>alert(1)</script>']) {
      const html = await (await get(path, { SITE_URL: SITE })).text();
      assert.equal(meta(html, 'og:image'), `${SITE}/previews/wet-paint.jpg`, path);
      assert.ok(html.includes(`location.replace(${JSON.stringify(`${SITE}/wet-paint`)})`), path);
      assert.ok(!html.includes('<script>alert'), path);
    }
    assert.deepEqual(asked, []);
  });
});

describe('the card', () => {
  test('is drawn for a word on the map, and refused for anything else', async () => {
    const { env } = fakeEnv();
    const response = await get(`/f/${SLUG}.png`, env);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('Content-Type'), 'image/png');
    assert.equal(renders.length, 1);
    assert.ok(renders[0].includes(PLACED.w));
    assert.ok(renders[0].includes('NOT YET CHARTED'));
    assert.ok(renders[0].includes('0.4% of the universe charted'));
    assert.ok(renders[0].includes('>games.test<'));
    assert.equal((await get('/f/f-zzzz-1-2-3.png', env)).status, 404);
    assert.equal(renders.length, 1);
  });

  test('a charted word\'s card is drawn once and kept in R2; others are only kept at the edge', async () => {
    const { env, stored } = fakeEnv({ claims: new Map([[KEY, { initials: 'ZED', at: AT }]]) });
    const path = `/f/${SLUG}.png?s=cZED.20766.0.4.w3`;
    const first = await get(path, env);
    assert.equal(first.headers.get('Cache-Control'), 'public, max-age=31536000, immutable');
    assert.deepEqual([...stored.keys()], [`m4/light/${SLUG}/cZED.20766.0.4.w3.png`]);
    await get(path, env);  // another data centre: no edge copy, but R2 has it
    assert.equal(renders.length, 1);

    const open = fakeEnv();
    await get(`/f/${SLUG}.png?s=o.0.4.w3`, open.env);
    assert.equal(open.stored.size, 0);
  });

  test('asked for with an old or made-up state, it draws the card as it is now, kept briefly and never stored', async () => {
    const { env, stored } = fakeEnv({ claims: new Map([[KEY, { initials: 'ZED', at: AT }]]) });
    const response = await get(`/f/${SLUG}.png?s=cEVE.1.50.w3`, env);
    assert.equal(response.headers.get('Cache-Control'), 'public, max-age=300');
    assert.ok(renders[0].includes('by ZED · 9 Nov 2026'));
    assert.ok(!renders[0].includes('EVE'));
    assert.equal(stored.size, 0);
  });

  test('is drawn dark for a dark share', async () => {
    const { env } = fakeEnv();
    await get(`/f/d/${SLUG}.png`, env);
    assert.ok(renders[0].includes('#0F171A'));
  });

  test('cards already drawn are never limited; new ones are, per hashed address', async () => {
    const cache = fakeCache();
    globalThis.caches = cache;
    const { env, asked } = fakeEnv({ limited: true });
    const over = await get(`/f/${SLUG}.png?s=o.0.4.w3`, env);
    assert.equal(over.status, 302);
    assert.equal(over.headers.get('Location'), `${SITE}/previews/letterfield.jpg`);
    assert.equal(renders.length, 0);
    assert.equal(asked.limits.length, 1);
    assert.match(asked.limits[0], /^[0-9a-f]{64}$/);
    assert.ok(!asked.limits[0].includes('203.0.113.9'));

    const free = fakeEnv();
    await get(`/f/${SLUG}.png?s=o.0.4.w3`, free.env);  // drawn, and kept at the edge
    assert.equal(renders.length, 1);
    const again = await get(`/f/${SLUG}.png?s=o.0.4.w3`, env);  // the limited address, from the edge
    assert.equal(again.status, 200);
    assert.equal(renders.length, 1);
  });
});

describe('limiting by address', () => {
  test('counts an IPv6 address by its /64', async () => {
    const { env, asked } = fakeEnv({ limited: true });
    await get(`/f/${SLUG}.png?s=x`, env, { 'CF-Connecting-IP': '2001:db8:1:2::1' });
    await get(`/f/${SLUG}.png?s=y`, env, { 'CF-Connecting-IP': '2001:db8:1:2:aaaa:bbbb:cccc:dddd' });
    await get(`/f/${SLUG}.png?s=z`, env, { 'CF-Connecting-IP': '2001:db8:1:3::1' });
    assert.equal(asked.limits.length, 3);
    assert.equal(asked.limits[0], asked.limits[1]);
    assert.notEqual(asked.limits[0], asked.limits[2]);
  });
});

describe('asking the survey', () => {
  test('asks the word\'s own sector by its key', async () => {
    const { env, asked } = fakeEnv();
    assert.equal(await claimOf(env, { ...PLACED }), null);
    const sx = Math.floor(PLACED.x / 192), sy = Math.floor(PLACED.y / 192);
    assert.deepEqual(asked.sectors, [[`${sx},${sy}`, `https://sector/claim/${encodeURIComponent(KEY)}`]]);
  });

  test('never asks a sector outside the shared world, so a card can\'t make one', async () => {
    const { env, asked } = fakeEnv();
    assert.equal(await claimOf(env, { ...FAR }), undefined);
    assert.equal(asked.sectors.length, 0);
    await get(`/f/${slugOf(FAR)}.png`, env);
    assert.equal(asked.sectors.length, 0);
    assert.ok(renders[0].includes('FIND IT ON THE MAP'));
  });

  test('keeps the totals for a minute', async () => {
    const { env, asked } = fakeEnv();
    await totalsOf(env, 1000);
    await totalsOf(env, 1000 + 59_000);
    assert.equal(asked.atlas, 1);
    await totalsOf(env, 1000 + 61_000);
    assert.equal(asked.atlas, 2);
  });

  test('leaves the lines off when the survey doesn\'t answer in time, or fails', async () => {
    mock.timers.enable({ apis: ['setTimeout'] });
    const hanging = { idFromName: (n) => n, get: () => ({ fetch: () => new Promise(() => {}) }) };
    const pending = claimOf({ SECTORS: hanging }, { ...PLACED });
    mock.timers.tick(ASK_MS);
    assert.equal(await pending, undefined);
    mock.timers.reset();

    const older = { idFromName: (n) => n, get: () => ({ fetch: async () => new Response('not found', { status: 404 }) }) };
    assert.equal(await claimOf({ SECTORS: older }, { ...PLACED }), undefined);

    const broken = { idFromName: (n) => n, get: () => ({ fetch: async () => { throw new Error('down'); } }) };
    assert.equal(await claimOf({ SECTORS: broken }, { ...PLACED }), undefined);
    assert.equal(await totalsOf({ ATLAS: broken }), null);
    const { env } = fakeEnv();
    await get(`/f/${SLUG}.png`, { ...env, SECTORS: broken, ATLAS: broken });
    assert.ok(renders[0].includes('FIND IT ON THE MAP'));
    assert.ok(!renders[0].includes('universe charted'));
  });

  test('works with no survey bindings at all, as a Worker Preview does', async () => {
    const { env } = fakeEnv();
    const { SECTORS, ATLAS, ...preview } = env;
    const html = await (await get(`/f/${SLUG}`, preview)).text();
    assert.match(meta(html, 'og:image'), /\?s=u\.x\.w3$/);
    await get(`/f/${SLUG}.png?s=u.x.w3`, preview);
    assert.equal(renders.length, 1);
  });

  test('names the state the card shows', () => {
    assert.equal(stateToken({ claim: { initials: 'ZED', at: AT }, progressText: '3% of the universe charted' }), 'cZED.20766.3.w3');
    assert.equal(stateToken({ claim: { initials: '', at: AT }, progressText: null }), 'c.20766.x.w3');
    assert.equal(stateToken({ claim: null, progressText: 'Every word in the universe charted' }), 'o.every.w3');
    assert.equal(stateToken({ claim: undefined, progressText: 'Under 0.1% of the universe charted' }), 'u.under.w3');
  });
});

// ---------- A supernova the log hasn't got yet ----------

describe('a territory gone supernova moments ago', () => {
  const NOW = Date.UTC(2026, 10, 11, 1, 47), at = NOW - 20_000;
  const NOVA = [0, 1, at, 'MULTITOOL', 15, 71, 0, 'LMW', at - 21 * 3_600_000, 116, 1, 'LMW', 116, regionTheme(0, 1)];
  // The log, a few words behind and with no supernova yet; the sector, with it.
  function sectorEnv({ charted = 112, nova = NOVA, status = 200 } = {}) {
    const asked = [];
    const env = {
      SITE_URL: SITE,
      LOG: { fetch: async () => Response.json({ rx: 0, ry: 1, charted, total: 116, nova: null, entries: [['TENT', 5, 50, 0, 0, 'LMW', at - 60_000, 15]], themes: {} }) },
      SECTORS: {
        idFromName: (name) => name,
        get: (name) => ({
          fetch: async (url) => {
            asked.push([name, new URL(url).pathname]);
            return status === 200 && nova ? Response.json({ nova }) : Response.json({ error: 'no supernova' }, { status: 404 });
          },
        }),
      },
    };
    return { env, asked };
  }
  let realNow;
  beforeEach(() => { renders = []; waits = []; delete globalThis.caches; realNow = Date.now; Date.now = () => NOW; });
  afterEach(() => { Date.now = realNow; });

  test('asks its sector, and shows the supernova card straight away', async () => {
    const { env, asked } = sectorEnv();
    const html = await (await get('/v/territory/0,1', env)).text();
    assert.deepEqual(asked, [['0,0', '/nova/0/1']]);
    assert.match(meta(html, 'og:description'), /^Sodden Wold went supernova in Letterfield’s shared survey on 11 Nov 2026: all 116 hidden words charted by 1 surveyor in 21 hours, the last, MULTITOOL, by LMW\.$/);
    assert.match(meta(html, 'og:image'), /\/v\/territory\/0,1\.png\?s=112\.[a-z0-9]+n\.w3$/);
    await get('/v/territory/0,1.png', env);
    assert.ok(renders[0].includes('>LETTERFIELD · SUPERNOVA · ') && renders[0].includes('>MULTITOOL<'));
  });

  test('keeps the log\'s card when the sector has none, can\'t say, or nothing is charted there', async () => {
    for (const [state, wantAsked] of [[{ nova: null }, 1], [{ status: 500 }, 1], [{ charted: 0 }, 0]]) {
      renders = [];
      const { env, asked } = sectorEnv(state);
      await get('/v/territory/0,1.png', env);
      assert.equal(asked.length, wantAsked, JSON.stringify(state));
      assert.ok(renders[0].includes('SURVEY LOG · TERRITORY'), JSON.stringify(state));
    }
  });

  test('checks what the sector says, and never asks one outside the shared world', async () => {
    const { env, asked } = sectorEnv({ nova: [...NOVA.slice(0, 13)] });
    assert.equal(await novaOf(env, 0, 1), null);  // the wrong shape
    assert.equal(await novaOf(sectorEnv({ nova: [1, ...NOVA.slice(1)] }).env, 0, 1), null);  // another territory's
    assert.deepEqual(await novaOf(sectorEnv().env, 0, 1), NOVA);
    assert.equal(await novaOf(env, 400, 1), null);
    assert.equal(await novaOf({}, 0, 1), null);
    assert.equal(asked.filter(([, path]) => path === '/nova/400/1').length, 0);
    assert.equal(regionName(0, 1), 'Sodden Wold');
  });
});

describe('a guild\'s page', () => {
  test('passes on the name from its address when the log doesn\'t answer, as on a Worker Preview', async () => {
    const down = { fetch: async () => new Response('down', { status: 500 }) };
    for (const env of [{ SITE_URL: SITE }, { SITE_URL: SITE, LOG: down }]) {
      const html = await (await get('/v/guild/c0ba17c0ba/all?name=11-0-0', env)).text();
      assert.equal(meta(html, 'og:title'), 'Cobalt Compass Society · Letterfield survey log');
      assert.match(html, /<meta http-equiv="refresh" content="0;url=https:\/\/games\.test\/letterfield-log\?guild=c0ba17c0ba&amp;name=11-0-0">/);
    }
  });

  test('sends people to the guild\'s page in the log with its name, so it\'s named at once', async () => {
    const env = {
      SITE_URL: SITE,
      LOG: { fetch: async () => Response.json({ words: 1, world: 1, name: 'Cobalt Compass Society', hue: 220, hours: [], entries: [['BIRCH', 7, 9, 0, 0, 'ZED', AT, 11]], themes: {} }) },
    };
    const html = await (await get('/v/guild/c0ba17c0ba/all', env)).text();
    assert.match(html, /<meta http-equiv="refresh" content="0;url=https:\/\/games\.test\/letterfield-log\?guild=c0ba17c0ba&amp;name=11-0-0">/);
  });
});

describe('the Supernovas page', () => {
  test('carries a card of the period\'s supernovas and the page\'s line, and sends people to the tab', async () => {
    const asked = [];
    const env = {
      SITE_URL: SITE,
      LOG: {
        fetch: async (r) => {
          asked.push(new URL(r.url).pathname);
          return Response.json({ count: 1, hours: [], novas: [[1, 0, AT, 'OAK', 70, 10, 2, 'ZED', AT - 1_800_000, 2, 2, 'AMY', 1, 0]], places: { '1,0': 'Monet Reach' }, themes: { 0: ['Old Masters', 56] } });
        },
      },
    };
    const html = await (await get('/v/novas/all', env)).text();
    assert.deepEqual(asked.slice(-1).map((p) => p.split('/').slice(0, 5).join('/')), ['/v1/survey/log/novas']);
    assert.equal(meta(html, 'og:title'), 'Supernovas · Letterfield survey log');
    assert.equal(meta(html, 'og:description'), '1 territory went supernova in Letterfield’s shared survey so far, every hidden word charted. Latest: Monet Reach.');
    assert.match(meta(html, 'og:image'), /^https:\/\/share\.test\/v\/novas\/all\.png\?s=1\.[a-z0-9]+\.w3$/);
    assert.match(html, /<meta http-equiv="refresh" content="0;url=https:\/\/games\.test\/letterfield-log\?supernovas">/);
    await get('/v/novas/all.png', env);
    assert.ok(renders.at(-1).includes('>SUPERNOVAS<') && renders.at(-1).includes('>OAK<'));
  });
});

describe('a new guild\'s page', () => {
  test('is named from its address while the log has no word from it, and passes the name on', async () => {
    const env = {
      SITE_URL: SITE,
      LOG: { fetch: async () => Response.json({ words: 0, world: 0, hours: [], entries: [], themes: {} }) },
    };
    const html = await (await get('/v/guild/c0ba17c0ba/all?name=11-0-0', env)).text();
    assert.equal(meta(html, 'og:title'), 'Cobalt Compass Society · Letterfield survey log');
    assert.equal(meta(html, 'og:description'), 'The Cobalt Compass Society charted no words in Letterfield’s shared survey so far.');
    assert.equal(meta(html, 'og:url'), 'https://share.test/v/guild/c0ba17c0ba/all?name=11-0-0');
    assert.match(meta(html, 'og:image'), /^https:\/\/share\.test\/v\/guild\/c0ba17c0ba\/all\.png\?name=11-0-0&s=/);
    assert.match(html, /url=https:\/\/games\.test\/letterfield-log\?guild=c0ba17c0ba&amp;name=11-0-0">/);
    await get(meta(html, 'og:image').replace('https://share.test', ''), env);
    assert.ok(renders.at(-1).includes('>COBALT COMPASS SOCIETY<'));
    // A name out of range names nothing: no card, and "A guild".
    const bad = await (await get('/v/guild/c0ba17c0ba/all?name=16-0-0', env)).text();
    assert.equal(meta(bad, 'og:title'), 'A guild · Letterfield survey log');
  });
});

describe('an achievement', () => {
  test('has a page that carries its card and sends people on to it in the game', async () => {
    const { env } = fakeEnv();
    const response = await get('/a/seven-seas', env);
    assert.equal(response.status, 200);
    const html = await response.text();
    assert.equal(meta(html, 'og:title'), 'Seven Seas · Letterfield');
    assert.equal(meta(html, 'og:description'), 'Find words from all 7 themes of the sea. One of 40 achievements in Letterfield, a word search the size of a world.');
    assert.equal(meta(html, 'og:url'), `${SHARE}/a/seven-seas`);
    assert.match(meta(html, 'og:image'), new RegExp(`^${SHARE}/a/seven-seas\\.png\\?s=[0-9a-f]{12}$`));
    assert.ok(html.includes(`location.replace(${JSON.stringify(`${SITE}/letterfield#a-seven-seas`)})`));
    assert.equal(renders.length, 0);
    // A dark share points at the dark card, whose token differs, and goes to the same place.
    const dark = await (await get('/a/d/seven-seas', env)).text();
    assert.match(meta(dark, 'og:image'), new RegExp(`^${SHARE}/a/d/seven-seas\\.png\\?s=[0-9a-f]{12}$`));
    assert.notEqual(meta(dark, 'og:image').split('s=')[1], meta(html, 'og:image').split('s=')[1]);
    assert.ok(dark.includes(`location.replace(${JSON.stringify(`${SITE}/letterfield#a-seven-seas`)})`));
  });

  test('one that isn\'t in the catalog gets the game\'s own card, and the game; its card isn\'t drawn', async () => {
    const { env } = fakeEnv();
    const html = await (await get('/a/no-such-badge', env)).text();
    assert.equal(meta(html, 'og:image'), `${SITE}/previews/letterfield.jpg`);
    assert.ok(html.includes(`location.replace(${JSON.stringify(`${SITE}/letterfield`)})`));
    assert.equal((await get('/a/no-such-badge.png', env)).status, 404);
    assert.equal((await get('/a/Seven-Seas', env)).status, 404);
    assert.equal(renders.length, 0);
  });

  test('its card is drawn once for what it shows and kept for good in R2; asked for otherwise, it\'s kept briefly', async () => {
    const { env, stored } = fakeEnv();
    const image = meta(await (await get('/a/seven-seas', env)).text(), 'og:image').slice(SHARE.length);
    const first = await get(image, env);
    assert.equal(first.status, 200);
    assert.equal(first.headers.get('Content-Type'), 'image/png');
    assert.equal(first.headers.get('Cache-Control'), 'public, max-age=31536000, immutable');
    assert.deepEqual([...stored.keys()], [`a/light/seven-seas/${image.split('s=')[1]}.png`]);
    assert.ok(renders[0].includes('SEVEN SEAS') && renders[0].includes('>games.test<'));
    await get(image, env);  // another data centre: R2 has it
    assert.equal(renders.length, 1);
    const old = await get('/a/seven-seas.png?s=000000000000', env);
    assert.equal(old.headers.get('Cache-Control'), 'public, max-age=300');
    assert.equal(stored.size, 1);
    await get('/a/d/seven-seas.png', env);
    assert.ok(renders.at(-1).includes('#0F171A'));
  });

  test('new cards share the render limit', async () => {
    const { env } = fakeEnv({ limited: true });
    const over = await get('/a/seven-seas.png', env);
    assert.equal(over.status, 302);
    assert.equal(over.headers.get('Location'), `${SITE}/previews/letterfield.jpg`);
    assert.equal(renders.length, 0);
  });
});

describe('a hunt of Fogbound\'s daily fleet', () => {
  // 23 shots at the first daily fleet, 6 of them in open water.
  const CODE = codeOf(6, FIRST_DAY), HUNT = `/fogbound/${FIRST_DAY}/${CODE}`;

  test('has a page that carries its card and sends people on to Fogbound', async () => {
    const { env } = fakeEnv();
    const response = await get(HUNT, env);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('Cache-Control'), 'public, max-age=60');
    const html = await response.text();
    assert.equal(meta(html, 'og:title'), 'Fleet sunk in 23 shots · Fogbound');
    assert.equal(meta(html, 'og:description'), 'Fogbound\'s fleet of 6 Dec 2026, sunk in 23 shots: 6 in open water. A new fleet hides in the fog every day.');
    assert.equal(meta(html, 'og:url'), `${SHARE}${HUNT}`);
    assert.match(meta(html, 'og:image'), new RegExp(`^${SHARE}${HUNT}\\.png\\?s=[0-9a-f]{12}$`));
    assert.equal(meta(html, 'og:image:type'), 'image/png');
    assert.match(meta(html, 'og:image:alt'), /23 shots, 6 in open water$/);
    assert.equal(meta(html, 'twitter:card'), 'summary_large_image');
    assert.ok(html.includes(`location.replace(${JSON.stringify(`${SITE}/fogbound`)})`));
    assert.equal(renders.length, 0);
    // A dark page's share points at the dark card, whose token differs, and goes to the same place.
    const dark = await (await get(`/fogbound/d/${FIRST_DAY}/${CODE}`, env)).text();
    assert.match(meta(dark, 'og:image'), new RegExp(`^${SHARE}/fogbound/d/${FIRST_DAY}/${CODE}\\.png\\?s=[0-9a-f]{12}$`));
    assert.notEqual(meta(dark, 'og:image').split('s=')[1], meta(html, 'og:image').split('s=')[1]);
    assert.ok(dark.includes(`location.replace(${JSON.stringify(`${SITE}/fogbound`)})`));
  });

  test('a link no hunt could have made gets Fogbound\'s own card, and the game; its card isn\'t drawn', async () => {
    const { env } = fakeEnv();
    for (const path of [`/fogbound/${FIRST_DAY}/${CODE.slice(0, -1)}`, `/fogbound/2099-01-01/${CODE}`, `/fogbound/2026-12-05/${CODE}`]) {
      const response = await get(path, env);
      assert.equal(response.status, 200, path);
      const html = await response.text();
      assert.equal(meta(html, 'og:title'), 'Fogbound');
      assert.equal(meta(html, 'og:image'), `${SITE}/previews/fogbound.jpg`);
      assert.equal(meta(html, 'og:image:type'), 'image/jpeg');
      assert.ok(html.includes(`location.replace(${JSON.stringify(`${SITE}/fogbound`)})`));
      assert.equal((await get(`${path}.png`, env)).status, 404, path);
    }
    for (const path of ['/fogbound', `/fogbound/${FIRST_DAY}`, `/fogbound/${FIRST_DAY}/${CODE}/x`, `/fogbound/${FIRST_DAY}/${CODE}.jpg`]) assert.equal((await get(path, env)).status, 404, path);
    assert.equal(renders.length, 0);
  });

  test('its card is drawn from the link alone, kept for good by what it shows, and never stored', async () => {
    const { env, stored, asked } = fakeEnv();
    const image = meta(await (await get(HUNT, env)).text(), 'og:image').slice(SHARE.length);
    const first = await get(image, env);
    assert.equal(first.status, 200);
    assert.equal(first.headers.get('Content-Type'), 'image/png');
    assert.equal(first.headers.get('Cache-Control'), 'public, max-age=31536000, immutable');
    assert.equal(renders.length, 1);
    assert.ok(renders[0].includes('>23<') && renders[0].includes('THE FLEET OF 6 DEC 2026') && renders[0].includes('>games.test/fogbound<'));
    // Nothing is asked of the survey or put in R2: there's a card for every way a hunt can go.
    assert.equal(stored.size, 0);
    assert.deepEqual([asked.sectors.length, asked.atlas], [0, 0]);
    const old = await get(`${HUNT}.png?s=000000000000`, env);
    assert.equal(old.headers.get('Cache-Control'), 'public, max-age=300');
    await get(`/fogbound/d/${FIRST_DAY}/${CODE}.png`, env);
    assert.ok(renders.at(-1).includes('#0d171c'));
    assert.equal(stored.size, 0);
  });

  test('its card and page are kept at the edge, so each is made once there', async () => {
    const cache = fakeCache();
    globalThis.caches = cache;
    const { env } = fakeEnv();
    const image = meta(await (await get(HUNT, env)).text(), 'og:image').slice(SHARE.length);
    await get(image, env);
    await get(image, env);
    await get(HUNT, env);
    assert.equal(renders.length, 1);
    assert.deepEqual([...cache.kept.keys()].sort(), [`${SHARE}${HUNT}`, `${SHARE}${image}`].sort());
  });

  test('new cards share the render limit, and Fogbound\'s own preview stands in', async () => {
    const { env, asked } = fakeEnv({ limited: true });
    const over = await get(`${HUNT}.png`, env);
    assert.equal(over.status, 302);
    assert.equal(over.headers.get('Location'), `${SITE}/previews/fogbound.jpg`);
    assert.equal(over.headers.get('Cache-Control'), 'no-store');
    assert.equal(asked.limits.length, 1);
    assert.equal(renders.length, 0);
  });
});
