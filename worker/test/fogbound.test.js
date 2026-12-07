// Tests for Fogbound's rules (js/fogbound/core.js) and rooms (src/fogbound.js), run with:
//   node --disable-warning=ExperimentalWarning --test "worker/test/*.test.js"
// The rules run as they are. Rooms run against stand-ins for a Durable
// Object's state and its WebSockets; HTTP routes against a stand-in D1 and a
// namespace of those rooms.

import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { afterEach, beforeEach, describe, mock, test } from 'node:test';

import { FOG_ADMIRALS, FOG_FLAG, FOG_MOMENTS, FOG_PORTRAIT, fogAdmiral, fogDailyAdmiral, fogPortrait, fogRandomAdmiral } from '../../js/fogbound/admirals.js';
import {
  fogCellName, fogCodeShotList, fogRandomFleet, fogShipCells, fogShotList, fogShotListCode, fogShotListOk,
} from '../../js/fogbound/core.js';
import {
  EMOTE_MS, EXPIRE_MS, FOG, FogboundRoom, MAX_SOCKETS, ROOM_MESSAGES, ROOM_MOVES, fogBoard, fogFire, fogFleetCells,
  fogSeen, handleFogbound,
} from '../src/fogbound.js';

const ORIGIN = 'https://games.michaelwarkentin.com';
const NOW = Date.UTC(2026, 11, 6, 12);

