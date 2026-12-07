// A finished hunt for one of Fogbound's daily fleets as an SVG card,
// 1200×630: how many shots it took and its shot list, what each shot found
// in the order they were fired, in either of the page's themes. Nothing on it
// says where a shot fell or where a ship lies, so it gives nothing away to
// someone who hasn't hunted that fleet yet.
//
// Its address carries the whole hunt: /fogbound/<day>/<code>, the fleet's UTC
// day and the shot list as the game writes it (fogShotListCode in
// js/fogbound/core.js). The card is drawn from that alone; the Worker never
// sees a shot's square, and keeps nothing.

import { FOG, fogCodeShotList } from '../../js/fogbound/core.js';
import { H, W, day, fit, measure, text } from './card.js';

export const HUNT_PATH = /^\/fogbound\/(d\/)?(\d{4}-\d{2}-\d{2})\/([A-Za-z0-9]{1,50})(\.png)?$/;
// The first day there was a daily fleet: no hunt is older.
export const FIRST_DAY = '2026-12-06';

// The page's two themes: its :root and dark custom properties
// (test/hunt.test.js checks they still match fogbound.html).
export const SEAS = {
  light: { bg: '#dfe7ea', ink: '#15303c', soft: '#526c78', panel: '#f4f8f9', edge: '#b7c8cf', fog: '#c6d3d9', water: '#86bbd0', sunk: '#6d7f87', flare: '#e2512a', lamp: '#f2b233' },
  dark: { bg: '#0d171c', ink: '#dbe8ec', soft: '#8ea6af', panel: '#16272e', edge: '#2c444d', fog: '#25363e', water: '#1d6682', sunk: '#4d6069', flare: '#ff6a3c', lamp: '#f2b233' },
};

// The hunt an address names, or null: a day that has had a daily fleet (a
// real date, from the first to today's, UTC) and a shot list a hunt could
// have made (fogCodeShotList checks that).
export function parseHunt(pathname, now = Date.now()) {
  const m = HUNT_PATH.exec(pathname);
  if (!m) return null;
  const at = Date.parse(`${m[2]}T00:00:00Z`);
  if (!Number.isFinite(at) || new Date(at).toISOString().slice(0, 10) !== m[2]) return null;
  if (m[2] < FIRST_DAY || at > now) return null;
  const list = fogCodeShotList(m[3]);
  if (!list) return null;
  const sinkings = [];
  list.forEach((mark, i) => { if (mark >= 2) sinkings.push({ ship: FOG.FLEET[mark - 2].name, shot: i + 1 }); });
  return { dark: !!m[1], day: m[2], at, code: m[3], png: !!m[4], list, shots: list.length, misses: list.filter((mark) => mark === 0).length, sinkings };
}

export const shotCount = (n) => `${n} shot${n === 1 ? '' : 's'}`;
// How much of a hunt went into open water, as the card and the page's
// description say it.
export const openWater = (h) => (h.misses === 0 ? 'Not one in open water' : `${h.misses} in open water`);

// One shot's mark, centred on (cx, cy) in a square of side s: a ring for
// open water, a flare for a hit, and a hull with a flare in it for the hit
// that sank a ship, as the page draws them.
function drawMark(kind, cx, cy, s, C) {
  const x = cx.toFixed(1), y = cy.toFixed(1);
  if (kind === 0) return `<circle cx="${x}" cy="${y}" r="${(s * 0.3).toFixed(1)}" fill="none" stroke="${C.water}" stroke-width="${(s * 0.1).toFixed(1)}"/>`;
  if (kind === 1) return `<circle cx="${x}" cy="${y}" r="${(s * 0.27).toFixed(1)}" fill="${C.flare}"/>`;
  const r = s * 0.39;
  return `<rect x="${(cx - r).toFixed(1)}" y="${(cy - r).toFixed(1)}" width="${(2 * r).toFixed(1)}" height="${(2 * r).toFixed(1)}" rx="${(r * 0.55).toFixed(1)}" fill="${C.sunk}"/>`
    + `<circle cx="${x}" cy="${y}" r="${(s * 0.15).toFixed(1)}" fill="${C.flare}"/>`;
}

