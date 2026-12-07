"""Fogbound's daily fleet: one fleet a day, hunted once, fewest shots first on the leaderboard.

#debug's window.__fog has three hooks for it: daily() is the day, the hunt as
it's kept and the leaderboard's two machines; day(d) makes it another day, as
?day=<d> does from the start (with #debug only); dailyFleet(d) is a day's
fleet, each ship's squares.

Most tests fix the day, so a new fleet sails at the same time in each, and
pick the hunt up one shot from its end, as the page keeps one, so they don't
each fire twenty shots. Tests that make the fake answer 4xx or 5xx skip the
`errors` fixture, because the browser logs those responses as console errors.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import Locator, Page, expect

from fake_fogbound_room import ROWS
from fake_leaderboard import API, WORKER_URL, FakeLeaderboard, Held, without_worker
from page_changes import repeated_no_op_writes

STATE = "window.__fog.state()"
PHONE = pytest.mark.browser_context_args(has_touch=True, is_mobile=True, viewport={"width": 375, "height": 667})
KEY = "fogbound.daily"  # where the page keeps the day's hunt

# A Wednesday. The test browser's clock is Toronto's, five hours behind UTC in
# January, so the next fleet sails at 7:00 PM.
DAY, NEXT = "2026-01-14", "2026-01-15"
HOUR_MS = 60 * 60 * 1000
DAY_MS = 24 * HOUR_MS
DAY_START = int(datetime(2026, 1, 14, tzinfo=UTC).timestamp() * 1000)
MONDAY = int(datetime(2026, 1, 12, tzinfo=UTC).timestamp() * 1000)
FIRST = int(datetime(2026, 1, 1, tzinfo=UTC).timestamp() * 1000)

FAMILY = [{"code": "K7QP", "name": "Family"}]


def scores_get(request) -> bool:
    return request.method == "GET" and "/v1/scores" in request.url


def scores_post(request) -> bool:
    return request.method == "POST" and request.url.endswith("/v1/scores")


def html(page: Page) -> Locator:
    return page.locator("html")


def theirs(page: Page, cell: int) -> Locator:
    """A square of the waters the fleet is in."""
    return page.locator(f'#targetBoard .cell[data-cell="{cell}"]')


def state(page: Page) -> dict:
    return page.evaluate(STATE)


def stored(page: Page, key: str):
    return json.loads(page.evaluate("key => localStorage.getItem(key)", key) or "null")


def seed(initials: str, shots: int, scope: str = "*") -> dict:
    """A hunt on the fake leaderboard: ranked by 101 less its shots, which its level says outright."""
    return {
        "initials": initials,
        "score": 101 - shots,
        "level": shots,
        "difficulty": "daily",
        "mode": "hunt",
        "scope": scope,
    }


def open_game(page: Page, site_url: str, fake: FakeLeaderboard | Held | None = None, query: str = "", day: str = DAY):
    """Opens the game on `day`, with `fake` for its leaderboard, or with none at all."""
    if fake:
        page.route(f"{API}/**", fake.handle)
        query = f"&leaderboard={API}{query}"
    else:
        without_worker(page, site_url, "fogbound")
    page.goto(f"{site_url}/fogbound?day={day}{query}#debug")
    expect(html(page)).to_have_attribute("data-screen", "menu")


def fleet(page: Page, day: str | None = None) -> list[list[int]]:
    """A day's fleet, each ship's squares: today's unless `day` says."""
    return page.evaluate("day => window.__fog.dailyFleet(day || undefined)", day)


def hull(page: Page, day: str | None = None) -> list[int]:
    """Every square of a day's fleet, ship by ship."""
    return [cell for ship in fleet(page, day) for cell in ship]


def water(page: Page, count: int, day: str | None = None) -> list[int]:
    """The first `count` squares with none of a day's fleet in them."""
    ships = set(hull(page, day))
    return [cell for cell in range(100) if cell not in ships][:count]


def fire(page: Page, cell: int) -> None:
    """Fires at a square with a mouse, where one click fires, once the turn is yours."""
    expect(html(page)).to_have_attribute("data-turn", "mine")
    theirs(page, cell).click()
    page.wait_for_function(f"{STATE}.outgoing[{cell}] !== 0")


def keep(page: Page, shots: list[int], day: str = DAY) -> None:
    """Puts a hunt in the browser's storage, as the page keeps one, and loads the page again."""
    kept = {"v": 1, "day": day, "shots": shots, "entry": None, "initials": ""}
    page.evaluate("([key, kept]) => localStorage.setItem(key, JSON.stringify(kept))", [KEY, kept])
    page.reload()
    expect(html(page)).to_have_attribute("data-screen", "menu")