// A seeded random number generator (mulberry32), so rooms and fleets repeat exactly.
function seeded(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Two fleets that share no square, so a shot at one side's ship misses on the other's grid.
// ROWS lies across the top left: A1-E1, A2-D2, A3-C3, A4-C4, A5-B5.
const ROWS = [[0, 0, 1], [1, 0, 1], [2, 0, 1], [3, 0, 1], [4, 0, 1]];
// COLUMNS stands down the right: J1-J5, I1-I4, H1-H3, G1-G3, F1-F2.
const COLUMNS = [[0, 9, 0], [0, 8, 0], [0, 7, 0], [0, 6, 0], [0, 5, 0]];
const squares = (ships) => fogFleetCells(ships).flat();

describe('the admirals', () => {
  test('each has an id, a name and a nation that nobody else has', () => {
    assert.ok(FOG_ADMIRALS.length >= 20);
    for (const key of ['id', 'name', 'title', 'nation', 'tint', 'line']) {
      const values = FOG_ADMIRALS.map((admiral) => admiral[key]);
      assert.ok(values.every((value) => typeof value === 'string' && value.length > 0), key);
      assert.equal(new Set(values).size, values.length, `${key}: no two the same`);
    }
    for (const admiral of FOG_ADMIRALS) {
      assert.match(admiral.id, /^[a-z]{3,16}$/, admiral.id);
      assert.match(admiral.tint, /^#[0-9a-f]{6}$/, admiral.id);
      assert.equal(fogAdmiral(admiral.id), admiral);
    }
    for (const unknown of ['nobody', '', null, undefined, 3, 'constructor', '__proto__']) assert.equal(fogAdmiral(unknown), null);
  });

  test('ids stay as they are, and new admirals go at the end', () => {
    assert.deepEqual(FOG_ADMIRALS.slice(0, 20).map((admiral) => admiral.id), [
      'vane', 'pomfret', 'ironjaw', 'pearl', 'emberhand', 'frostlantern', 'barnacle', 'hollow',
      'gullwright', 'plumduff', 'gup', 'gloam', 'kettle', 'mackerel', 'vainglory', 'rustbeard', 'driftwood', 'seaglass', 'brackish', 'maelstrom',
    ]);
  });

  test('a portrait and a flag are whole pictures, in inks the admiral has', () => {
    const [flagWidth, flagHeight] = FOG_FLAG;
    const pictures = new Set();
    for (const { id, inks, art, flag } of FOG_ADMIRALS) {
      for (const [letter, ink] of Object.entries(inks)) {
        assert.match(letter, /^[A-Za-z]$/, `${id}: ${letter}`);
        assert.match(ink, /^#[0-9a-f]{6}$/, `${id}: ${letter}`);
      }
      const whole = (rows, width, height, what) => {
        assert.equal(rows.length, height, `${id}'s ${what} is ${height} rows`);
        for (const row of rows) {
          assert.equal(row.length, width, `${id}'s ${what} is ${width} wide`);
          for (const letter of row) assert.ok(letter === '.' || Object.hasOwn(inks, letter), `${id}'s ${what} uses ${letter}`);
        }
      };
      whole(art, FOG_PORTRAIT, FOG_PORTRAIT, 'portrait');
      whole(flag, flagWidth, flagHeight, 'flag');
      const used = new Set([...art, ...flag].join(''));
      for (const letter of Object.keys(inks)) assert.ok(used.has(letter), `${id} uses ink ${letter}`);
      // A portrait is a face, not a smudge: most of the square, in a good few colours.
      const painted = art.join('').replaceAll('.', '').length;
      assert.ok(painted > FOG_PORTRAIT * FOG_PORTRAIT * 0.4, `${id}'s portrait fills ${painted} pixels`);
      assert.ok(new Set(art.join('')).size >= 12, `${id}'s portrait has colours`);
      pictures.add(art.join('')).add(flag.join(''));
    }
    assert.equal(pictures.size, FOG_ADMIRALS.length * 2, 'and no two pictures are the same');
  });

  // A patch is [x, y, ...rows] over the portrait: it lies wholly on it, in the
  // admiral's own inks (a dot clears a pixel, a space leaves it), and changes
  // something. Returns the portrait with these patches laid over it.
  const posed = (admiral, patches, what) => {
    const { id, inks, art } = admiral;
    assert.ok(Array.isArray(patches) && patches.length > 0, `${id}'s ${what} has patches`);
    for (const patch of patches) {
      const [x, y, ...rows] = patch;
      assert.ok(Number.isInteger(x) && Number.isInteger(y) && x >= 0 && y >= 0, `${id}'s ${what} starts on the portrait`);
      assert.ok(rows.length > 0 && y + rows.length <= FOG_PORTRAIT, `${id}'s ${what} ends on the portrait`);
      for (const row of rows) {
        assert.equal(typeof row, 'string', `${id}'s ${what} is rows of letters`);
        assert.ok(x + row.length <= FOG_PORTRAIT, `${id}'s ${what} is no wider than the portrait`);
        for (const letter of row) assert.ok(letter === '.' || letter === ' ' || Object.hasOwn(inks, letter), `${id}'s ${what} uses ${letter}`);
      }
      assert.ok(rows.some((row) => row.trim()), `${id}'s ${what} paints something`);
    }
    const picture = fogPortrait(admiral, patches);
    assert.equal(picture.length, FOG_PORTRAIT);
    for (const row of picture) assert.equal(row.length, FOG_PORTRAIT);
    assert.notEqual(picture.join(''), art.join(''), `${id}'s ${what} changes the portrait`);
    // A move is a touch, not another picture: a blink, a mouth, a wisp of steam.
    const changed = [...picture.join('')].filter((letter, i) => letter !== art.join('')[i]).length;
    assert.ok(changed <= FOG_PORTRAIT * FOG_PORTRAIT * 0.08, `${id}'s ${what} changes ${changed} pixels`);
    return picture.join('');
  };

  test('each stands and talks in a way of their own, in their own inks', () => {
    const moves = new Set();
    for (const admiral of FOG_ADMIRALS) {
      const { id, stand, talk } = admiral;
      assert.ok(Array.isArray(stand) && stand.length >= 1, `${id} does something while standing`);
      for (const [i, move] of stand.entries()) {
        assert.deepEqual(Object.keys(move).sort(), ['at', 'off', 'on'], `${id}'s standing move ${i}`);
        assert.ok(Number.isInteger(move.on) && move.on >= 100 && move.on <= 2000, `${id}'s move ${i} shows for a moment`);
        const away = Array.isArray(move.off) ? move.off : [move.off, move.off];
        assert.equal(away.length, 2, `${id}'s move ${i} is away for a time, or between two`);
        assert.ok(away.every(Number.isInteger) && away[0] >= 200 && away[0] <= away[1] && away[1] <= 10000, `${id}'s move ${i} comes back`);
        moves.add(`${posed(admiral, move.at, `standing move ${i}`)}`);
      }
      assert.ok(Array.isArray(talk) && talk.length >= 1 && talk.length <= 3, `${id} has a mouth that moves`);
      const mouths = talk.map((frame, i) => posed(admiral, frame, `talking frame ${i}`));
      assert.equal(new Set(mouths).size, mouths.length, `${id}'s mouth shapes differ`);
      for (const mouth of mouths) moves.add(mouth);
      // Talking and standing don't fight over the same pixels: a blink mid-word leaves the mouth alone.
      const touched = (patches) => new Set(patches.flatMap(([x, y, ...rows]) => rows.flatMap((row, down) => [...row].flatMap((letter, across) => (letter === ' ' ? [] : [`${x + across},${y + down}`])))));
      const mouth = touched(talk.flat());
      for (const [i, move] of stand.entries()) {
        for (const pixel of touched(move.at)) assert.ok(!mouth.has(pixel), `${id}'s standing move ${i} keeps off the mouth at ${pixel}`);
      }
    }
    const frames = FOG_ADMIRALS.reduce((sum, { stand, talk }) => sum + stand.length + talk.length, 0);
    assert.equal(moves.size, frames, 'and no two frames are the same picture');
  });

  test('each has a voice', () => {
    for (const { id, voice } of FOG_ADMIRALS) {
      assert.ok(Array.isArray(voice) && voice.length === 3, id);
      const [hz, wave, ms] = voice;
      // High enough for a phone's speaker, which plays next to nothing under a few hundred hertz.
      assert.ok(Number.isInteger(hz) && hz >= 250 && hz <= 1200, `${id}'s pitch`);
      assert.ok(['square', 'sawtooth', 'triangle', 'sine'].includes(wave), `${id}'s wave`);
      assert.ok(Number.isInteger(ms) && ms >= 40 && ms <= 140, `${id}'s pace`);
    }
    assert.ok(new Set(FOG_ADMIRALS.map(({ voice }) => voice.join())).size >= FOG_ADMIRALS.length - 2, 'and they sound unalike');
  });

  test('each has a few short lines of their own for every big moment', () => {
    assert.deepEqual(FOG_MOMENTS, ['hit', 'struck', 'sink', 'lost', 'win', 'lose']);
    const said = new Map();
    for (const { id, says, line } of FOG_ADMIRALS) {
      assert.deepEqual(Object.keys(says), FOG_MOMENTS, `${id} speaks to every moment`);
      for (const moment of FOG_MOMENTS) {
        const lines = says[moment];
        assert.ok(Array.isArray(lines) && lines.length >= 3, `${id} has a few things to say about ${moment}`);
        for (const text of lines) {
          assert.equal(typeof text, 'string');
          // Short enough for a speech bubble on a phone, and plain text: nothing a page could take for markup.
          assert.ok(text.length >= 3 && text.length <= 40, `${id}: "${text}" fits a bubble`);
          assert.match(text, /^[A-Za-z0-9 .,!?'-]+$/, `${id}: "${text}"`);
          assert.equal(text, text.trim());
          assert.ok(!said.has(text), `"${text}" is said by ${id} and ${said.get(text)}`);
          said.set(text, id);
        }
      }
      assert.ok(!said.has(line) || said.get(line) === id, `${id}'s greeting is nobody else's line`);
    }
  });

  test("a day's fleet has one admiral, the same for everyone", () => {
    assert.equal(fogDailyAdmiral('2026-12-07'), fogDailyAdmiral('2026-12-07'));
    assert.equal(fogDailyAdmiral('2026-12-07').id, 'vainglory', "who it is doesn't change for a day gone by");
    assert.equal(fogDailyAdmiral('2026-12-06').id, 'vane');
    const days = new Map();
    for (let i = 0; i < 365; i++) {
      const { id } = fogDailyAdmiral(new Date(Date.UTC(2027, 0, 1 + i)).toISOString().slice(0, 10));
      days.set(id, (days.get(id) || 0) + 1);
    }
    assert.equal(days.size, FOG_ADMIRALS.length, 'and everyone gets their days');
    const fair = 365 / FOG_ADMIRALS.length;
    for (const [id, count] of days) assert.ok(count > fair / 2 && count < fair * 2, `${id} has ${count} days of the year`);
  });

  test('an admiral picked at random is never the one across the water', () => {
    const random = seeded(7);
    const seen = new Set();
    for (let i = 0; i < 400; i++) {
      const admiral = fogRandomAdmiral('pearl', random);
      assert.notEqual(admiral.id, 'pearl');
      seen.add(admiral.id);
    }
    assert.equal(seen.size, FOG_ADMIRALS.length - 1, 'and it can be any of the others');
    assert.ok(fogRandomAdmiral(null, () => 0.999999));
    assert.ok(fogRandomAdmiral('nobody', () => 0));
  });
});

describe('the rules', () => {
  test('a fleet is five ships covering seventeen squares', () => {
    assert.deepEqual(FOG.FLEET.map((ship) => ship.size), [5, 4, 3, 3, 2]);
    assert.equal(new Set(FOG.FLEET.map((ship) => ship.id)).size, 5);
    assert.equal(FOG.CELLS, 100);
    assert.equal(squares(ROWS).length, 17);
  });

  test('a ship runs across or down from its first square, and must lie on the grid', () => {
    assert.deepEqual(fogShipCells([2, 3, 1], 4), [23, 24, 25, 26]);
    assert.deepEqual(fogShipCells([2, 3, 0], 3), [23, 33, 43]);
    assert.deepEqual(fogShipCells([9, 5, 1], 5), [95, 96, 97, 98, 99], 'flush with the corner');
    assert.equal(fogShipCells([9, 6, 1], 5), null, 'off the right');
    assert.equal(fogShipCells([8, 0, 0], 3), null, 'off the bottom');
    assert.equal(fogShipCells([-1, 0, 1], 2), null);
    for (const bad of [null, 'A1', [1, 2], [1, 2, 2], [1.5, 2, 1], ['1', 2, 1], [1, 2, true], [1, 2, 1, 0]]) {
      assert.equal(fogShipCells(bad, 2), null, JSON.stringify(bad));
    }
  });

  test('a fleet is every ship, each on the grid, none sharing a square', () => {
    assert.deepEqual(fogFleetCells(ROWS), [[0, 1, 2, 3, 4], [10, 11, 12, 13], [20, 21, 22], [30, 31, 32], [40, 41]]);
    assert.ok(fogFleetCells(COLUMNS), 'ships may lie side by side');
    assert.equal(fogFleetCells(ROWS.slice(0, 4)), null, 'a ship short');
    assert.equal(fogFleetCells([...ROWS, [9, 0, 1]]), null, 'a ship too many');
    assert.equal(fogFleetCells([[0, 0, 1], [0, 4, 0], [2, 0, 1], [3, 0, 1], [4, 0, 1]]), null, 'two ships crossing at E1');
    assert.equal(fogFleetCells([[0, 6, 1], ...ROWS.slice(1)]), null, 'a ship off the grid');
    assert.equal(fogFleetCells('fleet'), null);
    assert.equal(fogFleetCells(null), null);
  });

  test('a random fleet is always a fleet, and not always the same one', () => {
    const seen = new Set();
    for (let seed = 0; seed < 300; seed++) {
      const ships = fogRandomFleet(seeded(seed));
      assert.ok(fogFleetCells(ships), `seed ${seed}`);
      seen.add(JSON.stringify(ships));
    }
    assert.ok(seen.size > 290);
    assert.ok(fogFleetCells(fogRandomFleet()));
  });

  test('a shot hits or misses, sinks a ship with its last square, and can only be fired once', () => {
    const board = fogBoard(ROWS);
    assert.deepEqual(fogFire(board, 99), { cell: 99, hit: false, sunk: null, lost: false });
    assert.deepEqual(fogFire(board, 40), { cell: 40, hit: true, sunk: null, lost: false });
    assert.deepEqual(fogFire(board, 41), { cell: 41, hit: true, sunk: 4, lost: false }, 'the cutter, both squares hit');
    assert.equal(fogFire(board, 41), null, 'fired at before');
    for (const bad of [-1, 100, 4.5, '7', null, undefined]) assert.equal(fogFire(board, bad), null, String(bad));
    assert.deepEqual(board.shots, [99, 40, 41], 'only real shots are kept');
  });

  test('the fleet is lost with the last square of its last ship', () => {
    const board = fogBoard(ROWS);
    const cells = squares(ROWS);
    for (const cell of cells.slice(0, -1)) assert.equal(fogFire(board, cell).lost, false);
    assert.deepEqual(fogFire(board, cells.at(-1)), { cell: 41, hit: true, sunk: 4, lost: true });
  });

  test('a board keeps its own copy of the fleet', () => {
    const ships = ROWS.map((ship) => ship.slice());
    const board = fogBoard(ships);
    ships[0][0] = 9;
    assert.deepEqual(board.ships, ROWS);
  });

  test('the other side sees its shots and the ships it has sunk, and nothing of the rest', () => {
    const board = fogBoard(ROWS);
    for (const cell of [40, 55, 41, 0]) fogFire(board, cell);
    assert.deepEqual(fogSeen(board), { shots: [[40, 1], [55, 0], [41, 1], [0, 1]], sunk: [[4, 4, 0, 1]] });
    assert.deepEqual(fogSeen(fogBoard(ROWS)), { shots: [], sunk: [] });
  });

  test('squares are named by column letter and row number', () => {
    assert.deepEqual([0, 9, 10, 34, 99].map(fogCellName), ['A1', 'J1', 'A2', 'E4', 'J10']);
  });
});

// ---- Rooms ----

class FakeSocket {
  constructor() {
    this.readyState = 1;
    this.sent = [];
    this.attachment = null;
    this.closedWith = null;
  }
  send(text) {
    if (this.readyState !== 1) throw new Error('closed');
    this.sent.push(JSON.parse(text));
  }
  close(code) { this.readyState = 3; this.closedWith ??= code; }
  serializeAttachment(value) { this.attachment = structuredClone(value); }
  deserializeAttachment() { return structuredClone(this.attachment); }
  last(t) { return this.sent.filter((m) => m.t === t).at(-1); }
  all(t) { return this.sent.filter((m) => m.t === t); }
}

function fakeState() {
  const data = new Map();
  const sockets = [];
  const state = {
    alarm: null,
    writes: 0,
    storage: {
      get: async (key) => structuredClone(data.get(key)),
      put: async (key, value) => { state.writes++; data.set(key, structuredClone(value)); },
      deleteAll: async () => data.clear(),
      setAlarm: async (at) => { state.alarm = at; },
    },
    data,
    acceptWebSocket: (ws) => sockets.push(ws),
    getWebSockets: () => sockets.filter((ws) => ws.readyState !== 3),
  };
  return state;
}

function newRoom(state = fakeState()) {
  const room = new FogboundRoom(state, {});
  room.clock = NOW;
  room.now = () => room.clock;
  room.random = seeded(1234);
  return room;
}

const token = (name) => `token-${name}-0123456789`;
const say = (room, ws, message) => room.webSocketMessage(ws, JSON.stringify(message));

async function join(room, name, admiral = undefined) {
  const ws = new FakeSocket();
  room.connect(ws);
  await say(room, ws, { t: 'hello', token: token(name), admiral });
  return ws;
}

async function drop(room, ws) {
  ws.close();
  await room.webSocketClose(ws);
}

async function openRoom() {
  const room = newRoom();
  assert.equal(await room.create('K7QP'), true);
  return room;
}

// A room with Dana (seat 0, ROWS) and Bob (seat 1, COLUMNS) playing, and whose turn it is first.
async function playing(room) {
  const dana = await join(room, 'dana');
  const bob = await join(room, 'bob');
  await say(room, dana, { t: 'place', ships: ROWS });
  await say(room, bob, { t: 'place', ships: COLUMNS });
  const first = dana.last('state').turn;
  return { dana, bob, players: [dana, bob], first };
}

// Fires every square of `seat`'s target fleet but the last `leave`, with the
// other side missing in between. Returns the squares still to hit.
async function pound(room, players, seat, leave = 0) {
  const target = squares(seat === 0 ? COLUMNS : ROWS);
  const waste = Array.from({ length: 100 }, (_, i) => 99 - i).filter((cell) => !squares(ROWS).includes(cell) && !squares(COLUMNS).includes(cell));
  if (room.room.turn !== seat) await say(room, players[1 - seat], { t: 'fire', cell: waste.pop() });
  const todo = target.slice(0, target.length - leave);
  for (const [i, cell] of todo.entries()) {
    await say(room, players[seat], { t: 'fire', cell });
    if (room.room.phase === 'playing' && i < todo.length - 1) await say(room, players[1 - seat], { t: 'fire', cell: waste.pop() });
  }
  return target.slice(target.length - leave);
}

// Shots at a fleet that would make a shot list, or null if none could: open
// water for a 0, the ship's last square for its sinking, and for a plain hit a
// square of whichever ship goes down soonest and still has one to spare,
// which finds a way whenever there is one. A hunt ends with its last sinking.
function shotsFor(ships, list) {
  if (!(list.at(-1) >= 2)) return null;
  const left = fogFleetCells(ships).map((cells) => [...cells]);
  const water = Array.from({ length: FOG.CELLS }, (_, cell) => cell).filter((cell) => !left.flat().includes(cell));
  const sinks = left.map((_, n) => list.indexOf(2 + n));
  const shots = [];
  for (const [at, mark] of list.entries()) {
    let from = water;
    if (mark === 1) {
      const n = left.map((_, i) => i).filter((i) => left[i].length > 1 && sinks[i] > at).sort((a, b) => sinks[a] - sinks[b])[0];
      from = left[n];
    } else if (mark !== 0) {
      from = left[mark - 2]?.length === 1 ? left[mark - 2] : null;
    }
    if (!from?.length) return null;
    shots.push(from.pop());
  }
  return left.every((cells) => cells.length === 0) ? shots : null;
}

describe('a hunt\'s shot list', () => {
  // The same hunt of two fleets that share no square: a miss, the Cutter, two
  // hits, a miss, the rest of the Flagship, then the others in turn.
  const HUNT = [99, 40, 41, 0, 1, 98, 2, 3, 4, 10, 11, 12, 13, 20, 21, 22, 30, 31, 32];
  const SAME = [0, 5, 15, 9, 19, 1, 29, 39, 49, 8, 18, 28, 38, 7, 17, 27, 6, 16, 26];
  const LIST = [0, 1, 6, 1, 1, 0, 1, 1, 2, 1, 1, 1, 3, 1, 1, 4, 1, 1, 5];

  test('says what each shot found, in order, and nothing of where', () => {
    assert.deepEqual(fogShotList(ROWS, HUNT), LIST);
    assert.deepEqual(fogShotList(COLUMNS, SAME), LIST, 'another fleet, other squares, the same list');
    assert.equal(fogShotListOk(LIST), true);
  });

  test('only a finished hunt has one', () => {
    assert.equal(fogShotList(ROWS, HUNT.slice(0, -1)), null, 'a ship still afloat');
    assert.equal(fogShotList(ROWS, [...HUNT, 50]), null, 'a shot after the last ship went down');
    assert.equal(fogShotList(ROWS, [99, 99, ...HUNT.slice(1)]), null, 'a square fired at twice');
    assert.equal(fogShotList(ROWS, [100, ...HUNT]), null, 'a square off the grid');
    assert.equal(fogShotList(ROWS, 'A1'), null);
    assert.equal(fogShotList([[0, 0, 1]], HUNT), null, 'not a fleet');
  });

  test('a list is one a hunt could have made, whatever the fleet', () => {
    const perfect = [1, 1, 1, 1, 2, 1, 1, 1, 3, 1, 1, 4, 1, 1, 5, 1, 6];
    assert.equal(fogShotListOk(perfect), true, 'seventeen shots, seventeen hits');
    assert.equal(fogShotListOk([...Array(83).fill(0), ...perfect]), true, 'every square of the grid');
    const refused = {
      'not a list': 'AAAA',
      'no shots': [],
      'a ship still afloat': perfect.slice(0, -1),
      'more shots than squares': [...Array(84).fill(0), ...perfect],
      'a shot after the last ship went down': [...perfect, 0],
      'a ship sunk twice': [1, 1, 1, 1, 2, 1, 1, 1, 2, 1, 1, 4, 1, 1, 5, 1, 6],
      'a ship that isn\'t in the fleet': [1, 1, 1, 1, 7, 1, 1, 1, 3, 1, 1, 4, 1, 1, 5, 1, 6],
      'the Flagship down on the second shot': [1, 2, 1, 1, 1, 1, 1, 1, 3, 1, 1, 4, 1, 1, 5, 1, 6],
      'more hits than the fleet has squares': [1, ...perfect],
      'too few hits': perfect.slice(1),
      'half a mark': [1.5, ...perfect.slice(1)],
    };
    for (const [why, list] of Object.entries(refused)) assert.equal(fogShotListOk(list), false, why);
  });

  test('every list it takes can be shot at any fleet, and no other can', () => {
    const random = seeded(77);
    const pick = (n) => Math.floor(random() * n);
    const shuffled = (list) => { const a = [...list]; for (let i = a.length - 1; i > 0; i--) { const j = pick(i + 1); [a[i], a[j]] = [a[j], a[i]]; } return a; };
    const marks = [...Array(12).fill(1), 2, 3, 4, 5, 6];
    let taken = 0, refused = 0;
    for (let round = 0; round < 3000; round++) {
      // Half are real hunts with two marks swapped, which often still hold; half are any order at all.
      let list;
      if (round % 2) {
        const fleet = fogRandomFleet(random), ships = fogFleetCells(fleet).flat();
        const water = shuffled(Array.from({ length: 100 }, (_, cell) => cell).filter((cell) => !ships.includes(cell))).slice(0, pick(20));
        const last = ships.splice(pick(ships.length), 1);
        list = fogShotList(fleet, [...shuffled([...ships, ...water]), ...last]);
        assert.ok(list && fogShotListOk(list), 'a real hunt\'s list always holds');
        const a = pick(list.length), b = pick(list.length);
        [list[a], list[b]] = [list[b], list[a]];
      } else {
        list = shuffled([...marks, ...Array(pick(6)).fill(0)]);
        if (pick(2)) list.push(list.splice(list.findIndex((mark) => mark >= 2), 1)[0]);   // more of them end on a sinking
      }
      const ok = fogShotListOk(list);
      for (const fleet of [ROWS, fogRandomFleet(random)]) {
        const shots = shotsFor(fleet, list);
        assert.equal(shots !== null, ok, JSON.stringify(list));
        if (shots) assert.deepEqual(fogShotList(fleet, shots), list);
      }
      if (ok) taken += 1; else refused += 1;
    }
    assert.ok(taken > 500 && refused > 500, `${taken} taken, ${refused} refused`);
  });

  test('goes into a link as a short code, and comes back out the same', () => {
    assert.equal(fogShotListCode(LIST), 'BxIJRJZMJv');
    assert.deepEqual(fogCodeShotList('BxIJRJZMJv'), LIST);
    assert.equal(fogShotListCode([1, 1, 1, 1, 2, 1, 1, 1, 3, 1, 1, 4, 1, 1, 5, 1, 6]), 'JJRJZMJp3', 'an odd shot out is padded');
    const random = seeded(5);
    for (let round = 0; round < 200; round++) {
      const fleet = fogRandomFleet(random), ships = fogFleetCells(fleet).flat();
      const water = Array.from({ length: 100 }, (_, cell) => cell).filter((cell) => !ships.includes(cell)).slice(0, round % 84);
      const list = fogShotList(fleet, [...water, ...ships]);
      const code = fogShotListCode(list);
      assert.match(code, /^[A-Za-z0-9]{9,50}$/);
      assert.equal(code.length, Math.ceil(list.length / 2));
      assert.deepEqual(fogCodeShotList(code), list);
    }
  });

  test('a code that no hunt could have made is refused', () => {
    const refused = {
      'not text': 12, 'nothing': '', 'a ship still afloat': 'BxIJRJZMJ', 'a letter the code doesn\'t use': 'BxIJRJZMJ-',
      'a mark past the last': 'BxIJRJZMJ4', 'padded in the middle': 'BHIJRJZMJv', 'padded twice': 'BxIJRJZMJv3',
      'far too long': 'A'.repeat(51), 'no hits': 'A'.repeat(50),
    };
    for (const [why, code] of Object.entries(refused)) assert.equal(fogCodeShotList(code), null, why);
    // Each list has one code: the same shots can't be written two ways.
    assert.equal(fogCodeShotList('BxIJRJZMJv').length, 19);
    assert.equal(fogCodeShotList('BxIJRJZMJu'), null, 'an odd list ends in the pad, nothing else');
  });
});

describe('rooms', () => {
  let room, errors;
  beforeEach(async () => {
    errors = mock.method(console, 'error', () => {});
    room = await openRoom();
  });
  // A move ROOM_MOVES doesn't list is a bug, whichever test makes it.
  afterEach(() => {
    const logged = errors.mock.calls.map((c) => c.arguments[0]);
    errors.mock.restore();
    assert.deepEqual(logged, [], 'no moves refused');
  });

  test('a code in use is not given out again until the room has been idle a while', async () => {
    assert.equal(await room.create('K7QP'), false);
    room.clock += EXPIRE_MS;
    assert.equal(await room.create('K7QP'), true);
  });

  test('two players take the two seats, and each hears about the other', async () => {
    const dana = await join(room, 'dana');
    assert.deepEqual(dana.last('state').seats, [
      { taken: true, online: true, ready: false, admiral: null }, { taken: false, online: false, ready: false, admiral: null },
    ]);
    const bob = await join(room, 'bob');
    const state = bob.last('state');
    assert.equal(state.phase, 'placing');
    assert.equal(state.you, 1);
    assert.equal(state.code, 'K7QP');
    assert.deepEqual(dana.last('state').seats.map((s) => s.taken), [true, true], 'everyone hears about newcomers');
    assert.equal(dana.last('state').you, 0);
    assert.ok(!JSON.stringify(state).includes('token-'), 'tokens stay private');
    assert.deepEqual(room.info(), { code: 'K7QP', phase: 'placing', players: 2, full: true });
  });

  test('a third person is told the room is full, and takes no seat', async () => {
    await join(room, 'dana');
    await join(room, 'bob');
    const eve = await join(room, 'eve');
    assert.equal(eve.last('error').error, 'This room already has two players.');
    assert.equal(eve.closedWith, 4003);
    assert.equal(eve.all('state').length, 0);
    assert.equal(room.info().players, 2);
  });

  test('one socket takes one seat, whatever tokens it sends', async () => {
    const ws = new FakeSocket();
    room.connect(ws);
    await say(room, ws, { t: 'hello', token: token('one') });
    await say(room, ws, { t: 'hello', token: token('two') });
    assert.equal(ws.last('error').error, 'Bad token.');
    assert.equal(room.info().players, 1);
    await say(room, new FakeSocket(), { t: 'hello', token: 'short' });
    assert.equal(room.info().players, 1, 'and a token must look like one');
  });

  test('each player is told the admiral the other commands as', async () => {
    const admirals = (ws) => ws.last('state').seats.map((seat) => seat.admiral);
    const dana = await join(room, 'dana', 'pearl');
    assert.deepEqual(admirals(dana), ['pearl', null], 'an empty seat has none');
    const bob = await join(room, 'bob', 'ironjaw');
    assert.deepEqual(admirals(dana), ['pearl', 'ironjaw']);
    assert.deepEqual(admirals(bob), ['pearl', 'ironjaw']);

    // Coming back says it again, and it can have changed; saying nothing keeps it.
    await join(room, 'bob', 'hollow');
    assert.deepEqual(admirals(dana), ['pearl', 'hollow']);
    await join(room, 'bob');
    assert.deepEqual(admirals(dana), ['pearl', 'hollow']);

    // It's kept from one game to the next, and by a room woken from hibernation.
    await say(room, dana, { t: 'place', ships: ROWS });
    await say(room, bob, { t: 'place', ships: COLUMNS });
    await say(room, dana, { t: 'leave' });
    await say(room, bob, { t: 'again' });
    assert.deepEqual(admirals(bob), [null, 'hollow'], "and a seat that's left takes its admiral with it");
    const woken = newRoom(room.state);
    const eve = await join(woken, 'eve', 'vane');
    assert.deepEqual(admirals(eve), ['vane', 'hollow']);
  });

  test("an admiral the room doesn't know counts as none", async () => {
    for (const bad of ['nobody', 'Pearl', '', 7, null, ['pearl'], { id: 'pearl' }, 'constructor', '__proto__', 'x'.repeat(300)]) {
      const fresh = await openRoom();
      const ws = await join(fresh, 'dana', bad);
      assert.equal(ws.last('state').you, 0, `${JSON.stringify(bad)} still takes a seat`);
      assert.equal(ws.last('state').seats[0].admiral, null, JSON.stringify(bad));
    }
    // A seat saved before rooms knew of admirals has none either.
    room.room.seats[0] = { token: token('old'), fleet: null };
    const old = await join(room, 'old');
    assert.deepEqual(old.last('state').seats.map((seat) => seat.admiral), [null, null]);
  });

  test('a fleet is set, taken back and set again, and only a real fleet counts', async () => {
    const dana = await join(room, 'dana');
    const bob = await join(room, 'bob');
    await say(room, dana, { t: 'place', ships: [[0, 6, 1], ...ROWS.slice(1)] });
    assert.equal(dana.last('error').error, "That fleet doesn't fit the grid.");
    assert.deepEqual(dana.last('state').seats.map((s) => s.ready), [false, false]);

    await say(room, dana, { t: 'place', ships: ROWS });
    assert.deepEqual(bob.last('state').seats.map((s) => s.ready), [true, false], 'the other side sees you are ready');
    assert.deepEqual(dana.last('state').fleet, ROWS);
    assert.equal(bob.last('state').fleet, null, 'and nothing of your fleet');
    assert.equal(bob.last('state').phase, 'placing');

    await say(room, dana, { t: 'lift' });
    assert.deepEqual(bob.last('state').seats.map((s) => s.ready), [false, false]);
    assert.equal(dana.last('state').fleet, null);
    await say(room, bob, { t: 'lift' });
    assert.equal(room.state.writes, 5, 'lifting a fleet that was never set changes nothing');
  });

  test('the game begins once both fleets are set, and one player can set theirs before the other arrives', async () => {
    const dana = await join(room, 'dana');
    await say(room, dana, { t: 'place', ships: ROWS });
    assert.equal(dana.last('state').phase, 'placing');
    const bob = await join(room, 'bob');
    assert.deepEqual(bob.last('state').seats.map((s) => s.ready), [true, false]);
    await say(room, bob, { t: 'place', ships: COLUMNS });
    for (const ws of [dana, bob]) {
      const state = ws.last('state');
      assert.equal(state.phase, 'playing');
      assert.ok(state.turn === 0 || state.turn === 1);
      assert.equal(state.first, state.turn);
      assert.deepEqual(state.outgoing, { shots: [], sunk: [] });
      assert.deepEqual(state.incoming, []);
      assert.equal(state.reveal, null);
    }
    assert.deepEqual(dana.last('state').fleet, ROWS);
    assert.deepEqual(bob.last('state').fleet, COLUMNS);
    assert.equal(dana.last('state').turn, bob.last('state').turn);
  });

  test('either player may be dealt the first shot', async () => {
    const firsts = new Set();
    for (let seed = 0; seed < 20; seed++) {
      const other = await openRoom();
      other.random = seeded(seed);
      firsts.add((await playing(other)).first);
    }
    assert.deepEqual([...firsts].sort(), [0, 1]);
  });

  test('players take turns, and a shot tells both what it found', async () => {
    const { dana, bob, players, first } = await playing(room);
    const shooter = players[first], other = players[1 - first];
    const target = squares(first === 0 ? COLUMNS : ROWS);

    await say(room, other, { t: 'fire', cell: 50 });
    assert.equal(dana.all('shot').length, 0, 'out of turn: nothing happens');

    await say(room, shooter, { t: 'fire', cell: target[0] });
    const hit = { t: 'shot', by: first, cell: target[0], hit: true, sunk: null, turn: 1 - first, winner: null };
    assert.deepEqual(dana.last('shot'), hit);
    assert.deepEqual(bob.last('shot'), hit);

    await say(room, shooter, { t: 'fire', cell: target[1] });
    assert.equal(dana.all('shot').length, 1, 'one shot a turn');

    await say(room, other, { t: 'fire', cell: 77 });
    assert.equal(dana.last('shot').hit, false);
    assert.equal(dana.last('shot').turn, first);

    await say(room, shooter, { t: 'fire', cell: target[0] });
    assert.equal(dana.all('shot').length, 2, 'a square already fired at is not a shot');
    assert.equal(room.room.turn, first, 'and the turn stays');
    for (const bad of [-1, 100, 'A1', null, 2.5]) await say(room, shooter, { t: 'fire', cell: bad });
    assert.equal(dana.all('shot').length, 2);
  });

  test('a ship shows whole to the side that sank it, and no sooner', async () => {
    const { dana, bob, first } = await playing(room);
    // Dana hunts Bob's cutter, F1 and F2, the last two squares of COLUMNS.
    const [f1, f2] = squares(COLUMNS).slice(-2);
    if (room.room.turn !== 0) await say(room, bob, { t: 'fire', cell: 99 });
    await say(room, dana, { t: 'fire', cell: f1 });
    assert.equal(dana.last('shot').sunk, null);
    assert.ok(!JSON.stringify(dana.sent).includes(JSON.stringify(COLUMNS[0])), "nothing of Bob's fleet has been sent to Dana");
    await say(room, bob, { t: 'fire', cell: 98 });
    await say(room, dana, { t: 'fire', cell: f2 });
    assert.deepEqual(dana.last('shot').sunk, [4, 0, 5, 0]);
    assert.deepEqual(bob.last('shot').sunk, [4, 0, 5, 0]);

    // A page that reconnects is told the same, and still nothing of the ships afloat.
    await drop(room, dana);
    const back = await join(room, 'dana');
    const state = back.last('state');
    assert.equal(state.you, 0);
    assert.deepEqual(state.outgoing.sunk, [[4, 0, 5, 0]]);
    assert.deepEqual(state.outgoing.shots, [[f1, 1], [f2, 1]]);
    assert.deepEqual(state.incoming, first === 1 ? [99, 98] : [98], "and what Bob has fired at Dana's");
    assert.equal(state.reveal, null);
    assert.deepEqual(state.fleet, ROWS);
  });

  test('sinking the whole fleet wins, and then each side sees the other fleet', async () => {
    const { dana, bob, players } = await playing(room);
    const [last] = await pound(room, players, 0, 1);
    assert.equal(room.roomState(), 'playing');
    if (room.room.turn !== 0) await say(room, bob, { t: 'fire', cell: 60 });
    await say(room, dana, { t: 'fire', cell: last });
    const shot = bob.last('shot');
    assert.equal(shot.winner, 0);
    assert.equal(shot.turn, null);
    assert.ok(shot.sunk);
    for (const [ws, fleet] of [[dana, COLUMNS], [bob, ROWS]]) {
      const state = ws.last('state');
      assert.equal(state.phase, 'over');
      assert.equal(state.winner, 0);
      assert.equal(state.left, null);
      assert.equal(state.games, 1);
      assert.deepEqual(state.reveal, fleet);
      assert.ok(ws.sent.indexOf(ws.last('shot')) < ws.sent.indexOf(state), 'the last shot comes before the result');
    }
    await say(room, bob, { t: 'fire', cell: 61 });
    assert.equal(bob.last('shot'), shot, 'no more shots once it is over');
  });

  test('either player sets up the next game, where the loser fires first', async () => {
    const { dana, bob, players } = await playing(room);
    await pound(room, players, 1);
    assert.equal(dana.last('state').winner, 1);

    await say(room, dana, { t: 'again' });
    for (const ws of [dana, bob]) {
      const state = ws.last('state');
      assert.equal(state.phase, 'placing');
      assert.equal(state.fleet, null, 'both fleets come off the grid');
      assert.deepEqual(state.seats.map((s) => s.ready), [false, false]);
      assert.deepEqual(state.outgoing, { shots: [], sunk: [] });
      assert.equal(state.winner, null);
    }
    const states = bob.all('state').length;
    await say(room, bob, { t: 'again' });
    assert.equal(bob.all('state').length, states, 'the second to ask finds it already set up');

    await say(room, bob, { t: 'place', ships: ROWS });
    await say(room, dana, { t: 'place', ships: COLUMNS });
    assert.equal(dana.last('state').phase, 'playing');
    assert.equal(dana.last('state').turn, 0, 'Dana lost, so Dana fires first');
    assert.deepEqual(bob.last('state').fleet, ROWS, 'with the fleets they set this time');
  });

  test('leaving a game gives it up, and frees the seat for the next one', async () => {
    const { dana, bob } = await playing(room);
    await say(room, bob, { t: 'leave' });
    assert.equal(bob.readyState, 3);
    const state = dana.last('state');
    assert.equal(state.phase, 'over');
    assert.equal(state.winner, 0);
    assert.equal(state.left, 1);
    assert.deepEqual(state.seats.map((s) => s.taken), [true, false]);
    assert.deepEqual(state.reveal, COLUMNS);

    // The finished game keeps its two seats; a new friend joins once the next is set up.
    const early = await join(room, 'carol');
    assert.match(early.last('error').error, /That game has ended/);
    assert.equal(early.closedWith, 4003);
    await say(room, dana, { t: 'again' });
    const carol = await join(room, 'carol');
    assert.equal(carol.last('state').you, 1);
    assert.equal(carol.last('state').phase, 'placing');
    await say(room, carol, { t: 'place', ships: COLUMNS });
    await say(room, dana, { t: 'place', ships: ROWS });
    assert.equal(carol.last('state').turn, 1, "the loser's seat fires first, whoever now sits there");
  });

  test('leaving while fleets are arranged frees the seat, fleet and all', async () => {
    const dana = await join(room, 'dana');
    const bob = await join(room, 'bob');
    await say(room, bob, { t: 'place', ships: COLUMNS });
    await say(room, bob, { t: 'leave' });
    assert.deepEqual(dana.last('state').seats, [
      { taken: true, online: true, ready: false, admiral: null }, { taken: false, online: false, ready: false, admiral: null },
    ]);
    const carol = await join(room, 'carol');
    assert.equal(carol.last('state').you, 1);
    assert.equal(carol.last('state').fleet, null);
  });

  test('once both have left a finished game, the room is ready for whoever comes next', async () => {
    const { dana, bob, players } = await playing(room);
    await pound(room, players, 0);
    await say(room, dana, { t: 'leave' });
    assert.equal(room.roomState(), 'over');
    await say(room, bob, { t: 'leave' });
    assert.equal(room.roomState(), 'placing');
    assert.deepEqual(room.info(), { code: 'K7QP', phase: 'placing', players: 0, full: false });
    const eve = await join(room, 'eve');
    const state = eve.last('state');
    assert.equal(state.you, 0);
    assert.deepEqual([state.fleet, state.winner, state.first, state.reveal], [null, null, null, null]);
  });

  test('a dropped connection keeps the seat, and the other side sees who is here', async () => {
    const { dana, bob, first } = await playing(room);
    await drop(room, bob);
    assert.deepEqual(dana.last('state').seats.map((s) => s.online), [true, false]);
    assert.equal(dana.last('state').phase, 'playing', 'the game waits');
    const back = await join(room, 'bob');
    assert.equal(back.last('state').you, 1);
    assert.equal(back.last('state').turn, first);
    assert.deepEqual(back.last('state').fleet, COLUMNS);
    assert.deepEqual(dana.last('state').seats.map((s) => s.online), [true, true]);
    assert.equal(room.info().players, 2);
  });

  test('a room woken from hibernation carries on exactly where it was', async () => {
    const { dana, bob, players, first } = await playing(room);
    await say(room, players[first], { t: 'fire', cell: 0 });
    const woken = newRoom(room.state);
    await say(woken, players[1 - first], { t: 'fire', cell: 9 });
    const shot = dana.last('shot');
    assert.deepEqual([shot.by, shot.cell, shot.turn], [1 - first, 9, first]);
    assert.equal(bob.last('shot').cell, 9);
    assert.equal(woken.roomState(), 'playing');
    const fresh = new FakeSocket();
    woken.connect(fresh);
    await say(woken, fresh, { t: 'hello', token: token('dana') });
    assert.equal(fresh.last('state').you, 0);
    assert.equal(fresh.last('state').outgoing.shots.length + fresh.last('state').incoming.length, 2);
  });

  test('messages that save the room are paced, and nonsense is ignored', async () => {
    const dana = await join(room, 'dana');
    const writes = room.state.writes;
    for (let i = 0; i < 30; i++) await say(room, dana, { t: 'place', ships: ROWS });
    assert.ok(room.state.writes - writes <= 5, `${room.state.writes - writes} saves from a burst of 30`);
    room.clock += 5000;
    await say(room, dana, { t: 'lift' });
    assert.equal(dana.last('state').seats[0].ready, false, 'and taken again after a moment');

    const before = room.state.writes;
    await room.webSocketMessage(dana, 'not json');
    await room.webSocketMessage(dana, JSON.stringify(null));
    await room.webSocketMessage(dana, new ArrayBuffer(8));
    await room.webSocketMessage(dana, JSON.stringify({ t: 'place', ships: ROWS, pad: 'x'.repeat(600) }));
    await say(room, dana, { t: 'fire', cell: 3 });
    await say(room, dana, { t: 'again' });
    await say(room, dana, { t: 'toString' });
    assert.equal(room.state.writes, before);
    const stranger = new FakeSocket();
    room.connect(stranger);
    await say(room, stranger, { t: 'place', ships: ROWS });
    assert.equal(room.state.writes, before, 'a socket with no seat sets no fleet');
  });

  test('an emote goes to both players, whatever the room is doing, and changes nothing', async () => {
    assert.ok(FOG.EMOTES.length >= 6 && FOG.EMOTES.length <= 8);
    assert.equal(new Set(FOG.EMOTES).size, FOG.EMOTES.length);
    for (const id of FOG.EMOTES) assert.match(id, /^[a-z]{2,8}$/);

    const dana = await join(room, 'dana');
    const bob = await join(room, 'bob');
    const emotes = () => [dana, bob].map((ws) => ws.all('emote'));
    const untouched = async (act) => {
      const before = { room: structuredClone(room.room), writes: room.state.writes, states: dana.all('state').length };
      await act();
      assert.deepEqual({ room: room.room, writes: room.state.writes, states: dana.all('state').length }, before);
    };

    // While they arrange their fleets.
    await untouched(() => say(room, dana, { t: 'emote', id: 'ahoy' }));
    assert.deepEqual(emotes(), [[{ t: 'emote', by: 0, id: 'ahoy' }], [{ t: 'emote', by: 0, id: 'ahoy' }]]);
    await untouched(() => say(room, bob, { t: 'emote', id: 'laugh' }));
    assert.deepEqual(dana.last('emote'), { t: 'emote', by: 1, id: 'laugh' }, 'each seat has its own allowance');
    assert.deepEqual(bob.last('emote'), { t: 'emote', by: 1, id: 'laugh' });

    // In a battle, on your turn or not, without the turn moving.
    await say(room, dana, { t: 'place', ships: ROWS });
    await say(room, bob, { t: 'place', ships: COLUMNS });
    const turn = room.room.turn;
    for (const [ws, by, id] of [[dana, 0, 'shot'], [bob, 1, 'close']]) {
      room.clock += EMOTE_MS;
      await untouched(() => say(room, ws, { t: 'emote', id }));
      assert.deepEqual(dana.last('emote'), { t: 'emote', by, id });
      assert.deepEqual(bob.last('emote'), { t: 'emote', by, id });
    }
    assert.equal(room.room.turn, turn);
    assert.equal(dana.all('shot').length, 0);

    // And once it's over.
    await pound(room, [dana, bob], 0);
    assert.equal(room.roomState(), 'over');
    room.clock += EMOTE_MS;
    await untouched(() => say(room, bob, { t: 'emote', id: 'gg' }));
    assert.deepEqual(dana.last('emote'), { t: 'emote', by: 1, id: 'gg' });
    assert.deepEqual(emotes().map((list) => list.length), [5, 5]);
  });

  test('an emote that is not one, or from nobody, or to nobody, is dropped without a word', async () => {
    const dana = await join(room, 'dana');
    await say(room, dana, { t: 'emote', id: 'ahoy' });
    assert.equal(dana.all('emote').length, 0, 'nobody is in the other seat yet');

    const bob = await join(room, 'bob');
    const heard = () => [dana, bob].map((ws) => ws.all('emote').length + ws.all('error').length);
    for (const id of [undefined, null, '', 'nope', 'AHOY', 'ahoy ', 0, 1, true, ['ahoy'], { id: 'ahoy' }, 'toString', 'length']) {
      await say(room, dana, { t: 'emote', id });
    }
    await say(room, dana, { t: 'emote' });
    await say(room, dana, { t: 'emote', e: 'ahoy', text: 'hello there' });

    // A socket that never took a seat, and one turned away from a full room.
    const stranger = new FakeSocket();
    room.connect(stranger);
    await say(room, stranger, { t: 'emote', id: 'ahoy' });
    const eve = await join(room, 'eve');
    await say(room, eve, { t: 'emote', id: 'ahoy' });
    assert.deepEqual(heard(), [0, 0], 'no emote, no error, nothing');
    assert.equal(stranger.all('emote').length + eve.all('emote').length, 0);

    // None of that used up Dana's turn to send one, and a socket with no seat isn't told of it.
    await say(room, dana, { t: 'emote', id: 'ahoy' });
    assert.deepEqual(bob.last('emote'), { t: 'emote', by: 0, id: 'ahoy' });
    assert.equal(stranger.all('emote').length, 0);

    // Someone who has left has no seat to send from, and nobody is left to send to.
    await say(room, bob, { t: 'leave' });
    room.clock += EMOTE_MS;
    await say(room, dana, { t: 'emote', id: 'gg' });
    assert.equal(dana.all('emote').length, 1);
  });

  test('a seat sends one emote at a time, however many sockets it has', async () => {
    const dana = await join(room, 'dana');
    const bob = await join(room, 'bob');
    await say(room, dana, { t: 'emote', id: 'ahoy' });
    for (let i = 0; i < 20; i++) await say(room, dana, { t: 'emote', id: 'laugh' });
    room.clock += EMOTE_MS - 1;
    await say(room, dana, { t: 'emote', id: 'laugh' });
    assert.deepEqual(bob.all('emote').map((m) => m.id), ['ahoy'], 'the rest are dropped');
    assert.equal(bob.all('error').length + dana.all('error').length, 0, 'without a word');

    await say(room, bob, { t: 'emote', id: 'shot' });
    assert.equal(dana.last('emote').by, 1, "one seat's wait is not the other's");

    room.clock += 1;
    await say(room, dana, { t: 'emote', id: 'gg' });
    assert.deepEqual(bob.all('emote').map((m) => m.id), ['ahoy', 'shot', 'gg']);

    // The same player in a second tab shares the seat's allowance, and sees its emotes.
    const tab = await join(room, 'dana');
    await say(room, tab, { t: 'emote', id: 'laugh' });
    assert.equal(bob.all('emote').length, 3);
    room.clock += EMOTE_MS;
    await say(room, tab, { t: 'emote', id: 'laugh' });
    assert.deepEqual(bob.last('emote'), { t: 'emote', by: 0, id: 'laugh' });
    assert.deepEqual(dana.last('emote'), tab.last('emote'));
    await say(room, dana, { t: 'emote', id: 'ahoy' });
    assert.equal(bob.all('emote').length, 4, "and the first tab waits for the second's");

    // Saying hello again doesn't start the wait over.
    await say(room, tab, { t: 'hello', token: token('dana') });
    await say(room, tab, { t: 'emote', id: 'ahoy' });
    assert.equal(bob.all('emote').length, 4);
    assert.equal(tab.last('state').you, 0);

    // Nor does dropping every socket for a new one.
    await drop(room, dana);
    await drop(room, tab);
    const back = await join(room, 'dana');
    await say(room, back, { t: 'emote', id: 'ahoy' });
    assert.equal(bob.all('emote').length, 4);
    room.clock += EMOTE_MS;
    await say(room, back, { t: 'emote', id: 'ahoy' });
    assert.equal(bob.all('emote').length, 5);
    assert.deepEqual(back.last('emote'), { t: 'emote', by: 0, id: 'ahoy' });
  });

  test('a room woken from hibernation still knows when a seat last sent an emote', async () => {
    const { dana, bob } = await playing(room);
    const tab = await join(room, 'dana');
    await say(room, dana, { t: 'emote', id: 'ahoy' });
    assert.equal(room.state.data.get('room').emoted, undefined, 'nothing of it is stored with the room');
    assert.ok(!JSON.stringify(room.state.data.get('room')).includes('ahoy'));

    const woken = newRoom(room.state);
    woken.clock = room.clock + EMOTE_MS - 100;
    await say(woken, dana, { t: 'emote', id: 'laugh' });
    assert.deepEqual(bob.all('emote').map((m) => m.id), ['ahoy'], 'still inside the wait');
    await say(woken, dana, { t: 'hello', token: token('dana') });
    await say(woken, dana, { t: 'emote', id: 'laugh' });
    await say(woken, tab, { t: 'emote', id: 'laugh' });
    assert.deepEqual(bob.all('emote').map((m) => m.id), ['ahoy'], 'and neither hello again nor a second tab is a way out of it');
    await say(woken, bob, { t: 'emote', id: 'shot' });
    assert.deepEqual(dana.last('emote'), { t: 'emote', by: 1, id: 'shot' }, 'and it still knows who sits where');

    woken.clock += 100;
    await say(woken, dana, { t: 'emote', id: 'laugh' });
    assert.deepEqual(bob.all('emote').map((m) => m.id), ['ahoy', 'shot', 'laugh']);
    assert.equal(woken.roomState(), 'playing');
  });

  test('an idle room is deleted, but not while someone is connected', async () => {
    const dana = await join(room, 'dana');
    assert.equal(room.state.alarm, NOW + EXPIRE_MS);
    room.clock = room.state.alarm;
    await room.alarm();
    assert.equal(room.roomState(), 'placing', 'someone is still here');
    assert.ok(room.state.alarm > room.clock, 'so it looks again later');

    await drop(room, dana);
    room.clock += EXPIRE_MS;
    await room.alarm();
    assert.equal(room.roomState(), 'absent');
    assert.equal(room.state.data.size, 0);
    const late = new FakeSocket();
    room.connect(late);
    await say(room, late, { t: 'hello', token: token('late') });
    assert.equal(late.closedWith, 4004, 'a socket left over from the deleted room is closed');
  });

  test('an alarm that goes off early leaves a room in use alone', async () => {
    await join(room, 'dana');
    room.clock += 1000;
    await room.alarm();
    assert.equal(room.roomState(), 'placing');
    assert.equal(room.state.alarm, NOW + EXPIRE_MS);
  });
});

describe('the room machine', () => {
  test('names only states it has, and gives each message the states it may come in', () => {
    const states = Object.keys(ROOM_MOVES);
    assert.deepEqual(states, ['absent', 'placing', 'playing', 'over']);
    for (const to of Object.values(ROOM_MOVES).flat()) assert.ok(states.includes(to), to);
    assert.deepEqual(Object.keys(ROOM_MESSAGES).sort(), ['again', 'emote', 'fire', 'hello', 'leave', 'lift', 'place']);
    for (const [type, list] of Object.entries(ROOM_MESSAGES)) {
      for (const s of list) assert.ok(states.includes(s) && s !== 'absent', `${type}: ${s}`);
    }
  });

  test('refuses a move the table does not list, and changes nothing', async () => {
    const errors = mock.method(console, 'error', () => {});
    try {
      const room = await openRoom();
      const before = structuredClone(room.room);
      assert.equal(room.roomState(), 'placing');
      assert.equal(room.go('over', 0), false);
      assert.equal(room.go('placing'), false);
      assert.deepEqual(room.room, before);
      assert.equal(errors.mock.calls.length, 2);
    } finally {
      errors.mock.restore();
    }
  });

  test('reads its state from the room as stored', async () => {
    const room = await openRoom();
    await playing(room);
    const stored = room.state.data.get('room');
    assert.deepEqual(Object.keys(stored).sort(),
      ['boards', 'code', 'createdAt', 'first', 'games', 'left', 'phase', 'seats', 'touchedAt', 'turn', 'winner']);
    assert.equal(stored.phase, 'playing');
    const woken = newRoom(room.state);
    assert.equal(woken.roomState(), 'absent', 'nothing is known until the room is loaded');
    await woken.load();
    assert.equal(woken.roomState(), 'playing');
  });
});

// ---- HTTP routes ----

function fakeD1() {
  const db = new DatabaseSync(':memory:');
  const migrations = new URL('../migrations/', import.meta.url);
  for (const file of readdirSync(migrations).sort()) db.exec(readFileSync(new URL(file, migrations), 'utf8'));
  const statement = (sql, params = []) => ({
    bind: (...values) => statement(sql, values),
    first: async (column) => {
      const row = db.prepare(sql).get(...params);
      return row ? (column ? row[column] : row) : null;
    },
    run: async () => { db.prepare(sql).run(...params); return { success: true }; },
  });
  return { prepare: (sql) => statement(sql) };
}

function fakeNamespace() {
  const rooms = new Map();
  return {
    rooms,
    forwarded: [],
    idFromName: (name) => name,
    get(id) {
      if (!rooms.has(id)) rooms.set(id, newRoom());
      const room = rooms.get(id);
      return {
        fetch: async (input, init) => {
          const request = input instanceof Request ? input : new Request(input, init);
          if (request.headers.get('Upgrade') === 'websocket') {
            this.forwarded.push(id);
            return new Response('upgraded');
          }
          return room.fetch(request);
        },
      };
    },
  };
}

describe('routes', () => {
  let env;
  beforeEach(() => {
    env = { DB: fakeD1(), FOGBOUND_ROOMS: fakeNamespace(), ALLOWED_ORIGINS: ORIGIN, IP_SALT: 'salt' };
  });

  const call = (method, path, { origin = ORIGIN, headers = {} } = {}) => handleFogbound(
    new Request(`https://leaderboard.test${path}`, {
      method, headers: { ...(origin ? { Origin: origin } : {}), 'CF-Connecting-IP': '203.0.113.9', ...headers },
    }),
    env,
    NOW,
  );

  test('a new room gets a code that can be looked up', async () => {
    const response = await call('POST', '/v1/fogbound/rooms');
    assert.equal(response.status, 201);
    assert.equal(response.headers.get('Access-Control-Allow-Origin'), ORIGIN);
    const { code } = await response.json();
    assert.match(code, /^[A-HJKMNP-Z2-9]{4}$/);
    const info = await call('GET', `/v1/fogbound/rooms/${code}`);
    assert.equal(info.status, 200);
    assert.deepEqual(await info.json(), { code, phase: 'placing', players: 0, full: false });
  });

  test('unknown and malformed codes are not found', async () => {
    assert.equal((await call('GET', '/v1/fogbound/rooms/ZZZZ')).status, 404);
    assert.equal((await call('GET', '/v1/fogbound/rooms/zz')).status, 404);
    assert.equal(env.FOGBOUND_ROOMS.rooms.size, 1, 'a malformed code never reaches a room');
    assert.equal((await call('GET', '/v1/fogbound/nope')).status, 404);
    assert.equal((await call('OPTIONS', '/v1/fogbound/rooms')).status, 204);
  });

  test('only the games may start or join rooms', async () => {
    assert.equal((await call('POST', '/v1/fogbound/rooms', { origin: 'https://evil.example' })).status, 403);
    const ws = { headers: { Upgrade: 'websocket' } };
    assert.equal((await call('GET', '/v1/fogbound/rooms/K7QP', { ...ws, origin: 'https://evil.example' })).status, 403);
    assert.equal((await call('GET', '/v1/fogbound/rooms/K7QP', ws)).status, 200);
    assert.deepEqual(env.FOGBOUND_ROOMS.forwarded, ['K7QP']);
  });

  test('one address can only start so many rooms', async () => {
    for (let i = 0; i < 20; i++) assert.equal((await call('POST', '/v1/fogbound/rooms')).status, 201);
    assert.equal((await call('POST', '/v1/fogbound/rooms')).status, 429);
  });

  test('rooms turn away connections past the socket limit, and one that was never made', async () => {
    const room = await openRoom();
    for (let i = 0; i < MAX_SOCKETS; i++) room.connect(new FakeSocket());
    const upgrade = () => new Request('https://fogbound-room/v1/fogbound/rooms/K7QP', { headers: { Upgrade: 'websocket' } });
    assert.equal((await room.fetch(upgrade())).status, 429);
    assert.equal((await newRoom().fetch(upgrade())).status, 404);
  });
});