export function huntSvg(h, { dark = false, host = 'games.michaelwarkentin.com' } = {}) {
  const C = dark ? SEAS.dark : SEAS.light;
  const out = [`<rect width="${W}" height="${H}" fill="${C.bg}"/>`, `<rect width="${W}" height="10" fill="${C.lamp}"/>`];

  // On the left: whose fleet, how many shots, and when each ship went down.
  const X = 64, R = 476;
  out.push(text(`FOGBOUND · THE FLEET OF ${day(h.at).toUpperCase()}`, X, 86, 'sea6', 24, C.soft, 0.08));
  out.push(text('SUNK IN', X, 154, 'sea7', 46, C.ink, 0.04));
  const count = String(h.shots), word = h.shots === 1 ? 'SHOT' : 'SHOTS';
  const px = fit(count, 'sea7', 200, 120, R - X - 16 - measure(word, 'sea7', 64, 0.02));
  out.push(text(count, X - px * 0.03, 310, 'sea7', px, C.ink));
  out.push(text(word, X + measure(count, 'sea7', px) + 14, 310, 'sea7', 64, C.ink, 0.02));
  out.push(text(openWater(h), X, 358, 'sea6', 30, C.soft));
  let y = 410;
  for (const s of h.sinkings) {
    out.push(drawMark(2, X + 12, y - 10, 30, C));
    out.push(text(s.ship, X + 38, y, 'sea6', 28, C.ink));
    const at = `shot ${s.shot}`;
    out.push(text(at, R - measure(at, 'sea6', 28), y, 'sea6', 28, C.soft));
    y += 34;
  }
  out.push(text(`${host}/fogbound`, X, 596, 'sea6', 22, C.soft, 0.02));

  // On the right: the shot list, ten shots to a row, each row numbered by its first.
  const rows = Math.ceil(h.shots / 10), PX = 520, PW = W - 64 - PX, PAD = 30, GUTTER = 52, HEAD = 64;
  const cell = Math.min(Math.floor((PW - 2 * PAD - GUTTER) / 10), Math.floor((H - 88 - HEAD - 2 * PAD + 20) / rows));
  const ph = HEAD + rows * cell + 2 * PAD - 10, py = Math.round((H + 10 - ph) / 2);
  out.push(`<rect x="${PX}" y="${py}" width="${PW}" height="${ph}" rx="22" fill="${C.panel}" stroke="${C.edge}" stroke-width="2"/>`);
  out.push(text('SHOT BY SHOT', PX + PAD, py + PAD + 22, 'sea7', 24, C.ink, 0.08));
  let lx = PX + PW - PAD;
  for (const [kind, label] of [[2, 'Ship sunk'], [1, 'Hit'], [0, 'Open water']]) {
    lx -= measure(label, 'sea6', 22);
    out.push(text(label, lx, py + PAD + 22, 'sea6', 22, C.soft));
    lx -= 16;
    out.push(drawMark(kind, lx, py + PAD + 14, 26, C));
    lx -= 30;
  }
  // (A long hunt's smaller marks sit in the middle of the panel.)
  const gx = PX + PAD + GUTTER + (PW - 2 * PAD - GUTTER - 10 * cell) / 2, gy = py + PAD + HEAD - 14;
  for (let r = 0; r < rows; r++) {
    const n = String(r * 10 + 1), ny = gy + r * cell + cell / 2;
    out.push(text(n, gx - 14 - measure(n, 'sea6', 22), ny + 8, 'sea6', 22, C.soft));
    for (let c = 0; c < 10 && r * 10 + c < h.shots; c++) out.push(drawMark(Math.min(2, h.list[r * 10 + c]), gx + c * cell + cell / 2, ny, cell, C));
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${out.join('')}</svg>`;
}
