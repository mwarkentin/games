"""Wet Paint: boards bigger than the screen, getting around them, and patterns to colour in.

On a bigger board only the part where paint could be moving is worked out at
each step, so these ask that no paint goes missing where that part ends. On a
pattern, __paint.shapes() says how much paint each shape holds, so a leak from
one to the next is a number. See test_wet_paint.py for the rest.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from test_wet_paint import (
    BLUE,
    PHONE,
    WHITE,
    YELLOW,
    all_of_it,
    at,
    drag,
    glob,
    html,
    playing,
    pot,
    spot,
    start,
    state,
    step,
)
from test_wet_paint_paintings import FULL, kept, rack

PATTERNS = ["pebbles", "waves", "shards", "rings", "petals", "hills"]
TOUCH = """([type, id, x, y]) => document.getElementById('view').dispatchEvent(
  new PointerEvent(type, { pointerId: id, pointerType: 'touch', clientX: x, clientY: y, bubbles: true }))"""


@pytest.fixture(autouse=True)
def on_a_phone(page: Page):
    page.set_viewport_size(PHONE)


def board(page: Page, big: str = "regular", pattern: str = "plain", colour: str = "white") -> dict:
    """Start one of this size, with this printed on it."""
    page.click("#rackBtn")
    expect(html(page)).to_have_attribute("data-rack", re.compile("ready|failed"))
    page.click(f"[data-big={big}]")
    page.click(f"[data-print={pattern}]")
    page.click(f"[data-board={colour}]")
    expect(html(page)).to_have_attribute("data-rack", "closed", timeout=15_000)
    return step(page, 0.1)


def shapes(page: Page) -> list[dict]:
    """The pattern's shapes, the biggest first, with no paint on the lines between them."""
    found = page.evaluate("__paint.shapes()")
    assert found["onLines"] == 0, "there's paint on the lines"
    return sorted(found["shapes"], key=lambda s: -s["area"])


def inside(page: Page) -> list[float]:
    """The middle of a good big shape that's nowhere near the edge of a regular board, which paint can run off."""
    return next(s["at"] for s in shapes(page) if 6 < s["at"][0] < 16 and 6 < s["at"][1] < 22)


def put_away(page: Page) -> None:
    step(page, 1.5)  # a bigger one waits longer
    kept(page)


def painted(page: Page) -> list[list[float]]:
    return [s["at"] for s in shapes(page) if s["paint"] > 0]


def zoom_in(page: Page, x: float, y: float, far: float = 700) -> dict:
    """Scroll in on a place on the board."""
    page.mouse.move(*spot(page, x, y))
    was = state(page)["eye"]["zoom"]
    page.mouse.wheel(0, -far)
    page.wait_for_function("was => __paint.state().eye.zoom > was", arg=was)
    return step(page, 0.1)


# ---- sizes ----


@pytest.mark.parametrize("big, size", [("large", [33, 42]), ("huge", [55, 70])])
def test_a_bigger_board_is_kept_at_its_size(page: Page, site_url, errors, big, size):
    start(page, site_url)
    assert board(page, big)["board"] == size
    glob(page, "oil", YELLOW, 6, 6)
    glob(page, "pour", BLUE, size[0] - 6, size[1] - 6)
    step(page, 3)
    before = all_of_it(page)["volume"]
    put_away(page)
    page.reload()
    playing(page)
    now = state(page)
    assert now["board"] == size and now["settings"]["big"] == big
    assert at(page, 6, 6)["pigments"]["yellow"] > 0.1
    assert at(page, size[0] - 6, size[1] - 6)["pigments"]["cyan"] > 0
    assert all_of_it(page)["volume"] == pytest.approx(before, rel=0.03)
    assert errors == []


def test_a_bigger_board_lies_on_its_side_where_theres_room(page: Page, site_url):
    page.set_viewport_size({"width": 1280, "height": 800})
    start(page, site_url)
    page.click("#rackBtn")
    expect(page.locator("[data-big=huge]")).to_have_text("Huge70 × 55 cm")
    page.click("#rackShut")
    assert board(page, "huge")["board"] == [70, 55]


