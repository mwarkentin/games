"""Folderol: drawing, folding it over, handing it on, and unfolding the picture.

Drawings are made with the mouse, at places given as how far across and down the
paper. `__folderol` (in #debug) says how the game stands, what colour a canvas is
at a place, and how fast folds move. See "Folderol" in AGENTS.md.
"""

from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import Locator, Page, expect

PHONE = {"width": 375, "height": 667}
BLACK, RED = [35, 33, 43, 255], [236, 58, 38, 255]
LEGS = [[(0.3, 0.3), (0.3, 1.1)], [(0.7, 0.3), (0.7, 1.1)]]  # two lines right off the bottom
BLOB = [[(0.4, 0.4), (0.6, 0.4)]]  # nowhere near an edge
# Two lines right over each edge, and where the last drawing's edge is for the next player.
OVER = {
    "down": LEGS,
    "up": [[(0.3, 0.7), (0.3, -0.1)], [(0.7, 0.7), (0.7, -0.1)]],
    "left": [[(0.7, 0.3), (-0.1, 0.3)], [(0.7, 0.7), (-0.1, 0.7)]],
    "right": [[(0.3, 0.3), (1.1, 0.3)], [(0.3, 0.7), (1.1, 0.7)]],
}
STEP = {"down": (0, 1), "up": (0, -1), "left": (-1, 0), "right": (1, 0)}
EDGE = {"down": "bottom", "up": "top", "left": "left", "right": "right"}
SEEN = {"down": "above", "up": "below", "left": "on the right", "right": "on the left"}
# Keeps when each note starts, and how many audio contexts the page makes (not the ones it only renders into).
HEAR = """
(() => {
  const heard = window.__heard = { contexts: 0, notes: [], states: () => made.map((it) => it.state) };
  const made = [];
  window.AudioContext = class extends window.AudioContext {
    constructor(...args) { super(...args); made.push(this); heard.contexts += 1; }
  };
  const start = OscillatorNode.prototype.start;
  OscillatorNode.prototype.start = function (...args) {
    if (this.context instanceof AudioContext) heard.notes.push(performance.now());
    return start.apply(this, args);
  };
})()
"""
AT_REST = "(e) => Promise.all(e.getAnimations().map((a) => a.finished))"


@pytest.fixture(autouse=True)
def on_a_phone(page: Page):
    page.set_viewport_size(PHONE)


def is_now(page: Page, screen: str) -> None:
    expect(page.locator("html")).to_have_attribute("data-screen", screen)


def open_game(page: Page, site_url: str) -> None:
    page.goto(f"{site_url}/folderol#debug")
    page.evaluate("__folderol.pace(.05)")


def start(page: Page, site_url: str, goal: str | None = None, limit: str | None = None, way: str | None = None) -> None:
    open_game(page, site_url)
    if way:
        page.locator(f"#ways label:has([value='{way}'])").click()
    for row, choice in (("#goals", goal), ("#limits", limit)):
        if choice:
            page.locator(f"{row} label", has_text=re.compile(f"^{choice}$")).click()
    page.click("#startBtn")
    is_now(page, "drawing")


def line(page: Page, *path: tuple[float, float]) -> None:
    box = page.locator("#page").bounding_box()
    places = [(box["x"] + x * box["width"], box["y"] + y * box["height"]) for x, y in path]
    page.mouse.move(*places[0])
    page.mouse.down()
    for place in places[1:]:
        page.mouse.move(*place, steps=8)
    page.mouse.up()


def draw(page: Page, lines=LEGS, pen: str | None = None) -> None:
    if pen:
        page.locator(f"#pens label:has([aria-label='{pen}'])").click()
    for path in lines:
        line(page, *path)


def finish(page: Page) -> None:
    page.click("#doneBtn")
    is_now(page, "passing")


def next_player(page: Page) -> None:
    page.click("#nextBtn")
    is_now(page, "drawing")


def unfold(page: Page) -> None:
    page.click("#unfoldBtn")
    is_now(page, "whole")


def left(page: Page) -> float:
    return page.evaluate("__folderol.state().game.left")


def leave(page: Page, ms: int) -> None:
    """Give whoever's drawing this much longer, and no more."""
    page.evaluate("(ms) => __folderol.left(ms)", ms)


def at(page: Page, what: str | int, x: float, y: float) -> list[int]:
    return page.evaluate("([what, x, y]) => __folderol.at(what, x, y)", [what, x, y])


def papers(page: Page) -> list[dict]:
    return page.evaluate("__folderol.state().game.papers")


def marks(page: Page) -> int:
    return len(papers(page)[-1]["marks"])


def folds(page: Page) -> Locator:
    return page.locator("#roll canvas")


def cells(ways: list[str]) -> list[tuple[int, int]]:
    """Where each drawing is, given the ways from one to the next."""
    all_of_them = [(0, 0)]
    for way in ways:
        (x, y), (dx, dy) = all_of_them[-1], STEP[way]
        all_of_them.append((x + dx, y + dy))
    return all_of_them


