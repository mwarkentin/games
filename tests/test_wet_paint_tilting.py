"""Wet Paint: with Tip in hand, the phone is the board, held however the phone really is.

A phone says how it's held as two angles: beta, how far its top is up, and
gamma, how far its right side is down. No browser here has a sensor, so tests
send those events themselves (`hold`), and stand in for the question an iPhone
asks first (`asks`). How it feels in the hand is for a hand to say.
"""

from __future__ import annotations

import json
import math

import pytest
from playwright.sync_api import Page, expect

from page_changes import repeated_no_op_writes
from test_wet_paint import BLUE, KEY, at, glob, html, spot, start, state, step

PHONE = pytest.mark.browser_context_args(has_touch=True, is_mobile=True, viewport={"width": 375, "height": 740})
SLACK = 0.035  # how much of a tilt does nothing, as the sine of it
ABOVE = 1.52  # looking straight down


def hold(page: Page, beta: float, gamma: float = 0) -> None:
    """The phone's own word on how it's held."""
    page.evaluate(
        "([beta, gamma]) => dispatchEvent(new DeviceOrientationEvent('deviceorientation', { alpha: 0, beta, gamma }))",
        [beta, gamma],
    )


@pytest.fixture(autouse=True)
def doesnt_ask(page: Page):
    """A browser that says how it's held to anyone, unless a test has it ask."""
    page.add_init_script(
        "window.realAsk = DeviceOrientationEvent.requestPermission; delete DeviceOrientationEvent.requestPermission"
    )


def asks(page: Page, *answers: str) -> None:
    """Asks before it says how it's held, as iPhones do, and is answered like this each time. It counts the questions,
    and only a tap may ask one."""
    page.add_init_script(f"window.answers = {json.dumps(answers)}")
    page.add_init_script(
        """
        window.asked = 0;
        DeviceOrientationEvent.requestPermission = async () => {
          if (!navigator.userActivation.isActive) throw new DOMException('Not from a tap', 'NotAllowedError');
          window.asked++;
          return window.answers.shift();
        };
        """
    )


def screen_turned(page: Page, angle: int) -> None:
    page.evaluate(
        "angle => Object.defineProperty(screen.orientation, 'angle', { configurable: true, get: () => angle })", angle
    )


def take_hold(page: Page) -> None:
    """A finger on the board, held still."""
    page.mouse.move(*spot(page, 11, 14))
    page.mouse.down()
    expect(html(page)).to_have_attribute("data-hand", "tipping")


def tilting(page: Page, is_: str) -> None:
    expect(html(page)).to_have_attribute("data-tilt", is_)


def pick_tip(page: Page, beta: float = 0, gamma: float = 0) -> None:
    """Tip in hand, on a phone that's held like this: flat, unless it's said."""
    page.click("[data-hand=tip]")
    tilting(page, "listening")
    hold(page, beta, gamma)
    tilting(page, "feeling")


def tipped(page: Page, seconds: float = 1.5) -> list[float]:
    """How far the board's tipped, right and away, once it's had time to get there."""
    return step(page, seconds)["tip"]


def settled(page: Page, frames: int = 70) -> dict:
    """The page once the view has stopped moving, which it does a frame at a time."""
    return page.evaluate(
        "n => { for (let i = 1; i < n; i++) __paint.step(1 / 60); return __paint.step(1 / 60); }", frames
    )


def by(degrees: float) -> float:
    """How far this much tilt tips it."""
    return math.sin(math.radians(degrees)) - SLACK


@PHONE
def test_the_phone_is_the_board(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "pour", BLUE, 11, 18)
    glob(page, "oil", BLUE, 5, 18)
    pick_tip(page)
    expect(page.locator("#hint")).to_have_text("Your phone is the board now. Tilt it, and hold it flat to stop.")
    assert tipped(page, 0.5) == [0, 0], "it's tipped on a phone that's flat"
    hold(page, 45)  # its top comes up, as it's held to be read, with no finger on it
    expect(html(page)).to_have_attribute("data-hand", "idle")
    assert tipped(page, 2) == pytest.approx([0, -by(45)], abs=0.01)
    assert at(page, 11, 13.5)["kinds"]["pour"] > 0.03, "the paint stayed put"
    assert at(page, 5, 14)["wet"] < 0.01, "the oil ran"
    hold(page, 0)
    assert tipped(page) == [0, 0]
    hold(page, 45)
    step(page, 0.5)
    page.click("[data-hand=brush]")
    assert tipped(page) == [0, 0], "it's still tipped with a brush in hand"
    assert errors == []


