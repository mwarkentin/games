"""A fake of Fogbound rooms (worker/src/fogbound.js) for game tests.

fogbound.html reads the server's URL from ?rooms=, so tests point it at
https://leaderboard.test: page.route answers its HTTP requests and
page.route_web_socket stands in for the room's WebSocket. The fake runs a
room the way the real one does (two seats, fleets, turns, shots, another
game, leaving), so two pages can play each other through it. The real room
is tested in worker/test/fogbound.test.js.

A test with one page plays the other side itself, with friend(): a player
with no page, whose hello(), place(), fire(), emote() and the rest act on the
room as that player's messages would. friend(admiral=...) is who they command
as; a room with `admirals` off says nothing of anyone's, as one from before
admirals does.

Emotes go to both players, as the real room sends them, but a seat needn't
wait between two here: the real room's wait is tested with the room, and a
test's timing shouldn't decide what a page is sent. To test a page whose
emote never comes back, hold "emote".

For testing what a page does while the room isn't answering:

- `hold` names the message types the room sets aside instead of acting on;
  release() acts on them, in order, and stops holding (or clear `held` first,
  for messages that never arrived).
- `holding_http` sets aside the HTTP requests, until release_http().
- drop() cuts the sockets that are open, as a connection that drops does.
"""

from __future__ import annotations

import json
import re
import time
from urllib.parse import urlparse

from playwright.sync_api import Page, Route, WebSocketRoute

from fake_leaderboard import API

ROOM_PATH = re.compile(r"^/v1/fogbound/rooms/([^/]+)$")
# The fleet's sizes, as FOG.FLEET in js/fogbound/core.js.
FLEET = (5, 4, 3, 3, 2)
# Two fleets that share no square: ROWS across the top left (A1-E1, A2-D2,
# A3-C3, A4-C4, A5-B5) and COLUMNS down the top right (J1-J5, I1-I4, H1-H3,
# G1-G3, F1-F2). Nothing of either lies below row 5.
ROWS = [[0, 0, 1], [1, 0, 1], [2, 0, 1], [3, 0, 1], [4, 0, 1]]
COLUMNS = [[0, 9, 0], [0, 8, 0], [0, 7, 0], [0, 6, 0], [0, 5, 0]]
# The admirals, as FOG_ADMIRALS in js/fogbound/admirals.js, in its order.
ADMIRALS = (
    "vane",
    "pomfret",
    "ironjaw",
    "pearl",
    "emberhand",
    "frostlantern",
    "barnacle",
    "hollow",
    "gullwright",
    "plumduff",
    "gup",
    "gloam",
    "kettle",
    "mackerel",
    "vainglory",
    "rustbeard",
    "driftwood",
    "seaglass",
    "brackish",
    "maelstrom",
)
# The emotes a room passes on, as FOG.EMOTES in js/fogbound/core.js.
EMOTES = ("ahoy", "shot", "close", "groan", "laugh", "gg")


def ship_cells(ship: list[int], size: int) -> list[int]:
    """The squares a ship covers: [row, column, across] and its size."""
    row, col, across = ship
    return [row * 10 + col + i if across else (row + i) * 10 + col for i in range(size)]


def fleet_cells(ships: list[list[int]]) -> list[list[int]]:
    return [ship_cells(ship, size) for ship, size in zip(ships, FLEET)]


def squares(ships: list[list[int]]) -> list[int]:
    """Every square of a fleet, ship by ship."""
    return [cell for cells in fleet_cells(ships) for cell in cells]


class Friend:
    """A player with no page: what they do reaches the room as their messages would."""

    def __init__(self, room: FakeFogboundRoom, token: str, admiral: str | None = None):
        self.room = room
        self.conn = {"ws": None, "token": None, "open": True}
        self.token = token
        self.admiral = admiral
        room.sockets.append(self.conn)

    def say(self, message: dict) -> None:
        self.room.process(self.conn, message)

    def hello(self) -> Friend:
        self.conn["open"] = True
        self.say({"t": "hello", "token": self.token, "admiral": self.admiral})
        return self

    def place(self, ships: list[list[int]] = COLUMNS) -> None:
        self.say({"t": "place", "ships": ships})

    def fire(self, cell: int) -> None:
        self.say({"t": "fire", "cell": cell})

    def again(self) -> None:
        self.say({"t": "again"})

    def emote(self, emote_id: str) -> None:
        self.say({"t": "emote", "id": emote_id})

    def leave(self) -> None:
        self.say({"t": "leave"})

    def drop(self) -> None:
        """Goes offline, keeping the seat."""
        self.conn["open"] = False
        self.room.send_states()