def test_no_paint_is_lost_where_the_part_being_worked_out_ends(page: Page, site_url, errors):
    start(page, site_url)
    board(page, "huge")
    glob(page, "pour", BLUE, 10, 12, 2.2)
    volume = all_of_it(page)["volume"]
    for _ in range(4):
        step(page, 1)
        assert all_of_it(page)["volume"] == pytest.approx(volume, rel=0.02), "as it ran"
    glob(page, "oil", YELLOW, 45, 60, 2.2)  # a long way off
    glob(page, "oil", WHITE, 45, 57, 2.2)
    volume = all_of_it(page)["volume"]
    drag(page, (45, 62), (45, 55), (42, 58))
    step(page, 4)
    assert all_of_it(page)["volume"] == pytest.approx(volume, rel=0.04), "as it was stirred"
    assert at(page, 10, 12)["pigments"]["cyan"] > 0
    assert errors == []


def test_running_paint_goes_all_the_way_down_a_huge_board(page: Page, site_url):
    start(page, site_url)
    board(page, "huge")
    glob(page, "pour", BLUE, 27, 50, 2.7)
    step(page, 0.5)
    page.click("[data-hand=tip]")
    x, y = spot(page, 27, 40)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x, y + 200, steps=3)
    step(page, 5)
    page.mouse.up()
    assert at(page, 27, 30)["wet"] > 0.002, "it stopped short"


def test_what_is_dried_away_from_everything_else_is_dry(page: Page, site_url):
    start(page, site_url)
    board(page, "huge")
    glob(page, "acrylic", YELLOW, 12, 14, 0.6)
    glob(page, "oil", BLUE, 40, 50, 1.4)
    step(page, 40)
    page.click("[data-hand=dryer]")
    page.mouse.move(*spot(page, 12, 14))
    page.mouse.down()
    step(page, 25)
    page.mouse.up()
    step(page, 1)
    here = at(page, 12, 14)
    assert here["wet"] == 0 or here["set"] > 0.9
    assert at(page, 40, 50)["set"] < 0.1, "oil doesn't dry"


def test_undo_on_a_bigger_board(page: Page, site_url, errors):
    start(page, site_url)
    board(page, "huge")
    glob(page, "oil", YELLOW, 12, 14, 2)
    step(page, 3)
    before = at(page, 12, 14)["wet"]
    glob(page, "pour", BLUE, 40, 50, 2)
    step(page, 3)
    page.click("#undoBtn")
    step(page, 4)
    assert at(page, 12, 14)["wet"] == pytest.approx(before, rel=0.05)
    assert at(page, 40, 50)["wet"] == 0
    page.click("#undoBtn")
    step(page, 1)
    assert all_of_it(page)["volume"] == 0
    assert errors == []


def test_the_giant_size_is_for_bigger_boards(page: Page, site_url):
    start(page, site_url)
    board(page, "large")
    size = page.locator("#sizeBtn")
    names = []
    for _ in range(4):
        size.click()
        names.append(size.get_attribute("aria-label").removeprefix("Size: "))
    assert names == ["Large", "Giant", "Small", "Medium"]
    size.click()
    size.click()
    expect(size).to_have_accessible_name("Size: Giant")
    board(page, "regular")
    expect(size).to_have_accessible_name("Size: Large")


def test_a_board_of_another_size_asks_first_if_this_one_cant_be_kept(page: Page, site_url):
    page.add_init_script(FULL)
    start(page, site_url)
    page.evaluate("window.full = true")
    glob(page, "oil", YELLOW, 11, 14)
    step(page, 0.1)
    page.click("#rackBtn")
    expect(html(page)).to_have_attribute("data-kept", "failed", timeout=15_000)
    page.click("[data-big=large]")
    page.click("[data-board=white]")
    expect(page.locator("#rackSays")).to_contain_text("gone for good")
    expect(html(page)).to_have_attribute("data-rack", "ready")
    assert at(page, 11, 14)["wet"] > 0, "it's gone already"
    page.click("[data-board=kraft]")  # another colour is another question
    expect(html(page)).to_have_attribute("data-rack", "ready")
    assert state(page)["board"] == [22, 28]
    page.click("[data-board=kraft]")
    expect(html(page)).to_have_attribute("data-rack", "closed")
    assert state(page)["board"] == [33, 42]
    assert all_of_it(page)["volume"] == 0


# ---- getting around ----