@PHONE
@pytest.mark.parametrize(
    ("beta", "gamma", "way"),
    [
        (0, 30, (by(30), 0)),  # its right side goes down
        (0, -30, (-by(30), 0)),
        (-30, 0, (0, by(30))),  # its top goes down
        (30, 0, (0, -by(30))),
        (90, 0, (0, -by(90))),  # upright
        (0, 90, (by(90), 0)),  # on its side
        (45, 90, (by(90) * 0.707, -by(90) * 0.707)),  # upright, and turned like a steering wheel
        (180, 0, (0, 0)),  # flat over your head
        (150, 0, (0, -by(30))),  # and its bottom end lower
        (-150, 0, (0, by(30))),
        (1, 1, (0, 0)),  # a table that isn't quite level
    ],
)
def test_it_tips_as_far_as_the_phone_does(page: Page, site_url, beta, gamma, way):
    start(page, site_url)
    pick_tip(page, beta, gamma)
    assert tipped(page) == pytest.approx(list(way), abs=0.01)


@PHONE
def test_the_picture_stays_still_and_is_seen_from_above(page: Page, site_url):
    """It's the phone that tilts. If the picture did as well, it would lean twice as far."""
    start(page, site_url)
    before = state(page)["eye"]
    pick_tip(page)
    flat = settled(page)
    assert flat["eye"]["el"] == pytest.approx(ABOVE, abs=0.01) and before["el"] < 1.2
    corner = spot(page, 1, 27)
    hold(page, 50, 20)
    now = settled(page)
    assert abs(now["tip"][1]) > 0.5 and now["leans"] == [0, 0]
    assert spot(page, 1, 27) == pytest.approx(corner, abs=0.5)
    page.click("[data-hand=finger]")
    assert settled(page)["eye"] == pytest.approx(before, abs=0.01), "the view didn't go back"


@PHONE
def test_dragging_tips_it_from_there_and_shows(page: Page, site_url):
    start(page, site_url)
    pick_tip(page, -20)
    settled(page)
    x, y = spot(page, 11, 14)
    take_hold(page)
    page.mouse.move(x + 40, y, steps=3)
    both = step(page, 1.5)
    assert both["tip"][0] > 0.2 and both["tip"][1] == pytest.approx(by(20), abs=0.01)
    assert both["leans"] == pytest.approx([both["tip"][0], 0], abs=0.01)
    page.mouse.up()
    assert tipped(page) == pytest.approx([0, by(20)], abs=0.01)


@PHONE
def test_it_goes_by_the_screen_from_wherever_you_look(page: Page, site_url):
    start(page, site_url)
    pick_tip(page)
    settled(page)
    x, y = spot(page, 11, 14)
    page.keyboard.down("Shift")
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 140, y, steps=6)  # round to one side
    page.mouse.up()
    page.keyboard.up("Shift")
    looked = settled(page, 150)["eye"]
    assert abs(looked["az"]) > 0.5, "the view went back by itself"
    x, y = spot(page, 11, 14)
    hold(page, -25)  # its top goes down
    right, away = tipped(page)
    to = spot(page, 11 + right * 6, 14 + away * 6)
    assert to[1] < y - 5 and abs(to[0] - x) < 0.25 * (y - to[1]), "the low side isn't the top of the screen"
    page.click("[data-hand=brush]")
    assert settled(page)["eye"] == pytest.approx(looked, abs=0.01), "a view you chose was taken away"


@PHONE
def test_a_sheet_over_the_board_holds_it_flat(page: Page, site_url):
    start(page, site_url)
    glob(page, "pour", BLUE, 11, 18)
    pick_tip(page, 45)
    assert step(page, 0.5)["running"]
    page.click("#aboutBtn")
    still = step(page, 1.5)
    assert still["tip"] == [0, 0] and not still["running"]
    page.click("#shutBtn")
    assert tipped(page) == pytest.approx([0, -by(45)], abs=0.01)