def hung(page: Page) -> list[tuple[int, int]]:
    """Where each drawing is on the screen, in drawings across and down from the first."""
    page.locator("#roll").evaluate(AT_REST)
    boxes = [it.bounding_box() for it in folds(page).all()]
    first = boxes[0]
    places = [((b["x"] - first["x"]) / first["width"], (b["y"] - first["y"]) / first["height"]) for b in boxes]
    assert all(abs(v - round(v)) < 0.01 for place in places for v in place), places
    return [(round(x), round(y)) for x, y in places]


def saved_size(page: Page) -> tuple[int, int]:
    with page.expect_download() as saved:
        page.click("#saveBtn")
    png = saved.value.path().read_bytes()
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")


def test_players_draw_until_they_say_thats_everyone(page: Page, site_url, errors):
    start(page, site_url)
    expect(page.locator("#turn")).to_have_text("Drawing 1")
    expect(page.locator("#peek")).to_be_hidden()
    draw(page)
    finish(page)
    expect(page.locator("#unfoldBtn")).to_be_hidden()  # one drawing isn't folded yet
    next_player(page)
    expect(page.locator("#turn")).to_have_text("Drawing 2")
    draw(page, pen="Red")
    finish(page)
    unfold(page)

    expect(folds(page)).to_have_count(2)
    assert at(page, 0, 0.3, 0.7) == BLACK
    assert at(page, 1, 0.3, 0.7) == RED
    assert at(page, 1, 0.5, 0.5) == [255, 255, 255, 255]
    assert errors == []


def test_the_next_player_sees_the_edge_and_no_more(page: Page, site_url):
    start(page, site_url)
    draw(page, [*LEGS, [(0.45, 0.4), (0.55, 0.4)]])  # and something they mustn't see
    finish(page)
    expect(page.locator("canvas:visible")).to_have_count(0)  # nothing shows while it changes hands
    next_player(page)

    expect(page.locator("canvas:visible")).to_have_count(2)
    peek, paper = (page.locator(f"#{name}").bounding_box() for name in ("peek", "page"))
    assert peek["height"] == pytest.approx(paper["height"] / 10, abs=1)
    assert peek["y"] + peek["height"] == pytest.approx(paper["y"], abs=1)
    assert at(page, "peek", 0.3, 0.5) == at(page, "peek", 0.7, 0.5) == BLACK
    across = page.evaluate(
        "[...Array(200).keys()].filter((i) => __folderol.at('peek', i / 200, .5)[3] > 0).map((i) => i / 200)"
    )
    assert all(abs(x - 0.3) < 0.03 or abs(x - 0.7) < 0.03 for x in across), across
    assert marks(page) == 0
    assert at(page, "page", 0.3, 0.5)[3] == 0


def test_a_line_carried_over_the_fold_meets_the_one_before(page: Page, site_url):
    start(page, site_url)
    draw(page)
    finish(page)
    next_player(page)
    draw(page, [[(0.3, -0.06), (0.3, 0.5)]])  # begun up on the edge that's showing
    finish(page)
    unfold(page)
    assert at(page, 0, 0.3, 0.995) == at(page, 1, 0.3, 0.002) == BLACK
    assert at(page, 0, 0.5, 0.995)[3] == 255  # paper


@pytest.mark.parametrize("way", STEP)
def test_it_can_unfold_any_way(page: Page, site_url, errors, way):
    start(page, site_url, way=way)
    dx, dy = STEP[way]
    note, peek, paper = page.locator("#fold span"), page.locator("#peek"), page.locator("#page")
    expect(page.locator("#hint")).to_contain_text(f"over the {EDGE[way]} edge")
    draw(page, [[(0.5 - 0.6 * dx, 0.5 - 0.6 * dy), (0.5, 0.5)]])  # over the edge behind, which is nobody's business
    expect(note).to_be_visible()
    draw(page, OVER[way])
    expect(note).to_be_hidden()
    finish(page)
    expect(page.locator("#passSays")).to_contain_text(f"the {EDGE[way]} edge of yours")
    next_player(page)

    expect(page.locator("#hint")).to_contain_text(f"Carry on from the edge {SEEN[way]}")
    edge, box = peek.bounding_box(), paper.bounding_box()
    assert edge["x"] + edge["width"] / 2 == pytest.approx(box["x"] + box["width"] * (0.5 - 0.55 * dx), abs=1)
    assert edge["y"] + edge["height"] / 2 == pytest.approx(box["y"] + box["height"] * (0.5 - 0.55 * dy), abs=1)
    assert at(page, "peek", *((0.5, 0.3) if dx else (0.3, 0.5))) == BLACK
    # Carry one of the lines on, from up on the edge that's showing, to the middle.
    begun = (-0.05 if dx > 0 else 1.05 if dx < 0 else 0.3, -0.05 if dy > 0 else 1.05 if dy < 0 else 0.3)
    draw(page, [[begun, (0.5 if dx else 0.3, 0.5 if dy else 0.3)]])
    finish(page)
    unfold(page)

    out, into = ((0.998 if d > 0 else 0.002 if d < 0 else 0.3 for d in it) for it in ((dx, dy), (-dx, -dy)))
    assert at(page, 0, *out) == at(page, 1, *into) == BLACK  # they meet
    assert hung(page) == [(0, 0), (dx, dy)]
    width, height = saved_size(page)
    tall = page.evaluate("__folderol.state().game.h") / 1000
    assert height / width == pytest.approx(tall * (2 if dy else 1) / (2 if dx else 1), rel=0.01)
    assert errors == []