def sink(page: Page, misses: int = 3) -> list[int]:
    """Sinks today's fleet in 17 shots and `misses` more, and gives back the shots.

    All but the last are a hunt kept from before, which this carries on."""
    shots = water(page, misses) + hull(page)
    keep(page, shots[:-1])
    page.click("#dailyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    fire(page, shots[-1])
    expect(html(page)).to_have_attribute("data-screen", "over", timeout=15000)
    return shots


def a_new_day(page: Page, day: str = NEXT) -> None:
    """Midnight UTC passes with the tab left in the background, and it's looked at again."""
    page.evaluate("day => window.__fog.day(day)", day)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")


def answer(page: Page, held: Held, index: int = 0) -> None:
    """Answers one held request, and waits until the page has had the reply."""
    with page.expect_response(lambda response: response.url.startswith(API)) as reply:
        held.answer(index)
    reply.value.finished()
    page.evaluate("() => new Promise((done) => setTimeout(done, 50))")


def save_as(page: Page, initials: str) -> None:
    page.fill("#lbInitials", initials)
    page.click("#saveBtn")


def test_the_day_is_the_utc_date_and_only_debug_changes_it(page: Page, site_url, errors):
    before = datetime.now(UTC).date().isoformat()
    page.goto(f"{site_url}/fogbound#debug")
    day = page.evaluate("window.__fog.daily().day")
    assert day in (before, datetime.now(UTC).date().isoformat())
    # The fleet comes from the date alone: five ships, the same whenever it's asked for.
    assert fleet(page) == fleet(page, day)
    assert sorted(len(ship) for ship in fleet(page)) == [2, 3, 3, 4, 5]
    assert len(set(hull(page))) == 17

    # Without #debug, ?day= is only something in the address.
    page.goto(f"{site_url}/fogbound?day={DAY}")
    page.click("#dailyBtn")
    theirs(page, 0).click()
    page.wait_for_function("key => localStorage.getItem(key)", arg=KEY)
    assert stored(page, KEY)["day"] in (before, datetime.now(UTC).date().isoformat())
    assert errors == []


def test_todays_fleet_is_on_the_menu(page: Page, site_url, errors):
    open_game(page, site_url)
    expect(page.locator("#daily h2")).to_have_text("Today's fleet")
    expect(page.locator("#dailyBtn")).to_have_text("Hunt today's fleet")
    expect(page.locator("#dailyNote")).to_contain_text("nobody fires back")
    expect(page.locator("#dailyDone")).to_be_hidden()
    assert page.evaluate("window.__fog.daily()") == {"day": DAY, "hunt": None, "save": "none", "board": "closed"}
    expect(html(page)).to_have_attribute("data-save", "none")
    expect(html(page)).to_have_attribute("data-board", "closed")
    assert errors == []


def test_hunt_the_fleet_down_with_no_leaderboard(page: Page, site_url, errors):
    asked = []
    page.on("request", lambda request: asked.append(request.url) if request.url.startswith((API, WORKER_URL)) else None)
    open_game(page, site_url)
    expect(page.locator("#dailyBoardBtn")).to_be_hidden()
    page.evaluate("window.__fog.think(0)")  # were anything to fire back, it would at once
    ships, misses = hull(page), water(page, 4)

    page.click("#dailyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-session", "solo")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(page.locator("#turnTag")).to_have_text("Today's fleet")
    # There are no waters of yours: a count of your shots is where they'd be.
    expect(page.locator("#fleetBoard")).to_be_hidden()
    expect(page.locator("#huntCount")).to_be_visible()
    expect(page.locator("#huntShots")).to_have_text("0")
    expect(page.locator("#huntSunk")).to_have_text("0 of 5 sunk")

    for count, cell in enumerate(misses, 1):
        fire(page, cell)
        expect(html(page)).to_have_attribute("data-turn", "mine")  # every turn is yours
        expect(page.locator("#huntShots")).to_have_text(str(count))
        expect(theirs(page, cell)).to_have_class(re.compile(r"\bmiss\b"))
    for cell in ships[:-1]:
        fire(page, cell)
        expect(theirs(page, cell)).to_have_class(re.compile(r"\bhit\b"))
    assert state(page)["incoming"] == []  # nobody fired back
    assert state(page)["shots"] == 20
    expect(page.locator("#huntSunk")).to_have_text("4 of 5 sunk")

    fire(page, ships[-1])
    expect(html(page)).to_have_attribute("data-screen", "over", timeout=15000)
    expect(page.locator("#turnTag")).to_have_text("Fleet sunk!")
    expect(page.locator("#says")).to_have_text("You sank today's fleet in 21 shots. A new fleet sails at 7:00 PM.")
    expect(page.locator("#huntShots")).to_have_text("21")
    expect(page.locator("#huntSunk")).to_have_text("5 of 5 sunk")
    expect(page.locator("#againBtn")).to_be_hidden()  # a fleet is hunted once
    expect(page.locator("#lbBtn")).to_be_hidden()
    expect(html(page)).to_have_attribute("data-save", "none")
    expect(html(page)).to_have_attribute("data-board", "closed")
    # It's no win over the computer, and no battle to continue.
    assert all(record["won"] == 0 and record["lost"] == 0 for record in state(page)["stats"].values())
    assert stored(page, "fogbound.save") is None
    assert stored(page, KEY) == {"v": 1, "day": DAY, "shots": misses + ships, "entry": None, "initials": ""}

    page.click("#quitBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(page.locator("#dailyResult")).to_have_text("Sunk in 21 shots.")
    assert asked == []
    assert errors == []


def test_a_hunt_is_kept_and_carried_on(page: Page, site_url, errors):
    open_game(page, site_url)
    ships, misses = hull(page), water(page, 2)
    page.click("#dailyBtn")
    for cell in misses + ships[:3]:
        fire(page, cell)
    assert stored(page, KEY) == {"v": 1, "day": DAY, "shots": misses + ships[:3], "entry": None, "initials": ""}

    page.reload()
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(page.locator("#dailyBtn")).to_have_text("Carry on the hunt")
    expect(page.locator("#dailyNote")).to_have_text("5 shots fired so far, and the fleet is still out there.")
    page.click("#dailyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(page.locator("#huntShots")).to_have_text("5")
    assert [cell for cell, seen in enumerate(state(page)["outgoing"]) if seen] == sorted(misses + ships[:3])
    expect(theirs(page, ships[0])).to_have_class(re.compile(r"\bhit\b"))
    expect(theirs(page, misses[0])).to_have_class(re.compile(r"\bmiss\b"))

    # Leaving from the game's own menu keeps it too.
    fire(page, ships[3])
    page.click("#menuBtn")
    expect(page.locator("#leaveNote")).to_contain_text("This hunt is kept")
    page.click("#leaveBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(page.locator("#dailyNote")).to_contain_text("6 shots fired so far")
    assert errors == []


def test_a_hunt_leaves_a_battle_with_the_computer_alone(page: Page, site_url, errors):
    open_game(page, site_url)
    page.evaluate("window.__fog.think(0)")
    page.click("#newBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    page.evaluate("ships => window.__fog.place(ships)", ROWS)
    page.click("#readyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    fire(page, 0)
    page.wait_for_function(f"{STATE}.incoming.length === 1")  # the computer fires back, as ever
    expect(html(page)).to_have_attribute("data-turn", "mine")
    battle = stored(page, "fogbound.save")
    page.click("#menuBtn")
    page.click("#leaveBtn")
    expect(page.locator("#continueBtn")).to_be_visible()

    miss = water(page, 1)[0]
    page.click("#dailyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    assert state(page)["incoming"] == []
    fire(page, miss)
    assert stored(page, "fogbound.save") == battle  # the battle is where it was left
    page.click("#menuBtn")
    page.click("#leaveBtn")

    page.click("#continueBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(page.locator("#fleetBoard")).to_be_visible()
    expect(page.locator("#huntCount")).to_be_hidden()
    expect(page.locator("#theirTitle")).to_have_text("The computer's waters")
    assert len(state(page)["incoming"]) == 1
    fire(page, 1)
    page.wait_for_function(f"{STATE}.incoming.length === 2")
    assert stored(page, KEY)["shots"] == [miss]  # and so is the hunt
    assert errors == []


def test_a_sunk_fleet_is_not_hunted_again(page: Page, site_url, errors):
    open_game(page, site_url)
    sink(page, misses=2)
    page.click("#quitBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    for _ in range(2):  # at once, and when the page is next opened
        expect(page.locator("#dailyBtn")).to_be_hidden()
        expect(page.locator("#dailyResult")).to_have_text("Sunk in 19 shots.")
        expect(page.locator("#dailyNote")).to_have_text("A new fleet sails at 7:00 PM.")
        # Its chart: every ship, and the two shots that found open water.
        expect(page.locator("#dailyChart .cell.hit")).to_have_count(17)
        expect(page.locator("#dailyChart .cell.miss")).to_have_count(2)
        page.reload()
        expect(html(page)).to_have_attribute("data-screen", "menu")
    # Even a click that reached the button would start nothing.
    page.evaluate("document.getElementById('dailyBtn').click()")
    assert state(page)["screen"] == "menu" and state(page)["session"] == "none"
    assert len(stored(page, KEY)["shots"]) == 19
    assert errors == []


def test_a_new_day_brings_a_new_fleet(page: Page, site_url, errors):
    open_game(page, site_url)
    assert fleet(page, DAY) != fleet(page, NEXT)
    sink(page)
    page.click("#quitBtn")
    expect(page.locator("#dailyBtn")).to_be_hidden()

    a_new_day(page)
    expect(page.locator("#dailyBtn")).to_have_text("Hunt today's fleet")
    expect(page.locator("#dailyDone")).to_be_hidden()
    assert stored(page, KEY) is None  # yesterday's hunt is dropped
    assert page.evaluate("window.__fog.daily()") == {"day": NEXT, "hunt": None, "save": "none", "board": "closed"}

    # The new day's fleet is the one in the water: a square only it has is a hit.
    new = next(cell for cell in hull(page, NEXT) if cell not in hull(page, DAY))
    page.click("#dailyBtn")
    expect(page.locator("#huntShots")).to_have_text("0")
    fire(page, new)
    expect(theirs(page, new)).to_have_class(re.compile(r"\bhit\b"))
    assert stored(page, KEY)["day"] == NEXT
    assert errors == []


@pytest.mark.parametrize("finished", [False, True])
def test_an_earlier_days_hunt_is_dropped_when_the_page_opens(page: Page, site_url, errors, finished):
    open_game(page, site_url, day=NEXT)
    keep(page, water(page, 3, DAY) + (hull(page, DAY) if finished else []), day=DAY)
    expect(page.locator("#dailyBtn")).to_have_text("Hunt today's fleet")
    expect(page.locator("#dailyDone")).to_be_hidden()
    assert stored(page, KEY) is None
    assert errors == []


def test_a_kept_hunt_that_makes_no_sense_is_ignored(page: Page, site_url, errors):
    open_game(page, site_url)
    ships = hull(page)
    for shots in ([3, 3], [100], ships + water(page, 1), "nonsense"):  # twice, off the grid, on after the end
        keep(page, shots)
        expect(page.locator("#dailyBtn")).to_have_text("Hunt today's fleet")
        expect(page.locator("#dailyDone")).to_be_hidden()
    assert errors == []


def test_a_sunk_fleet_is_offered_a_place_on_the_leaderboard(page: Page, site_url, errors):
    fake = FakeLeaderboard([seed("ANA", 18), seed("BOB", 25)])
    open_game(page, site_url, fake)
    expect(page.locator("#dailyBoardBtn")).to_be_visible()
    shots = sink(page, misses=3)
    assert len(shots) == 20

    # The leaderboard comes up over the hunt, which takes no taps meanwhile.
    expect(html(page)).to_have_attribute("data-board", "open")
    expect(html(page)).to_have_attribute("data-save", "offered")
    expect(page.locator("#app")).to_have_attribute("inert", "")
    expect(page.locator("#lbResult")).to_have_text("You sank today's fleet in 20 shots.")
    expect(page.locator("#saveNote")).to_have_text("That's #2 on today's leaderboard.")
    expect(page.locator("#lbInitials")).to_be_focused()
    rows = page.locator("#lbList li")
    expect(rows).to_have_count(10)
    expect(rows.nth(0)).to_have_text(re.compile(r"^1\s*ANA\s*18 shots$"))
    expect(rows.nth(1)).to_have_text(re.compile(r"^2\s*BOB\s*25 shots$"))
    expect(rows.nth(2)).to_have_class("open")

    page.fill("#lbInitials", "z1")
    page.click("#saveBtn")
    expect(page.locator("#saveMsg")).to_have_text("Initials are three letters, A to Z.")
    page.fill("#lbInitials", "zed")
    expect(page.locator("#lbInitials")).to_have_value("ZED")
    page.click("#saveBtn")
    expect(html(page)).to_have_attribute("data-save", "saved")
    assert fake.posts == [
        {
            "game": "fogbound",
            "difficulty": "daily",
            "mode": "hunt",
            "initials": "ZED",
            "score": 81,
            "level": 20,
            "day": DAY,
            "shots": shots,
            "groups": [],
            "public": True,
            "since": DAY_START,
        }
    ]
    expect(page.locator("#saveForm")).to_be_hidden()
    expect(page.locator("#saveNote")).to_have_text("Saved! #2 today on Everyone.")
    expect(page.locator("#lbDone")).to_be_focused()  # the form it was in has gone
    expect(page.locator("#lbList li.mine")).to_have_text(re.compile(r"^2\s*ZED\s*20 shots$"))
    expect(page.locator("#lbList")).not_to_contain_text("81")  # ranked by it, never shown it
    assert stored(page, "games.initials") == "ZED"
    assert stored(page, KEY)["entry"] == "entry-1" and stored(page, KEY)["initials"] == "ZED"

    page.click("#lbDone")
    expect(html(page)).to_have_attribute("data-board", "closed")
    expect(page.locator("#lbBtn")).to_be_focused()
    page.click("#quitBtn")
    expect(page.locator("#dailyNote")).to_have_text("On the leaderboard as ZED. A new fleet sails at 7:00 PM.")

    # It's saved once: the page opened again knows, and offers nothing.
    page.reload()
    expect(html(page)).to_have_attribute("data-save", "saved")
    expect(page.locator("#dailyNote")).to_contain_text("On the leaderboard as ZED.")
    page.click("#dailyBoardBtn")
    expect(html(page)).to_have_attribute("data-board", "open")
    expect(page.locator("#saveForm")).to_be_hidden()
    expect(page.locator("#lbInitials")).to_be_hidden()
    expect(page.locator("#lbList li.mine")).to_contain_text("ZED")
    assert len(fake.posts) == 1
    assert errors == []


def test_a_hunt_that_ties_tenth_place_is_not_offered(page: Page, site_url, errors):
    fake = FakeLeaderboard([seed(f"P{letter}{letter}", 17 + i % 2) for i, letter in enumerate("ABCDEFGHIJ")])
    open_game(page, site_url, fake)
    sink(page, misses=1)  # 18 shots, as the last of the ten took: whoever got there first keeps the place
    expect(html(page)).to_have_attribute("data-board", "open")
    expect(html(page)).to_have_attribute("data-save", "ineligible")
    expect(page.locator("#saveForm")).to_be_hidden()
    expect(page.locator("#saveNote")).to_have_text(
        "Today's top 10 all took 18 shots or fewer. In a group, every hunt is kept."
    )
    expect(page.locator("#lbList li.open")).to_have_count(0)
    assert fake.posts == []
    assert errors == []


def test_the_leaderboard_counts_its_days_in_utc(page: Page, site_url, errors):
    fake = FakeLeaderboard([seed("NOW", 30), seed("TUE", 20), seed("JAN", 19), seed("OLD", 18)])
    # An hour into the day; six hours before it, which is the same evening in Toronto; and longer ago.
    for row, at in zip(
        fake.scores, [DAY_START + HOUR_MS, DAY_START - 6 * HOUR_MS, FIRST + DAY_MS, FIRST - 12 * DAY_MS]
    ):
        row["at"] = at
    open_game(page, site_url, fake)
    assert fake.views == []  # nothing is asked for until there's somewhere to show it
    page.click("#dailyBoardBtn")
    expect(html(page)).to_have_attribute("data-board", "open")
    rows = page.locator("#lbList li")

    expect(page.locator("#lbPeriods button[aria-pressed=true]")).to_have_text("Today")
    expect(rows.nth(0)).to_have_text(re.compile(r"^1\s*NOW\s*30 shots$"))
    expect(rows.nth(1)).to_have_class("open")
    assert fake.views[-1] == {
        "game": "fogbound",
        "scope": "*",
        "difficulty": "daily",
        "mode": "hunt",
        "since": str(DAY_START),
    }

    page.click("#lbPeriods button[data-period=week]")
    expect(rows.nth(0)).to_have_text(re.compile(r"^1\s*TUE\s*20 shots\s*Jan 13$"))  # each says which day's fleet
    expect(rows.nth(1)).to_have_text(re.compile(r"^2\s*NOW\s*30 shots\s*Jan 14$"))
    assert fake.views[-1]["since"] == str(MONDAY)

    page.click("#lbPeriods button[data-period=month]")
    expect(rows.nth(0)).to_have_text(re.compile(r"^1\s*JAN\s*19 shots\s*Jan 2$"))
    assert fake.views[-1]["since"] == str(FIRST)

    page.click("#lbPeriods button[data-period=all]")
    expect(rows.nth(0)).to_have_text(re.compile(r"^1\s*OLD\s*18 shots\s*Dec 20$"))
    assert "since" not in fake.views[-1]
    expect(page.locator("#lbPeriods button[aria-pressed=true]")).to_have_text("All time")

    # Today is where it starts, each time the page is opened.
    page.reload()
    page.click("#dailyBoardBtn")
    expect(page.locator("#lbPeriods button[aria-pressed=true]")).to_have_text("Today")
    expect(page.locator("#lbNote")).to_have_text("")
    assert errors == []


def test_the_leaderboard_is_the_sites_own_worker(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound?day={DAY}#debug")
    with page.expect_request(lambda request: request.url.startswith(f"{WORKER_URL}/v1/scores?")) as asked:
        page.click("#dailyBoardBtn")
    query = {key: values[0] for key, values in parse_qs(urlparse(asked.value.url).query).items()}
    assert query == {"game": "fogbound", "scope": "*", "difficulty": "daily", "mode": "hunt", "since": str(DAY_START)}
    expect(page.locator("#lbNote")).to_have_text("No hunts saved today yet.")
    assert errors == []


def test_a_hunt_on_screen_at_midnight_is_saved_as_yesterdays(page: Page, site_url, errors):
    fake = FakeLeaderboard()
    open_game(page, site_url, fake)
    shots = water(page, 3) + hull(page)
    keep(page, shots[:-1])
    page.click("#dailyBtn")
    page.evaluate("day => window.__fog.day(day)", NEXT)  # midnight UTC passes, mid-hunt
    fire(page, shots[-1])
    expect(html(page)).to_have_attribute("data-screen", "over", timeout=15000)
    expect(page.locator("#says")).to_have_text("You sank yesterday's fleet in 20 shots. Today's fleet is waiting.")
    expect(html(page)).to_have_attribute("data-save", "offered")
    expect(page.locator("#saveNote")).to_have_text("The first hunt on yesterday's leaderboard!")
    save_as(page, "ZED")
    expect(html(page)).to_have_attribute("data-save", "saved")
    assert fake.posts[0]["day"] == DAY and fake.posts[0]["since"] == DAY_START  # the day its fleet was for
    expect(page.locator("#saveNote")).to_have_text("Saved! #1 that day on Everyone.")

    # Back at the menu it's a new day, with a fleet to hunt.
    page.click("#lbDone")
    page.click("#quitBtn")
    expect(page.locator("#dailyBtn")).to_have_text("Hunt today's fleet")
    expect(html(page)).to_have_attribute("data-save", "none")
    assert stored(page, KEY) is None
    assert errors == []


def test_a_leaderboard_out_of_reach_says_so_in_a_line(page: Page, site_url):
    fake = FakeLeaderboard(status=503)
    open_game(page, site_url, fake)
    sink(page)
    expect(html(page)).to_have_attribute("data-board", "open")
    expect(page.locator("#lbNote")).to_have_text("Can't reach the leaderboard right now.")
    expect(page.locator("#lbList li")).to_have_count(10)
    expect(page.locator("#lbList")).not_to_have_class(re.compile(r"\bwaiting\b"))
    expect(page.locator("#saveForm")).to_be_hidden()
    expect(html(page)).to_have_attribute("data-save", "checking")

    # The game carries on, and the hunt is kept.
    page.click("#lbDone")
    page.click("#quitBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(page.locator("#dailyResult")).to_have_text("Sunk in 20 shots.")

    # Once it's back, the hunt can still go on it.
    fake.status = 200
    page.click("#dailyBoardBtn")
    expect(html(page)).to_have_attribute("data-save", "offered")
    expect(page.locator("#lbNote")).to_have_text("No hunts saved today yet.")
    save_as(page, "ZED")
    expect(html(page)).to_have_attribute("data-save", "saved")


def test_a_save_that_fails_can_be_tried_again(page: Page, site_url):
    fake = FakeLeaderboard()
    open_game(page, site_url, fake)
    sink(page)
    expect(html(page)).to_have_attribute("data-save", "offered")
    fake.status = 503
    save_as(page, "ZED")
    expect(page.locator("#saveMsg")).to_have_text("Couldn't reach the leaderboard. Try again in a moment.")
    expect(html(page)).to_have_attribute("data-save", "offered")
    expect(page.locator("#lbInitials")).to_have_value("ZED")
    expect(page.locator("#saveBtn")).to_be_enabled()
    expect(page.locator("#saveBtn")).to_be_focused()
    assert stored(page, KEY)["entry"] is None

    fake.status = 200
    page.click("#saveBtn")
    expect(html(page)).to_have_attribute("data-save", "saved")
    expect(page.locator("#saveMsg")).to_have_text("")
    assert len(fake.posts) == 1


def test_a_save_the_worker_refuses_says_why(page: Page, site_url):
    fake = FakeLeaderboard(reject_with="day must be today or yesterday (UTC), as YYYY-MM-DD")
    open_game(page, site_url, fake)
    sink(page)
    save_as(page, "ZED")
    expect(page.locator("#saveMsg")).to_have_text(
        "That didn't save: day must be today or yesterday (UTC), as YYYY-MM-DD."
    )
    expect(html(page)).to_have_attribute("data-save", "offered")
    assert stored(page, KEY)["entry"] is None


def test_the_offer_waits_for_the_days_list(page: Page, site_url, errors):
    fake = FakeLeaderboard([seed("ANA", 18)])
    held = Held(fake, scores_get)
    open_game(page, site_url, held)
    sink(page)
    expect(html(page)).to_have_attribute("data-board", "open")
    held.wait_for(page)
    # Ten places hold the list's room while it's out, and nothing is offered yet.
    expect(html(page)).to_have_attribute("data-save", "checking")
    expect(page.locator("#saveForm")).to_be_hidden()
    expect(page.locator("#lbList")).to_have_class(re.compile(r"\bwaiting\b"))
    expect(page.locator("#lbList li")).to_have_count(10)
    assert len(held.routes) == 1  # one list answers both: what to show, and whether to offer

    held.release()
    expect(html(page)).to_have_attribute("data-save", "offered")
    expect(page.locator("#lbList")).not_to_have_class(re.compile(r"\bwaiting\b"))
    expect(page.locator("#lbList li").nth(0)).to_contain_text("ANA")
    expect(page.locator("#lbInitials")).to_be_focused()
    assert errors == []


def test_a_list_that_lands_after_the_leaderboard_closed_leaves_focus_alone(page: Page, site_url, errors):
    fake = FakeLeaderboard([seed("ANA", 18)])
    held = Held(fake, scores_get)
    open_game(page, site_url, held)
    sink(page)
    held.wait_for(page)
    page.click("#lbClose")
    expect(html(page)).to_have_attribute("data-board", "closed")
    expect(page.locator("#lbBtn")).to_be_focused()

    held.release()
    expect(html(page)).to_have_attribute("data-save", "offered")  # the offer stands, for when it's opened
    expect(html(page)).to_have_attribute("data-board", "closed")
    expect(page.locator("#lbBtn")).to_be_focused()
    page.click("#lbBtn")
    expect(page.locator("#lbInitials")).to_be_focused()
    assert errors == []


def test_lists_answered_out_of_order_show_the_one_asked_for_last(page: Page, site_url, errors):
    fake = FakeLeaderboard([seed("NOW", 30), seed("OLD", 18)])
    fake.scores[0]["at"], fake.scores[1]["at"] = DAY_START + HOUR_MS, DAY_START - 30 * DAY_MS
    held = Held(fake, scores_get)
    open_game(page, site_url, held)
    page.click("#dailyBoardBtn")
    held.wait_for(page)  # today's list is out
    page.click("#lbPeriods button[data-period=all]")
    held.wait_for(page, 2)  # and so is all time's

    rows = page.locator("#lbList li")
    answer(page, held, 1)  # all time's comes back first
    expect(rows.nth(0)).to_contain_text("OLD")
    answer(page, held, 0)  # and today's after it, too late to be wanted
    expect(rows.nth(0)).to_contain_text("OLD")
    expect(rows.nth(1)).to_contain_text("NOW")
    expect(page.locator("#lbPeriods button[aria-pressed=true]")).to_have_text("All time")
    assert errors == []


def test_a_save_that_lands_after_the_leaderboard_closed_leaves_it_closed(page: Page, site_url, errors):
    fake = FakeLeaderboard()
    held = Held(fake, scores_post)
    open_game(page, site_url, held)
    sink(page)
    save_as(page, "ZED")
    held.wait_for(page)
    expect(html(page)).to_have_attribute("data-save", "saving")
    expect(page.locator("#saveMsg")).to_have_text("Saving…")
    expect(page.locator("#saveBtn")).to_be_disabled()
    expect(page.locator("#lbInitials")).to_be_disabled()

    # The player doesn't wait for it: back to the menu, and on to something else.
    page.click("#lbDone")
    page.click("#quitBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    page.locator("#newBtn").focus()

    held.release()
    expect(html(page)).to_have_attribute("data-save", "saved")
    expect(html(page)).to_have_attribute("data-board", "closed")  # it doesn't come back up
    expect(page.locator("#newBtn")).to_be_focused()  # nor take the focus
    expect(page.locator("#dailyNote")).to_contain_text("On the leaderboard as ZED.")
    assert len(fake.posts) == 1 and stored(page, KEY)["entry"] == "entry-1"
    assert errors == []


def test_a_save_that_lands_after_midnight_is_let_go(page: Page, site_url, errors):
    fake = FakeLeaderboard()
    held = Held(fake, scores_post)
    open_game(page, site_url, held)
    sink(page)
    save_as(page, "ZED")
    held.wait_for(page)
    page.click("#lbDone")
    page.click("#quitBtn")
    expect(html(page)).to_have_attribute("data-save", "saving")

    a_new_day(page)  # the hunt it was for is yesterday's now, and dropped
    expect(html(page)).to_have_attribute("data-save", "none")
    expect(page.locator("#dailyBtn")).to_have_text("Hunt today's fleet")

    answer(page, held)
    # The reply finds nothing to mark saved: the new day's hunt isn't touched, and no move is refused.
    expect(html(page)).to_have_attribute("data-save", "none")
    expect(page.locator("#dailyBtn")).to_have_text("Hunt today's fleet")
    expect(page.locator("#dailyDone")).to_be_hidden()
    assert stored(page, KEY) is None
    assert page.evaluate("window.__fog.daily().hunt") is None
    assert errors == []


def test_a_second_tap_saves_once(page: Page, site_url, errors):
    fake = FakeLeaderboard()
    held = Held(fake, scores_post)
    open_game(page, site_url, held)
    sink(page)
    page.fill("#lbInitials", "ZED")
    page.evaluate("for (let i = 0; i < 3; i += 1) document.getElementById('saveForm').requestSubmit()")
    held.wait_for(page)
    held.release()
    expect(html(page)).to_have_attribute("data-save", "saved")
    assert len(fake.posts) == 1
    assert errors == []


def test_in_a_group_every_hunt_is_kept(page: Page, site_url, errors):
    fake = FakeLeaderboard([seed(f"P{letter}{letter}", 17) for letter in "ABCDEFGHIJ"], groups={"K7QP": "Family"})
    open_game(page, site_url, fake)
    page.evaluate("groups => localStorage.setItem('games.groups', JSON.stringify(groups))", FAMILY)
    sink(page, misses=5)
    expect(html(page)).to_have_attribute("data-save", "offered")  # though ten did better in public
    expect(page.locator("#lbScopes button")).to_have_text(["Everyone", "Family"])
    expect(page.locator("#lbPublicRow")).to_be_visible()
    expect(page.locator("#lbPublic")).to_be_checked()

    page.uncheck("#lbPublic")
    save_as(page, "ZED")
    expect(html(page)).to_have_attribute("data-save", "saved")
    assert fake.posts[0]["groups"] == ["K7QP"] and fake.posts[0]["public"] is False
    assert stored(page, "games.public") is False
    expect(page.locator("#saveNote")).to_have_text("Saved! #1 today in Family.")
    # The list turns to where it went.
    expect(page.locator("#lbScopes button[aria-pressed=true]")).to_have_text("Family")
    expect(page.locator("#lbList li.mine")).to_have_text(re.compile(r"^1\s*ZED\s*22 shots$"))
    assert fake.views[-1]["scope"] == "K7QP"

    page.click("#lbScopes button[data-scope='*']")
    expect(page.locator("#lbList li.mine")).to_have_count(0)
    expect(page.locator("#lbList li").nth(0)).to_contain_text("PAA")
    assert errors == []


def test_start_join_and_leave_groups_from_the_leaderboard(page: Page, site_url, errors):
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    fake = FakeLeaderboard(groups={"W3XY": "Chess Club"})
    fake.new_codes = iter(["K7QP"])
    open_game(page, site_url, fake)
    page.click("#dailyBoardBtn")
    expect(page.locator("#lbNoGroups")).to_be_visible()
    expect(page.locator("#lbScopes")).to_be_hidden()

    page.fill("#lbGroupName", "Family")
    page.click("#lbCreateForm button")
    expect(page.locator("#lbGroupNote")).to_have_text("Started Family. Share code K7QP so others can join.")
    assert stored(page, "games.groups") == FAMILY  # the site's other games see it too
    expect(page.locator("#lbGroupList li code")).to_have_text("K7QP")
    expect(page.locator("#lbScopes button")).to_have_text(["Everyone", "Family"])
    expect(page.locator("#lbScopes button[aria-pressed=true]")).to_have_text("Family")
    expect(page.locator("#lbNote")).to_have_text("No hunts saved in Family today yet.")

    page.click('#lbGroupList button[data-share="K7QP"]')
    expect(page.locator("#lbGroupNote")).to_have_text("Copied an invite to Family.")
    copied = page.evaluate("navigator.clipboard.readText()")
    assert copied.startswith('Join "Family" on Fogbound\'s leaderboard with code K7QP: ')
    invite = urlparse(copied.rsplit(" ", 1)[-1])
    assert invite.path == "/fogbound" and parse_qs(invite.query)["join"] == ["K7QP"]

    page.fill("#lbJoinCode", "w3xy")
    expect(page.locator("#lbJoinCode")).to_have_value("W3XY")
    page.click("#lbJoinForm button")
    expect(page.locator("#lbGroupNote")).to_have_text(
        "Joined Chess Club. Hunts you save from now on go to Chess Club too."
    )
    assert [group["code"] for group in stored(page, "games.groups")] == ["K7QP", "W3XY"]
    expect(page.locator("#lbScopes button[aria-pressed=true]")).to_have_text("Chess Club")

    page.once("dialog", lambda dialog: dialog.accept())
    page.click('#lbGroupList button[data-leave="W3XY"]')
    expect(page.locator("#lbGroupNote")).to_have_text("Left Chess Club.")
    assert stored(page, "games.groups") == FAMILY
    expect(page.locator("#lbScopes button[aria-pressed=true]")).to_have_text("Everyone")
    assert errors == []


def test_joining_checks_the_code(page: Page, site_url):
    fake = FakeLeaderboard(groups={"K7QP": "Family"})
    open_game(page, site_url, fake)
    page.click("#dailyBoardBtn")
    page.fill("#lbJoinCode", "k7")
    page.click("#lbJoinForm button")
    expect(page.locator("#lbGroupNote")).to_have_text("Group codes are four letters and numbers, like K7QP.")
    page.fill("#lbJoinCode", "zzzz")
    page.click("#lbJoinForm button")
    expect(page.locator("#lbGroupNote")).to_have_text("There's no group with code ZZZZ.")
    assert stored(page, "games.groups") is None


def test_an_invite_link_opens_the_leaderboard_ready_to_join(page: Page, site_url, errors):
    fake = FakeLeaderboard(groups={"K7QP": "Family"})
    open_game(page, site_url, fake, query="&join=k7qp")
    expect(html(page)).to_have_attribute("data-board", "open")
    expect(page.locator("#menu")).to_have_attribute("inert", "")
    expect(page.locator("#lbJoinCode")).to_have_value("K7QP")
    expect(page.locator("#lbGroupNote")).to_have_text("You're invited to Family. Tap Join to add it.")
    assert "join=" not in page.url and f"day={DAY}" in page.url
    page.click("#lbJoinForm button")
    expect(page.locator("#lbGroupNote")).to_contain_text("Joined Family.")
    assert stored(page, "games.groups") == FAMILY
    page.click("#lbDone")
    expect(html(page)).to_have_attribute("data-board", "closed")
    expect(page.locator("#dailyBoardBtn")).to_be_focused()
    assert errors == []


def test_a_group_joined_while_a_hunt_waits_offers_to_save_it(page: Page, site_url, errors):
    fake = FakeLeaderboard([seed(f"P{letter}{letter}", 17) for letter in "ABCDEFGHIJ"], groups={"K7QP": "Family"})
    open_game(page, site_url, fake)
    sink(page)
    expect(html(page)).to_have_attribute("data-save", "ineligible")
    page.fill("#lbJoinCode", "K7QP")
    page.click("#lbJoinForm button")
    expect(html(page)).to_have_attribute("data-save", "offered")
    expect(page.locator("#saveForm")).to_be_visible()
    expect(page.locator("#lbPublicRow")).to_be_visible()
    assert errors == []


def test_escape_closes_the_leaderboard_and_nothing_more(page: Page, site_url, errors):
    fake = FakeLeaderboard()
    open_game(page, site_url, fake)
    sink(page)
    expect(html(page)).to_have_attribute("data-board", "open")
    page.keyboard.press("Escape")
    expect(html(page)).to_have_attribute("data-board", "closed")
    expect(html(page)).to_have_attribute("data-overlay", "none")  # not the game's own menu, under it
    expect(page.locator("#lbBtn")).to_be_focused()
    expect(html(page)).to_have_attribute("data-save", "offered")  # still on offer
    page.click("#lbBtn")
    expect(html(page)).to_have_attribute("data-board", "open")
    expect(page.locator("#saveForm")).to_be_visible()
    assert errors == []


def test_nothing_is_rewritten_while_a_hunt_or_its_leaderboard_waits(page: Page, site_url, errors):
    fake = FakeLeaderboard([seed("ANA", 18)])
    open_game(page, site_url, fake)
    page.click("#dailyBtn")
    fire(page, water(page, 1)[0])
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert repeated_no_op_writes(page, seconds=2) == {}
    page.click("#menuBtn")
    page.click("#leaveBtn")
    page.click("#dailyBoardBtn")
    expect(page.locator("#lbList li").nth(0)).to_contain_text("ANA")
    assert repeated_no_op_writes(page, seconds=2) == {}
    assert errors == []


@PHONE
def test_the_hunt_and_its_leaderboard_fit_a_phone(page: Page, site_url, errors):
    fake = FakeLeaderboard([seed("ANA", 18)], groups={"K7QP": "Family"})
    open_game(page, site_url, fake)
    page.evaluate("groups => localStorage.setItem('games.groups', JSON.stringify(groups))", FAMILY)
    no_sideways = "document.documentElement.scrollWidth <= window.innerWidth"
    assert page.evaluate(no_sideways)
    shots = water(page, 2) + hull(page)
    keep(page, shots[:-2])

    page.locator("#dailyBtn").tap()
    expect(html(page)).to_have_attribute("data-screen", "battle")
    # The waters, the count and the button that fires are all on the screen at once.
    for part in ("#targetBoard", "#huntCount", "#fireBtn"):
        box = page.locator(part).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 375, part
        assert box["y"] >= 0 and box["y"] + box["height"] <= 667, part
    assert page.evaluate(no_sideways)
    assert page.evaluate("document.documentElement.scrollHeight <= window.innerHeight")

    # On a phone a tap aims, and the button fires.
    for cell in shots[-2:]:
        expect(html(page)).to_have_attribute("data-turn", "mine")
        theirs(page, cell).tap()
        expect(page.locator("#fireBtn")).to_have_text(re.compile("^Fire at "))
        page.locator("#fireBtn").tap()
        page.wait_for_function(f"{STATE}.outgoing[{cell}] !== 0")
    expect(html(page)).to_have_attribute("data-screen", "over", timeout=15000)

    expect(html(page)).to_have_attribute("data-board", "open")
    expect(html(page)).to_have_attribute("data-save", "offered")
    expect(page.locator("#lbInitials")).not_to_be_focused()  # no keyboard jumps up unasked
    assert page.evaluate(no_sideways)
    sheet = page.locator("#lb .card").bounding_box()
    assert sheet["x"] >= 0 and sheet["x"] + sheet["width"] <= 375
    sizes = page.evaluate(
        "[...document.querySelectorAll('#lb input:not([type=checkbox])')].map((el) => parseFloat(getComputedStyle(el).fontSize))"
    )
    assert len(sizes) == 3 and min(sizes) >= 16  # or iOS zooms in on them
    page.locator("#lbInitials").fill("ZED")
    page.locator("#saveBtn").tap()
    expect(html(page)).to_have_attribute("data-save", "saved")
    page.locator("#lbClose").tap()
    for part in ("#targetBoard", "#huntCount", "#lbBtn", "#quitBtn"):
        box = page.locator(part).bounding_box()
        assert box["y"] >= 0 and box["y"] + box["height"] <= 667, part
    assert errors == []
