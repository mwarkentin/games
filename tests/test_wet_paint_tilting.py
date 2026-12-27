"""Wet Paint: tipping the board by tilting the phone.

A phone says how it's held as two angles: beta, how far its top is up, and
gamma, how far its right side is down. No browser here has a sensor, so tests
send those events themselves (`hold`), and stand in for the question an iPhone
asks first (`asks`). How it feels in the hand is for a hand to say.
"""

from __future__ import annotations

import json

import pytest
from playwright.sync_api import Page, expect

from page_changes import repeated_no_op_writes
from test_wet_paint import BLUE, KEY, at, glob, html, spot, start, state, step

PHONE = pytest.mark.browser_context_args(has_touch=True, is_mobile=True, viewport={"width": 375, "height": 740})
MOST = 0.52  # as far as the board tips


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


def pick_tip(page: Page, beta: float = 40) -> None:
    """Tip in hand, on a phone that's held like this."""
    page.click("[data-hand=tip]")
    tilting(page, "listening")
    hold(page, beta)
    tilting(page, "feeling")


def tipped(page: Page, seconds: float = 1.5) -> list[float]:
    """How far the board's tipped, right and away, once it's had time to get there."""
    return step(page, seconds)["tip"]


@PHONE
def test_tilting_the_phone_runs_the_paint(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "pour", BLUE, 11, 18)
    pick_tip(page)
    expect(page.locator("#hint")).to_have_text("Hold the board and tilt your phone, or drag it.")
    hold(page, 80)
    assert tipped(page, 0.5) == [0, 0], "it tipped with nobody holding it"
    take_hold(page)
    assert tipped(page, 0.5) == [0, 0], "it didn't start from how the phone was held"
    hold(page, 105)  # its top comes up and over, toward you
    right, away = tipped(page, 2)
    assert right == pytest.approx(0, abs=0.01) and away == pytest.approx(-MOST, abs=0.01)
    assert at(page, 11, 13.5)["kinds"]["pour"] > 0.03, "the paint stayed put"
    page.mouse.up()
    assert tipped(page) == [0, 0]
    assert errors == []


@PHONE
@pytest.mark.parametrize(
    ("held", "then", "way"),
    [
        ((0, 0), (0, 25), (1, 0)),  # flat on a table, and its right side goes down
        ((0, 0), (0, -25), (-1, 0)),
        ((0, 0), (-25, 0), (0, 1)),  # its top goes down
        ((45, 0), (20, 0), (0, 1)),  # in your hands
        ((45, 0), (70, 0), (0, -1)),
        ((45, 0), (33.6, 45), (1, 0)),
        ((90, 0), (65, 0), (0, 1)),  # upright
        ((90, 0), (65, 90), (1, 0)),  # turned like a steering wheel, clockwise
        ((90, 0), (65, -90), (-1, 0)),
        ((180, 0), (155, 0), (0, 1)),  # over your head: the side that goes away from you, as ever
        ((-179, 0), (156, 0), (0, 1)),
        ((180, 0), (180, 25), (1, 0)),
        ((0, 90), (25, 90), (0, -1)),  # lying on your right side
        ((0, 89), (0, 64), (-1, 0)),
    ],
)
def test_it_goes_the_way_the_phone_does_however_its_held(page: Page, site_url, held, then, way):
    start(page, site_url)
    pick_tip(page)
    hold(page, *held)
    take_hold(page)
    step(page, 0.1)
    hold(page, *then)
    assert tipped(page) == pytest.approx([v * MOST for v in way], abs=0.06)


@PHONE
def test_a_hand_that_shakes_tips_nothing_and_a_bit_of_tilt_tips_a_bit(page: Page, site_url):
    start(page, site_url)
    pick_tip(page)
    take_hold(page)
    step(page, 0.1)
    hold(page, 42, 1)
    assert tipped(page) == [0, 0]
    hold(page, 51.5)
    assert tipped(page)[1] == pytest.approx(-MOST / 2, abs=0.01)
    hold(page, 100, 30)
    right, away = tipped(page)
    assert (right**2 + away**2) ** 0.5 == pytest.approx(MOST, abs=0.01), "it went past as far as it goes"