def test_at_random_it_turns_and_never_shuts_itself_in(page: Page, site_url):
    open_game(page, site_url)
    walks = page.evaluate(
        """() => [...Array(400)].map(() => {
          const ways = [];
          while (ways.length < 20) ways.push(__folderol.wayOn('any', ways));
          return ways;
        })"""
    )
    for ways in walks:
        assert len(set(cells(ways))) == 21, ways  # none over another
        assert all(a != b for a, b in zip(ways[:6], ways[1:6], strict=False)), ways
    assert {ways[0] for ways in walks} == set(STEP)


def test_a_picture_that_turns_corners(page: Page, site_url, errors):
    # Right, down and left again, so the fourth is under the first without being folded to it.
    page.add_init_script("(() => { const luck = [.99, .3, 0, .3]; Math.random = () => luck.shift() ?? .5; })()")
    start(page, site_url, "4", way="any")
    ways = []
    for n in range(1, 5):
        ways.append(papers(page)[-1]["to"])
        if n > 1:
            expect(page.locator("#hint")).to_contain_text(f"Carry on from the edge {SEEN[ways[-2]]}")
        draw(page, OVER[ways[-1]])
        finish(page)
        if n < 4:
            next_player(page)
    assert ways[:3] == ["right", "down", "left"]
    unfold(page)
    assert hung(page) == cells(ways[:3])
    assert at(page, 0, 0.5, 0.999) == at(page, 3, 0.5, 0.001) == [185, 196, 207, 255]  # a line between those two
    assert at(page, 1, 0.5, 0.001) == [255, 255, 255, 255]
    solid = "(it) => it.getContext('2d').getImageData(0, 0, it.width, it.height).data.every((v, i) => i % 4 < 3 || v === 255)"
    assert all(it.evaluate(solid) for it in folds(page).all())  # right to the edge, so nothing shows through a fold

    roll = page.locator("#roll").bounding_box()
    page.mouse.click(roll["x"] + roll["width"] / 4, roll["y"] + roll["height"] * 3 / 4)  # closer to the fourth
    page.locator("#roll").evaluate(AT_REST)
    fourth, view = folds(page).nth(3).bounding_box(), page.locator("#view").bounding_box()
    assert fourth["width"] > roll["width"] * 0.6
    assert abs(fourth["x"] + fourth["width"] / 2 - view["x"] - view["width"] / 2) < fourth["width"] / 4
    assert abs(fourth["y"] + fourth["height"] / 2 - view["y"] - view["height"] / 2) < fourth["height"] / 4

    page.reload()
    expect(page.locator("#ways input:checked")).to_have_value("any")  # as they had it last
    page.click("#keptBtn")
    is_now(page, "whole")
    assert hung(page) == cells(ways[:3])
    assert errors == []


def test_looking_closer_from_the_keyboard_starts_at_the_first_drawing(page: Page, site_url):
    start(page, site_url, "3", way="left")
    for n in range(3):
        draw(page, OVER["left"])
        finish(page)
        if n < 2:
            next_player(page)
    unfold(page)
    page.locator("#roll").focus()
    page.keyboard.press("Enter")
    page.locator("#roll").evaluate(AT_REST)
    first, view = folds(page).first.bounding_box(), page.locator("#view").bounding_box()
    assert first["x"] >= view["x"] and first["x"] + first["width"] <= view["x"] + view["width"]


def test_the_next_drawing_can_start_the_moment_its_handed_over(page: Page, site_url, errors):
    start(page, site_url)
    draw(page)
    tall = page.locator("#page").bounding_box()["height"]
    # Pressed by the page itself, quicker than any finger or this test could be.
    paper = page.evaluate(
        """() => new Promise((done) => {
          const root = document.documentElement;
          new MutationObserver((_, watch) => {
            if (root.dataset.screen !== 'passing') return;
            watch.disconnect();
            document.getElementById('nextBtn').click();
            const it = document.getElementById('page');
            done({ height: it.getBoundingClientRect().height, moving: it.getAnimations().length });
          }).observe(root, { attributes: true });
          document.getElementById('doneBtn').click();
        })"""
    )
    is_now(page, "drawing")
    assert paper == {"height": pytest.approx(tall, abs=1), "moving": 0}  # not still folded flat
    assert errors == []


def test_a_set_number_of_drawings(page: Page, site_url):
    start(page, site_url, "3")
    for n in (1, 2):
        expect(page.locator("#turn")).to_have_text(f"Drawing {n} of 3")
        expect(page.locator("#fold")).to_be_visible()
        draw(page)
        finish(page)
        expect(page.locator("#passTitle")).to_have_text("Pass it on")
        expect(page.locator("#nextBtn")).to_have_text(f"Start drawing {n + 1}")
        next_player(page)
    expect(page.locator("#hint")).to_contain_text("last one")
    expect(page.locator("#fold")).to_be_hidden()  # nobody's next
    draw(page, BLOB)
    finish(page)
    expect(page.locator("#passTitle")).to_have_text("All folded up")
    expect(page.locator("#nextBtn")).to_be_hidden()
    unfold(page)
    expect(folds(page)).to_have_count(3)

    page.reload()
    expect(page.locator("#goals input:checked")).to_have_value("3")  # as they had it last


