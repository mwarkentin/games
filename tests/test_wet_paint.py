"""Wet Paint: how each paint moves, mixes and dries, and the tools and controls over it.

In #debug the scene holds still and the board starts bare, until
window.__paint.step(seconds) moves it on, so a test sees the same seconds pass
however slow the machine is. __paint.glob(kind, recipe, x, y, radius) puts
paint straight on the board, __paint.at(x, y) says what's at a place, in
centimetres from the board's bottom left corner, and __paint.all() adds up the
wet paint.

The tests' browser has no graphics hardware. The page notices (Show.soft) and
works on a coarse board, a third as fine as a computer's, so tests ask what a
paint does, with room to spare, never for an exact height or shape.
"""

from __future__ import annotations

import base64
import json
import re

import pytest
from playwright.sync_api import Locator, Page, expect

from page_changes import repeated_no_op_writes

KEY = "wet-paint:settings"
PHONE = {"width": 375, "height": 740}
BLUE, YELLOW, WHITE = {"cyan": 1}, {"yellow": 1}, {"white": 1}
HIDE = """hidden => {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  document.dispatchEvent(new Event('visibilitychange'));
}"""


@pytest.fixture(autouse=True)
def on_a_phone(page: Page):
    page.set_viewport_size(PHONE)


def html(page: Page) -> Locator:
    return page.locator("html")


def start(page: Page, site_url: str, settings: dict | None = None, at: str = "#debug") -> None:
    """Open the page, from these kept settings if there are any, and wait for the board."""
    if settings is not None:
        page.goto(f"{site_url}/robots.txt")
        page.evaluate("([key, value]) => localStorage.setItem(key, value)", [KEY, json.dumps(settings)])
    page.goto(f"{site_url}/wet-paint{at}")
    playing(page)


def playing(page: Page) -> None:
    expect(html(page)).to_have_attribute("data-screen", "playing", timeout=30_000)  # shaders take a while without a GPU


def step(page: Page, seconds: float) -> dict:
    return page.evaluate("seconds => __paint.step(seconds, 1 / 30)", seconds)


def state(page: Page) -> dict:
    return page.evaluate("__paint.state()")


def glob(page: Page, kind: str, recipe: dict, x: float, y: float, r: float = 1.4) -> None:
    page.evaluate("a => __paint.glob(...a)", [kind, recipe, x, y, r])


def at(page: Page, x: float, y: float) -> dict:
    return page.evaluate("a => __paint.at(...a)", [x, y])


def all_of_it(page: Page) -> dict:
    return page.evaluate("__paint.all()")


def spot(page: Page, x: float, y: float) -> tuple[float, float]:
    """Where a place on the board is on the screen."""
    where = page.evaluate("a => __paint.where(...a)", [x, y])
    return where["x"], where["y"]


def drag(page: Page, *path: tuple[float, float]) -> None:
    """A stroke with the tool in hand, through these places on the board."""
    page.mouse.move(*spot(page, *path[0]))
    page.mouse.down()
    for place in path[1:]:
        page.mouse.move(*spot(page, *place), steps=4)
        step(page, 0.1)
    page.mouse.up()
    step(page, 0.1)


def pot(page: Page, name: str) -> Locator:
    return page.locator(f"[data-pot={name}]")


def fresh_board(page: Page, colour: str = "white") -> None:
    """Start one from My paintings, which keeps the one that's there first."""
    page.click("#rackBtn")
    expect(html(page)).to_have_attribute("data-rack", re.compile("ready|failed"))
    page.click(f"[data-board={colour}]")
    expect(html(page)).to_have_attribute("data-rack", "closed", timeout=15_000)


def carry(page: Page, name: str, x: float, y: float) -> None:
    """Drag a glob from its pot until the glob itself is over a place on the board."""
    pot(page, name).hover()
    page.mouse.down()
    page.mouse.move(*spot(page, x, y), steps=5)


# ---- paint ----