@pytest.mark.parametrize("big, most", [("regular", 4), ("huge", 10)])
def test_scrolling_zooms_in_on_the_pointer(page: Page, site_url, big, most):
    start(page, site_url)
    now = board(page, big)
    expect(page.locator("#map")).to_be_hidden()
    place = [now["board"][0] * 0.3, now["board"][1] * 0.7]
    before = spot(page, *place)
    after = zoom_in(page, *place)
    assert after["cursor"] == pytest.approx(place, abs=0.6), "the ring isn't under the pointer"
    assert after["eye"]["zoom"] > 2
    assert spot(page, *place) == pytest.approx(before, abs=12), "it went from under the pointer"
    expect(page.locator("#map")).to_be_visible()
    for _ in range(4):
        page.mouse.wheel(0, -2000)
    page.wait_for_function("most => __paint.state().eye.zoom === most", arg=most)
    for _ in range(4):
        page.mouse.wheel(0, 3000)
    page.wait_for_function("__paint.state().eye.zoom === .7")
    assert step(page, 0.1)["over"] == [0, 0], "zoomed out, it's the middle again"
    expect(page.locator("#map")).to_be_hidden()


def test_two_fingers_go_along_a_board_thats_zoomed_in(page: Page, site_url, errors):
    start(page, site_url)
    board(page, "huge")
    zoom_in(page, 27, 35)
    before = state(page)
    x, y = 180, 260
    under = page.evaluate("a => __paint.under(...a)", [x, y])
    page.evaluate("Element.prototype.setPointerCapture = () => {}")  # only a real finger can be captured
    moves = [["pointerdown", 11, x - 40, y], ["pointerdown", 12, x + 40, y]]
    for i in range(1, 11):
        moves += [["pointermove", id, x + side + 6 * i, y + 5 * i] for id, side in [(11, -40), (12, 40)]]
    page.evaluate("([touch, ...all]) => all.forEach(eval(touch))", [TOUCH, *moves])
    after = step(page, 0.1)
    assert after["eye"]["zoom"] == pytest.approx(before["eye"]["zoom"], rel=0.01)
    assert after["eye"]["az"] == before["eye"]["az"], "it looked round as well"
    assert spot(page, *under) == pytest.approx((x + 60, y + 50), abs=4), "it isn't under the fingers"
    page.evaluate(TOUCH, ["pointerup", 12, x + 100, y + 50])
    page.evaluate(TOUCH, ["pointermove", 11, x, y + 50])
    page.evaluate(TOUCH, ["pointerup", 11, x, y + 50])
    expect(html(page)).to_have_attribute("data-hand", "idle")
    assert spot(page, *under)[0] == pytest.approx(x + 40, abs=4), "the finger that's left goes on with it"
    assert all_of_it(page)["volume"] == 0 and not page.locator("#undoBtn").is_enabled(), "it painted"
    assert errors == []


def test_the_map_and_the_middle_button_go_along_too(page: Page, site_url, errors):
    start(page, site_url)
    board(page, "huge")
    zoom_in(page, 27, 35)
    box = page.locator("#map").bounding_box()
    assert box["height"] / box["width"] == pytest.approx(70 / 55, rel=0.08)
    page.mouse.move(box["x"] + box["width"] * 0.25, box["y"] + box["height"] * 0.25)
    page.mouse.down()
    expect(html(page)).to_have_attribute("data-hand", "panning")
    over = step(page, 0.1)["over"]
    assert over == pytest.approx([-55 / 4, 70 / 4], abs=2)
    page.mouse.move(box["x"] - 300, box["y"] + 900)
    corner = step(page, 0.1)["over"]
    assert -27.5 <= corner[0] < over[0] and -35 <= corner[1] < 0, "it stops at the board's edges"
    page.mouse.up()
    expect(html(page)).to_have_attribute("data-hand", "idle")

    page.mouse.move(200, 300)
    page.mouse.down(button="middle")
    page.mouse.move(150, 360, steps=3)
    page.mouse.up(button="middle")
    now = step(page, 0.1)["over"]
    assert now[0] > corner[0] and now[1] > corner[1]
    page.focus("#view")
    page.keyboard.press("0")
    now = step(page, 0.1)
    assert now["over"] == [0, 0] and now["eye"]["zoom"] == 1
    assert errors == []