def test_a_set_number_can_stop_early(page: Page, site_url):
    start(page, site_url, "6")
    for _ in range(2):
        draw(page)
        finish(page)
        if len(papers(page)) < 2:
            next_player(page)
    unfold(page)
    expect(folds(page)).to_have_count(2)


def test_a_bare_edge_is_pointed_out_and_can_be_put_right(page: Page, site_url):
    start(page, site_url)
    note = page.locator("#fold span")
    expect(note).to_be_visible()
    draw(page, BLOB)
    expect(note).to_be_visible()
    finish(page)
    expect(page.locator("#passSays")).to_contain_text("nothing on the bottom edge")
    page.get_by_role("button", name="Add a line to drawing 1").click()
    is_now(page, "drawing")
    assert marks(page) == 1
    draw(page)
    expect(note).to_be_hidden()
    finish(page)
    expect(page.locator("#passSays")).not_to_contain_text("nothing on the bottom edge")
    expect(page.locator("#backBtn")).to_have_text("Go back to drawing 1")


def test_theres_no_clock_without_a_limit(page: Page, site_url):
    start(page, site_url)
    expect(page.locator("#clock")).to_be_hidden()
    expect(page.locator("#sand")).to_be_hidden()
    draw(page)
    finish(page)
    expect(page.locator("#nextBtn")).to_have_text("Start drawing 2")


def test_time_runs_out_and_the_drawing_folds_itself_over(page: Page, site_url, errors):
    start(page, site_url, limit="½")
    clock = page.locator("#clock")
    expect(clock).to_have_text(re.compile(r"^0:(30|2\d)$"))
    expect(page.locator("#turn")).to_have_text("Drawing 1")
    draw(page)
    # Still drawing when it stops: what's on the paper by then counts.
    box = page.locator("#page").bounding_box()
    page.mouse.move(box["x"] + 100, box["y"] + 100)
    page.mouse.down()
    page.mouse.move(box["x"] + 250, box["y"] + 100, steps=5)
    leave(page, 60)
    is_now(page, "passing")
    page.mouse.up()
    assert marks(page) == 3
    expect(page.locator("#passTitle")).to_have_text("Time’s up")
    expect(page.locator("#passSays")).to_contain_text("Drawing 2 is somebody else’s")
    expect(page.locator("#backBtn")).to_be_hidden()  # their time's gone
    expect(page.locator("#nextBtn")).to_have_text("Start drawing 2 30 seconds on the clock")

    next_player(page)  # who has all of theirs
    assert left(page) > 25_000
    expect(clock).not_to_have_class(re.compile("late"))
    assert errors == []


def test_the_last_seconds_are_pointed_out(page: Page, site_url):
    start(page, site_url, limit="1")
    clock, says = page.locator("#clock"), page.locator("#says")
    expect(clock).to_have_text(re.compile(r"^(1:00|0:5\d)$"))
    expect(clock).not_to_have_class(re.compile("late"))
    expect(says).to_have_text("")
    leave(page, 9_900)
    expect(clock).to_have_class(re.compile("late"))
    expect(says).to_have_text("10 seconds left")


def notes(page: Page) -> int:
    return page.evaluate("__heard.notes.length")


def test_it_ticks_for_the_last_five_seconds(page: Page, site_url, errors):
    page.add_init_script(HEAR)
    start(page, site_url, limit="½")
    page.wait_for_function("__heard.states()[0] === 'running'")  # the press that began the drawing let it
    leave(page, 7_300)
    page.wait_for_timeout(1_500)
    assert notes(page) == 0  # 6 and 5.8 seconds left
    leave(page, 5_300)
    expect(page.locator("html")).to_have_attribute("data-screen", "passing", timeout=15_000)
    times = page.evaluate("__heard.notes")
    assert len(times) == 5
    assert all(700 < b - a < 1_300 for a, b in zip(times, times[1:], strict=False)), times
    page.wait_for_function("__heard.states()[0] === 'suspended'")  # nothing to do while it changes hands

    next_player(page)
    page.wait_for_function("__heard.states()[0] === 'running'")
    draw(page)
    leave(page, 1_100)
    page.wait_for_function("__heard.notes.length === 6")
    assert page.evaluate("__heard.contexts") == 1
    assert errors == []


def test_the_ticking_can_be_switched_off(page: Page, site_url, errors):
    page.add_init_script(HEAR)
    open_game(page, site_url)
    switch = page.get_by_role("button", name="Tick for the last five seconds")
    expect(switch).to_be_hidden()  # nothing ticks without a limit
    page.locator("#limits label", has_text="½").click()
    expect(switch).to_have_attribute("aria-pressed", "true")
    switch.click()
    expect(switch).to_have_attribute("aria-pressed", "false")
    page.click("#startBtn")
    is_now(page, "drawing")
    draw(page)
    leave(page, 1_300)
    is_now(page, "passing")
    assert page.evaluate("[__heard.contexts, __heard.notes.length]") == [0, 0]  # no audio at all

    page.reload()
    expect(switch).to_have_attribute("aria-pressed", "false")  # as they left it
    switch.click()
    page.wait_for_function("__heard.notes.length === 1")  # what it sounds like
    page.wait_for_function("__heard.states()[0] === 'suspended'")
    is_now(page, "menu")
    page.reload()
    expect(switch).to_have_attribute("aria-pressed", "true")
    assert errors == []


