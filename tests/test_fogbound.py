"""Fogbound against the computer: arranging a fleet, trading shots, winning and losing.

#debug gives window.__fog: state() is the game as the page knows it, enemy()
the computer's ships, think(ms) how long it takes over a shot, flight(ms) how
long a shot is in the air (a blink, unless a test says), script(cells) its
next shots, place(ships) your fleet, pick() a shot it would fire and sounds()
how loud each sound is.
Games with a friend are in tests/test_fogbound_rooms.py.
"""

from __future__ import annotations

import json
import random

import pytest
from playwright.sync_api import Locator, Page, expect

from fake_fogbound_room import COLUMNS, FLEET, ROWS, ship_cells, squares
from fake_leaderboard import without_worker
from page_changes import repeated_no_op_writes

STATE = "window.__fog.state()"
PHONE = pytest.mark.browser_context_args(has_touch=True, is_mobile=True, viewport={"width": 375, "height": 667})


def html(page: Page) -> Locator:
    return page.locator("html")


def theirs(page: Page, cell: int) -> Locator:
    """A square of the other side's waters."""
    return page.locator(f'#targetBoard .cell[data-cell="{cell}"]')


def mine(page: Page, cell: int) -> Locator:
    """A square of your own waters."""
    return page.locator(f'#fleetBoard .cell[data-cell="{cell}"]')


def state(page: Page) -> dict:
    return page.evaluate(STATE)


def new_game(page: Page, site_url: str, level: str | None = None, think: int = 0) -> None:
    """Opens the game and starts one against the computer, which fires after `think` ms."""
    page.goto(f"{site_url}/fogbound#debug")
    if level:
        page.click(f"#levels button[data-level={level}]")
    page.evaluate("ms => window.__fog.think(ms)", think)
    page.click("#newBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")