@PHONE
def test_dragging_and_tilting_add_up(page: Page, site_url):
    start(page, site_url)
    pick_tip(page)
    x, y = spot(page, 11, 14)
    take_hold(page)
    page.mouse.move(x + 40, y, steps=3)
    right, away = tipped(page)
    assert right > 0.2 and away == pytest.approx(0, abs=0.01)
    hold(page, 28.5)
    both = tipped(page)
    assert both[0] == pytest.approx(right, abs=0.01) and both[1] == pytest.approx(MOST / 2, abs=0.01)


@PHONE
def test_it_goes_by_the_screen_from_wherever_you_look(page: Page, site_url):
    start(page, site_url)
    pick_tip(page)
    x, y = spot(page, 11, 14)
    page.keyboard.down("Shift")
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 140, y, steps=6)  # round to one side
    page.mouse.up()
    page.keyboard.up("Shift")
    step(page, 3)
    assert abs(state(page)["eye"]["az"]) > 0.5
    x, y = spot(page, 11, 14)
    take_hold(page)
    step(page, 0.1)
    hold(page, 15)  # away from you
    right, away = tipped(page)
    page.mouse.up()
    step(page, 1.5)
    to = spot(page, 11 + right * 6, 14 + away * 6)
    assert to[1] < y - 5 and abs(to[0] - x) < 0.25 * (y - to[1]), "the low side isn't the far one"


@PHONE
def test_a_screen_that_turns_goes_by_its_own_sides(page: Page, site_url):
    start(page, site_url)
    pick_tip(page)
    screen_turned(page, 90)  # its top is to your left now
    hold(page, 0, 0)
    take_hold(page)
    step(page, 0.1)
    hold(page, 25, 0)  # the phone's own top comes up, so the right of the screen goes down
    assert tipped(page) == pytest.approx([MOST, 0], abs=0.01)
    screen_turned(page, 0)
    hold(page, 25, 0)
    assert tipped(page) == [0, 0], "it jumped as the screen turned"


@PHONE
def test_pressing_tip_again_turns_it_off_and_on(page: Page, site_url, errors):
    start(page, site_url)
    pick_tip(page)
    page.click("[data-hand=tip]")
    tilting(page, "off")
    expect(page.locator("#hint")).to_contain_text("Tilt’s off.")
    take_hold(page)
    step(page, 0.1)
    hold(page, 70)
    assert tipped(page) == [0, 0]
    page.mouse.up()
    page.wait_for_function("key => JSON.parse(localStorage.getItem(key) || '{}').tilt === false", arg=KEY)
    page.reload()
    expect(html(page)).to_have_attribute("data-screen", "playing", timeout=30_000)
    assert state(page)["tool"] == "tip"
    tilting(page, "off")
    pick_tip(page)
    expect(page.locator("#hint")).to_contain_text("tilt your phone")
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
    pick_tip(page)
    take_hold(page)
    step(page, 0.1)
    hold(page, 15)
    assert tipped(page)[1] == pytest.approx(MOST, abs=0.01)
    page.mouse.up()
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
    start(page, site_url, {"tool": "tip"})
    expect(html(page)).to_have_attribute("data-tilt", "listening")
    hold(page, 40)
    tilting(page, "feeling")
    expect(page.locator("#hint")).not_to_contain_text("tilt your phone")  # nobody's just picked it
    assert errors == []


@PHONE
def test_an_iphone_that_opens_with_tip_in_hand_is_asked_at_the_first_touch(page: Page, site_url, errors):
    asks(page, "granted")
    start(page, site_url, {"tool": "tip"})
    assert state(page)["tool"] == "tip"
    tilting(page, "off")
    assert page.evaluate("asked") == 0
    page.touchscreen.tap(*spot(page, 11, 14))
    tilting(page, "listening")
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