@PHONE
def test_a_painting_thats_running_is_kept_meanwhile(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "pour", BLUE, 11, 18)
    pick_tip(page, 60)
    assert step(page, 2)["running"]
    page.wait_for_function("() => __paint.state().painting.rev")
    first = state(page)
    assert first["running"]
    step(page, 11)
    page.wait_for_function("rev => __paint.state().painting.rev !== rev", arg=first["painting"]["rev"])
    assert errors == []


@PHONE
def test_the_screen_stays_on_only_while_paint_runs(page: Page, site_url, errors):
    """Nobody's touching the phone, so it would go dark."""
    page.add_init_script(
        """
        window.lit = 0;
        Object.defineProperty(navigator, 'wakeLock', { value: { request: async () => {
          window.lit++;
          return { release: async () => { window.lit--; } };
        } } });
        """
    )
    start(page, site_url)
    pick_tip(page, 45)
    step(page, 0.5)
    assert page.evaluate("lit") == 0, "there's no paint to run"
    glob(page, "pour", BLUE, 11, 18)
    step(page, 0.5)
    assert page.evaluate("lit") == 1
    hold(page, 0)
    step(page, 1.5)
    assert page.evaluate("lit") == 0
    hold(page, 45)
    step(page, 0.5)
    assert page.evaluate("lit") == 1
    page.click("[data-hand=brush]")
    step(page, 1.5)
    assert page.evaluate("lit") == 0
    assert errors == []


@PHONE
def test_a_screen_that_turns_goes_by_its_own_sides(page: Page, site_url):
    start(page, site_url)
    pick_tip(page)
    screen_turned(page, 90)  # its top is to your left now
    hold(page, 25, 0)  # the phone's own top comes up, so the right of the screen goes down
    assert tipped(page) == pytest.approx([by(25), 0], abs=0.01)
    screen_turned(page, 0)
    hold(page, 25, 0)
    assert tipped(page) == pytest.approx([0, -by(25)], abs=0.01)


@PHONE
def test_pressing_tip_again_turns_it_off_and_on(page: Page, site_url, errors):
    start(page, site_url)
    pick_tip(page)
    page.click("[data-hand=tip]")
    tilting(page, "off")
    expect(page.locator("#hint")).to_contain_text("Tilt’s off.")
    hold(page, 70)
    assert tipped(page) == [0, 0]
    page.wait_for_function("key => JSON.parse(localStorage.getItem(key) || '{}').tilt === false", arg=KEY)
    page.reload()
    expect(html(page)).to_have_attribute("data-screen", "playing", timeout=30_000)
    assert state(page)["tool"] == "tip"
    tilting(page, "off")
    pick_tip(page)
    expect(page.locator("#hint")).to_contain_text("Your phone is the board")
    assert state(page)["settings"]["tilt"] is True
    assert errors == []


@PHONE
def test_it_listens_only_with_tip_in_hand(page: Page, site_url):
    page.add_init_script(
        """
        window.listening = 0;
        for (const [name, by] of [['addEventListener', 1], ['removeEventListener', -1]]) {
          const real = window[name];
          window[name] = function (type, ...rest) {
            if (type === 'deviceorientation') window.listening += by;
            return real.call(this, type, ...rest);
          };
        }
        """
    )
    start(page, site_url)
    tilting(page, "off")
    assert page.evaluate("listening") <= 0
    before = page.evaluate("listening")
    pick_tip(page)
    assert page.evaluate("listening") == before + 1
    page.click("[data-hand=brush]")
    tilting(page, "off")
    assert page.evaluate("listening") == before


@PHONE
def test_an_iphone_is_asked_when_tip_is_picked(page: Page, site_url, errors):
    asks(page, "granted")
    start(page, site_url)
    assert page.evaluate("asked") == 0
    pick_tip(page, -30)
    assert tipped(page)[1] == pytest.approx(by(30), abs=0.01)
    page.click("[data-hand=finger]")
    pick_tip(page)
    assert page.evaluate("asked") == 1
    assert errors == []