def set_sail(page: Page, ships: list[list[int]] = ROWS) -> None:
    page.evaluate("ships => window.__fog.place(ships)", ships)
    page.click("#readyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "mine")


def fire(page: Page, cell: int) -> None:
    """Fires at a square with a mouse, where one click fires, once it's your turn."""
    expect(html(page)).to_have_attribute("data-turn", "mine")
    theirs(page, cell).click()
    page.wait_for_function(f"{STATE}.outgoing[{cell}] !== 0")


def enemy(page: Page) -> list[int]:
    """Every square of the computer's fleet, ship by ship."""
    return [cell for cells in page.evaluate("window.__fog.enemy()") for cell in cells]


def stored(page: Page, key: str):
    return json.loads(page.evaluate("key => localStorage.getItem(key)", key) or "null")


def test_set_sail_and_trade_shots(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(page.locator("#app")).to_have_attribute("inert", "")  # the menu covers the game
    expect(page.locator("#levels button[data-level=captain]")).to_have_attribute("aria-pressed", "true")
    page.evaluate("window.__fog.think(0)")
    page.click("#newBtn")

    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(html(page)).to_have_attribute("data-session", "solo")
    expect(page.locator("#turnTag")).to_have_text("Arrange your fleet")
    expect(page.locator("#fleetBoard .cell.ship")).to_have_count(17)
    expect(page.locator("#roomBtn")).to_be_hidden()
    set_sail(page)
    expect(page.locator("#turnTag")).to_have_text("Your turn")
    expect(page.locator("#theirTitle")).to_have_text("The computer's waters")
    expect(page.locator("#fleetBoard .cell.ship")).to_have_count(17)
    expect(page.locator("#targetBoard .cell.hit, #targetBoard .cell.miss")).to_have_count(0)

    hull = enemy(page)
    water = next(cell for cell in range(100) if cell not in hull)
    fire(page, hull[0])
    expect(theirs(page, hull[0])).to_have_class("cell hit fresh")
    expect(theirs(page, hull[0])).to_have_attribute(
        "aria-label", "ABCDEFGHIJ"[hull[0] % 10] + f"{hull[0] // 10 + 1}, hit"
    )
    # One shot a turn, hit or miss: the computer answers, and it's yours again.
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(page.locator("#fleetBoard .cell.hit, #fleetBoard .cell.miss")).to_have_count(1)
    expect(page.locator("#says")).to_contain_text("The computer fired at")

    fire(page, water)
    expect(theirs(page, water)).to_have_class("cell miss fresh")
    expect(theirs(page, hull[0])).to_have_class("cell hit")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert state(page)["shots"] == 2 and len(state(page)["incoming"]) == 2
    assert errors == []


def test_drag_a_ship_to_move_it_and_tap_it_to_turn_it(page: Page, site_url, errors):
    new_game(page, site_url)
    page.evaluate("ships => window.__fog.place(ships)", ROWS)

    def centre(cell: int) -> tuple[float, float]:
        box = mine(page, cell).bounding_box()
        return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def drag(start: int, end: int) -> None:
        page.mouse.move(*centre(start))
        page.mouse.down()
        page.mouse.move(*centre(end), steps=4)
        page.mouse.up()

    # The Flagship lies along the top row (A1 to E1). Picked up by its middle and
    # carried down six rows, it's still under the pointer by its middle.
    drag(2, 62)
    assert state(page)["fleet"][0] == [6, 0, 1]
    expect(mine(page, 60)).to_have_class("cell ship sel")
    expect(page.locator("#says")).to_contain_text("Flagship, 5 squares, A7 to E7.")

    # A ship is never left lying across another: the Cruiser won't go onto the Frigate's row.
    drag(10, 20)
    assert state(page)["fleet"][1] == [1, 0, 1]

    # A tap turns a ship about its first square.
    page.mouse.click(*centre(40))
    assert state(page)["fleet"][4] == [4, 0, 0]
    expect(mine(page, 50)).to_have_attribute("data-part", "tail")
    expect(mine(page, 50)).to_have_attribute("data-dir", "v")

    # The Turn button turns the ship picked last, to the nearest place it fits turned.
    page.click("#turnBtn")
    assert state(page)["fleet"][4] == [4, 0, 1]
    assert errors == []


def test_arrange_the_fleet_with_the_keyboard(page: Page, site_url, errors):
    new_game(page, site_url)
    page.evaluate("ships => window.__fog.place(ships)", ROWS)
    page.keyboard.press("5")
    assert state(page)["sel"] == 4
    expect(page.locator("#says")).to_contain_text("Cutter, 2 squares, A5 to B5.")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowDown")
    assert state(page)["fleet"][4] == [5, 1, 1]
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")  # the Frigate and Submarine are in the way above
    assert state(page)["fleet"][4] == [4, 1, 1]
    page.keyboard.press("r")
    assert state(page)["fleet"][4][2] == 0
    page.keyboard.press("s")
    assert state(page)["fleet"] != ROWS and len(page.evaluate(f"window.__fog.cells({STATE}.fleet)")) == 5
    assert errors == []


def test_shuffle_lays_out_a_whole_fleet(page: Page, site_url, errors):
    new_game(page, site_url)
    before = state(page)["fleet"]
    seen = set()
    for _ in range(5):
        page.click("#shuffleBtn")
        fleet = state(page)["fleet"]
        cells = page.evaluate("ships => window.__fog.cells(ships)", fleet)
        assert [len(ship) for ship in cells] == [5, 4, 3, 3, 2]
        assert len({cell for ship in cells for cell in ship}) == 17
        seen.add(json.dumps(fleet))
    assert len(seen | {json.dumps(before)}) > 1
    expect(page.locator("#fleetBoard .cell.ship")).to_have_count(17)
    assert errors == []


@PHONE
def test_on_a_phone_a_tap_aims_and_fire_fires(page: Page, site_url, errors):
    new_game(page, site_url)
    expect(page.locator("#quickSwitch")).to_have_attribute("aria-pressed", "false")
    set_sail(page)
    # The whole battle fits the screen: their waters, yours and the Fire button.
    assert page.evaluate("document.documentElement.scrollHeight <= window.innerHeight")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    for selector in ("#targetBoard", "#fleetBoard", "#fireBtn"):
        box = page.locator(selector).bounding_box()
        assert box["y"] >= 0 and box["y"] + box["height"] <= 667, selector
    assert theirs(page, 0).bounding_box()["width"] >= 28  # squares big enough for a thumb

    expect(page.locator("#fireBtn")).to_be_disabled()
    expect(page.locator("#fireBtn")).to_have_text("Pick a square")
    theirs(page, 44).tap()
    expect(theirs(page, 44)).to_have_class("cell aim")
    expect(page.locator("#fireBtn")).to_have_text("Fire at E5")
    assert state(page)["shots"] == 0
    theirs(page, 45).tap()  # changed your mind
    expect(theirs(page, 44)).to_have_class("cell")
    expect(page.locator("#fireBtn")).to_have_text("Fire at F5")
    page.locator("#fireBtn").tap()
    page.wait_for_function(f"{STATE}.outgoing[45] !== 0")
    assert state(page)["outgoing"][44] == 0

    # A second tap on the square you're aiming at fires too.
    expect(html(page)).to_have_attribute("data-turn", "mine")
    theirs(page, 46).tap()
    assert state(page)["shots"] == 1
    theirs(page, 46).tap()
    page.wait_for_function(f"{STATE}.outgoing[46] !== 0")
    assert errors == []


def test_one_tap_fires_and_sound_are_remembered(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    # With a mouse, one click fires unless you'd rather aim first.
    expect(page.locator("#quickSwitch")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#soundSwitch")).to_have_attribute("aria-pressed", "true")
    page.click("#quickSwitch")
    page.click("#soundSwitch")
    expect(page.locator("#quickSwitch")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#soundSwitch")).to_have_attribute("aria-pressed", "false")
    page.click("#levels button[data-level=admiral]")
    assert stored(page, "fogbound.prefs") == {
        "level": "admiral",
        "sound": False,
        "quick": False,
        "admiral": None,
        "sea": True,
    }

    page.reload()
    expect(page.locator("#quickSwitch")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#soundBtn")).to_have_attribute("aria-label", "Sound off")
    expect(page.locator("#levels button[data-level=admiral]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#levelNote")).to_have_text("Works out where your ships can still be.")
    page.evaluate("window.__fog.think(0)")
    page.click("#newBtn")
    set_sail(page)
    theirs(page, 3).click()
    expect(theirs(page, 3)).to_have_class("cell aim")
    assert state(page)["shots"] == 0
    page.click("#fireBtn")
    page.wait_for_function(f"{STATE}.outgoing[3] !== 0")
    assert state(page)["level"] == "admiral"
    assert errors == []


# Counts the audio contexts the page makes and the notes it starts on them (not on the
# offline ones sounds() renders into), and keeps each note's wave and how many seconds
# ahead it was set to start. Each context starts out suspended and runs a moment after
# it's asked to, as Safari's do; Chromium's own run from the start.
COUNT_AUDIO = """
(() => {
  const heard = window.__heard = { contexts: 0, notes: 0 };
  const starts = window.__starts = [];
  const start = OscillatorNode.prototype.start;
  OscillatorNode.prototype.start = function (when = 0) {
    if (!(this.context instanceof OfflineAudioContext)) starts.push({ type: this.type, after: when - this.context.currentTime });
    return start.call(this, when);
  };
  window.AudioContext = class extends window.AudioContext {
    #awake = false;
    constructor(...args) { super(...args); heard.contexts += 1; }
    get state() { return this.#awake ? super.state : 'suspended'; }
    resume() { return super.resume().then(() => { this.#awake = true; }); }
  };
  const make = BaseAudioContext.prototype.createOscillator;
  BaseAudioContext.prototype.createOscillator = function () {
    if (!(this instanceof OfflineAudioContext)) heard.notes += 1;
    return make.call(this);
  };
})();
"""


def test_sound_starts_with_the_first_tap_and_that_taps_sound_plays(page: Page, site_url, errors):
    page.add_init_script(COUNT_AUDIO)
    page.add_init_script("localStorage.setItem('fogbound.prefs', JSON.stringify({ sound: false, sea: false }))")
    page.goto(f"{site_url}/fogbound#debug")
    expect(page.locator("#soundSwitch")).to_have_attribute("aria-pressed", "false")
    page.click("#levels button[data-level=cadet]")
    assert page.evaluate("window.__heard") == {"contexts": 0, "notes": 0}  # sound off: no audio at all

    # Turning sound on makes the audio and asks for a tick at once, before the
    # audio is running: the tick plays once it is, rather than being dropped.
    page.click("#soundSwitch")
    page.wait_for_function("window.__heard.notes === 1")
    assert page.evaluate("window.__heard.contexts") == 1

    # A tab nobody's looking at stays quiet, and sounds again when it's back.
    page.evaluate("Object.defineProperty(document, 'hidden', { configurable: true, get: () => true })")
    page.click("#soundSwitch")
    page.click("#soundSwitch")
    assert page.evaluate("window.__heard.notes") == 1
    page.evaluate("delete document.hidden")
    page.click("#soundSwitch")
    page.click("#soundSwitch")
    assert page.evaluate("window.__heard") == {"contexts": 1, "notes": 2}
    assert errors == []


def test_every_sound_carries_on_a_phone_speaker(page: Page, site_url, errors):
    """A phone's speaker plays next to nothing under about 400 Hz, so a sound that's all bass is silence there."""
    page.goto(f"{site_url}/fogbound#debug")
    levels = page.evaluate("window.__fog.sounds()")
    assert set(levels) == {"tick", "launch", "whistle", "miss", "hit", "sunk", "horn", "win", "lose"}
    for name, level in levels.items():
        assert level["peak"] < 1, f"{name} clips: {level}"
        # Loudness over the loudest 150 ms; a tick is a few hundredths of a second, so its bar is lower.
        assert level["small"] > (0.02 if name == "tick" else 0.05), f"{name} is too quiet on a small speaker: {level}"
        assert level["small"] > level["loud"] / 2, f"{name} loses most of itself on a small speaker: {level}"

    # A miss is a big splash, a hit a big explosion and a sinking a bigger one:
    # each louder than the last and than everything else, on a small speaker
    # too, and none of them over in a moment.
    miss, hit, sunk = levels["miss"], levels["hit"], levels["sunk"]
    rest = max(levels[name]["loud"] for name in ("tick", "launch", "whistle", "horn", "win", "lose"))
    assert sunk["loud"] > hit["loud"] > miss["loud"] > rest, levels
    # A shot leaving, or coming in, is quieter than anything it could do when it lands.
    assert max(levels["launch"]["loud"], levels["whistle"]["loud"]) < miss["loud"] * 0.8, levels
    assert sunk["small"] > hit["small"] and min(miss["small"], hit["small"]) > 0.15, levels
    assert miss["secs"] > 0.8 and hit["secs"] > 0.7, levels
    assert sunk["secs"] > 1.5 * hit["secs"], levels
    assert errors == []


# Notes every piece of an effect as it's drawn over the table (they're gone in a
# second or so), and every buzz asked of the phone.
WATCH_FX = """
window.__pieces = [];
window.__buzz = [];
Object.defineProperty(Navigator.prototype, 'vibrate', {
  configurable: true, value: (pattern) => { window.__buzz.push(pattern); return true; },
});
document.addEventListener('DOMContentLoaded', () => {
  new MutationObserver((records) => {
    for (const r of records) for (const piece of r.addedNodes) window.__pieces.push(piece.className);
  }).observe(document.getElementById('fx'), { childList: true });
});
"""


def pause_clock(page: Page) -> None:
    """Stops the page's timers, so a shot stays in the air until the test moves time on.
    (wait_for_function polls on the page's own clock: don't use fire() after this.)"""
    page.clock.install()
    page.clock.pause_at(page.evaluate("Date.now() + 1000"))


def drawn(page: Page) -> list[str]:
    """The pieces drawn since this was last asked."""
    return page.evaluate("window.__pieces.splice(0)")


def test_a_shot_is_in_the_air_before_anyone_sees_what_it_found(page: Page, site_url, errors):
    new_game(page, site_url)
    set_sail(page)
    hull = enemy(page)
    page.evaluate("window.__fog.flight(400)")
    pause_clock(page)

    # Yours is away: where it's headed stays fog until it gets there.
    theirs(page, hull[0]).click()
    expect(html(page)).to_have_attribute("data-flight", "out")
    expect(html(page)).to_have_attribute("data-turn", "sent")
    expect(page.locator("#says")).to_have_text("Your shot is on its way…")
    expect(theirs(page, hull[0])).to_have_class("cell")
    assert state(page)["shots"] == 0
    page.clock.run_for(399)
    expect(html(page)).to_have_attribute("data-flight", "out")
    expect(theirs(page, hull[0])).to_have_class("cell")

    # It lands. The computer's answer waited behind it, and is in the air in its turn.
    page.clock.run_for(1)
    expect(theirs(page, hull[0])).to_have_class("cell hit fresh")
    expect(html(page)).to_have_attribute("data-flight", "in")
    expect(html(page)).to_have_attribute("data-turn", "theirs")
    expect(page.locator("#says")).to_contain_text("a hit!")
    expect(page.locator("#fleetBoard .cell.hit, #fleetBoard .cell.miss")).to_have_count(0)
    assert state(page)["incoming"] == []

    page.clock.run_for(400)
    expect(html(page)).to_have_attribute("data-flight", "none")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(page.locator("#fleetBoard .cell.hit, #fleetBoard .cell.miss")).to_have_count(1)
    expect(page.locator("#says")).to_contain_text("The computer fired at")
    assert errors == []


def test_a_shot_comes_up_from_below_when_your_waters_arent_on_screen(page: Page, site_url, errors):
    # Where the newest shell starts, from its first frame: "translate(Xpx, Ypx) ...". (One that has landed
    # can still be about: its piece goes when its animation ends, which the page's stopped clock doesn't hurry.)
    start = """() => {
      const move = [...document.querySelectorAll('#fx .shell')].pop().getAnimations()[0].effect.getKeyframes()[0].transform;
      return move.match(/translate\\((-?[\\d.]+)px, (-?[\\d.]+)px\\)/).slice(1).map(Number);
    }"""
    new_game(page, site_url)
    set_sail(page)
    page.evaluate("window.__fog.flight(400)")
    pause_clock(page)
    size = page.viewport_size

    # From one of your ships, while they're there to fire from.
    theirs(page, 0).click()
    expect(html(page)).to_have_attribute("data-flight", "out")
    waters = page.locator("#fleetBoard").bounding_box()
    x, y = page.evaluate(start)
    assert waters["x"] <= x <= waters["x"] + waters["width"] and waters["y"] <= y <= waters["y"] + waters["height"]
    page.clock.run_for(800)  # it lands, and so does the answer to it
    expect(html(page)).to_have_attribute("data-flight", "none")
    expect(html(page)).to_have_attribute("data-turn", "mine")

    # With your waters off the screen, it has nowhere on it to start: not from the corner, then, but from below.
    page.evaluate("document.getElementById('fleetBoard').parentElement.style.display = 'none'")
    theirs(page, 1).click()
    expect(html(page)).to_have_attribute("data-flight", "out")
    assert page.evaluate(start) == [size["width"] / 2, size["height"]]
    assert errors == []


def test_a_shot_in_the_air_never_lands_on_another_game(page: Page, site_url, errors):
    new_game(page, site_url)
    set_sail(page)
    page.evaluate("window.__fog.flight(400)")
    pause_clock(page)
    theirs(page, 12).click()
    expect(html(page)).to_have_attribute("data-flight", "out")

    # Off to the menu and into a new game, with the old one's shot still up there.
    page.keyboard.press("Escape")
    page.click("#leaveBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(html(page)).to_have_attribute("data-flight", "none")
    expect(page.locator("#fx > i")).to_have_count(0)
    page.click("#newBtn")
    set_sail(page)
    page.clock.run_for(2000)
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(page.locator("#targetBoard .cell.hit, #targetBoard .cell.miss")).to_have_count(0)
    assert state(page)["shots"] == 0 and state(page)["incoming"] == []
    assert errors == []


def test_a_game_left_with_a_shot_in_the_air_is_kept_with_that_shot(page: Page, site_url, errors):
    new_game(page, site_url)
    set_sail(page)
    page.evaluate("window.__fog.flight(400)")
    pause_clock(page)
    theirs(page, 12).click()
    expect(html(page)).to_have_attribute("data-flight", "out")
    page.keyboard.press("Escape")
    page.click("#leaveBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")

    # The shot was fired: picked up again, the game has it, and the computer answers.
    page.click("#continueBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(page.locator("#targetBoard .cell.hit, #targetBoard .cell.miss")).to_have_count(1)
    assert state(page)["outgoing"][12] != 0
    page.clock.run_for(2000)
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert state(page)["shots"] == 1 and len(state(page)["incoming"]) == 1
    assert errors == []


def test_what_a_shot_does_where_it_lands(page: Page, site_url, errors):
    page.add_init_script(WATCH_FX)
    new_game(page, site_url)
    set_sail(page)
    hull = enemy(page)
    cutter = hull[-2:]  # the last and smallest ship, two squares
    water = next(cell for cell in range(100) if cell not in hull)
    page.evaluate("window.__fog.script([99, 98, 0, 97])")  # the computer misses twice, then hits the Flagship

    def volley(cell: int) -> list[str]:
        """Fires, and waits for the computer's shot back: every piece drawn for the two."""
        fire(page, cell)
        expect(html(page)).to_have_attribute("data-turn", "mine")
        expect(html(page)).to_have_attribute("data-flight", "none")
        return drawn(page)

    # The moment it's fired there's a shell on its way, trailing sparks.
    up = page.evaluate(
        """cell => {
          document.querySelector(`#targetBoard .cell[data-cell="${cell}"]`).click();
          return [...document.querySelectorAll('#fx > i')].map((piece) => piece.className);
        }""",
        water,
    )
    assert up.count("shell") == 1 and up.count("tail") == 3 and "flash" in up, up
    # A miss throws up water, and the fog about it swirls off. Nobody's phone buzzes for a miss.
    pieces = volley(water)
    assert {"plume", "ring", "drop", "mist"} <= set(pieces), pieces
    assert not {"shock", "ember", "puff", "hull", "hull v", "bubble"} & set(pieces), pieces
    assert pieces.count("shell") == 2  # yours, then the computer's
    assert page.evaluate("window.__buzz") == []
    expect(page.locator("#targetBoard .smoke")).to_have_count(0)

    # A hit bursts, the phone buzzes, and the square smokes from then on.
    pieces = volley(cutter[0])
    assert {"flash", "shock", "ember", "puff"} <= set(pieces), pieces
    assert not {"hull", "hull v", "bubble"} & set(pieces), pieces
    assert page.evaluate("window.__buzz.splice(0)") == [35]
    expect(theirs(page, cutter[0]).locator(".smoke")).to_have_count(1)
    expect(page.locator("#targetBoard .smoke")).to_have_count(1)
    expect(page.locator("#theirTally i.down")).to_have_count(0)

    # The ship's last square: its hull shows whole and goes under, the tally
    # strikes it off, the phone rumbles and the smoke's out. The computer's
    # shot back hits the Flagship, which buzzes and smokes too.
    pieces = volley(cutter[1])
    assert {"hull", "hull v"} & set(pieces) and "bubble" in pieces, pieces
    assert pieces.count("shock") == 4, pieces  # the hit, two more as the rest of it blows, and your Flagship struck
    assert page.evaluate("window.__buzz.splice(0)") == [[70, 50, 140], 35]
    expect(page.locator("#targetBoard .smoke")).to_have_count(0)
    expect(page.locator("#theirTally i.down.now")).to_have_count(1)
    expect(mine(page, 0).locator(".smoke")).to_have_count(1)

    # The next shot's a miss, and nothing's struck off afresh. Then the table is clear again.
    volley(next(cell for cell in range(water + 1, 100) if cell not in hull))
    expect(page.locator("#theirTally i.down")).to_have_count(1)
    expect(page.locator("#theirTally i.now")).to_have_count(0)
    expect(page.locator("#fx > i")).to_have_count(0)
    assert errors == []


@pytest.mark.browser_context_args(reduced_motion="reduce")
def test_with_motion_reduced_a_shot_just_lands(page: Page, site_url, errors):
    page.add_init_script(WATCH_FX)
    new_game(page, site_url)
    set_sail(page)
    hull = enemy(page)
    page.evaluate("window.__fog.flight(null)")  # as long as it really is: no time at all
    page.evaluate("window.__fog.think(60000)")
    landed = page.evaluate(
        """cell => {
          document.querySelector(`#targetBoard .cell[data-cell="${cell}"]`).click();
          return { ...window.__fog.state(), cls: document.querySelector(`#targetBoard .cell[data-cell="${cell}"]`).className };
        }""",
        hull[0],
    )
    assert landed["flight"] == "none" and landed["cls"] == "cell hit fresh" and landed["turn"] == "theirs", landed
    expect(theirs(page, hull[0]).locator(".smoke")).to_have_count(1)  # still there, and still
    assert page.evaluate("window.__pieces") == [] and page.evaluate("window.__buzz") == []
    assert errors == []


def test_aim_with_the_arrows_and_fire_with_enter(page: Page, site_url, errors):
    new_game(page, site_url)
    set_sail(page)
    page.keyboard.press("ArrowRight")  # the first press picks up the aim, mid-chart
    assert state(page)["aim"] == 44
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowUp")
    assert state(page)["aim"] == 35
    expect(theirs(page, 35)).to_be_focused()
    page.keyboard.press("Enter")
    page.wait_for_function(f"{STATE}.outgoing[35] !== 0")
    assert state(page)["shots"] == 1
    # The next aim starts from the last shot.
    expect(html(page)).to_have_attribute("data-turn", "mine")
    page.keyboard.press("ArrowLeft")
    assert state(page)["aim"] == 34
    assert errors == []


def test_no_firing_out_of_turn_or_at_a_square_already_known(page: Page, site_url, errors):
    new_game(page, site_url, think=60_000)  # the computer takes its time
    set_sail(page)
    hull = enemy(page)
    expect(page.locator("#says")).to_have_text("Call a square in their waters.")
    theirs(page, 0).click()
    expect(html(page)).to_have_attribute("data-turn", "theirs")
    expect(page.locator("#turnTag")).to_have_text("Computer's turn")
    expect(page.locator("#says")).to_have_text("A1: a hit!" if 0 in hull else "A1: nothing but fog.")
    theirs(page, 1).click()  # aims, and no more
    page.keyboard.press("Enter")
    expect(theirs(page, 1)).to_have_class("cell aim")
    expect(page.locator("#fireBtn")).to_be_disabled()
    expect(page.locator("#fireBtn")).to_have_text("Hold fire")
    assert state(page)["shots"] == 1

    # Opening and closing the menu has the computer think again, at once this time.
    page.evaluate("window.__fog.think(0)")
    page.keyboard.press("Escape")
    page.click("#resumeBtn")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    theirs(page, 0).click()  # fired at already
    assert state(page)["shots"] == 1 and state(page)["turn"] == "mine"
    expect(page.locator("#fireBtn")).to_have_text("Fire at B1")
    assert errors == []


def test_the_computer_waits_while_the_menu_is_open(page: Page, site_url, errors):
    new_game(page, site_url, think=300)
    set_sail(page)
    # Fire and open the menu in one go, before the computer has had its moment.
    page.evaluate("""() => {
      document.querySelector('#targetBoard .cell[data-cell="0"]').click();
      document.getElementById('menuBtn').click();
    }""")
    expect(html(page)).to_have_attribute("data-overlay", "pause")
    expect(page.locator("#pause")).to_be_visible()
    expect(page.locator("#app")).to_have_attribute("inert", "")
    expect(page.locator("#leaveNote")).to_have_text("This game is kept: Continue picks it up from the menu.")
    page.wait_for_timeout(900)
    assert state(page)["incoming"] == [] and state(page)["turn"] == "theirs"
    page.click("#resumeBtn")
    expect(html(page)).to_have_attribute("data-overlay", "none")
    page.wait_for_function(f"{STATE}.incoming.length === 1")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert errors == []


def test_sinking_the_whole_fleet_wins_and_the_next_game_plays(page: Page, site_url, errors):
    page.add_init_script(COUNT_AUDIO)
    new_game(page, site_url)
    set_sail(page)
    # The fanfare's notes are triangle waves, and so are some admirals' voices, but not these two's.
    page.evaluate("window.__fog.cast('vane', 'ironjaw')")
    hull = enemy(page)
    for cell in hull[:5]:
        fire(page, cell)
    # The Flagship is down: it shows whole, and the tally strikes it off.
    expect(page.locator("#targetBoard .cell.sunk")).to_have_count(5)
    expect(page.locator("#theirTally")).to_have_attribute("aria-label", "4 of their 5 ships afloat")
    expect(theirs(page, hull[0])).to_have_attribute(
        "aria-label", "ABCDEFGHIJ"[hull[0] % 10] + f"{hull[0] // 10 + 1}, hit, Flagship sunk"
    )
    for cell in hull[5:-1]:
        fire(page, cell)
    page.evaluate("window.__starts.length = 0")
    fire(page, hull[-1])

    expect(html(page)).to_have_attribute("data-screen", "ending")
    expect(page.locator("#turnTag")).to_have_text("Fleet sunk!")
    # The last ship goes down first, then the fanfare: its four notes wait for the sinking.
    late = sorted(note["after"] for note in page.evaluate("window.__starts") if note["type"] == "triangle")[-4:]
    assert late == pytest.approx([1.8, 1.92, 2.04, 2.16], abs=0.01), late
    expect(html(page)).to_have_attribute("data-screen", "over")
    expect(page.locator("#turnTag")).to_have_text("You won!")
    expect(page.locator("#says")).to_have_text(
        "You sank the whole fleet in 17 shots. Your best yet against the Captain!"
    )
    expect(page.locator("#targetBoard .cell.sunk")).to_have_count(17)
    expect(page.locator("#fireBtn")).to_be_hidden()
    assert stored(page, "fogbound.stats")["captain"] == {"won": 1, "lost": 0, "best": 17}
    assert stored(page, "fogbound.save") is None  # nothing left to continue

    # Another game starts clean, and its first shot goes through: the winning
    # shot of the last one isn't still on its way.
    page.click("#againBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(page.locator("#targetBoard .cell.hit, #targetBoard .cell.miss, #targetBoard .cell.ship")).to_have_count(0)
    set_sail(page, COLUMNS)
    fire(page, 55)
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert state(page)["shots"] == 1 and len(state(page)["incoming"]) == 1

    page.keyboard.press("Escape")
    page.click("#leaveBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(page.locator("#levelNote")).to_have_text(
        "Sweeps the grid and follows up every hit. Won 1, lost 0, best win 17 shots."
    )
    assert errors == []


def test_losing_your_fleet_shows_the_ships_you_missed(page: Page, site_url, errors):
    new_game(page, site_url, level="cadet")
    set_sail(page)
    hull = enemy(page)
    water = [cell for cell in range(100) if cell not in hull][:17]
    page.evaluate("cells => window.__fog.script(cells)", squares(ROWS))  # the computer never misses
    for cell in water[:5]:
        fire(page, cell)
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(page.locator("#fleetBoard .cell.sunk")).to_have_count(5)
    expect(page.locator("#myTally")).to_have_attribute("aria-label", "4 of your 5 ships afloat")
    expect(page.locator("#says")).to_have_text("The computer fired at E1 and sank your Flagship.")
    for cell in water[5:]:
        fire(page, cell)

    expect(html(page)).to_have_attribute("data-screen", "over")
    expect(html(page)).to_have_attribute("data-turn", "none")
    expect(page.locator("#turnTag")).to_have_text("You lost")
    expect(page.locator("#says")).to_have_text("The computer sank your fleet. The ships you missed are showing now.")
    expect(page.locator("#targetBoard .cell.ghost")).to_have_count(17)
    expect(page.locator("#targetBoard .cell.miss")).to_have_count(17)
    expect(page.locator("#fleetBoard .cell.sunk")).to_have_count(17)
    assert stored(page, "fogbound.stats")["cadet"] == {"won": 0, "lost": 1, "best": None}

    page.click("#quitBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(html(page)).to_have_attribute("data-session", "none")
    expect(page.locator("#continueBtn")).to_be_hidden()
    expect(page.locator("#levelNote")).to_have_text("Fires mostly at random. Won 0, lost 1.")
    assert errors == []


def test_a_battle_is_kept_and_picked_up_after_a_reload(page: Page, site_url, errors):
    new_game(page, site_url, level="admiral")
    expect(page.locator("#continueBtn")).to_be_hidden()
    set_sail(page)
    hull = enemy(page)
    fire(page, hull[0])
    expect(html(page)).to_have_attribute("data-turn", "mine")
    shot_at = state(page)["incoming"]
    assert len(shot_at) == 1

    page.reload()
    expect(html(page)).to_have_attribute("data-screen", "menu")
    page.click("#levels button[data-level=cadet]")  # the kept game is still against the Admiral
    expect(page.locator("#continueBtn")).to_have_text("Continue against the Admiral")
    page.click("#continueBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(theirs(page, hull[0])).to_have_class("cell hit")
    expect(page.locator("#fleetBoard .cell.hit, #fleetBoard .cell.miss")).to_have_count(1)
    assert state(page)["fleet"] == ROWS and state(page)["incoming"] == shot_at
    assert state(page)["level"] == "admiral" and enemy(page) == hull

    # Leaving keeps it too, and a new game takes its place.
    page.keyboard.press("Escape")
    page.click("#leaveBtn")
    expect(page.locator("#continueBtn")).to_be_visible()
    page.click("#newBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    page.click("#readyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    assert state(page)["shots"] == 0 and state(page)["level"] == "cadet"
    assert errors == []


def test_a_kept_game_that_makes_no_sense_is_ignored(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    bad = [
        "not json",
        {"v": 1, "level": "captain", "boards": [{"ships": ROWS, "shots": []}], "turn": 0},
        {
            "v": 1,
            "level": "captain",
            "boards": [{"ships": ROWS, "shots": [3, 3]}, {"ships": COLUMNS, "shots": []}],
            "turn": 0,
        },
        {
            "v": 1,
            "level": "captain",
            "boards": [{"ships": ROWS[:4], "shots": []}, {"ships": COLUMNS, "shots": []}],
            "turn": 0,
        },
        {
            "v": 1,
            "level": "midshipman",
            "boards": [{"ships": ROWS, "shots": []}, {"ships": COLUMNS, "shots": []}],
            "turn": 0,
        },
        {
            "v": 1,
            "level": "captain",
            "boards": [{"ships": ROWS, "shots": []}, {"ships": COLUMNS, "shots": []}],
            "turn": 2,
        },
    ]
    for save in bad:
        page.evaluate(
            "save => localStorage.setItem('fogbound.save', typeof save === 'string' ? save : JSON.stringify(save))",
            save,
        )
        page.reload()
        expect(page.locator("#newBtn")).to_be_visible()
        expect(page.locator("#continueBtn")).to_be_hidden()
    assert errors == []


def test_how_to_play_opens_over_the_menu_and_the_game(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    page.click("#helpBtn")
    expect(html(page)).to_have_attribute("data-overlay", "help")
    expect(page.locator("#help")).to_be_visible()
    expect(page.locator("#menu")).to_have_attribute("inert", "")
    expect(page.locator("#fleetList li:nth-child(even)")).to_have_text(
        ["Flagship, 5 squares", "Cruiser, 4 squares", "Frigate, 3 squares", "Submarine, 3 squares", "Cutter, 2 squares"]
    )
    page.keyboard.press("Escape")
    expect(page.locator("#help")).to_be_hidden()
    expect(page.locator("#helpBtn")).to_be_focused()

    page.click("#newBtn")
    page.click("#menuBtn")
    page.click("#helpBtn2")
    expect(page.locator("#help")).to_be_visible()
    expect(page.locator("#pause")).to_be_hidden()
    page.keyboard.press("s")  # keys don't reach the game under a sheet
    fleet = state(page)["fleet"]
    page.click("#helpDone")
    expect(html(page)).to_have_attribute("data-overlay", "none")
    assert state(page)["fleet"] == fleet
    assert errors == []


def test_the_computer_follows_up_its_hits(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")

    def pick(level: str, shots: list[list[int]], sunk: list[list[int]] | None = None, seed: int = 1) -> int:
        return page.evaluate(
            "([level, seen, seed]) => window.__fog.pick(level, seen, seed)",
            [level, {"shots": shots, "sunk": sunk or []}, seed],
        )

    for seed in range(1, 13):
        # Hunting, the Captain sweeps every other square.
        cell = pick("captain", [], seed=seed)
        assert (cell // 10 + cell % 10) % 2 == 0
        # One hit: one of the squares beside it. Two in a line: one of the line's ends.
        assert pick("captain", [[44, 1]], seed=seed) in {34, 54, 43, 45}
        assert pick("captain", [[44, 1], [45, 1]], seed=seed) in {43, 46}
        assert pick("captain", [[44, 1], [45, 1], [43, 0]], seed=seed) == 46
        assert pick("admiral", [[44, 1]], seed=seed) in {34, 54, 43, 45}
        assert pick("admiral", [[44, 1], [45, 1]], seed=seed) in {43, 46}
        # A ship already sunk is settled: nothing beside it to follow up, so back to the sweep.
        cell = pick("captain", [[0, 1], [1, 1]], sunk=[[4, 0, 0, 1]], seed=seed)
        assert (cell // 10 + cell % 10) % 2 == 0 and cell > 1
        # With only the Cutter afloat, the Admiral fires where a Cutter could still lie: the two
        # open squares side by side, never the one with misses all round it.
        hits = [[cell, 1] for cell in squares(ROWS)[:15]]
        misses = [[cell, 0] for cell in range(100) if cell not in {55, 98, 99} and [cell, 1] not in hits]
        sunk = [[index, *ROWS[index]] for index in range(4)]
        assert pick("admiral", hits + misses, sunk=sunk, seed=seed) in {98, 99}

    # Nobody fires at a square twice, down to the last one.
    for level in ("cadet", "captain", "admiral"):
        assert pick(level, [[cell, 0] for cell in range(100) if cell != 37]) == 37
        assert pick(level, [[cell, 0] for cell in range(100)]) is None
    assert errors == []


def random_fleet(rng: random.Random) -> list[list[int]]:
    """A fleet laid out at random, as fogRandomFleet does it."""
    while True:
        taken: set[int] = set()
        ships = []
        for size in FLEET:
            for _ in range(400):
                across = rng.randint(0, 1)
                ship = [rng.randrange(10 if across else 11 - size), rng.randrange(11 - size if across else 10), across]
                cells = set(ship_cells(ship, size))
                if not taken & cells:
                    taken |= cells
                    ships.append(ship)
                    break
        if len(ships) == len(FLEET):
            return ships


def test_the_better_the_computer_the_fewer_shots_it_needs(page: Page, site_url, errors):
    """Each level plays forty fleets through to the end, alone: every game finishes,
    and the Admiral needs fewer shots than the Captain, who needs fewer than the Cadet."""
    page.goto(f"{site_url}/fogbound#debug")
    rng = random.Random(7)
    shots = page.evaluate(
        """(fleets) => {
          const play = (level, ships, seed) => {
            const cells = window.__fog.cells(ships);
            const hull = new Set(cells.flat());
            const fired = [];
            for (let n = 1; n <= 101; n++) {
              const shot = new Set(fired);
              const seen = {
                shots: fired.map((cell) => [cell, hull.has(cell) ? 1 : 0]),
                sunk: cells.flatMap((ship, i) => (ship.every((c) => shot.has(c)) ? [[i, ...ships[i]]] : [])),
              };
              if (seen.sunk.length === cells.length) return n - 1;
              const cell = window.__fog.pick(level, seen, seed * 1000 + n);
              if (cell === null || shot.has(cell)) return 999;   // gave up, or fired at a square twice
              fired.push(cell);
            }
            return 999;
          };
          const all = (level) => fleets.map((ships, i) => play(level, ships, i + 1));
          return { cadet: all('cadet'), captain: all('captain'), admiral: all('admiral') };
        }""",
        [random_fleet(rng) for _ in range(40)],
    )
    mean = {level: sum(games) / len(games) for level, games in shots.items()}
    assert all(17 <= n <= 100 for games in shots.values() for n in games), shots
    assert mean["admiral"] + 3 < mean["captain"] < mean["cadet"] - 5, mean
    assert mean["admiral"] < 50, mean
    assert errors == []


def test_without_a_worker_theres_only_the_computer(page: Page, site_url, errors):
    without_worker(page, site_url, "fogbound")
    page.goto(f"{site_url}/fogbound#debug")
    expect(page.locator("#newBtn")).to_be_visible()
    expect(page.locator("#friends")).to_be_hidden()
    page.evaluate("window.__fog.think(0)")
    page.click("#newBtn")
    set_sail(page)
    fire(page, 12)
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert errors == []


def test_a_battle_at_rest_doesnt_keep_rewriting_the_page(page: Page, site_url, errors):
    new_game(page, site_url)
    set_sail(page)
    fire(page, 12)
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert repeated_no_op_writes(page, seconds=2) == {}
    assert errors == []


def test_side_by_side_on_a_wide_screen(page: Page, site_url, errors):
    page.set_viewport_size({"width": 1280, "height": 800})
    new_game(page, site_url)
    set_sail(page)
    theirs_box = page.locator("#targetBoard").bounding_box()
    mine_box = page.locator("#fleetBoard").bounding_box()
    assert mine_box["x"] + mine_box["width"] <= theirs_box["x"]  # yours on the left, theirs on the right
    assert abs(mine_box["y"] - theirs_box["y"]) < 4 and abs(mine_box["width"] - theirs_box["width"]) < 4
    assert page.evaluate("document.documentElement.scrollHeight <= window.innerHeight")
    assert errors == []
