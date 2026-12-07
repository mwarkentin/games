// Fogbound rooms: games of Fogbound between two friends, for fogbound.html.
// Each room is a Durable Object holding both fleets, with the two players
// connected over WebSockets. src/index.js exports the FogboundRoom class and
// sends /v1/fogbound/ requests here; tests import this module directly.
//
//   POST /v1/fogbound/rooms          start a room, returns its four-character code
//   GET  /v1/fogbound/rooms/<code>   look a room up, or, as a WebSocket, join it
//
// The room keeps both fleets and answers every shot; a page is only ever told
// its own fleet, what its shots found and the ships it has sunk, so nobody
// can read the other fleet out of their browser. Games against the computer
// run the same rules in the page: both import them from js/fogbound/core.js.
//
// Each player commands as an admiral of their choosing, one of
// js/fogbound/admirals.js, which the room passes on to the other player.
//
// There's no clock: a game waits as long as it takes for whoever's turn it
// is, and a player who drops off takes their seat back with the token their
// page keeps.
//
// The two can send each other emotes, a fixed set of drawings the page keeps
// (FOG.EMOTES names them): the room only passes on which one, never text.

import { fogAdmiral } from '../../js/fogbound/admirals.js';
import { FOG, fogBoard, fogFire, fogFleetCells, fogSeen } from '../../js/fogbound/core.js';
import { CODE, HttpError, corsHeaders, hashIp, json, randomCode, rateLimit } from './leaderboard.js';

export { FOG, fogBoard, fogFire, fogFleetCells, fogSeen };

const HOUR = 60 * 60 * 1000;
export const EXPIRE_MS = 6 * HOUR;  // a room nobody has used for this long is deleted
export const MAX_SOCKETS = 8;        // two players, with room for a page that's reconnecting
const MAX_MESSAGE = 512;
// Messages that save the room (hello, a fleet, another game): a few at once,
// then this many a second, per socket. Shots pace themselves, turn by turn.
const PACE_BURST = 5;
const PACE_PER_S = 2;
// Emotes: one from a seat every this long, and the rest are dropped. The page
// holds its button back as long (EMOTE_MS in fogbound.html).
export const EMOTE_MS = 1500;
const TOKEN = /^[A-Za-z0-9-]{16,64}$/;
const CLOSING = 2;

// The states a room can be in, and the moves it may make from each (see
// "State machines" in AGENTS.md). FogboundRoom.roomState() reads which one
// it's in from what's stored, and FogboundRoom.go() makes every move.
//
//   absent   no room: never made, or deleted once nobody had used it for EXPIRE_MS
//   placing  up to two players are here, each arranging a fleet
//   playing  both fleets are set, and the players take turns firing
//   over     a fleet has gone down, or a player gave the game up by leaving
export const ROOM_MOVES = {
  absent: ['placing'],
  placing: ['playing', 'absent'],
  playing: ['over', 'absent'],
  over: ['placing', 'absent'],
};

// The messages a room takes in each state. What else a message needs (a
// seat, the turn, a square not fired at) is checked where it's handled.
const ANY = ['placing', 'playing', 'over'];
export const ROOM_MESSAGES = {
  hello: ANY,
  leave: ANY,
  place: ['placing'],
  lift: ['placing'],
  fire: ['playing'],
  again: ['over'],
  emote: ANY,
};

const roomStub = (env, code) => env.FOGBOUND_ROOMS.get(env.FOGBOUND_ROOMS.idFromName(code));

// One room. Its state is a single storage value, saved whenever it changes,
// so a room woken from hibernation picks up exactly where it was; a socket's
// attachment holds its player's token, and when it last sent an emote. The
// alarm deletes a room once it's been idle long enough.
export class FogboundRoom {
  constructor(state, env) {
    this.state = state;
    this.env = env;
    this.room = undefined;
    this.alarmAt = null;
    this.gone = new WeakSet();
    this.paces = new WeakMap();
    this.emoted = [-Infinity, -Infinity];   // when each seat last sent an emote, since waking (see emote)
    this.now = () => Date.now();
    this.random = Math.random;
  }

