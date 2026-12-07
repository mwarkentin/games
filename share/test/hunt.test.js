// Cards for a hunt of one of Fogbound's daily fleets (src/hunt.js): what an
// address has to be, and the card laid out inside its 1200×630.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { describe, test } from 'node:test';

import { FOG, fogDailyFleet, fogFleetCells, fogShotList, fogShotListCode } from '../../js/fogbound/core.js';
import { H, W, measure } from '../src/card.js';
import { FIRST_DAY, SEAS, huntSvg, openWater, parseHunt } from '../src/hunt.js';

export const DAY = '2026-12-07';
const NOW = Date.UTC(2026, 11, 7, 12);
// A hunt of a day's fleet, as the game would put it in a link: `misses`
// squares of open water, then every square of every ship, the Flagship first.
export function codeOf(misses, day = DAY) {
  const fleet = fogDailyFleet(day), ships = fogFleetCells(fleet).flat();
  const water = Array.from({ length: FOG.CELLS }, (_, cell) => cell).filter((cell) => !ships.includes(cell)).slice(0, misses);
  return fogShotListCode(fogShotList(fleet, [...water, ...ships]));
}
const hunt = (misses, dark = false) => parseHunt(`/fogbound/${dark ? 'd/' : ''}${DAY}/${codeOf(misses)}`, NOW);

// The card's texts: [x, y, font size, weight, letter spacing, words].
const texts = (svg) => [...svg.matchAll(/<text x="([\d.]+)" y="([\d.]+)"[^>]* font-weight="(\d+)" font-size="(\d+)"(?: letter-spacing="([\d.]+)")?[^>]*>([^<]*)<\/text>/g)]
  .map(([, x, y, weight, px, spacing, t]) => ({ x: Number(x), y: Number(y), px: Number(px), font: weight === '700' ? 'sea7' : 'sea6', spacing: Number(spacing ?? 0) / Number(px), words: t.replaceAll('&amp;', '&') }));
const count = (svg, mark) => svg.split(mark).length - 1;

describe('parseHunt', () => {
  test('reads the day and the shot list out of an address', () => {
    const h = hunt(6);
    assert.equal(h.day, DAY);
    assert.equal(h.at, Date.UTC(2026, 11, 7));
    assert.equal(h.shots, 23);
    assert.equal(h.misses, 6);
    assert.deepEqual(h.list.slice(0, 7), [0, 0, 0, 0, 0, 0, 1]);
    assert.deepEqual(h.sinkings, [
      { ship: 'Flagship', shot: 11 }, { ship: 'Cruiser', shot: 15 }, { ship: 'Frigate', shot: 18 }, { ship: 'Submarine', shot: 21 }, { ship: 'Cutter', shot: 23 },
    ]);
    assert.deepEqual([h.dark, h.png], [false, false]);
    const png = parseHunt(`/fogbound/d/${DAY}/${codeOf(6)}.png`, NOW);
    assert.deepEqual([png.dark, png.png, png.shots, png.code], [true, true, 23, codeOf(6)]);
  });

  test('only takes a day that has had a daily fleet', () => {
    const code = codeOf(0);
    assert.ok(parseHunt(`/fogbound/${FIRST_DAY}/${code}`, NOW), 'the first');
    assert.ok(parseHunt(`/fogbound/${DAY}/${code}`, Date.UTC(2026, 11, 7)), 'today, from its first moment');
    const refused = {
      'before the daily fleet': '2026-12-05', 'tomorrow': '2026-12-08', 'next year': '2027-12-07',
      'not a month': '2026-13-01', 'not a day': '2026-02-30', 'the year 0': '0000-12-07',
    };
    for (const [why, day] of Object.entries(refused)) assert.equal(parseHunt(`/fogbound/${day}/${code}`, NOW), null, why);
    assert.equal(parseHunt(`/fogbound/${DAY}/${code}`, Date.UTC(2026, 11, 7) - 1), null, 'a moment before its day');
  });

  test('only takes a shot list a hunt could have made', () => {
    const code = codeOf(6);
    const refused = [
      `/fogbound/${DAY}/${code.slice(0, -1)}`,            // a ship still afloat
      `/fogbound/${DAY}/${'A'.repeat(50)}`,               // a hundred misses
      `/fogbound/${DAY}/${code}A`,                        // a shot after the last ship went down
      `/fogbound/${DAY}/`, `/fogbound/${DAY}`, `/fogbound/${code}`, '/fogbound', `/fogbound/${DAY}/${code}/`,
      `/fogbound/x/${DAY}/${code}`, `/fogbound/${DAY}/${code}.jpg`, `/fogbound/${DAY}/${'A'.repeat(51)}`,
      `/FOGBOUND/${DAY}/${code}`, `/fogbound/${DAY}/${code}%20`,
    ];
    for (const path of refused) assert.equal(parseHunt(path, NOW), null, path);
  });
});

