// What a packed painting is, and how many can be shared: for Wet Paint's page
// (wet-paint.html), which packs and opens them, and for the Workers that keep
// the ones people share (worker/src/paintings.js) and make their link previews
// (share/src/app.js). See "Modules" in AGENTS.md.
//
// A packed painting is a file: a mark, how long its heading is (both four
// bytes, the lowest first), the heading (JSON), then each channel of each of
// the six textures, gzipped. The page's pack() says how.

export const MARK = 0x544e5057; // WPNT
export const TEXTURES = 6;
const MOST_HEADING = 8192;      // bytes
const MOST_CELLS = 700_000;     // a computer's board has about 300,000

// Links someone can have up at once: a handful, or a lot more if they're signed in.
export const FEW = 5;
export const MANY = 50;
export const MOST_PAINT = 4_000_000;    // bytes: a crowded board is about 1.7 million
export const MOST_PICTURE = 300_000;    // WhatsApp shows no picture bigger than this
export const PICTURE = [1200, 630];     // its size, as link previews have it
// A shared painting's code: twelve characters nobody can guess, from the alphabet of every code here.
export const PAINTING_ID = /^[A-HJKMNP-Z2-9]{12}$/;

const between = (n, lo, hi) => typeof n === 'number' && n >= lo && n <= hi;
const whole = (n) => Number.isInteger(n) && between(n, 16, 2048);

// Reads the heading of a packed painting, given its bytes: {it, start, length},
// with what it says, where the rest begins, and how many bytes that comes to
// once it's unpacked. Null if it isn't one. Files come from strangers, so
// nothing in one is taken on trust, least of all how big it says it is.
export function readHeading(bytes) {
  try {
    const first = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const long = first.getUint32(4, true);
    if (first.getUint32(0, true) !== MARK || long > MOST_HEADING || 8 + long > bytes.length) return null;
    const start = 8 + long;
    const it = JSON.parse(new TextDecoder().decode(bytes.subarray(8, start)));
    const { v, size, W, H, ranges, alive, drying } = it;
    const right =
      v === 1 && whole(W) && whole(H) && W * H <= MOST_CELLS &&
      Array.isArray(size) && size.length === 2 && size.every((s) => between(s, 4, 80)) && size[0] * size[1] < 900 &&
      Array.isArray(ranges) && ranges.length === TEXTURES * 4 && ranges.every(([lo, hi]) => between(lo, -1e4, 1e4) && between(hi, lo, 1e4)) &&
      Number.isFinite(alive) && Number.isFinite(drying);
    return right ? { it, start, length: ranges.filter(([lo, hi]) => hi > lo).length * W * H * 2 } : null;
  } catch {
    return null;
  }
}
