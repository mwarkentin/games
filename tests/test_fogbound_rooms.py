"""Fogbound with a friend, against a fake of the room (tests/fake_fogbound_room.py).

One page plays, and the test plays the friend through the fake (friend()),
apart from one test where two pages play each other. Tests that make the fake
answer 4xx, or fail requests, skip the `errors` fixture, because the browser
logs those as console errors.
"""

from __future__ import annotations

import json
import re
import time

from playwright.sync_api import Locator, Page, expect

from fake_fogbound_room import COLUMNS, ROWS, FakeFogboundRoom, Friend, squares
from fake_leaderboard import API

STATE = "window.__fog.state()"
CORS = {"Access-Control-Allow-Origin": "*", "Content-Type": "application/json"}


def html(page: Page) -> Locator:
    return page.locator("html")


def theirs(page: Page, cell: int) -> Locator:
    return page.locator(f'#targetBoard .cell[data-cell="{cell}"]')


def mine(page: Page, cell: int) -> Locator:
    return page.locator(f'#fleetBoard .cell[data-cell="{cell}"]')


def state(page: Page) -> dict:
    return page.evaluate(STATE)


def stored(page: Page, key: str):
    return json.loads(page.evaluate("key => localStorage.getItem(key)", key) or "null")


def open_fog(page: Page, site_url: str, fake: FakeFogboundRoom, query: str = "") -> None:
    fake.route(page)
    page.goto(f"{site_url}/fogbound?rooms={API}{query}#debug")