  async load() {
    if (this.room === undefined) this.room = (await this.state.storage.get('room')) ?? null;
    return this.room;
  }

  // Which of ROOM_MOVES' states the room is in, read from what's stored.
  roomState() {
    return this.room ? this.room.phase : 'absent';
  }

  is(...states) {
    return states.includes(this.roomState());
  }

  // Makes one of the moves in ROOM_MOVES, and nothing else: every change of
  // state goes through here. Any other move is a bug, refused with an error in
  // the log. The caller saves.
  //   go('placing', code)       a new room
  //   go('placing')             another game: both fleets come off the grid
  //   go('playing')             both fleets are set: whoever lost the last game
  //                             fires first, or either of them in a room's first
  //   go('over', winner, left)  `left` is the seat that gave the game up, if one did
  //   go('absent')
  go(to, ...args) {
    const from = this.roomState();
    if (!ROOM_MOVES[from]?.includes(to)) {
      console.error({ fogbound: 'no such move', from, to });
      return false;
    }
    const now = this.now();
    const room = this.room;
    if (to === 'absent') {
      this.room = null;
    } else if (from === 'absent') {
      this.room = {
        code: args[0], createdAt: now, touchedAt: now, phase: 'placing', seats: [null, null],
        boards: null, turn: null, first: null, winner: null, left: null, games: 0,
      };
    } else if (to === 'placing') {
      for (const seat of room.seats) if (seat) seat.fleet = null;
      // The loser fires first next time. If they've gone, whoever takes their seat does.
      Object.assign(room, { phase: 'placing', boards: null, turn: null, first: 1 - room.winner, winner: null, left: null });
    } else if (to === 'playing') {
      const first = room.first ?? (this.random() < 0.5 ? 0 : 1);
      Object.assign(room, { phase: 'playing', boards: room.seats.map((seat) => fogBoard(seat.fleet)), turn: first, first });
    } else {
      const [winner, left = null] = args;
      Object.assign(room, { phase: 'over', turn: null, winner, left, games: room.games + 1 });
    }
    return true;
  }

  // Whether the room takes a message of this type in the state it's in (ROOM_MESSAGES).
  takes(type) {
    return typeof type === 'string' && Object.hasOwn(ROOM_MESSAGES, type) && ROOM_MESSAGES[type].includes(this.roomState());
  }

  // When the alarm should go off: the idle check, EXPIRE_MS after the room
  // was last used and never in the past, so with people still connected it
  // looks again in an hour.
  deadline() {
    return Math.max(this.room.touchedAt + EXPIRE_MS, this.now() + HOUR);
  }

  async save() {
    this.room.touchedAt = this.now();
    await this.state.storage.put('room', this.room);
    await this.schedule();
  }

  async fetch(request) {
    const room = await this.load();
    const url = new URL(request.url);
    if (request.headers.get('Upgrade') === 'websocket') {
      if (!room) return new Response('unknown room', { status: 404 });
      if (this.sockets().length >= MAX_SOCKETS) return new Response('room is full', { status: 429 });
      const [client, server] = Object.values(new WebSocketPair());
      this.connect(server);
      return new Response(null, { status: 101, webSocket: client });
    }
    if (url.pathname === '/create' && request.method === 'POST') {
      return new Response(null, { status: (await this.create(await request.text())) ? 201 : 409 });
    }
    if (url.pathname === '/info') return room ? Response.json(this.info()) : new Response(null, { status: 404 });
    return new Response(null, { status: 404 });
  }

  // Claims this room for a new code, unless someone is using it: it was used
  // in the last EXPIRE_MS, or someone is still connected to it.
  async create(code) {
    const room = await this.load();
    if (room && (this.now() - room.touchedAt < EXPIRE_MS || this.sockets().length)) return false;
    if (room) this.go('absent');
    this.go('placing', code);
    await this.save();
    return true;
  }