def test_yellow_and_blue_stirred_together_make_green(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "acrylic", YELLOW, 9.5, 14)
    glob(page, "acrylic", BLUE, 12.5, 14)
    step(page, 0.1)
    red, green, blue = at(page, 8.8, 14)["colour"]
    assert min(red, green) > 180 and blue < 90 and green < red, "not yellow"
    red, green, blue = at(page, 13.2, 14)["colour"]
    assert blue > 150 and red < 60, "not blue"
    before = all_of_it(page)["volume"]
    for _ in range(4):
        drag(page, (9, 14.4), (12.5, 14.4), (13, 13.4), (9.5, 13.4), (9, 14.4), (11, 15), (11, 13))
    middle = at(page, 11, 14)
    assert min(middle["pigments"]["yellow"], middle["pigments"]["cyan"]) > 0
    # How far green leads in any one place depends on the paint's texture, which is new each time, so it's the
    # greenest place along the stir that's asked about. (There it leads by 30 or more; in yellow alone, red leads.)
    colours = [at(page, x, 14)["colour"] for x in (9.5, 10, 10.5, 11, 11.5, 12, 12.5)]
    assert max(green - max(red, blue) for red, green, blue in colours) > 20, f"not green: {colours}"
    assert all_of_it(page)["volume"] == pytest.approx(before, rel=0.12), "stirring made paint, or lost it"
    assert errors == []


def test_oil_stands_where_pouring_paint_runs_flat(page: Page, site_url):
    start(page, site_url)
    glob(page, "oil", WHITE, 6, 20)
    glob(page, "pour", BLUE, 14, 10)
    oil, pour = at(page, 6, 20)["wet"], at(page, 14, 10)["wet"]
    step(page, 2)
    assert at(page, 6, 20)["wet"] > oil * 0.9
    assert at(page, 14, 10)["wet"] < pour * 0.35


def test_tipping_the_board_runs_what_can_run(page: Page, site_url):
    start(page, site_url)
    glob(page, "oil", WHITE, 6, 18)
    glob(page, "pour", BLUE, 15, 18)
    page.click("[data-hand=tip]")
    x, y = spot(page, 11, 14)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y + 90, steps=4)  # toward you
    expect(html(page)).to_have_attribute("data-hand", "tipping")
    assert step(page, 2)["tip"][1] < -0.3
    assert at(page, 15, 13.5)["kinds"]["pour"] > 0.03, "the pouring paint stayed put"
    assert at(page, 6, 14.5)["wet"] < 0.01, "the oil ran"
    page.mouse.up()
    assert step(page, 1.5)["tip"] == [0, 0]


def test_acrylic_dries_and_the_next_coat_goes_over_it(page: Page, site_url):
    start(page, site_url)
    glob(page, "acrylic", BLUE, 11, 14, 0.9)
    page.evaluate("for (let i = 0; i < 70; i++) __paint.step(2, 1 / 5)")
    dry = at(page, 11, 14)
    assert dry["wet"] == 0 and dry["dry"] > 0.2
    drag(page, (9, 14), (13, 14))
    after = at(page, 11, 14)
    assert after["colour"] == dry["colour"] and after["dry"] == pytest.approx(dry["dry"]), "it smeared"
    glob(page, "acrylic", YELLOW, 11, 14, 0.9)
    red, green, blue = at(page, 11, 14)["colour"]
    assert min(red, green) > 180 and blue < 90, "the blue shows through"
    drag(page, (9, 14), (13, 14))
    assert at(page, 11, 14)["pigments"]["cyan"] == 0, "the coats mixed"


def test_watercolour_spreads_then_dries_into_the_paper(page: Page, site_url):
    start(page, site_url)
    glob(page, "water", {"magenta": 1}, 11, 14, 0.7)
    paper = at(page, 3, 3)
    step(page, 1.5)
    wet = all_of_it(page)
    assert wet["highest"] < 0.2 and wet["covered"] > 20
    page.click("[data-hand=dryer]")
    page.mouse.move(*spot(page, 11, 14))
    page.mouse.down()
    page.evaluate("for (let i = 0; i < 20; i++) __paint.step(1, 1 / 10)")
    page.mouse.up()
    dry = at(page, 11, 14)
    assert dry["wet"] == 0, "still wet"
    assert dry["dry"] < 0.03, "it's a lump, not a stain"
    assert dry["colour"][1] < paper["colour"][1] - 20, "it left no colour"