def start_room(page: Page) -> None:
    page.click("#newRoomBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(page.locator("#invite")).to_be_visible()
    page.click("#inviteDone")


def join_room(page: Page, code: str = "k7qp") -> None:
    page.fill("#codeInput", code)
    page.click("#joinBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")


def ready(page: Page, ships: list[list[int]] = ROWS) -> None:
    page.evaluate("ships => window.__fog.place(ships)", ships)
    page.click("#readyBtn")


def fire(page: Page, cell: int) -> None:
    """Fires at a square with a mouse, where one click fires, once it's your turn."""
    expect(html(page)).to_have_attribute("data-turn", "mine")
    theirs(page, cell).click()
    page.wait_for_function(f"{STATE}.outgoing[{cell}] !== 0")


def battle(page: Page, site_url: str, fake: FakeFogboundRoom) -> Friend:
    """A battle under way: the page started the room, has ROWS and fires first;
    the friend the test plays has COLUMNS."""
    open_fog(page, site_url, fake)
    start_room(page)
    friend = fake.friend().hello()
    friend.place()
    ready(page)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    return friend


def sink_them(page: Page, friend: Friend) -> None:
    """The page sinks the friend's whole fleet, the friend missing in between."""
    targets = squares(COLUMNS)
    for i, cell in enumerate(targets):
        fire(page, cell)
        if i < len(targets) - 1:
            friend.fire(50 + i)
    expect(html(page)).to_have_attribute("data-screen", "over")


def test_start_a_room_invite_a_friend_and_begin(page: Page, context, site_url, errors):
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    fake = FakeFogboundRoom()
    open_fog(page, site_url, fake)
    expect(page.locator("#friends")).to_be_visible()
    page.click("#newRoomBtn")
    expect(html(page)).to_have_attribute("data-session", "room")
    expect(html(page)).to_have_attribute("data-conn", "open")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    # The room opens on its invite: the code, and the link to send.
    expect(html(page)).to_have_attribute("data-overlay", "invite")
    expect(page.locator("#inviteCode")).to_have_text("K7QP")
    assert fake.requests == [("POST", "/v1/fogbound/rooms")]
    assert len(fake.wait_for(page, "hello")[0]["token"]) >= 16
    assert page.url.split("#")[0].endswith("room=K7QP")  # a reload comes back to it
    page.click("#inviteLinkBtn")
    expect(page.locator("#shareNote")).to_have_text("Link copied.")
    link = page.evaluate("navigator.clipboard.readText()")
    assert link.endswith("room=K7QP") and "/fogbound?" in link and "#" not in link
    page.click("#inviteDone")
    expect(html(page)).to_have_attribute("data-overlay", "none")

    expect(page.locator("#roomBtn")).to_have_text("K7QP")
    expect(page.locator("#says")).to_contain_text("Waiting for a friend to join room K7QP.")
    page.click("#roomBtn")  # the invite again, whenever it's wanted
    expect(page.locator("#invite")).to_be_visible()
    page.keyboard.press("Escape")

    friend = fake.friend().hello()
    expect(page.locator("#says")).not_to_contain_text("Waiting for a friend")
    friend.place()
    expect(page.locator("#says")).to_contain_text("Your friend is ready.")
    expect(page.locator("#readyBtn")).to_have_text("Ready")
    ready(page)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(page.locator("#turnTag")).to_have_text("Your turn")
    expect(page.locator("#theirTitle")).to_have_text("Your friend's waters")
    assert fake.messages("place") == [{"t": "place", "ships": ROWS}]
    assert errors == []


def test_join_with_a_code_and_sink_their_fleet(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = fake.friend().hello()
    friend.place()
    open_fog(page, site_url, fake)
    join_room(page)  # typed in small letters
    assert fake.requests == [("GET", "/v1/fogbound/rooms/K7QP")]
    expect(html(page)).to_have_attribute("data-overlay", "none")  # no invite for the one invited
    expect(page.locator("#says")).to_contain_text("Your friend is ready.")
    assert state(page)["you"] == 1
    ready(page)

    # Whoever started the room fires first.
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "theirs")
    expect(page.locator("#turnTag")).to_have_text("Friend's turn")
    expect(page.locator("#says")).to_have_text("Waiting for your friend's shot.")
    theirs(page, 9).click()  # not your turn: aims, and no more
    expect(theirs(page, 9)).to_have_class("cell aim")
    friend.fire(99)
    expect(mine(page, 99)).to_have_class("cell miss fresh")
    expect(page.locator("#says")).to_have_text("Your friend fired at J10 and missed.")

    targets = squares(COLUMNS)
    for i, cell in enumerate(targets):
        fire(page, cell)
        if i == 0:
            expect(page.locator("#says")).to_have_text("J1: a hit!")
            expect(theirs(page, 9)).to_have_class("cell hit fresh")
        if i == 4:
            expect(page.locator("#says")).to_have_text("J5: you sank their Flagship!")
            expect(page.locator("#targetBoard .cell.sunk")).to_have_count(5)
        if i < len(targets) - 1:
            expect(html(page)).to_have_attribute("data-turn", "theirs")
            friend.fire(50 + i)

    expect(html(page)).to_have_attribute("data-screen", "ending")
    expect(html(page)).to_have_attribute("data-screen", "over")
    expect(html(page)).to_have_attribute("data-turn", "none")
    expect(page.locator("#turnTag")).to_have_text("You won!")
    expect(page.locator("#says")).to_have_text("You sank the whole fleet in 17 shots.")
    expect(page.locator("#targetBoard .cell.sunk")).to_have_count(17)
    expect(page.locator("#quitBtn")).to_have_text("Leave room")
    assert stored(page, "fogbound.stats")["friend"] == {"won": 1, "lost": 0, "best": None}
    assert [m["cell"] for m in fake.messages("fire")] == targets
    assert errors == []


def test_their_shots_land_on_your_waters_until_your_fleet_is_sunk(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    for i, cell in enumerate(squares(ROWS)):
        fire(page, 50 + i)
        expect(theirs(page, 50 + i)).to_have_class("cell miss fresh")
        friend.fire(cell)
        if i == 0:
            expect(mine(page, 0)).to_have_class("cell ship hit fresh")
            expect(page.locator("#says")).to_have_text("Your friend fired at A1 and hit your Flagship.")
        if i == 4:
            expect(page.locator("#says")).to_have_text("Your friend fired at E1 and sank your Flagship.")
            expect(page.locator("#fleetBoard .cell.sunk")).to_have_count(5)

    expect(html(page)).to_have_attribute("data-screen", "over")
    expect(page.locator("#turnTag")).to_have_text("You lost")
    expect(page.locator("#says")).to_have_text("Your friend sank your fleet. The ships you missed are showing now.")
    expect(page.locator("#targetBoard .cell.ghost")).to_have_count(17)
    expect(page.locator("#fleetBoard .cell.sunk")).to_have_count(17)
    assert stored(page, "fogbound.stats")["friend"] == {"won": 0, "lost": 1, "best": None}

    # Leaving a finished game frees the seat.
    page.click("#quitBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(html(page)).to_have_attribute("data-session", "none")
    expect(html(page)).to_have_attribute("data-conn", "off")
    fake.wait_for(page, "leave")
    assert fake.seats[0] is None and "room=" not in page.url
    expect(page.locator("#inviteNote")).to_have_text("Against friends: won 0, lost 1.")
    assert errors == []


def test_another_game_starts_clean_and_the_loser_fires_first(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    sink_them(page, friend)
    page.click("#againBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(page.locator("#turnTag")).to_have_text("Arrange your fleet")
    expect(page.locator("#targetBoard .cell.hit, #targetBoard .cell.miss, #targetBoard .cell.ship")).to_have_count(0)
    expect(page.locator("#shuffleBtn")).to_be_visible()  # your ships are yours to move again
    assert len(fake.messages("again")) == 1

    friend.place(ROWS)
    ready(page, COLUMNS)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "theirs")
    expect(page.locator("#fleetBoard .cell.hit, #fleetBoard .cell.miss")).to_have_count(0)
    friend.fire(9)
    expect(mine(page, 9)).to_have_class("cell ship hit fresh")
    fire(page, 0)
    expect(theirs(page, 0)).to_have_class("cell hit fresh")
    expect(html(page)).to_have_attribute("data-turn", "theirs")
    assert errors == []


def test_the_result_stays_up_while_your_friend_sets_up_the_next_game(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    sink_them(page, friend)
    expect(page.locator("#overNote")).to_be_hidden()

    friend.again()
    expect(page.locator("#overNote")).to_have_text("Your friend is setting up the next game.")
    expect(html(page)).to_have_attribute("data-screen", "over")
    expect(page.locator("#turnTag")).to_have_text("You won!")
    expect(page.locator("#targetBoard .cell.sunk")).to_have_count(17)  # the charts as the game ended
    expect(page.locator("#fleetBoard .cell.miss")).to_have_count(16)
    friend.place(ROWS)

    # Play again goes straight to the game they set up: nothing to ask the room for.
    page.click("#againBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(page.locator("#says")).to_contain_text("Your friend is ready.")
    expect(page.locator("#targetBoard .cell.hit, #targetBoard .cell.ship")).to_have_count(0)
    ready(page, COLUMNS)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "theirs")  # they lost the last one
    assert fake.messages("again") == []
    assert errors == []


def test_set_your_fleet_then_change_your_mind(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    open_fog(page, site_url, fake)
    start_room(page)
    ready(page)
    expect(page.locator("#says")).to_have_text("Fleet set. Waiting for a friend to join.")
    expect(page.locator("#liftBtn")).to_be_visible()
    expect(page.locator("#shuffleBtn")).to_be_hidden()
    expect(page.locator("#readyBtn")).to_be_hidden()
    fake.friend().hello()
    expect(page.locator("#says")).to_have_text("Fleet set. Waiting for your friend to finish theirs.")
    page.keyboard.press("s")  # a fleet that's set stays put
    assert state(page)["fleet"] == ROWS and state(page)["ready"] is True

    page.click("#liftBtn")
    expect(page.locator("#shuffleBtn")).to_be_visible()
    expect(page.locator("#says")).to_contain_text("Drag it to move it, tap it to turn it.")
    assert fake.seats[0]["fleet"] is None and state(page)["fleet"] == ROWS
    page.keyboard.press("s")
    assert state(page)["fleet"] != ROWS
    assert errors == []


def test_says_when_your_friend_is_offline(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    expect(page.locator("#connNote")).to_be_hidden()
    friend.drop()
    expect(page.locator("#connNote")).to_have_text("Your friend is offline. The game will wait for them.")
    fire(page, 9)  # your shot still goes through
    expect(html(page)).to_have_attribute("data-turn", "theirs")
    friend.hello()
    expect(page.locator("#connNote")).to_be_hidden()
    friend.fire(99)
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert errors == []


def watch_conn(page: Page) -> None:
    """Notes each state the connection moves to, with what the page showed then
    (window.connSeen), so a test needn't catch the second it spends reconnecting."""
    page.evaluate("""() => {
      window.connSeen = [];
      new MutationObserver(() => window.connSeen.push({
        conn: document.documentElement.dataset.conn,
        note: document.getElementById('connNote').textContent,
        fire: !document.getElementById('fireBtn').disabled,
      })).observe(document.documentElement, { attributes: true, attributeFilter: ['data-conn'] });
    }""")


def test_a_dropped_connection_comes_back_to_the_game_as_it_stands(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    fire(page, 9)
    expect(html(page)).to_have_attribute("data-turn", "theirs")

    watch_conn(page)
    fake.drop()
    friend.fire(0)  # lands while the page is away
    hellos = fake.wait_for(page, "hello", 2)
    assert hellos[0]["token"] == hellos[1]["token"]  # back in the same seat
    expect(html(page)).to_have_attribute("data-conn", "open")
    expect(page.locator("#connNote")).to_be_hidden()
    expect(mine(page, 0)).to_have_class(re.compile(r"\bhit\b"))
    expect(theirs(page, 9)).to_have_class(re.compile(r"\bhit\b"))
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert state(page)["shots"] == 1 and state(page)["incoming"] == [0]
    seen = page.evaluate("window.connSeen")
    assert [s["conn"] for s in seen] == ["retrying", "open"]
    assert seen[0]["note"] == "Reconnecting…"

    # While it's away the room can't hear a shot, so there's none to fire, even aimed and on your turn.
    page.keyboard.press("ArrowDown")
    expect(page.locator("#fireBtn")).to_have_text("Fire at J2")
    expect(page.locator("#fireBtn")).to_be_enabled()
    page.evaluate("window.connSeen = []")
    fake.drop()
    fake.wait_for(page, "hello", 3)
    expect(html(page)).to_have_attribute("data-conn", "open")
    seen = page.evaluate("window.connSeen")
    assert seen[0] == {"conn": "retrying", "note": "Reconnecting…", "fire": False}
    expect(page.locator("#fireBtn")).to_be_enabled()
    page.click("#fireBtn")
    page.wait_for_function(f"{STATE}.outgoing[19] !== 0")
    assert state(page)["shots"] == 2 and fake.messages("fire")[-1] == {"t": "fire", "cell": 19}
    assert errors == []


def test_a_shot_on_its_way_isnt_handed_back_for_a_second(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    fake.hold = {"fire"}  # the room is slow to answer
    theirs(page, 50).click()
    expect(html(page)).to_have_attribute("data-turn", "sent")
    expect(page.locator("#turnTag")).to_have_text("Firing…")
    expect(page.locator("#fireBtn")).to_have_text("Firing…")
    fake.wait_for(page, "fire")

    # The room says how things stand for another reason, the shot still not played:
    # it's your turn as far as the room knows, and the page mustn't fire again.
    friend.drop()
    expect(page.locator("#connNote")).to_be_visible()
    theirs(page, 51).click()
    expect(theirs(page, 51)).to_have_class("cell aim")
    page.keyboard.press("Enter")
    expect(html(page)).to_have_attribute("data-turn", "sent")
    page.wait_for_timeout(200)
    assert [m["cell"] for m in fake.messages("fire")] == [50]

    fake.release()
    expect(theirs(page, 50)).to_have_class("cell miss fresh")
    expect(html(page)).to_have_attribute("data-turn", "theirs")
    assert state(page)["shots"] == 1
    assert errors == []


def test_what_the_room_says_next_waits_behind_a_shot_in_the_air(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    page.evaluate("window.__fog.flight(400)")
    # Stop the page's timers: a shot stays in the air until the test moves time on.
    page.clock.install()
    page.clock.pause_at(page.evaluate("Date.now() + 1000"))

    def waiting(count: int) -> None:
        """Until that many of the room's messages are waiting their turn."""
        deadline = time.monotonic() + 5
        while state(page)["queued"] < count:
            assert time.monotonic() < deadline, state(page)
            page.wait_for_timeout(20)

    # The room answers your shot, and it's in the air. Before it lands your
    # friend fires back, and then drops off: both wait for it.
    theirs(page, 50).click()
    expect(html(page)).to_have_attribute("data-flight", "out")
    friend.fire(0)
    friend.drop()
    waiting(2)
    expect(html(page)).to_have_attribute("data-turn", "sent")
    expect(theirs(page, 50)).to_have_class("cell")
    expect(mine(page, 0)).to_have_class("cell ship")
    expect(page.locator("#connNote")).to_be_hidden()

    # Yours lands, then theirs is in the air, and only when that's landed does the page say they've gone.
    page.clock.run_for(400)
    expect(theirs(page, 50)).to_have_class("cell miss fresh")
    expect(html(page)).to_have_attribute("data-flight", "in")
    expect(html(page)).to_have_attribute("data-turn", "theirs")
    expect(mine(page, 0)).to_have_class("cell ship")
    expect(page.locator("#connNote")).to_be_hidden()

    page.clock.run_for(400)
    expect(html(page)).to_have_attribute("data-flight", "none")
    expect(mine(page, 0)).to_have_class("cell ship hit fresh")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(page.locator("#connNote")).to_be_visible()
    assert state(page)["queued"] == 0 and state(page)["incoming"] == [0]
    assert errors == []


def test_a_shot_lost_with_the_connection_can_be_fired_again(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    battle(page, site_url, fake)
    fake.hold = {"fire"}
    theirs(page, 50).click()
    expect(html(page)).to_have_attribute("data-turn", "sent")
    fake.wait_for(page, "fire")
    fake.held.clear()  # it never reached the room
    fake.hold = set()

    fake.drop()
    fake.wait_for(page, "hello", 2)  # it's back, on a new socket
    expect(html(page)).to_have_attribute("data-conn", "open")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert state(page)["shots"] == 0
    fire(page, 50)
    expect(theirs(page, 50)).to_have_class("cell miss fresh")
    expect(html(page)).to_have_attribute("data-turn", "theirs")
    assert errors == []


def test_losing_touch_for_good_goes_back_to_the_menu_with_the_code_ready(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    battle(page, site_url, fake)
    page.clock.install()  # the waits between tries are the test's to skip
    fake.hold = {"hello"}  # the room has stopped answering
    for attempt in range(7):
        fake.drop()
        if attempt < 6:
            page.clock.fast_forward(9000)
            fake.wait_for(page, "hello", attempt + 2)
            expect(html(page)).to_have_attribute("data-screen", "battle")  # still trying

    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(html(page)).to_have_attribute("data-session", "none")
    expect(html(page)).to_have_attribute("data-conn", "off")
    expect(page.locator("#friendsNote")).to_have_text("Lost touch with the room. Check your connection and join again.")
    expect(page.locator("#codeInput")).to_have_value("K7QP")
    assert fake.messages("leave") == [] and fake.seats[0] is not None  # the seat is kept

    # The room answers again, and Join takes the seat back mid-battle.
    fake.held.clear()
    fake.hold = set()
    page.click("#joinBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert state(page)["you"] == 0
    assert errors == []


def test_leaving_mid_battle_asks_twice_and_gives_the_game_up(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    battle(page, site_url, fake)
    page.click("#menuBtn")
    expect(page.locator("#pause")).to_be_visible()
    expect(page.locator("#inviteBtn")).to_be_visible()
    expect(page.locator("#leaveBtn")).to_have_text("Leave room")
    page.click("#leaveBtn")
    expect(page.locator("#leaveBtn")).to_have_text("Yes, give up and leave")
    expect(page.locator("#leaveNote")).to_have_text("Leaving now gives this game to your friend.")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    page.click("#resumeBtn")
    page.click("#menuBtn")
    expect(page.locator("#leaveBtn")).to_have_text("Leave room")  # it asks afresh each time
    assert fake.messages("leave") == []

    page.click("#leaveBtn")
    page.click("#leaveBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(html(page)).to_have_attribute("data-session", "none")
    expect(html(page)).to_have_attribute("data-overlay", "none")
    fake.wait_for(page, "leave")
    assert (fake.phase, fake.winner, fake.left) == ("over", 1, 0)
    assert stored(page, "fogbound.stats")["friend"] == {"won": 0, "lost": 1, "best": None}
    expect(page.locator("#newRoomBtn")).to_be_enabled()
    assert errors == []


def test_a_friend_who_leaves_gives_you_the_game(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    fire(page, 9)
    friend.leave()
    expect(html(page)).to_have_attribute("data-screen", "over")
    expect(html(page)).to_have_attribute("data-turn", "none")
    expect(page.locator("#turnTag")).to_have_text("You won!")
    expect(page.locator("#says")).to_have_text("Your friend left the game, so it goes to you.")
    expect(page.locator("#overNote")).to_have_text("Your friend has left the room. Play again to wait for someone new.")
    expect(page.locator("#targetBoard .cell.ghost")).to_have_count(17)  # their whole fleet shows, none of it sunk
    expect(theirs(page, 9)).to_have_class("cell ship ghost hit fresh")
    assert stored(page, "fogbound.stats")["friend"] == {"won": 1, "lost": 0, "best": None}

    page.click("#againBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(page.locator("#says")).to_contain_text("Waiting for a friend to join room K7QP.")
    fake.friend("someone-new-0123456789").hello()
    expect(page.locator("#says")).not_to_contain_text("Waiting for a friend")
    assert errors == []


def test_rejoining_after_a_reload_picks_the_battle_up(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    fire(page, 9)
    friend.fire(0)
    expect(html(page)).to_have_attribute("data-turn", "mine")

    fake.route(page)
    page.reload()
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(page.locator("#codeInput")).to_have_value("K7QP")
    expect(page.locator("#inviteNote")).to_have_text("You've been invited to room K7QP. Tap Join to play.")
    page.click("#joinBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-overlay", "none")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(theirs(page, 9)).to_have_class("cell hit")
    expect(mine(page, 0)).to_have_class("cell ship hit")
    assert state(page)["you"] == 0 and state(page)["fleet"] == ROWS
    fire(page, 19)
    expect(html(page)).to_have_attribute("data-turn", "theirs")
    assert errors == []


def test_an_invite_link_arrives_with_its_code_filled_in(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    fake.friend().hello()
    open_fog(page, site_url, fake, "&room=k7qp")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(page.locator("#codeInput")).to_have_value("K7QP")
    expect(page.locator("#inviteNote")).to_have_text("You've been invited to room K7QP. Tap Join to play.")
    page.click("#joinBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(html(page)).to_have_attribute("data-overlay", "none")
    expect(page.locator("#roomBtn")).to_have_text("K7QP")
    assert state(page)["you"] == 1
    assert errors == []


def test_a_room_with_no_seat_for_you_says_why(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    fake.friend("first-friend-0123456789").hello()
    fake.friend("second-friend-0123456789").hello()
    open_fog(page, site_url, fake, "&room=K7QP")
    page.click("#joinBtn")
    expect(page.locator("#friendsNote")).to_have_text("This room already has two players.")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(html(page)).to_have_attribute("data-session", "none")
    expect(html(page)).to_have_attribute("data-conn", "off")
    expect(page.locator("#joinBtn")).to_be_enabled()
    expect(page.locator("#inviteNote")).to_be_hidden()
    assert "room=" not in page.url

    # A game that ended with someone still in the room takes nobody new until they set up another.
    ended = FakeFogboundRoom()
    ended.friend().hello()
    ended.end(0)
    page.unroute_all()
    open_fog(page, site_url, ended)
    page.fill("#codeInput", "K7QP")
    page.click("#joinBtn")
    expect(page.locator("#friendsNote")).to_have_text(
        "That game has ended. Ask your friend to set up another, then join again."
    )
    expect(html(page)).to_have_attribute("data-session", "none")
    assert errors == []


def test_a_code_no_room_has_says_so(page: Page, site_url):
    fake = FakeFogboundRoom(exists=False)
    open_fog(page, site_url, fake)
    page.fill("#codeInput", "zz")
    page.click("#joinBtn")
    expect(page.locator("#friendsNote")).to_have_text("Room codes are four letters and numbers.")
    assert fake.requests == []

    page.fill("#codeInput", "zzzz")
    page.keyboard.press("Enter")
    expect(page.locator("#friendsNote")).to_have_text("No room has the code ZZZZ. Check it with your friend.")
    expect(html(page)).to_have_attribute("data-session", "none")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(page.locator("#joinBtn")).to_be_enabled()
    assert fake.requests == [("GET", "/v1/fogbound/rooms/ZZZZ")] and fake.messages("hello") == []


def test_rooms_out_of_reach_leave_the_computer_to_play(page: Page, site_url):
    fake = FakeFogboundRoom()
    fake.route(page)
    page.route(f"{API}/**", lambda route: route.abort())
    page.goto(f"{site_url}/fogbound?rooms={API}#debug")
    page.click("#newRoomBtn")
    expect(page.locator("#friendsNote")).to_have_text(
        "Can't reach the rooms right now. You can still play the computer."
    )
    expect(html(page)).to_have_attribute("data-session", "none")
    page.fill("#codeInput", "K7QP")
    page.click("#joinBtn")
    expect(page.locator("#friendsNote")).to_have_text(
        "Can't reach the rooms right now. You can still play the computer."
    )
    expect(page.locator("#newRoomBtn")).to_be_enabled()

    # Too many rooms from one place for now.
    page.route(
        f"{API}/v1/fogbound/rooms",
        lambda route: route.fulfill(status=429, headers=CORS, body='{"error":"too many"}'),
    )
    page.click("#newRoomBtn")
    expect(page.locator("#friendsNote")).to_have_text("That's a lot of rooms. Try again in a few minutes.")

    page.click("#newBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(html(page)).to_have_attribute("data-session", "solo")


def test_asking_twice_makes_one_room(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    open_fog(page, site_url, fake)
    page.fill("#codeInput", "K7QP")
    fake.holding_http = True
    page.click("#newRoomBtn")
    fake.wait_for_http(page)
    expect(html(page)).to_have_attribute("data-session", "joining")
    expect(page.locator("#friendsNote")).to_have_text("Starting a room…")
    expect(page.locator("#newRoomBtn")).to_be_disabled()
    expect(page.locator("#joinBtn")).to_be_disabled()
    # Enter in the code box asks to join, with the room still being made: nothing more goes out.
    page.press("#codeInput", "Enter")
    page.wait_for_timeout(200)
    assert fake.requests == [("POST", "/v1/fogbound/rooms")]

    fake.release_http()
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(html(page)).to_have_attribute("data-session", "room")
    assert fake.requests == [("POST", "/v1/fogbound/rooms")]
    assert len(fake.wait_for(page, "hello")) == 1
    assert errors == []


def test_playing_the_computer_while_a_room_is_on_its_way_drops_the_room(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    open_fog(page, site_url, fake)
    fake.holding_http = True
    page.click("#newRoomBtn")
    fake.wait_for_http(page)
    page.evaluate("window.__fog.think(0)")
    page.click("#newBtn")
    expect(html(page)).to_have_attribute("data-session", "solo")
    expect(html(page)).to_have_attribute("data-screen", "placing")

    # The room's code comes back to a page that has moved on.
    fake.release_http()
    page.wait_for_timeout(300)
    expect(html(page)).to_have_attribute("data-session", "solo")
    expect(html(page)).to_have_attribute("data-conn", "off")
    expect(page.locator("#roomBtn")).to_be_hidden()
    assert fake.messages("hello") == [] and "room=" not in page.url
    ready(page)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    fire(page, 12)
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert errors == []


def test_two_players_play_each_other(page: Page, browser, site_url, errors):
    fake = FakeFogboundRoom()
    open_fog(page, site_url, fake)
    start_room(page)

    guest_context = browser.new_context(
        viewport={"width": 375, "height": 740}, has_touch=True, is_mobile=True, service_workers="block"
    )
    guest = guest_context.new_page()
    guest_errors: list[str] = []
    guest.on("console", lambda msg: guest_errors.append(msg.text) if msg.type == "error" else None)
    guest.on("pageerror", lambda exc: guest_errors.append(f"Uncaught: {exc}"))
    open_fog(guest, site_url, fake)
    join_room(guest)
    expect(page.locator("#says")).not_to_contain_text("Waiting for a friend")

    ready(page, ROWS)
    expect(page.locator("#says")).to_have_text("Fleet set. Waiting for your friend to finish theirs.")
    expect(guest.locator("#says")).to_contain_text("Your friend is ready.")
    ready(guest, COLUMNS)
    for player, turn in ((page, "mine"), (guest, "theirs")):
        expect(html(player)).to_have_attribute("data-screen", "battle")
        expect(html(player)).to_have_attribute("data-turn", turn)

    def guest_fires(cell: int) -> None:
        """On a phone: a tap to aim, another to fire."""
        expect(html(guest)).to_have_attribute("data-turn", "mine")
        theirs(guest, cell).tap()
        expect(theirs(guest, cell)).to_have_class("cell aim")
        theirs(guest, cell).tap()
        guest.wait_for_function(f"{STATE}.outgoing[{cell}] !== 0")

    targets = squares(COLUMNS)
    for i, cell in enumerate(targets):
        fire(page, cell)
        if i == 0:
            expect(mine(guest, 9)).to_have_class("cell ship hit fresh")
            expect(guest.locator("#says")).to_have_text("Your friend fired at J1 and hit your Flagship.")
        if i < len(targets) - 1:
            guest_fires(50 + i)
    expect(mine(page, 50)).to_have_class("cell miss")

    expect(html(page)).to_have_attribute("data-screen", "over")
    expect(html(guest)).to_have_attribute("data-screen", "over")
    expect(page.locator("#turnTag")).to_have_text("You won!")
    expect(guest.locator("#turnTag")).to_have_text("You lost")
    expect(guest.locator("#targetBoard .cell.ghost")).to_have_count(17)  # the fleet they never found
    expect(guest.locator("#fleetBoard .cell.sunk")).to_have_count(17)

    # The loser asks for another, and the winner's result stays up until they're ready for it.
    guest.locator("#againBtn").tap()
    expect(html(guest)).to_have_attribute("data-screen", "placing")
    expect(page.locator("#overNote")).to_have_text("Your friend is setting up the next game.")
    page.click("#againBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    assert errors == [] and guest_errors == []
    guest_context.close()