  info() {
    const { code, phase, seats } = this.room;
    const players = seats.filter(Boolean).length;
    return { code, phase, players, full: players === seats.length };
  }

  connect(ws) {
    this.state.acceptWebSocket(ws);
    ws.serializeAttachment({ token: null });
  }

  // Connected sockets. One whose close is being handled can still be listed.
  sockets() {
    return this.state.getWebSockets().filter((ws) => !this.gone.has(ws) && !(ws.readyState >= CLOSING));
  }

  seatOf(ws) {
    const token = ws.deserializeAttachment()?.token ?? null;
    const seat = token ? this.room.seats.findIndex((s) => s && s.token === token) : -1;
    return seat < 0 ? null : seat;
  }

  onlineSeats() {
    return new Set(this.sockets().map((ws) => this.seatOf(ws)).filter((seat) => seat !== null));
  }

  send(ws, message) {
    try { ws.send(JSON.stringify(message)); } catch { /* it's going away */ }
  }

  broadcast(message) {
    for (const ws of this.sockets()) this.send(ws, message);
  }

  // The room as one socket's player may see it: their own fleet and what has
  // been fired at it, and of the other fleet only what their shots found
  // (fogSeen), until the game is over and it shows whole. Tokens never leave.
  snapshot(ws) {
    const room = this.room;
    const you = this.seatOf(ws);
    const online = this.onlineSeats();
    const mine = you !== null && room.boards ? room.boards[you] : null;
    const theirs = you !== null && room.boards ? room.boards[1 - you] : null;
    return {
      t: 'state', code: room.code, phase: room.phase, you,
      seats: room.seats.map((seat, i) => ({
        taken: Boolean(seat), online: online.has(i), ready: Boolean(seat && (room.boards || seat.fleet)),
        admiral: (seat && seat.admiral) || null,
      })),
      turn: room.turn, first: room.first, winner: room.winner, left: room.left, games: room.games,
      fleet: mine ? mine.ships : (you !== null && room.seats[you].fleet) || null,
      incoming: mine ? mine.shots : [],
      outgoing: theirs ? fogSeen(theirs) : { shots: [], sunk: [] },
      reveal: theirs && room.phase === 'over' ? theirs.ships : null,
    };
  }

  sendStates() {
    for (const ws of this.sockets()) this.send(ws, this.snapshot(ws));
  }

  // Whether ws may send another message that saves the room (PACE_BURST).
  paced(ws) {
    const now = this.now(), [left, at] = this.paces.get(ws) ?? [PACE_BURST, now];
    const have = Math.min(PACE_BURST, left + ((now - at) * PACE_PER_S) / 1000);
    if (have < 1) return false;
    this.paces.set(ws, [have - 1, now]);
    return true;
  }

