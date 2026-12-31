"""Wet Paint: what a phone makes of fingers on the board (see fingers.py)."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from fingers import PHONE, Finger, middle, pick_out, ringed, touches, watch_touches
from test_wet_paint import BLUE, all_of_it, glob, html, spot, start, step
from test_wet_paint_boards import zoom_in


@PHONE
def test_a_phone_is_left_no_press_to_pick_out_words_with(page: Page, site_url, errors):
    watch_touches(page, "view", "map", "pad", "pots")
    start(page, site_url)
    finger = Finger(page)
    x, y = spot(page, 11, 14)
    finger.tap(x, y)
    finger.tap(x, y)
    assert touches(page) == [["touchstart", "view", True]] * 2, "the phone can still make something of it"
    expect(page.locator("#view")).to_be_focused()  # so the arrows work, on a tablet with a keyboard
    assert not ringed(page, "#view"), "there's a ring round it all"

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
    watch_touches(page, "view", "map", "pad", "pots")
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
    page.evaluate("document.body.style.userSelect = document.body.style.webkitUserSelect = 'text'")
    pick_out(page, "h1")
    page.wait_for_function("getSelection().isCollapsed")
    page.click("#aboutBtn")
    pick_out(page, "#about")
    page.wait_for_timeout(200)  # nothing should come of it
    assert len(page.evaluate(chosen)) > 100
    assert errors == []
