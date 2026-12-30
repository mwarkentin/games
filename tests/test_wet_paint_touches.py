"""Wet Paint: what a phone makes of fingers on the board.

An iPhone takes a press straight after a tap for somebody picking out words,
picks the nearest ones and offers to search the web for them, however the page
is styled. No iPhone runs here, so these check what stops it: the page takes
those touches for itself. Then that what goes by touches still does.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from test_wet_paint import BLUE, all_of_it, glob, html, spot, start, step
from test_wet_paint_boards import zoom_in

PHONE = pytest.mark.browser_context_args(has_touch=True, is_mobile=True, viewport={"width": 375, "height": 740})
WATCH = """
window.touches = [];
for (const type of ['touchstart', 'click'])
  addEventListener(type, e => touches.push([type, e.target.id || e.target.closest('[id]')?.id, e.defaultPrevented]));
"""


class Finger:
    """A real touch, which the browser makes its own mind up about, unlike an event a test sends."""

    def __init__(self, page: Page):
        self.cdp = page.context.new_cdp_session(page)

    def send(self, kind: str, *at: float) -> None:
        points = [{"x": at[0], "y": at[1]}] if at else []
        self.cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

    def tap(self, x: float, y: float) -> None:
        self.send("touchStart", x, y)
        self.send("touchEnd")

    def drag(self, a: list[float], b: list[float]) -> None:
        self.send("touchStart", *a)
        for n in range(1, 6):
            self.send("touchMove", *[p + (q - p) * n / 5 for p, q in zip(a, b, strict=True)])
        self.send("touchEnd")


def middle(page: Page, what: str) -> tuple[float, float]:
    box = page.locator(what).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def touches(page: Page) -> list[list]:
    """What's been touched since this was last asked, and whether the page took it for itself."""
    return page.evaluate("touches.splice(0)")


@PHONE
def test_a_phone_is_left_no_press_to_pick_out_words_with(page: Page, site_url, errors):
    page.add_init_script(WATCH)
    start(page, site_url)
    finger = Finger(page)
    x, y = spot(page, 11, 14)
    finger.tap(x, y)
    finger.tap(x, y)
    assert touches(page) == [["touchstart", "view", True]] * 2, "the phone can still make something of it"
    expect(page.locator("#view")).to_be_focused()  # so the arrows work, on a tablet with a keyboard
    assert not page.evaluate("document.getElementById('view').matches(':focus-visible')"), "there's a ring round it all"

    zoom_in(page, 11, 14)
    expect(page.locator("#map")).to_be_visible()
    finger.tap(*middle(page, "#map"))
    assert touches(page) == [["touchstart", "map", True]]

    page.click("#plateBtn")
    page.locator("#titleIn").focus()
    touches(page)
    finger.tap(*middle(page, "#pad"))
    assert touches(page) == [["touchstart", "pad", True]]
    expect(page.locator("#titleIn")).not_to_be_focused()  # which puts the keyboard away
    assert errors == []


@PHONE
def test_a_finger_still_paints_and_taps_still_press(page: Page, site_url, errors):
    page.add_init_script(WATCH)
    start(page, site_url)
    glob(page, "oil", BLUE, 11, 14)
    step(page, 1)
    before = page.evaluate("[__paint.at(11, 14), __paint.at(15, 14)]")
    Finger(page).drag(spot(page, 11, 14), spot(page, 16, 14))
    step(page, 0.3)
    expect(html(page)).to_have_attribute("data-hand", "idle")
    assert page.evaluate("[__paint.at(11, 14), __paint.at(15, 14)]") != before, "the paint stayed where it was"
    volume = all_of_it(page)["volume"]
    Finger(page).tap(*middle(page, "[data-pot=red]"))
    page.wait_for_function("touches.some(([type, id]) => type === 'click' && id === 'pots')")
    step(page, 1.5)
    assert all_of_it(page)["volume"] > volume + 0.3, "no glob dropped"
    assert errors == []


@PHONE
def test_words_are_let_go_of_unless_theyre_in_a_sheet(page: Page, site_url, errors):
    start(page, site_url)
    chosen = "document.getSelection().toString()"
    # However a phone came to pick these out. Its own way goes by nothing the page says.
    page.evaluate("document.body.style.userSelect = document.body.style.webkitUserSelect = 'text'")
    page.evaluate("getSelection().selectAllChildren(document.querySelector('h1'))")
    page.wait_for_function("getSelection().isCollapsed")
    page.click("#aboutBtn")
    page.evaluate("getSelection().selectAllChildren(document.getElementById('about'))")
    page.wait_for_timeout(200)  # nothing should come of it
    assert len(page.evaluate(chosen)) > 100
    assert errors == []