def test_the_keyboards_finger_takes_the_view_with_it(page: Page, site_url):
    start(page, site_url)
    board(page, "huge")
    page.focus("#view")
    for _ in range(8):
        page.keyboard.press("+")
    page.keyboard.press("ArrowRight")
    page.keyboard.down("ArrowRight")
    now = step(page, 1.6)
    page.keyboard.up("ArrowRight")
    assert now["over"][0] > 5
    page.keyboard.down(" ")
    step(page, 0.1)
    expect(html(page)).to_have_attribute("data-hand", "working")
    page.keyboard.up(" ")


def test_a_pot_drops_its_glob_in_sight(page: Page, site_url):
    start(page, site_url)
    board(page, "huge")
    zoom_in(page, 45, 60, 900)
    for name in ("red", "blue", "yellow"):
        pot(page, name).click()
        x, y = spot(page, *state(page)["globs"][-1]["at"])
        assert 0 < x < PHONE["width"] and 0 < y < page.locator("#tray").bounding_box()["y"]


def test_a_picture_and_a_kept_painting_have_all_of_the_board(page: Page, site_url):
    """However far in you were, and with the view as it was afterwards."""
    start(page, site_url)
    board(page, "large")
    glob(page, "oil", BLUE, 6, 6, 2.4)
    before = zoom_in(page, 28, 36)
    put_away(page)
    after = state(page)
    assert after["eye"] == before["eye"] and after["over"] == before["over"]
    cards = rack(page)
    blue = (
        cards.nth(0)
        .locator("img")
        .evaluate(
            """async (img) => {
          await img.decode();
          const c = Object.assign(document.createElement('canvas'), { width: img.naturalWidth, height: img.naturalHeight }).getContext('2d');
          c.drawImage(img, 0, 0);
          return [...c.getImageData(c.canvas.width * 6 / 33, c.canvas.height * 36 / 42, 1, 1).data];
        }"""
        )
    )
    assert blue[2] > blue[0] + 40, f"the glob isn't in the picture: {blue}"


# ---- patterns ----


@pytest.mark.parametrize("pattern", PATTERNS)
def test_every_pattern_has_shapes_to_fill(page: Page, site_url, errors, pattern):
    start(page, site_url)
    for big, size, least in [("regular", 22 * 28, 10), ("huge", 55 * 70, 25)]:
        assert board(page, big, pattern, "black")["lined"]
        found = shapes(page)
        assert len(found) >= least
        assert all(s["area"] >= 0.5 for s in found), "one's too small to fill"
        assert sum(s["area"] for s in found) > size * 0.6, "it's mostly lines"
        assert found[0]["area"] < size * 0.35, "it's mostly one shape"
    assert errors == []


def test_no_two_patterns_are_alike_and_its_the_one_shown(page: Page, site_url):
    start(page, site_url)
    first = [s["at"] for s in (board(page, pattern="shards"), shapes(page))[1]]
    assert first != [s["at"] for s in (board(page, pattern="shards"), shapes(page))[1]]
    picture = "document.querySelector('[data-print=rings] canvas').toDataURL()"
    page.click("#rackBtn")
    was = page.evaluate(picture)
    page.click("#shuffleBtn")
    assert page.evaluate(picture) != was
    # the middle of each shape on the board is clear on the picture of it, too
    page.evaluate("window.shown = document.querySelector('[data-print=pebbles] canvas')")
    page.click("[data-print=pebbles]")
    page.click("[data-board=white]")
    expect(html(page)).to_have_attribute("data-rack", "closed")
    places = [s["at"] for s in shapes(page)]
    inked = page.evaluate(
        """(places) => places.filter(([x, y]) => {
          const { width, height } = shown;
          return shown.getContext('2d').getImageData(x / 22 * width, (1 - y / 28) * height, 1, 1).data[3] > 128;
        }).length""",
        places,
    )
    assert inked == 0


@pytest.mark.parametrize("kind", ["oil", "water", "pour"])
def test_paint_stays_in_its_shape_however_its_tipped(page: Page, site_url, errors, kind):
    start(page, site_url)
    board(page, pattern="pebbles")
    place = inside(page)
    glob(page, kind, BLUE, *place, 0.8)
    step(page, 1.5)
    assert painted(page) == [place]
    volume = all_of_it(page)["volume"]
    page.click("[data-hand=tip]")
    x, y = spot(page, 11, 14)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 150, y - 150, steps=3)
    step(page, 3)
    page.mouse.up()
    step(page, 1)
    assert painted(page) == [place], "it got out"
    if kind != "water":  # which dries
        assert all_of_it(page)["volume"] == pytest.approx(volume, rel=0.01)
    assert errors == []