def test_the_dryer_makes_puffy_paint_rise(page: Page, site_url):
    start(page, site_url)
    glob(page, "puff", YELLOW, 7, 14, 1.2)
    glob(page, "puff", YELLOW, 16, 14, 1.2)
    step(page, 0.2)
    warm, cool = at(page, 7, 14)["top"], at(page, 16, 14)["top"]
    page.click("[data-hand=dryer]")
    page.mouse.move(*spot(page, 7, 14))
    page.mouse.down()
    step(page, 3)
    page.mouse.up()
    assert at(page, 7, 14)["top"] > warm * 1.4
    assert at(page, 16, 14)["top"] < cool * 1.15


@pytest.mark.parametrize("hand", ["finger", "brush", "knife", "comb"])
def test_every_hand_tool_moves_paint_along(page: Page, site_url, errors, hand):
    start(page, site_url)
    glob(page, "oil", BLUE, 7, 14, 1.6)
    page.click(f"[data-hand={hand}]")
    expect(page.locator(f"[data-hand={hand}]")).to_have_attribute("aria-pressed", "true")
    before = all_of_it(page)["volume"]
    drag(page, (6, 14), (9, 14), (12, 14))
    assert max(at(page, 10.5, 14 + side)["wet"] for side in (-1, -0.5, 0, 0.5, 1)) > 0.01, "it dragged nothing"
    assert all_of_it(page)["volume"] == pytest.approx(before, rel=0.12)
    assert errors == []


def test_the_tube_draws_a_line_of_the_colour_chosen(page: Page, site_url):
    start(page, site_url, {"kind": "oil", "colour": "yellow", "tool": "tube"})
    drag(page, (5, 14), (11, 14), (17, 14))
    for x in (6, 11, 16):
        assert at(page, x, 14)["pigments"]["yellow"] > 0.1
    assert at(page, 11, 17)["wet"] == 0


# ---- globs ----


def test_a_glob_is_carried_from_its_pot_and_dropped(page: Page, site_url, errors):
    start(page, site_url)
    carry(page, "blue", 6, 20)
    expect(html(page)).to_have_attribute("data-hand", "holding")
    (held,) = step(page, 0.1)["globs"]
    assert held["state"] == "held" and held["up"] > 2
    assert all_of_it(page)["volume"] == 0
    page.mouse.up()
    expect(html(page)).to_have_attribute("data-hand", "idle")
    after = step(page, 1.5)
    assert after["globs"] == [] and after["settings"]["colour"] == "blue"
    x, y = held["at"]
    assert at(page, x, y)["pigments"]["blue"] > 0.3
    assert abs(x - 6) < 2.5, "it landed off to the side"
    assert errors == []


def test_a_glob_let_go_of_over_the_tray_goes_back(page: Page, site_url, errors):
    start(page, site_url)
    pot(page, "blue").hover()
    page.mouse.down()
    page.mouse.move(200, 560, steps=4)
    expect(page.locator("#held")).to_be_visible()
    page.mouse.up()
    step(page, 1)
    expect(page.locator("#held")).to_have_count(0)
    assert all_of_it(page)["volume"] == 0
    expect(html(page)).to_have_attribute("data-hand", "idle")
    expect(page.locator("#undoBtn")).to_be_disabled()
    assert errors == []


def test_a_press_on_a_pot_drops_a_glob_where_theres_room(page: Page, site_url):
    start(page, site_url)
    volumes = [0]
    for name in ("red", "white", "green"):
        pot(page, name).click()
        step(page, 1)
        volumes.append(all_of_it(page)["volume"])
        assert volumes[-1] > volumes[-2] + 2
        expect(pot(page, name)).to_have_attribute("aria-pressed", "true")
    assert all_of_it(page)["covered"] > 18, "they're all on top of each other"


