// The rules of Fogbound, for fogbound.html (games against the computer) and
// worker/src/fogbound.js (rooms played with a friend): one file, so the two
// always play by the same rules.
//
// Each side hides a fleet on a 10 by 10 grid, then they take turns firing at
// one square of the other's. A ship goes down once every square of it has
// been hit, and the first to sink the whole of the other fleet wins.
//
// No DOM: node:test imports it as it is (worker/test/fogbound.test.js).

const SIZE = 10;

const FOG = {
  SIZE,
  CELLS: SIZE * SIZE,
  // The fleet, biggest first. Messages and saved games name a ship by its
  // place in this list, so new ships go at the end.
  FLEET: [
    { id: 'flagship', name: 'Flagship', size: 5 },
    { id: 'cruiser', name: 'Cruiser', size: 4 },
    { id: 'frigate', name: 'Frigate', size: 3 },
    { id: 'submarine', name: 'Submarine', size: 3 },
    { id: 'cutter', name: 'Cutter', size: 2 },
  ],
  // The emotes two friends in a room can send each other, in the order the
  // page shows them: ahoy, well shot, close one, oh no, ha ha and good game.
  // Each is a drawing the page keeps; a message names one by its id here, so a
  // room passes on nothing else.
  EMOTES: ['ahoy', 'shot', 'close', 'groan', 'laugh', 'gg'],
};

// Squares are numbered row by row from the top left: row * 10 + column. A
// ship is placed as [row, column, across]: its first square, and whether it
// runs across (1) or down (0) from there.

// The squares a ship of this size covers, first square first, or null if
// that isn't a ship lying wholly on the grid.
function fogShipCells(ship, size) {
  if (!Array.isArray(ship) || ship.length !== 3) return null;
  const [row, col, across] = ship;
  if (!Number.isInteger(row) || !Number.isInteger(col) || (across !== 0 && across !== 1)) return null;
  if (row < 0 || col < 0 || (across ? col + size : col + 1) > SIZE || (across ? row + 1 : row + size) > SIZE) return null;
  return Array.from({ length: size }, (_, i) => (across ? row * SIZE + col + i : (row + i) * SIZE + col));
}

// Each ship's squares, in the fleet's order, or null unless these are the
// whole fleet, every ship on the grid and no two sharing a square. Ships may
// lie side by side.
function fogFleetCells(ships) {
  if (!Array.isArray(ships) || ships.length !== FOG.FLEET.length) return null;
  const taken = new Set();
  const fleet = [];
  for (const [index, ship] of ships.entries()) {
    const cells = fogShipCells(ship, FOG.FLEET[index].size);
    if (!cells || cells.some((cell) => taken.has(cell))) return null;
    for (const cell of cells) taken.add(cell);
    fleet.push(cells);
  }
  return fleet;
}

// A fleet laid out at random.
function fogRandomFleet(random = Math.random) {
  for (;;) {
    const ships = [];
    const taken = new Set();
    for (const { size } of FOG.FLEET) {
      // A ship that finds no room in a few hundred tries starts the fleet over.
      for (let tries = 0; tries < 400 && ships.length < FOG.FLEET.length; tries++) {
        const across = random() < 0.5 ? 1 : 0;
        const row = Math.floor(random() * (across ? SIZE : SIZE - size + 1));
        const col = Math.floor(random() * (across ? SIZE - size + 1 : SIZE));
        const cells = fogShipCells([row, col, across], size);
        if (!cells || cells.some((cell) => taken.has(cell))) continue;
        for (const cell of cells) taken.add(cell);
        ships.push([row, col, across]);
        break;
      }
    }
    if (ships.length === FOG.FLEET.length) return ships;
  }
}

// The fleet everyone hunts on one day ('YYYY-MM-DD', a UTC date): a fleet
// laid out at random, from random numbers that come from the date alone, so
// the page and the Worker work out the same one wherever they run. The date
// is hashed to 32 bits (FNV-1a), which seeds the generator (mulberry32). A
// change here, or to how fogRandomFleet lays a fleet out, changes every
// day's fleet, today's included: worker/test/leaderboard.test.js keeps one.
function fogDailyFleet(day) {
  let seed = 0x811c9dc5;
  for (const char of `fogbound ${day}`) seed = Math.imul(seed ^ char.charCodeAt(0), 0x01000193);
  const random = () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  return fogRandomFleet(random);
}
export { fogDailyFleet };

// One side's waters: its fleet, and the squares fired at so far, in order.
// Plain data, so a room or a saved game stores it as it is.
function fogBoard(ships) {
  return { ships: ships.map((ship) => ship.slice(0, 3)), shots: [] };
}