def test_each_glob_goes_in_a_shape_of_its_own(page: Page, site_url):
    start(page, site_url)
    board(page, pattern="shards")
    page.click("[data-kind=pour]")
    for n, name in enumerate(["red", "blue", "yellow", "green"], 1):
        pot(page, name).click()
        step(page, 1.5)
        assert len(painted(page)) == n


@pytest.mark.parametrize("tool", ["finger", "comb", "tube"])
def test_a_stroke_stays_in_the_shape_it_starts_in(page: Page, site_url, tool):
    start(page, site_url)
    board(page, pattern="pebbles")
    here, there = [s["at"] for s in shapes(page) if 6 < s["at"][0] < 16 and 6 < s["at"][1] < 22][:2]
    for recipe, place in [(YELLOW, here), (BLUE, there)]:
        glob(page, "oil", recipe, *place, 0.7)
    # these went on wherever they fell, so it's what's added or moved from here that counts
    step(page, 0.2)
    before = {tuple(s["at"]): s["paint"] for s in shapes(page)}
    page.click(f"[data-hand={tool}]")
    drag(page, here, there, here)
    step(page, 1)
    after = {tuple(s["at"]): s["paint"] for s in shapes(page)}
    others = [k for k in before if k != tuple(here)]
    assert [after[k] for k in others] == pytest.approx([before[k] for k in others], abs=0.02)
    if tool == "tube":
        assert after[tuple(here)] > before[tuple(here)] + 0.05
    assert at(page, *there)["pigments"]["yellow"] == 0, "it was dragged across"


@pytest.mark.parametrize("tool", ["finger", "brush", "knife", "comb"])
def test_scrubbing_against_the_lines_doesnt_wear_paint_away(page: Page, site_url, tool):
    start(page, site_url)
    board(page, pattern="pebbles")
    x, y = inside(page)
    glob(page, "oil", BLUE, x, y, 0.8)
    step(page, 0.3)
    volume = all_of_it(page)["volume"]
    page.click(f"[data-hand={tool}]")
    drag(page, (x, y), (x + 1.5, y), (x - 1.5, y), (x, y + 1.5), (x, y - 1.5), (x + 1, y + 1), (x - 1, y - 1), (x, y))
    assert painted(page) == [[x, y]]
    assert all_of_it(page)["volume"] == pytest.approx(volume, rel=0.05)


def test_a_pattern_is_kept_and_undone_with_the_painting(page: Page, site_url, errors):
    start(page, site_url)
    board(page, "large", "petals", "kraft")
    page.click("[data-kind=pour]")
    pot(page, "white").click()
    step(page, 1.5)
    before = shapes(page)
    put_away(page)
    page.reload()
    playing(page)
    after = shapes(page)
    assert len(after) == len(before)
    assert [s["area"] for s in after] == pytest.approx([s["area"] for s in before], rel=0.01)
    [place] = painted(page)
    pot(page, "blue").click()
    step(page, 1.5)
    assert len(painted(page)) == 2
    page.click("#undoBtn")
    step(page, 1)
    assert painted(page) == [place]
    assert errors == []


def test_a_fresh_pattern_can_be_undone_where_nothing_can_be_kept(page: Page, site_url):
    page.add_init_script(FULL)
    start(page, site_url)
    page.evaluate("window.full = true")
    glob(page, "oil", YELLOW, 11, 14)
    step(page, 0.1)
    assert board(page, pattern="waves")["lined"]
    page.click("#undoBtn")
    assert not step(page, 0.1)["lined"]
    assert at(page, 11, 14)["wet"] > 0


def test_the_page_opens_with_a_plain_board(page: Page, site_url):
    """Of the size chosen last, as nothing's been asked for yet."""
    start(page, site_url, {"big": "large", "pattern": "hills", "size": 3})
    now = state(page)
    assert now["board"] == [33, 42] and not now["lined"]
    assert now["settings"]["pattern"] == "hills" and now["settings"]["size"] == 3