def test_the_last_five_seconds_count_down_across_the_paper(page: Page, site_url, errors):
    page.add_init_script("localStorage.setItem('folderol:sound', 'off')")  # whoever has the sound off sees them
    start(page, site_url, limit="1")
    count = page.locator("#count")
    leave(page, 7_000)
    expect(page.locator("#clock")).to_have_text("0:06")
    expect(count).to_have_text("")
    for n in "543":
        expect(count).to_have_text(n)
    paper, number = (
        page.locator("#page").bounding_box(),
        page.evaluate(
            "(() => { const it = document.createRange(); it.selectNodeContents(count); return it.getBoundingClientRect().height; })()"
        ),
    )
    assert number > paper["width"] / 2
    before = marks(page)
    draw(page, [[(0.4, 0.5), (0.6, 0.5)]])  # right through it
    assert marks(page) == before + 1
    assert at(page, "page", 0.5, 0.5) == BLACK
    finish(page)

    page.click("#nextBtn")
    is_now(page, "drawing")
    expect(count).to_have_text("")
    leave(page, 3_000)
    draw(page)
    expect(count).to_have_text(re.compile("[123]"))
    finish(page)
    unfold(page)
    page.click("#newBtn")
    page.locator("#limits label", has_text="No limit").click()
    page.click("#startBtn")
    page.click("#scrapBtn")
    is_now(page, "drawing")
    expect(count).to_be_hidden()  # nothing left over from the last game
    assert errors == []


def test_a_game_without_a_limit_makes_no_sound(page: Page, site_url):
    page.add_init_script(HEAR)
    start(page, site_url)
    draw(page)
    finish(page)
    assert page.evaluate("[__heard.contexts, __heard.notes.length]") == [0, 0]


def test_a_tick_is_heard_and_doesnt_clip(page: Page, site_url):
    open_game(page, site_url)
    for high in (True, False):
        samples = page.evaluate("(high) => __folderol.tick(high)", high)
        assert 0.3 < max(map(abs, samples)) < 0.9
        assert max(map(abs, samples[-300:])) < 0.01  # it's over within a tenth of a second


def test_the_clock_waits_while_nobody_can_draw(page: Page, site_url):
    start(page, site_url, limit="1")
    draw(page)
    finish(page)
    folded = left(page)
    assert 0 < folded < 60_000
    page.wait_for_timeout(400)
    assert left(page) == folded  # it's changing hands
    page.click("#backBtn")
    is_now(page, "drawing")
    page.wait_for_function("(was) => __folderol.state().game.left < was", arg=folded)  # and on from where it was

    page.click("#homeBtn")
    is_now(page, "menu")
    at_the_menu = left(page)
    assert at_the_menu < folded
    page.wait_for_timeout(400)
    assert left(page) == at_the_menu

    page.click("#keptBtn")
    is_now(page, "drawing")
    page.evaluate("Object.defineProperty(document, 'hidden', { value: true, configurable: true })")
    page.wait_for_timeout(200)
    away = left(page)
    page.wait_for_timeout(400)
    assert left(page) == away
    page.evaluate("delete document.hidden")
    page.wait_for_function("(was) => __folderol.state().game.left < was", arg=away)


def test_a_phone_that_slept_loses_no_time(page: Page, site_url):
    start(page, site_url, limit="½")
    page.evaluate(
        "(() => { const now = performance.now.bind(performance); performance.now = () => now() + 60_000; })()"
    )
    page.wait_for_timeout(300)
    is_now(page, "drawing")
    assert left(page) > 20_000


def test_time_runs_out_on_a_blank_page(page: Page, site_url, errors):
    start(page, site_url, "3", "½")
    leave(page, 0)
    is_now(page, "passing")
    expect(page.locator("#passSays")).to_contain_text("nothing on drawing 1")
    page.get_by_role("button", name="Have another go at drawing 1").click()
    is_now(page, "drawing")
    assert left(page) > 25_000  # a fresh start
    assert len(papers(page)) == 1

    leave(page, 0)
    is_now(page, "passing")
    next_player(page)  # or leave it blank
    draw(page, pen="Red")
    finish(page)
    next_player(page)
    leave(page, 0)
    is_now(page, "passing")
    expect(page.locator("#nextBtn")).to_be_hidden()
    expect(page.locator("#backBtn")).to_be_visible()
    unfold(page)
    expect(folds(page)).to_have_count(3)
    assert at(page, 0, 0.3, 0.5) == at(page, 2, 0.3, 0.5) == [255, 255, 255, 255]
    assert at(page, 1, 0.3, 0.7) == RED
    assert errors == []