@PHONE
def test_no_is_an_answer_until_tip_is_pressed_again(page: Page, site_url, errors):
    asks(page, "denied", "granted")
    start(page, site_url)
    page.click("[data-hand=tip]")
    expect(page.locator("#hint")).to_contain_text("won’t say how it’s tilted")
    tilting(page, "off")
    x, y = spot(page, 11, 14)
    take_hold(page)
    page.mouse.move(x, y + 90, steps=4)
    assert tipped(page)[1] < -0.3, "dragging stopped working"
    page.mouse.up()
    page.click("[data-hand=finger]")
    page.click("[data-hand=tip]")
    assert page.evaluate("asked") == 1, "it asked again"
    page.click("[data-hand=tip]")
    tilting(page, "listening")
    assert page.evaluate("asked") == 2
    assert errors == []


@PHONE
def test_a_question_thats_waved_away_comes_back_only_with_tip(page: Page, site_url, errors):
    asks(page, "prompt", "granted")
    start(page, site_url)
    page.click("[data-hand=tip]")
    tilting(page, "off")
    for _ in range(2):
        page.touchscreen.tap(*spot(page, 11, 14))
    assert page.evaluate("asked") == 1, "it asked again at a touch"
    assert state(page)["settings"]["tilt"] is True
    page.click("[data-hand=brush]")
    page.click("[data-hand=tip]")
    tilting(page, "listening")
    assert page.evaluate("asked") == 2
    assert errors == []


@PHONE
def test_a_browser_that_says_yes_by_itself_is_never_waited_for(page: Page, site_url, errors):
    """Chrome's own answer, with its sensors allowed."""
    page.add_init_script("if (window.realAsk) DeviceOrientationEvent.requestPermission = window.realAsk")
    page.context.grant_permissions(["accelerometer", "gyroscope"], origin=site_url)
    start(page, site_url)
    pick_tip(page, 40)
    assert tipped(page) == pytest.approx([0, -by(40)], abs=0.01)
    assert errors == []


@PHONE
@pytest.mark.parametrize("asking", [False, True])
def test_a_page_that_opens_with_tip_in_hand_waits_for_a_touch(page: Page, site_url, errors, asking):
    """Or the painting you left would run away as you came back to it."""
    if asking:
        asks(page, "granted")
    start(page, site_url, {"tool": "tip"})
    assert state(page)["tool"] == "tip"
    hold(page, 45)
    assert tipped(page) == [0, 0]
    tilting(page, "off")
    page.touchscreen.tap(*spot(page, 11, 14))
    tilting(page, "listening")
    hold(page, 45)
    expect(page.locator("#hint")).to_contain_text("Your phone is the board")
    assert tipped(page) == pytest.approx([0, -by(45)], abs=0.01)
    if asking:
        assert page.evaluate("asked") == 1
    assert errors == []


@PHONE
def test_a_tablet_with_no_sensors_is_dragged(page: Page, site_url, errors):
    start(page, site_url)
    page.click("[data-hand=tip]")
    page.evaluate("dispatchEvent(new DeviceOrientationEvent('deviceorientation'))")
    tilting(page, "listening")
    expect(page.locator("#hint")).to_have_text("Drag the board to tip it, and let go to set it down.")
    page.click("[data-hand=tip]")
    tilting(page, "listening")
    assert state(page)["settings"]["tilt"] is True
    assert errors == []


@PHONE
def test_a_phone_held_still_changes_nothing_on_the_page(page: Page, site_url):
    start(page, site_url)
    pick_tip(page)
    step(page, 0.5)
    page.evaluate("__paint.roll()")
    page.evaluate(
        """() => setInterval(
          () => dispatchEvent(new DeviceOrientationEvent('deviceorientation', { alpha: 0, beta: 40, gamma: 0 })), 16
        )"""
    )
    assert repeated_no_op_writes(page) == {}


def test_a_computer_only_drags(page: Page, site_url, errors):
    start(page, site_url)
    page.click("[data-hand=tip]")
    tilting(page, "off")
    expect(page.locator("#hint")).to_have_text("Drag the board to tip it, and let go to set it down.")
    page.click("[data-hand=tip]")
    expect(page.locator("#hint")).to_have_text("Drag the board to tip it, and let go to set it down.")
    page.click("#aboutBtn")
    expect(page.locator("#tilting")).to_be_hidden()
    assert errors == []


@PHONE
def test_the_about_page_says_how(page: Page, site_url):
    start(page, site_url)
    page.click("#aboutBtn")
    expect(page.locator("#tilting")).to_be_visible()
    expect(page.locator("#tilting")).to_contain_text("Press Tip again to turn that off")