class FakeFogboundRoom:
    def __init__(self, code: str = "K7QP", exists: bool = True, first: int = 0, admirals: bool = True):
        self.code = code
        self.rooms = {code} if exists else set()
        self.admirals = admirals  # whether the room keeps who each player commands as
        self.phase = "placing"
        self.seats: list[dict | None] = [None, None]  # {token, fleet, admiral}
        self.boards: list[dict] | None = None  # {ships, shots} for each seat
        self.turn: int | None = None
        self.first: int | None = first  # who fires first: the first to join, unless a test says
        self.winner: int | None = None
        self.left: int | None = None
        self.games = 0
        self.sockets: list[dict] = []  # {ws, token, open}
        self.received: list[dict] = []  # every message from a page
        self.hold: set[str] = set()  # message types set aside
        self.held: list[tuple[dict, dict]] = []
        self.requests: list[tuple[str, str]] = []  # (method, path) of every HTTP request
        self.holding_http = False
        self.held_http: list[Route] = []

    def route(self, page: Page) -> None:
        page.route(f"{API}/**", self.handle_http)
        page.route_web_socket(re.compile(r"^wss://leaderboard\.test/v1/fogbound/rooms/"), self.handle_ws)

    def friend(self, token: str = "friend-token-0123456789", admiral: str | None = None) -> Friend:
        return Friend(self, token, admiral)

    # ---- HTTP ----

    def handle_http(self, route: Route) -> None:
        self.requests.append((route.request.method, urlparse(route.request.url).path))
        if self.holding_http:
            self.held_http.append(route)
        else:
            self.answer_http(route)

    def answer_http(self, route: Route) -> None:
        request = route.request
        path = urlparse(request.url).path

        def reply(status: int, body: dict) -> None:
            headers = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}
            route.fulfill(status=status, headers=headers, body=json.dumps(body))

        found = ROOM_PATH.match(path)
        if path == "/v1/fogbound/rooms" and request.method == "POST":
            self.rooms.add(self.code)
            reply(201, {"code": self.code})
        elif found and request.method == "GET" and found[1] in self.rooms:
            players = sum(1 for seat in self.seats if seat)
            reply(200, {"code": found[1], "phase": self.phase, "players": players, "full": players == 2})
        elif found and request.method == "GET":
            reply(404, {"error": "unknown room"})
        else:
            reply(404, {"error": "not found"})

    def wait_for_http(self, page: Page, count: int = 1, timeout_ms: int = 5000) -> None:
        """Wait until `count` HTTP requests are being held."""
        deadline = time.monotonic() + timeout_ms / 1000
        while len(self.held_http) < count:
            assert time.monotonic() < deadline, f"only {len(self.held_http)} of {count} requests arrived"
            page.wait_for_timeout(20)  # lets Playwright hand the route over

    def release_http(self) -> None:
        self.holding_http = False
        while self.held_http:
            self.answer_http(self.held_http.pop(0))

    # ---- WebSocket ----

    def handle_ws(self, ws: WebSocketRoute) -> None:
        conn = {"ws": ws, "token": None, "open": True}
        self.sockets.append(conn)
        ws.on_message(lambda message: self.on_message(conn, message))
        ws.on_close(lambda code, reason: self.on_close(conn))

    def drop(self) -> None:
        """Cuts every page's socket, as a connection that drops does. Call it from
        the test, not from a handler: closing waits for the page."""
        for conn in self.open_sockets():
            if conn["ws"]:
                conn["open"] = False
                conn["ws"].close(code=1001, reason="connection lost")
        self.send_states()

    def on_close(self, conn: dict) -> None:
        if conn["open"]:
            conn["open"] = False
            self.send_states()

    def open_sockets(self) -> list[dict]:
        return [c for c in self.sockets if c["open"]]

    def seat_of(self, conn: dict) -> int | None:
        for seat, taken in enumerate(self.seats):
            if taken and conn["token"] and taken["token"] == conn["token"]:
                return seat
        return None

    def online(self) -> set[int]:
        return {s for s in (self.seat_of(c) for c in self.open_sockets()) if s is not None}

    def seen(self, board: dict) -> dict:
        """What the other side knows of a board, as fogSeen gives it."""
        fleet = fleet_cells(board["ships"])
        hull = {cell for cells in fleet for cell in cells}
        return {
            "shots": [[cell, 1 if cell in hull else 0] for cell in board["shots"]],
            "sunk": [
                [index, *board["ships"][index]]
                for index, cells in enumerate(fleet)
                if all(cell in board["shots"] for cell in cells)
            ],
        }

    def snapshot(self, conn: dict) -> dict:
        you = self.seat_of(conn)
        online = self.online()
        mine = self.boards[you] if self.boards and you is not None else None
        theirs = self.boards[1 - you] if self.boards and you is not None else None
        return {
            "t": "state",
            "code": self.code,
            "phase": self.phase,
            "you": you,
            "seats": [
                {
                    "taken": bool(seat),
                    "online": i in online,
                    "ready": bool(seat and (self.boards or seat["fleet"])),
                    **({"admiral": seat["admiral"] if seat else None} if self.admirals else {}),
                }
                for i, seat in enumerate(self.seats)
            ],
            "turn": self.turn,
            "first": self.first,
            "winner": self.winner,
            "left": self.left,
            "games": self.games,
            "fleet": mine["ships"] if mine else (self.seats[you]["fleet"] if you is not None else None),
            "incoming": mine["shots"] if mine else [],
            "outgoing": self.seen(theirs) if theirs else {"shots": [], "sunk": []},
            "reveal": theirs["ships"] if theirs and self.phase == "over" else None,
        }

    def send(self, conn: dict, message: dict) -> None:
        if conn["open"] and conn["ws"]:
            conn["ws"].send(json.dumps(message))

    def send_states(self) -> None:
        for conn in self.open_sockets():
            self.send(conn, self.snapshot(conn))

    def broadcast(self, message: dict) -> None:
        for conn in self.open_sockets():
            self.send(conn, message)

    def messages(self, kind: str) -> list[dict]:
        return [m for m in self.received if m.get("t") == kind]

    def on_message(self, conn: dict, text) -> None:
        message = json.loads(text)
        self.received.append(message)
        if message.get("t") in self.hold:
            self.held.append((conn, message))
        else:
            self.process(conn, message)

    def wait_for(self, page: Page, kind: str, count: int = 1, timeout_ms: int = 5000) -> list[dict]:
        """Wait until `count` messages of a kind have arrived from pages, and give them back."""
        deadline = time.monotonic() + timeout_ms / 1000
        while len(self.messages(kind)) < count:
            assert time.monotonic() < deadline, f"only {len(self.messages(kind))} of {count} {kind} messages arrived"
            page.wait_for_timeout(20)  # lets Playwright hand the message over
        return self.messages(kind)

    def release(self) -> None:
        """Acts on the messages set aside, in order, and stops holding."""
        self.hold = set()
        while self.held:
            self.process(*self.held.pop(0))

    def end(self, winner: int, left: int | None = None) -> None:
        self.phase, self.turn, self.winner, self.left = "over", None, winner, left
        self.games += 1

    def reset(self) -> None:
        """Another game: both fleets come off the grid, and the loser fires first."""
        for seat in self.seats:
            if seat:
                seat["fleet"] = None
        self.first = None if self.winner is None else 1 - self.winner
        self.phase, self.boards, self.turn, self.winner, self.left = "placing", None, None, None, None

    def process(self, conn: dict, message: dict) -> None:
        kind = message.get("t")
        seat = self.seat_of(conn)
        if kind == "hello":
            conn["token"] = message["token"]
            seat = self.seat_of(conn)
            if seat is None and self.phase == "placing" and None in self.seats:
                seat = self.seats.index(None)
                self.seats[seat] = {"token": message["token"], "fleet": None, "admiral": None}
            if seat is None:
                conn["token"] = None
                error = (
                    "This room already has two players."
                    if all(self.seats)
                    else "That game has ended. Ask your friend to set up another, then join again."
                )
                self.send(conn, {"t": "error", "error": error, "full": True})
                return
            # One the room doesn't know counts as none, and none leaves the seat's as it was.
            if message.get("admiral") in ADMIRALS:
                self.seats[seat]["admiral"] = message["admiral"]
            self.send_states()
        elif kind == "leave":
            if seat is not None:
                if self.phase == "playing":
                    self.end(1 - seat, left=seat)
                self.seats[seat] = None
                if self.phase == "over" and not any(self.seats):
                    self.reset()
                    self.first = None
            conn["open"] = False
            conn["token"] = None
            self.send_states()
        elif kind == "place" and self.phase == "placing" and seat is not None:
            self.seats[seat]["fleet"] = message["ships"]
            if all(s and s["fleet"] for s in self.seats):
                self.phase = "playing"
                self.boards = [{"ships": s["fleet"], "shots": []} for s in self.seats]
                self.first = 0 if self.first is None else self.first
                self.turn = self.first
            self.send_states()
        elif kind == "lift" and self.phase == "placing" and seat is not None:
            self.seats[seat]["fleet"] = None
            self.send_states()
        elif kind == "fire" and self.phase == "playing" and seat is not None and seat == self.turn:
            board = self.boards[1 - seat]
            cell = message["cell"]
            if cell in board["shots"]:
                return
            board["shots"].append(cell)
            fleet = fleet_cells(board["ships"])
            index = next((i for i, cells in enumerate(fleet) if cell in cells), None)
            sunk = index is not None and all(c in board["shots"] for c in fleet[index])
            lost = all(c in board["shots"] for cells in fleet for c in cells)
            if lost:
                self.end(seat)
            else:
                self.turn = 1 - seat
            self.broadcast(
                {
                    "t": "shot",
                    "by": seat,
                    "cell": cell,
                    "hit": index is not None,
                    "sunk": [index, *board["ships"][index]] if sunk else None,
                    "turn": self.turn,
                    "winner": self.winner,
                }
            )
            if lost:
                self.send_states()
        elif kind == "again" and self.phase == "over" and seat is not None:
            self.reset()
            self.send_states()
        elif kind == "emote" and seat is not None and all(self.seats) and message.get("id") in EMOTES:
            # To both players, the sender too, and nothing about the game changes.
            for other in self.open_sockets():
                if self.seat_of(other) is not None:
                    self.send(other, {"t": "emote", "by": seat, "id": message["id"]})