def test_a_hand_still_dabbing_doesnt_start_the_next_player(page: Page, site_url):
    start(page, site_url, limit="½")
    draw(page)
    # The buttons can't be pressed for 1.6 seconds at this pace, which leaves a busy machine time to try.
    page.evaluate("__folderol.pace(2)")
    leave(page, 0)
    page.wait_for_function("document.documentElement.dataset.screen === 'passing'")  # looks at every frame
    choices = page.locator("#choices")
    assert choices.evaluate("(it) => it.inert")
    box = page.locator("#nextBtn").bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    is_now(page, "passing")
    expect(choices).to_have_js_property("inert", False)
    next_player(page)


def test_a_limit_is_kept_with_the_game(page: Page, site_url, errors):
    start(page, site_url, limit="2")
    draw(page)
    leave(page, 45_000)
    page.reload()
    expect(page.locator("#limits input:checked")).to_have_value("120")  # as they had it last
    page.locator("#limits label", has_text="No limit").click()  # which is for the next game, not this one
    page.click("#keptBtn")
    is_now(page, "drawing")
    expect(page.locator("#clock")).to_have_text(re.compile(r"^0:4\d$"))
    assert errors == []


@pytest.mark.parametrize("clock", [{}, {"limit": "soon", "left": None}, {"limit": -30, "left": 9}, {"limit": 1e9}])
def test_a_kept_game_with_no_limit_that_makes_sense_has_none(page: Page, site_url, errors, clock):
    kept = {"v": 1, "h": 1000, "goal": 0, "stage": "drawing", "saved": False, "papers": [{"marks": [], "bare": True}]}
    open_game(page, site_url)
    page.evaluate("(kept) => { localStorage.setItem('folderol:game', kept); }", json.dumps(kept | clock))
    page.reload()
    page.click("#keptBtn")
    is_now(page, "drawing")
    expect(page.locator("#clock")).to_be_hidden()
    assert page.evaluate("__folderol.state().game.limit") == 0
    assert errors == []


@pytest.mark.parametrize("way", [{}, {"way": "sideways"}, {"way": ["up"]}])
def test_a_kept_game_with_no_way_that_makes_sense_goes_down(page: Page, site_url, errors, way):
    papers_then = [{"marks": [[0, 16, "??"]], "bare": True}, {"marks": [], "bare": True, "to": "toString"}]
    kept = {"v": 1, "h": 1000, "goal": 0, "stage": "drawing", "saved": False, "papers": papers_then}
    open_game(page, site_url)
    page.evaluate("(kept) => { localStorage.setItem('folderol:game', kept); }", json.dumps(kept | way))
    page.reload()
    page.click("#keptBtn")
    is_now(page, "drawing")
    assert page.evaluate("__folderol.state().game.way") == "down"
    assert [it["to"] for it in papers(page)] == ["down", "down"]
    expect(page.locator("#hint")).to_contain_text("Carry on from the edge above")
    assert errors == []


def test_undo_redo_clear_and_the_eraser(page: Page, site_url, errors):
    start(page, site_url)
    done, undo, redo, clear = (page.locator(f"#{name}Btn") for name in ("done", "undo", "redo", "wipe"))
    for button in (done, undo, redo, clear):
        expect(button).to_be_disabled()
    draw(page)
    expect(page.locator("#hint")).to_be_hidden()
    assert at(page, "page", 0.7, 0.6) == BLACK
    undo.click()
    assert at(page, "page", 0.7, 0.6)[3] == 0
    assert at(page, "page", 0.3, 0.6) == BLACK
    redo.click()
    assert at(page, "page", 0.7, 0.6) == BLACK
    expect(redo).to_be_disabled()

    clear.click()
    assert at(page, "page", 0.3, 0.6)[3] == 0
    expect(done).to_be_disabled()  # a blank page can't be passed on
    page.keyboard.press("Control+z")
    assert at(page, "page", 0.3, 0.6) == BLACK
    expect(done).to_be_enabled()

    draw(page, [[(0.2, 0.6), (0.4, 0.6)]], pen="Eraser")
    assert at(page, "page", 0.3, 0.6)[3] == 0
    assert at(page, "page", 0.3, 0.8) == BLACK
    assert errors == []


def test_a_line_that_misses_the_paper_isnt_kept(page: Page, site_url):
    start(page, site_url)
    line(page, (0.3, 1.08), (0.6, 1.1))
    assert marks(page) == 0
    expect(page.locator("#hint")).to_be_visible()
    expect(page.locator("#undoBtn")).to_be_disabled()


def test_a_hand_resting_beside_a_stylus_draws_nothing(page: Page, site_url):
    start(page, site_url)
    box = page.locator("#page").bounding_box()
    cdp = page.context.new_cdp_session(page)

    def stylus(kind: str, x: float) -> None:
        cdp.send(
            "Input.dispatchMouseEvent",
            {
                "type": kind,
                "x": box["x"] + x,
                "y": box["y"] + 100,
                "button": "left",
                "buttons": 1,
                "clickCount": 1,
                "pointerType": "pen",
            },
        )

    def touch() -> None:
        point = [{"x": box["x"] + 150, "y": box["y"] + 300}]
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": point})
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    touch()
    assert marks(page) == 1  # a finger draws
    stylus("mousePressed", 50)
    stylus("mouseMoved", 120)
    stylus("mouseReleased", 120)
    assert marks(page) == 2
    touch()
    assert marks(page) == 2  # until there's a stylus