def test_a_drop_of_pouring_paint_makes_room_for_itself(page: Page, site_url):
    """It shoves aside what it lands in, so drops in one place make rings."""
    start(page, site_url, {"kind": "pour"})
    for name in ("white", "red", "cyan"):
        carry(page, name, 11, 16)
        step(page, 0.1)
        page.mouse.up()
        step(page, 0.8)
    x, y = 11, state(page)["board"][1] / 2
    row = [at(page, x, y + d / 2)["pigments"] for d in range(-14, 24)]
    top = [max(p, key=p.get) for p in row if sum(p.values()) > 0.01]
    order = [name for i, name in enumerate(top) if i == 0 or top[i - 1] != name]
    assert order == ["white", "red", "cyan", "red", "white"]


# ---- undo, boards and mixes ----


def test_undo_takes_back_one_thing_at_a_time(page: Page, site_url):
    start(page, site_url)
    expect(page.locator("#undoBtn")).to_be_disabled()
    pot(page, "red").click()
    step(page, 1)
    before = all_of_it(page)
    pot(page, "blue").click()
    step(page, 1)
    assert all_of_it(page)["volume"] > before["volume"]
    page.click("#undoBtn")
    assert all_of_it(page) == before
    page.keyboard.press("z")
    assert all_of_it(page)["volume"] == 0
    expect(page.locator("#undoBtn")).to_be_disabled()


def test_a_board_of_another_colour(page: Page, site_url):
    start(page, site_url)
    assert min(at(page, 5, 5)["colour"]) > 200
    fresh_board(page, "black")
    expect(page.locator("#rack")).not_to_be_visible()
    assert max(at(page, 5, 5)["colour"]) < 60
    assert state(page)["settings"]["board"] == "black"


def test_the_dropper_keeps_a_mixture_and_says_whats_in_it(page: Page, site_url):
    start(page, site_url, {"tool": "knife"})
    glob(page, "oil", {"yellow": 0.75, "cyan": 0.25}, 11, 14)
    page.click("#mixBtn")
    expect(html(page)).to_have_attribute("data-tool", "dropper")
    page.mouse.click(*spot(page, 3, 24))  # bare board
    expect(page.locator("#hint")).to_contain_text("Try some wet paint")
    expect(html(page)).to_have_attribute("data-tool", "dropper")
    page.mouse.click(*spot(page, 11, 14))
    expect(page.locator("#hint")).to_have_text("Kept: 3 yellow, 1 phthalo.")
    expect(html(page)).to_have_attribute("data-tool", "knife")  # back to what was in hand
    mix = page.get_by_role("button", name="Your mix: 3 yellow, 1 phthalo")
    expect(mix).to_have_attribute("aria-pressed", "true")
    expect(mix.locator("canvas")).to_have_count(1)
    fresh_board(page)
    mix.click()
    step(page, 1)
    seen = page.evaluate("__paint.all()")
    assert seen["volume"] > 2
    page.wait_for_function("key => JSON.parse(localStorage.getItem(key) || '{}').mixes?.length === 1", arg=KEY)
    page.reload()
    playing(page)
    expect(mix).to_have_attribute("aria-pressed", "true")


def test_only_so_many_mixtures_are_kept(page: Page, site_url):
    start(page, site_url)
    glob(page, "oil", {"yellow": 0.5, "red": 0.5}, 11, 14)
    for _ in range(8):
        page.click("#mixBtn")
        page.mouse.click(*spot(page, 11, 14))
    expect(page.locator("#hint")).to_contain_text("Your oldest mix made room")
    expect(page.locator("[data-pot^=mix]")).to_have_count(7)