// Fires at a square of a board. Null if that isn't a square, or it was fired
// at before; otherwise what happened: whether it hit, the ship it sank (its
// place in the fleet, or null), and whether the whole fleet is now down.
function fogFire(board, cell) {
  if (!Number.isInteger(cell) || cell < 0 || cell >= FOG.CELLS || board.shots.includes(cell)) return null;
  board.shots.push(cell);
  const fleet = fogFleetCells(board.ships);
  const shot = new Set(board.shots);
  const down = (cells) => cells.every((c) => shot.has(c));
  const index = fleet.findIndex((cells) => cells.includes(cell));
  return { cell, hit: index >= 0, sunk: index >= 0 && down(fleet[index]) ? index : null, lost: fleet.every(down) };
}

// What the other side knows of a board: each shot with whether it hit (1 or
// 0), and the ships sunk, which show whole, as [place in the fleet, row,
// column, across]. Ships still afloat stay hidden.
function fogSeen(board) {
  const fleet = fogFleetCells(board.ships);
  const shot = new Set(board.shots);
  const hull = new Set(fleet.flat());
  return {
    shots: board.shots.map((cell) => [cell, hull.has(cell) ? 1 : 0]),
    sunk: fleet.flatMap((cells, index) => (cells.every((c) => shot.has(c)) ? [[index, ...board.ships[index]]] : [])),
  };
}

// A square's name on the chart: its column's letter, then its row's number.
function fogCellName(cell) {
  return `${'ABCDEFGHIJ'[cell % SIZE]}${Math.floor(cell / SIZE) + 1}`;
}

// ---------- A hunt's shot list ----------
// What each shot at a fleet found, in the order they were fired, and nothing
// of where: 0 for open water, 1 for a hit, and 2 + n for the hit that sank
// ship n (its place in FOG.FLEET). It gives away none of where the fleet
// lies, so a day's hunt can be shared while everyone else is still hunting
// the same fleet. The page draws it and puts it in a link, and the share
// Worker (share/src/hunt.js) draws a card from that link.

// The shot list of a fleet sunk by these squares, fired at in this order.
// Null unless they sink the whole fleet, with the last of them and no sooner.
function fogShotList(ships, shots) {
  if (!fogFleetCells(ships) || !Array.isArray(shots)) return null;
  const waters = fogBoard(ships);
  const list = [];
  let done = false;
  for (const cell of shots) {
    const shot = done ? null : fogFire(waters, cell);
    if (!shot) return null;
    list.push(shot.sunk !== null ? 2 + shot.sunk : shot.hit ? 1 : 0);
    done = shot.lost;
  }
  return done ? list : null;
}

// Whether a list is the shot list of a hunt that could have happened, on
// some fleet: no more shots than there are squares, every ship sunk once,
// the last ship by the last shot, and each ship going down only once enough
// hits had landed for every square of it, and of the ships sunk before it,
// to have been hit. That's all a list has to keep to: whatever order of
// hits, misses and sinkings passes, some hunt of some fleet gives it. So a
// link's code is checked without knowing the fleet, or a single square.
function fogShotListOk(list) {
  if (!Array.isArray(list) || list.length > FOG.CELLS) return false;
  const sunk = new Set();
  let hits = 0, owed = 0;   // the hits that sank nothing so far, and how many of those the ships sunk so far took
  for (const [index, mark] of list.entries()) {
    if (mark === 0) continue;
    if (mark === 1) { hits += 1; continue; }
    const ship = Number.isInteger(mark) ? FOG.FLEET[mark - 2] : null;
    if (!ship || sunk.has(mark)) return false;
    sunk.add(mark);
    owed += ship.size - 1;
    if (owed > hits) return false;
    if (sunk.size === FOG.FLEET.length) return index === list.length - 1 && owed === hits;
  }
  return false;
}

// A shot list as a short code of letters and digits, for a link: two shots
// to a character, the first of them times 8 plus the second, with 7 in the
// second's place when a list of odd length has run out. A first shot is
// never 7, so 56 characters cover every pair.
const SHOT_CODE = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123';
function fogShotListCode(list) {
  let code = '';
  for (let i = 0; i < list.length; i += 2) code += SHOT_CODE[list[i] * 8 + (i + 1 < list.length ? list[i + 1] : 7)];
  return code;
}

// The shot list a code stands for, or null unless it's the code of one a
// hunt could give (fogShotListOk). Each list has the one code: a 7 anywhere
// but the very end is no shot, so no other spelling passes.
function fogCodeShotList(code) {
  if (typeof code !== 'string' || code.length > FOG.CELLS / 2) return null;
  const list = [];
  for (const char of code) {
    const pair = SHOT_CODE.indexOf(char);
    if (pair < 0) return null;
    list.push(pair >> 3, pair & 7);
  }
  if (list.at(-1) === 7) list.pop();
  return fogShotListOk(list) ? list : null;
}
export { fogCodeShotList, fogShotList, fogShotListCode, fogShotListOk };

export { FOG, fogBoard, fogCellName, fogFire, fogFleetCells, fogRandomFleet, fogSeen, fogShipCells };