def test_a_game_is_kept_when_the_page_goes(page: Page, site_url, errors):
    start(page, site_url)
    draw(page)
    finish(page)
    next_player(page)
    draw(page, BLOB, pen="Red")
    page.reload()
    is_now(page, "menu")
    page.get_by_role("button", name="Carry on, drawing 2").click()
    is_now(page, "drawing")
    expect(page.locator("#pens input:checked")).to_have_attribute("aria-label", "Black")
    assert at(page, "page", 0.5, 0.4) == RED
    assert at(page, "peek", 0.3, 0.5) == BLACK

    page.evaluate("__folderol.pace(.05)")
    finish(page)
    page.reload()
    page.get_by_role("button", name="Carry on to drawing 3").click()
    is_now(page, "passing")
    unfold(page)
    page.reload()
    page.get_by_role("button", name="Last picture").click()
    is_now(page, "whole")
    expect(folds(page)).to_have_count(2)
    assert errors == []


@pytest.mark.parametrize(
    "kept",
    [
        "not json",
        "null",
        json.dumps({"v": 1, "h": 1000, "goal": 0, "stage": "drawing", "papers": []}),
        json.dumps({"v": 1, "h": 1000, "goal": 0, "stage": "lost", "papers": [{"marks": []}]}),
        json.dumps({"v": 1, "h": 1000, "goal": 0, "stage": "drawing", "papers": [{"marks": [[99, 5, "??"]]}]}),
        json.dumps({"v": 1, "h": 1000, "goal": 0, "stage": "drawing", "papers": [{"marks": [[0, 5, "?"]]}]}),
        # it goes back over itself
        json.dumps(
            {
                "v": 1,
                "h": 1000,
                "goal": 0,
                "stage": "drawing",
                "papers": [{"marks": [], "to": to} for to in ("left", "right")],
            }
        ),
    ],
)
def test_a_kept_game_that_makes_no_sense_makes_way(page: Page, site_url, errors, kept):
    page.add_init_script(f"localStorage.setItem('folderol:game', {json.dumps(kept)})")
    open_game(page, site_url)
    expect(page.locator("#keptBtn")).to_be_hidden()
    page.click("#startBtn")
    is_now(page, "drawing")
    assert errors == []


def test_starting_again_asks_before_throwing_anything_away(page: Page, site_url):
    start(page, site_url)
    draw(page)
    page.click("#homeBtn")
    is_now(page, "menu")
    page.click("#startBtn")
    ask = page.locator("#ask")
    expect(ask).to_contain_text("It has one drawing in it.")
    ask.get_by_role("button", name="Keep it").click()
    expect(ask).to_be_hidden()
    page.click("#keptBtn")
    is_now(page, "drawing")
    assert marks(page) == 2

    page.click("#homeBtn")
    page.click("#startBtn")
    ask.get_by_role("button", name="Throw it away").click()
    is_now(page, "drawing")
    assert marks(page) == 0


def test_saving_the_picture(page: Page, site_url):
    start(page, site_url)
    draw(page)
    finish(page)
    next_player(page)
    draw(page, pen="Red")
    finish(page)
    unfold(page)
    with page.expect_download() as saved:
        page.click("#saveBtn")
    assert re.fullmatch(r"folderol-\d{4}-\d\d-\d\d\.png", saved.value.suggested_filename)
    png = saved.value.path().read_bytes()
    assert png.startswith(b"\x89PNG")
    width, height = (int.from_bytes(png[i : i + 4], "big") for i in (16, 20))
    tall = page.evaluate("__folderol.state().game.h")
    assert height / width == pytest.approx(2 * tall / 1000, rel=0.01)  # both drawings, one above the other
    expect(page.locator("#saveBtn")).to_have_text("Save again")

    page.click("#newBtn")
    is_now(page, "menu")
    page.click("#startBtn")  # nothing to lose, so nothing's asked
    is_now(page, "drawing")


def test_unfolding_opens_from_the_top_and_can_be_skipped_and_replayed(page: Page, site_url):
    start(page, site_url)
    for _ in range(2):
        draw(page)
        finish(page)
        next_player(page)
    draw(page, BLOB)
    finish(page)
    page.evaluate("__folderol.pace(1)")
    page.click("#unfoldBtn")
    is_now(page, "unfolding")
    page.wait_for_function("document.querySelector('#roll canvas').style.transform === 'none'")
    assert folds(page).nth(2).evaluate("(it) => it.style.transform") == "scaleY(0)"  # still a surprise
    page.locator("#view").click()
    is_now(page, "whole")
    assert folds(page).evaluate_all("(all) => all.map((it) => it.style.transform)") == ["", "", ""]
    page.evaluate("__folderol.pace(.05)")
    page.click("#againBtn")
    is_now(page, "whole")
    expect(page.locator("#says")).to_have_text("Unfolded: one picture in 3 drawings.")