  async webSocketMessage(ws, data) {
    if (typeof data !== 'string' || data.length > MAX_MESSAGE) return;
    let message;
    try { message = JSON.parse(data); } catch { return; }
    if (!message || typeof message !== 'object') return;
    const room = await this.load();
    if (!room) { try { ws.close(4004, 'unknown room'); } catch { /* already closed */ } return; }
    if (!this.takes(message.t)) return;
    const seat = this.seatOf(ws);
    switch (message.t) {
      case 'hello': return this.paced(ws) ? this.hello(ws, message) : undefined;
      case 'leave': return this.leave(ws);
      case 'place': {
        // A player's fleet is set: once both are, the game begins.
        if (seat === null || !this.paced(ws)) return;
        if (!fogFleetCells(message.ships)) return this.send(ws, { t: 'error', error: "That fleet doesn't fit the grid." });
        room.seats[seat].fleet = message.ships.map((ship) => ship.slice(0, 3));
        if (room.seats.every((s) => s && s.fleet)) this.go('playing');
        await this.save();
        return this.sendStates();
      }
      case 'lift':
        // A player takes their fleet back to move it, while the other still arranges theirs.
        if (seat === null || !room.seats[seat].fleet || !this.paced(ws)) return;
        room.seats[seat].fleet = null;
        await this.save();
        return this.sendStates();
      case 'fire': {
        if (seat === null || room.turn !== seat) return;
        const board = room.boards[1 - seat];
        const shot = fogFire(board, message.cell);
        if (!shot) return;
        if (shot.lost) this.go('over', seat);
        else room.turn = 1 - seat;
        await this.save();
        this.broadcast({
          t: 'shot', by: seat, cell: shot.cell, hit: shot.hit,
          sunk: shot.sunk === null ? null : [shot.sunk, ...board.ships[shot.sunk]],
          turn: room.turn, winner: room.winner,
        });
        // The game is over: each side now sees the other's whole fleet.
        if (shot.lost) this.sendStates();
        return;
      }
      case 'again':
        // Either player sets up the next game; the other joins it when they're ready.
        if (seat === null || !this.paced(ws)) return;
        this.go('placing');
        await this.save();
        return this.sendStates();
      case 'emote': return this.emote(ws, seat, message.id);
      default:
    }
  }

  // An emote for the other player: one of FOG.EMOTES, drawings the page
  // keeps, so nothing anyone typed passes through here. It needs a seat and
  // someone in the other, goes to both players (the sender's page shows it
  // once it's back), is never stored and changes nothing about the game. A
  // seat gets one every EMOTE_MS, and anything else is dropped without a word.
  // When a seat last sent one is in its sockets' attachments, which a room
  // woken from hibernation still has, and in a field too, so a player who
  // drops a socket for a new one hasn't got round the wait.
  emote(ws, seat, id) {
    if (seat === null || !this.room.seats.every(Boolean) || !FOG.EMOTES.includes(id)) return;
    const now = this.now();
    const seated = this.sockets().filter((s) => this.seatOf(s) !== null);
    const kept = seated.filter((s) => this.seatOf(s) === seat).map((s) => s.deserializeAttachment()?.emoted ?? -Infinity);
    if (now - Math.max(this.emoted[seat], ...kept) < EMOTE_MS) return;
    this.emoted[seat] = now;
    ws.serializeAttachment({ ...ws.deserializeAttachment(), emoted: now });
    for (const s of seated) this.send(s, { t: 'emote', by: seat, id });
  }

  // Takes a seat, or takes one back with the same token. A room has two
  // seats, and a game under way or just finished keeps both for its players:
  // a newcomer gets a free one only while fleets are being arranged.
  //
  // It says which admiral the player commands as, by id. One the room
  // doesn't know (a page older or newer than this Worker, or nonsense)
  // counts as none, and the other page picks someone to show instead; a
  // hello with none leaves the seat's admiral as it was.
  async hello(ws, message) {
    const room = this.room;
    if (typeof message.token !== 'string' || !TOKEN.test(message.token)) return this.send(ws, { t: 'error', error: 'Bad token.' });
    // One socket is one person: it can't take a second seat with another token.
    const was = ws.deserializeAttachment()?.token;
    if (was && was !== message.token) return this.send(ws, { t: 'error', error: 'Bad token.' });
    let seat = room.seats.findIndex((s) => s && s.token === message.token);
    if (seat < 0 && this.is('placing')) {
      seat = room.seats.indexOf(null);
      if (seat >= 0) room.seats[seat] = { token: message.token, fleet: null, admiral: null };
    }
    if (seat < 0) {
      // No seat: both are taken, or a finished game is waiting for whoever
      // stayed to set up the next one.
      const error = room.seats.every(Boolean) ? 'This room already has two players.'
        : 'That game has ended. Ask your friend to set up another, then join again.';
      this.send(ws, { t: 'error', error, full: true });
      try { ws.close(4003, 'room is full'); } catch { /* already closed */ }
      return this.closed(ws);
    }
    const admiral = typeof message.admiral === 'string' ? fogAdmiral(message.admiral) : null;
    if (admiral) room.seats[seat].admiral = admiral.id;
    // The token joins whatever else the attachment holds (see emote).
    ws.serializeAttachment({ ...ws.deserializeAttachment(), token: message.token });
    await this.save();
    return this.sendStates();
  }