describe('huntSvg', () => {
  test('says how many shots it took, when each ship went down, and draws every shot', () => {
    const svg = huntSvg(hunt(6));
    assert.deepEqual(texts(svg).map((t) => t.words), [
      'FOGBOUND · THE FLEET OF 7 DEC 2026', 'SUNK IN', '23', 'SHOTS', '6 in open water',
      'Flagship', 'shot 11', 'Cruiser', 'shot 15', 'Frigate', 'shot 18', 'Submarine', 'shot 21', 'Cutter', 'shot 23',
      'games.michaelwarkentin.com/fogbound',
      'SHOT BY SHOT', 'Ship sunk', 'Hit', 'Open water', '1', '11', '21',
    ]);
    // Its marks: the list's 6 rings, 12 flares and 5 hulls (a flare in each),
    // one of each in the key, and a hull beside each ship's line.
    assert.equal(count(svg, `stroke="${SEAS.light.water}"`), 6 + 1);
    assert.equal(count(svg, `fill="${SEAS.light.sunk}"`), 5 + 1 + 5);
    assert.equal(count(svg, `fill="${SEAS.light.flare}"`), 12 + 1 + (5 + 1 + 5));
  });

  test('is drawn in either of the page\'s themes, and names the site it\'s on', () => {
    const light = huntSvg(hunt(6)), dark = huntSvg(hunt(6, true), { dark: true, host: 'pr-1-games-preview.example' });
    assert.ok(light.includes(`fill="${SEAS.light.bg}"`) && !light.includes(SEAS.dark.bg));
    assert.ok(dark.includes(`fill="${SEAS.dark.bg}"`) && !dark.includes(SEAS.light.bg));
    assert.ok(texts(dark).some((t) => t.words === 'pr-1-games-preview.example/fogbound'));
  });

  test('a hunt with no misses, and one with a single miss, read right', () => {
    assert.equal(openWater(hunt(0)), 'Not one in open water');
    assert.equal(openWater(hunt(1)), '1 in open water');
    assert.ok(texts(huntSvg(hunt(0))).some((t) => t.words === 'Not one in open water'));
    assert.equal(count(huntSvg(hunt(0)), `stroke="${SEAS.light.water}"`), 1, 'no rings but the key\'s');
  });

  test('lays every hunt out inside the card, from 17 shots to 100', () => {
    for (let misses = 0; misses <= 83; misses++) {
      const h = hunt(misses), svg = huntSvg(h, { dark: misses % 2 === 1 });
      const all = texts(svg), where = `${h.shots} shots`;
      assert.equal(all.filter((t) => /^\d+$/.test(t.words) && t.x > 520).length, Math.ceil(h.shots / 10), `${where}: a number for each row`);
      for (const t of all) {
        const right = t.x + measure(t.words, t.font, t.px, t.spacing);
        assert.ok(t.x >= 56 && right <= W - 64 && t.y <= H - 30 && t.y - t.px * 0.75 >= 30, `${where}: "${t.words}" at ${t.x},${t.y} to ${right.toFixed(0)}`);
        // What's said on the left stays clear of the shot list's panel.
        if (t.x < 520) assert.ok(right <= 500, `${where}: "${t.words}" runs to ${right.toFixed(0)}`);
      }
      const panel = /<rect x="520" y="(\d+)" width="616" height="(\d+)"/.exec(svg);
      assert.ok(panel && Number(panel[1]) >= 30 && Number(panel[1]) + Number(panel[2]) <= H - 30, `${where}: the panel, ${panel?.[1]} down and ${panel?.[2]} tall`);
      const marks = [...svg.matchAll(/<circle cx="([\d.]+)" cy="([\d.]+)" r="([\d.]+)"/g)].map((m) => m.slice(1).map(Number));
      for (const [cx, cy, r] of marks.filter(([cx]) => cx > 520)) {
        assert.ok(cx - r >= 520 + 30 && cx + r <= W - 64 - 20 && cy - r >= Number(panel[1]) + 20 && cy + r <= Number(panel[1]) + Number(panel[2]) - 16, `${where}: a mark at ${cx},${cy}`);
      }
    }
  });
});

describe('the card\'s colours', () => {
  const html = readFileSync(new URL('../../fogbound.html', import.meta.url), 'utf8');
  const root = /:root\s*\{([^}]*)\}/.exec(html)[1];
  const dark = /@media \(prefers-color-scheme: dark\)\s*\{\s*:root\s*\{([^}]*)\}/.exec(html)[1];
  const NAMES = { bg: 'bg', ink: 'ink', soft: 'ink-soft', panel: 'panel', edge: 'panel-edge', fog: 'fog', water: 'water', sunk: 'hull-sunk', flare: 'flare', lamp: 'lamp' };
  for (const [name, block] of [['light', root], ['dark', dark]]) {
    test(`${name} matches fogbound.html`, () => {
      for (const [key, prop] of Object.entries(NAMES)) {
        const value = new RegExp(`--${prop}:\\s*(#[0-9a-fA-F]{6})\\s*;`).exec(block)?.[1];
        assert.equal(SEAS[name][key], value, `--${prop}`);
      }
    });
  }
});

describe('the example in a pull request\'s Preview comment', () => {
  test('is a hunt the Worker draws', () => {
    const workflow = readFileSync(new URL('../../.github/workflows/preview.yml', import.meta.url), 'utf8');
    const paths = [...workflow.matchAll(/\$SHARE(\/fogbound\/[^)\s]+)\)/g)].map((m) => m[1]);
    assert.equal(paths.length, 3);
    for (const path of paths) assert.ok(parseHunt(path, NOW), path);
    assert.deepEqual(paths.map((path) => [parseHunt(path, NOW).dark, parseHunt(path, NOW).png]), [[false, false], [false, true], [true, true]]);
  });
});