def test_looking_closer(page: Page, site_url):
    start(page, site_url)
    for _ in range(3):
        draw(page)
        finish(page)
        next_player(page)
    draw(page)
    finish(page)
    unfold(page)
    roll, view = page.locator("#roll"), page.locator("#view")
    roll.evaluate(AT_REST)
    whole = roll.bounding_box()
    assert whole["height"] <= view.bounding_box()["height"]  # all of it fits
    roll.click()
    roll.evaluate(AT_REST)
    assert roll.bounding_box()["width"] > whole["width"] * 2
    roll.focus()
    page.keyboard.press("Enter")
    roll.evaluate(AT_REST)
    assert roll.bounding_box()["width"] == pytest.approx(whole["width"], abs=1)


def test_a_whole_game_from_the_keyboard(page: Page, site_url, errors):
    open_game(page, site_url)
    page.locator("#startBtn").focus()
    page.keyboard.press("Enter")
    is_now(page, "drawing")
    for n in (1, 2):
        expect(page.locator("#page")).to_be_focused()
        page.keyboard.press("2")  # red
        page.keyboard.press("Space")
        for _ in range(25):
            page.keyboard.press("Shift+ArrowDown")
        page.keyboard.press("Space")
        assert marks(page) == 1
        assert at(page, "page", 0.5, 0.6) == RED
        page.locator("#doneBtn").focus()
        page.keyboard.press("Enter")
        is_now(page, "passing")
        page.locator("#nextBtn" if n == 1 else "#unfoldBtn").focus()
        page.keyboard.press("Enter")
    is_now(page, "whole")
    assert errors == []


def test_turning_the_phone_keeps_the_drawing(page: Page, site_url):
    start(page, site_url)
    draw(page, [[(0.3, 0.3), (0.3, 0.7)]])
    tall = page.evaluate("__folderol.state().game.h")
    page.set_viewport_size({"width": 667, "height": 375})
    page.wait_for_function("document.querySelector('#page').getBoundingClientRect().bottom < 375")
    assert page.evaluate("__folderol.state().game.h") == tall
    assert at(page, "page", 0.3, 0.5) == BLACK
    draw(page, [[(0.7, 0.3), (0.7, 0.7)]])
    assert at(page, "page", 0.7, 0.5) == BLACK


@pytest.mark.parametrize("limit", [None, "5"])
@pytest.mark.parametrize("size", [(320, 568), (375, 553), (375, 667), (667, 375), (768, 1024), (1280, 800)])
def test_everything_fits_the_screen(page: Page, site_url, size, limit):
    page.set_viewport_size({"width": size[0], "height": size[1]})

    def fits(*selectors: str) -> None:
        for selector in selectors:
            for box in page.locator(selector).evaluate_all(
                "(all) => all.map((it) => it.getBoundingClientRect()).map((r) => [r.left, r.top, r.right, r.bottom])"
            ):
                assert box[0] >= -1 and box[1] >= -1 and box[2] <= size[0] + 1 and box[3] <= size[1] + 1, (
                    selector,
                    box,
                )

    open_game(page, site_url)
    fits("#goals span", "#ways span", "#limits span", "#startBtn", "#soundBtn", "#lede")
    sound, above, below = (
        page.locator(it).last.bounding_box() for it in ("#soundBtn", "#ways span", "#limits span")
    )  # between the two rows, and over neither
    assert above["y"] + above["height"] <= sound["y"] and sound["y"] + sound["height"] <= below["y"]
    start(page, site_url, limit=limit, way="any" if limit else None)  # which leaves the paper least room
    fits("#page", "#doneBtn", "#homeBtn", "#undoBtn", "#wipeBtn", "#sizes i", "#pens label", "#turn")
    if limit:
        fits("#clock", "#sand")
    draw(page)
    finish(page)
    next_player(page)
    fits("#peek", "#page")
    draw(page, BLOB)
    finish(page)
    page.locator("#packet").evaluate(AT_REST)
    fits("#packet", "#passTitle", "#nextBtn", "#unfoldBtn", "#backBtn")
    unfold(page)
    page.locator("#roll").evaluate(AT_REST)
    fits("#roll", "#saveBtn", "#againBtn", "#newBtn")
    page.click("#newBtn")
    fits("#keptBtn", "#goals span", "#ways span")


def test_without_motion_it_just_unfolds(page: Page, site_url, errors):
    page.emulate_media(reduced_motion="reduce")
    start(page, site_url)
    draw(page)
    finish(page)
    next_player(page)
    draw(page)
    finish(page)
    unfold(page)
    assert page.evaluate("document.getAnimations().length") == 0
    assert errors == []


def test_the_creature_on_the_menu_changes_a_part_at_a_time(page: Page, site_url):
    open_game(page, site_url)
    head = page.locator("#toy button").first
    expect(head).to_have_attribute("aria-label", "Head: a toucan. Press for another.")
    head.click()
    expect(head).to_have_attribute("aria-label", "Head: a robot. Press for another.")


def test_lines_are_packed_and_unpacked_whole(page: Page, site_url):
    open_game(page, site_url)
    points = [0, 0, 1, -1, 1400, 1650, -400, -400, 15, 16, 15, 16]
    assert page.evaluate("(pts) => __folderol.unpack(__folderol.pack(pts))", points) == points