  // A player leaves for good, and their seat is free again. Leaving a game
  // gives it up: the other player wins it.
  async leave(ws) {
    const room = this.room;
    const seat = this.seatOf(ws);
    ws.serializeAttachment({ token: null });
    if (seat !== null) {
      if (this.is('playing')) this.go('over', 1 - seat, seat);
      room.seats[seat] = null;
      // With nobody left, the finished game is cleared away for whoever comes next.
      if (this.is('over') && room.seats.every((s) => !s)) {
        this.go('placing');
        room.first = null;
      }
      await this.save();
    }
    try { ws.close(1000, 'left'); } catch { /* already closed */ }
    return this.closed(ws);
  }

  async schedule() {
    const at = this.deadline();
    if (at === this.alarmAt) return;
    this.alarmAt = at;
    await this.state.storage.setAlarm(at);
  }

  // The idle check. A room nobody has used for EXPIRE_MS is deleted, unless
  // someone is still connected, which counts as using it: then, as when it
  // has been used since the alarm was set, it looks again later.
  async alarm() {
    this.alarmAt = null;
    const room = await this.load();
    if (!room) return;
    if (this.now() >= room.touchedAt + EXPIRE_MS && !this.sockets().length) {
      await this.state.storage.deleteAll();
      this.go('absent');
      return;
    }
    return this.schedule();
  }

  async webSocketClose(ws) {
    try { ws.close(1000, 'bye'); } catch { /* already closed */ }
    return this.closed(ws);
  }

  async webSocketError(ws) {
    return this.closed(ws);
  }

  // Someone's connection ended. Their seat is kept, and the game waits for
  // them; whoever's still here sees that they've gone.
  async closed(ws) {
    if (this.gone.has(ws)) return;
    this.gone.add(ws);
    const room = await this.load();
    if (!room) return;
    return this.sendStates();
  }
}

// Routes /v1/fogbound/ requests, from src/index.js.
export async function handleFogbound(request, env, now = Date.now()) {
  const url = new URL(request.url);
  const cors = corsHeaders(request, env);
  const allowedOrigin = Boolean(cors['Access-Control-Allow-Origin']);
  const roomPath = url.pathname.match(/^\/v1\/fogbound\/rooms\/([^/]+)$/);
  try {
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    if (url.pathname === '/v1/fogbound/rooms' && request.method === 'POST') {
      if (!allowedOrigin) throw new HttpError(403, 'origin not allowed');
      // New rooms count against the same limit per address as War's.
      await rateLimit(env.DB, 'room', await hashIp(request, env.IP_SALT), now);
      for (let attempt = 0; attempt < 8; attempt++) {
        const code = randomCode(4);
        const created = await roomStub(env, code).fetch('https://fogbound-room/create', { method: 'POST', body: code });
        if (created.status === 201) return json({ code }, 201, cors);
      }
      throw new HttpError(503, 'could not pick a free room code, try again');
    }
    if (roomPath && request.method === 'GET') {
      const code = roomPath[1];
      if (!CODE.test(code)) throw new HttpError(404, 'unknown room');
      if (request.headers.get('Upgrade') === 'websocket') {
        if (!allowedOrigin) throw new HttpError(403, 'origin not allowed');
        return roomStub(env, code).fetch(request);
      }
      const info = await roomStub(env, code).fetch('https://fogbound-room/info');
      if (info.status !== 200) throw new HttpError(404, 'unknown room');
      return json(await info.json(), 200, cors);
    }
    return json({ error: 'not found' }, 404, cors);
  } catch (error) {
    if (error instanceof HttpError) return json({ error: error.message }, error.status, cors);
    throw error;
  }
}