def test_a_picture_is_saved(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", {"red": 1}, 11, 14, 2)
    before = state(page)
    page.click("#handoutBtn")
    with page.expect_download() as saving:
        page.click("#saveBtn")
    assert saving.value.suggested_filename == "wet-paint.jpg"
    data = saving.value.path().read_bytes()
    assert data[:3] == b"\xff\xd8\xff", "it isn't a JPEG"
    width, height, *red = page.evaluate(
        """async data => {
          const picture = await createImageBitmap(await (await fetch('data:image/jpeg;base64,' + data)).blob());
          const to = new OffscreenCanvas(picture.width, picture.height).getContext('2d');
          to.drawImage(picture, 0, 0);
          return [picture.width, picture.height, ...to.getImageData(picture.width / 2, picture.height / 2, 1, 1).data];
        }""",
        base64.b64encode(data).decode(),
    )
    assert height == 500 and 370 < width < 420  # the board's shape
    assert red[0] > red[1] + 60, f"the paint isn't in it: {red}"
    after = state(page)
    assert after["eye"] == before["eye"] and after["canvas"] == before["canvas"]
    assert errors == []


# ---- hands and keys ----


def test_two_fingers_zoom_and_take_back_the_dab_the_first_one_made(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", BLUE, 11, 14, 1.6)
    before = all_of_it(page)
    x, y = spot(page, 11, 14)
    touch = """([type, id, x, y]) => {
      const at = { pointerId: id, pointerType: 'touch', clientX: x, clientY: y, bubbles: true, isPrimary: id === 11 };
      document.getElementById('view').dispatchEvent(new PointerEvent(type, at));
    }"""
    page.evaluate("Element.prototype.setPointerCapture = () => {}")  # only a real finger can be captured
    page.evaluate(
        "([touch, a, b]) => { const f = eval(touch); f(a); f(b); }",
        [touch, ["pointerdown", 11, x - 30, y], ["pointerdown", 12, x + 30, y]],
    )
    expect(html(page)).to_have_attribute("data-hand", "pinching")
    page.evaluate(touch, ["pointermove", 12, x + 90, y])
    assert step(page, 0.1)["eye"]["zoom"] == pytest.approx(2)
    assert all_of_it(page)["highest"] == pytest.approx(before["highest"], rel=0.02)
    page.evaluate(touch, ["pointerup", 12, x + 90, y])
    expect(html(page)).to_have_attribute("data-hand", "panning")  # the finger left doesn't start painting
    page.evaluate(touch, ["pointerup", 11, x - 30, y])
    expect(html(page)).to_have_attribute("data-hand", "idle")
    assert errors == []


def test_dragging_the_table_looks_round_and_the_wheel_zooms(page: Page, site_url):
    start(page, site_url)
    was = state(page)["eye"]
    page.mouse.move(8, 80)
    page.mouse.down()
    page.mouse.move(68, 110, steps=3)
    expect(html(page)).to_have_attribute("data-hand", "looking")
    now = step(page, 0.05)["eye"]
    page.mouse.up()
    assert now["az"] < was["az"] - 0.2 and now["el"] > was["el"] + 0.1
    page.mouse.wheel(0, -400)
    page.wait_for_function("__paint.state().eye.zoom > 1.5")


def test_the_keyboard_can_do_it_all(page: Page, site_url, errors):
    start(page, site_url)
    width, height = state(page)["board"]
    page.focus("#view")
    page.keyboard.down("ArrowLeft")
    step(page, 0.4)
    page.keyboard.up("ArrowLeft")
    pot(page, "blue").focus()
    page.keyboard.press("Enter")
    step(page, 1)
    x, y = width / 2 - 0.4 * 13, height / 2
    dollop = at(page, x, y)["wet"]
    assert dollop > 0.3, "it didn't drop where the keyboard's finger is"
    page.focus("#view")
    page.keyboard.down(" ")
    expect(html(page)).to_have_attribute("data-hand", "working")
    page.keyboard.down("ArrowRight")
    step(page, 0.3)
    page.keyboard.up("ArrowRight")
    page.keyboard.up(" ")
    expect(html(page)).to_have_attribute("data-hand", "idle")
    assert at(page, x + 2.6, y)["wet"] > 0.02, "it dragged nothing"
    for key, tool in {"3": "knife", "6": "dryer", "1": "finger"}.items():
        page.keyboard.press(key)
        expect(html(page)).to_have_attribute("data-tool", tool)
    page.keyboard.press("Shift+ArrowLeft")
    page.keyboard.press("+")
    eye = state(page)["eye"]
    assert eye["az"] != 0 and eye["zoom"] > 1
    page.keyboard.press("0")
    assert state(page)["eye"] == {"az": 0, "el": 1.05, "zoom": 1}
    assert errors == []


# ---- the page ----


def test_it_starts_with_some_paint_to_get_a_finger_into(page: Page, site_url, errors):
    start(page, site_url, at="")
    expect(page.locator("#hint")).to_have_text(
        "Get your finger in it. Drag more colours from the pots.", timeout=15_000
    )
    assert repeated_no_op_writes(page) == {}
    assert errors == []


def test_everything_waits_while_the_tab_is_hidden(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", BLUE, 11, 14)
    page.mouse.move(*spot(page, 11, 14))
    page.mouse.down()
    expect(html(page)).to_have_attribute("data-hand", "working")
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-screen", "paused")
    expect(html(page)).to_have_attribute("data-hand", "idle")
    page.mouse.up()
    page.evaluate(HIDE, False)
    expect(html(page)).to_have_attribute("data-screen", "playing")
    assert errors == []


def test_settings_are_kept(page: Page, site_url):
    start(page, site_url)
    page.click("[data-kind=puff]")
    pot(page, "violet").click()
    page.click("[data-hand=comb]")
    page.click("#sizeBtn")
    page.click("#soundBtn")
    expect(page.locator("#says")).to_contain_text("foam")
    page.wait_for_function(
        "key => { const s = JSON.parse(localStorage.getItem(key) || '{}'); return s.size === 2 && !s.sound; }", arg=KEY
    )
    page.reload()
    playing(page)
    now = state(page)
    assert now["tool"] == "comb"
    assert now["settings"] == {
        "kind": "puff",
        "colour": "violet",
        "size": 2,
        "board": "white",
        "big": "regular",
        "pattern": "plain",
        "sound": False,
        "tilt": True,
        "mixes": [],
        "signature": None,
    }
    expect(page.locator("[data-kind=puff]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#sizeBtn")).to_have_accessible_name("Size: Large")


@pytest.mark.parametrize(
    "kept",
    [
        "not json",
        "[]",
        "null",
        json.dumps(
            {
                "kind": "constructor",
                "colour": "mix3",
                "size": 9,
                "board": "toString",
                "big": "constructor",
                "pattern": "valueOf",
                "tool": "dropper",
                "mixes": 4,
            }
        ),
        json.dumps({"mixes": [None, {}, {"yellow": -1}, {"red": "2"}, {"constructor": 3}], "colour": "mix0"}),
        json.dumps({"signature": {"ink": "constructor", "lines": [[1, 2]]}}),
        json.dumps({"signature": {"ink": "red", "lines": [[1, 2, 3], [9999, 0]]}}),
    ],
)
def test_kept_settings_that_make_no_sense_are_put_right(page: Page, site_url, errors, kept):
    page.goto(f"{site_url}/robots.txt")
    page.evaluate("([key, value]) => localStorage.setItem(key, value)", [KEY, kept])
    start(page, site_url)
    now = state(page)
    assert now["tool"] == "finger"
    assert now["settings"] == {
        "kind": "oil",
        "colour": "red",
        "size": 1,
        "board": "white",
        "big": "regular",
        "pattern": "plain",
        "sound": True,
        "tilt": True,
        "mixes": [],
        "signature": None,
    }
    assert errors == []


def test_sound_waits_for_a_tap_and_stops_with_the_tab(page: Page, site_url, errors):
    start(page, site_url)
    expect(html(page)).to_have_attribute("data-sound", "waiting")
    page.click("[data-hand=brush]")
    expect(html(page)).to_have_attribute("data-sound", "playing")
    pot(page, "red").click()
    step(page, 1)  # a plop, and a squelch
    drag(page, (8, 14), (14, 14))
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-sound", "waiting")
    page.evaluate(HIDE, False)
    expect(html(page)).to_have_attribute("data-sound", "playing")
    page.click("#soundBtn")
    expect(html(page)).to_have_attribute("data-sound", "off")
    expect(page.locator("#soundBtn")).to_have_attribute("aria-pressed", "false")
    assert errors == []


@pytest.mark.parametrize(
    "size", [(320, 568), (375, 667), (430, 932), (667, 375), (820, 1180), (1024, 768), (1440, 900)]
)
def test_the_tray_fits_and_leaves_the_board_in_view(page: Page, site_url, size):
    width, height = size
    page.set_viewport_size({"width": width, "height": height})
    start(page, site_url)
    step(page, 0.1)
    tray = page.locator("#tray").bounding_box()
    assert tray["x"] >= 0 and tray["y"] >= 0
    assert tray["x"] + tray["width"] <= width and tray["y"] + tray["height"] <= height + 1
    hands = page.locator("#hands button").all()
    assert len(hands) == 8
    for button in [*hands, *page.locator("#kinds button").all(), *page.locator("#acts button").all()]:
        box = button.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
        assert box["y"] >= 0 and box["y"] + box["height"] <= height
        assert button.evaluate("b => b.scrollWidth <= b.clientWidth + 1"), "its words don't fit"
    # The sign is whole and clear of the buttons, or where there's no room it's left to screen readers.
    sign, first = page.locator("h1").bounding_box(), page.locator("#undoBtn").bounding_box()
    assert (
        sign["width"] == 1
        if size in [(320, 568), (667, 375)]
        else page.locator("h1").evaluate("h => h.clientWidth > 40 && h.scrollWidth <= h.clientWidth")
    )
    assert sign["x"] + sign["width"] < first["x"]
    expect(page.get_by_role("heading", name="Wet Paint", exact=True)).to_be_attached()
    across, up = state(page)["board"]
    for corner in [(0, 0), (across, 0), (0, up), (across, up)]:
        x, y = spot(page, *corner)
        assert 0 <= x <= width and 0 <= y <= height, "a corner of the board is off the screen"
        beside = tray["x"] > width * 0.4
        assert x < tray["x"] if beside else y < tray["y"] + 1, "a corner of the board is behind the tray"


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_studio_follows_the_devices_colours(page: Page, site_url, scheme):
    page.emulate_media(color_scheme=scheme)
    start(page, site_url)
    enamel = page.locator("#tray").evaluate("t => getComputedStyle(t).backgroundColor")
    assert (sum(json.loads(enamel.replace("rgb(", "[").replace(")", "]"))) > 600) == (scheme == "light")


def test_with_reduced_motion_a_glob_is_just_there(page: Page, site_url):
    page.emulate_media(reduced_motion="reduce")
    start(page, site_url)
    pot(page, "red").click()
    page.evaluate("__paint.step(.25, 1 / 60)")
    assert all_of_it(page)["volume"] > 2


def test_without_webgl_2_a_card_says_so_and_takes_the_feedback_link(page: Page, site_url, errors):
    page.add_init_script(
        """const get = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
          return kind === 'webgl2' ? null : get.call(this, kind, ...rest);
        };"""
    )
    page.goto(f"{site_url}/wet-paint")
    expect(html(page)).to_have_attribute("data-screen", "failed")
    expect(page.get_by_role("alert")).to_contain_text("WebGL 2")
    expect(page.locator("#oops [data-feedback]")).to_be_visible()
    expect(page.locator("#again")).not_to_be_visible()
    expect(page.locator("#tray")).not_to_be_visible()
    assert errors == []


def test_losing_the_graphics_offers_to_start_again(page: Page, site_url):
    start(page, site_url)
    page.evaluate(
        "document.getElementById('view').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext()"
    )
    expect(html(page)).to_have_attribute("data-screen", "failed")
    page.click("#again")
    playing(page)
