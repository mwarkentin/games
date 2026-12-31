"""Wacky Balloon Guys: what a phone makes of fingers on the lot, and on the dial (see fingers.py)."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from fingers import PHONE, Finger, middle, pick_out, ringed, touches, watch_touches
from test_wacky_balloon_guys import CALM, html, start, state, step


@PHONE
def test_a_phone_is_left_no_press_to_pick_out_words_with(page: Page, site_url, errors):
    watch_touches(page, "view", "dial")
    start(page, site_url, {"wx": CALM, "count": 1})
    step(page, 2)
    finger = Finger(page)
    chest = page.evaluate("__wacky.where(0, 0.45)")
    finger.tap(chest["x"], chest["y"])
    finger.tap(chest["x"], chest["y"])
    assert touches(page) == [["touchstart", "view", True]] * 2, "the phone can still make something of it"
    expect(page.locator("#view")).to_be_focused()  # so the arrows work, on a tablet with a keyboard
    assert not ringed(page, "#view"), "there's a ring round it all"

    page.locator("#weatherTab").tap()
    touches(page)
    finger.tap(*middle(page, "#dial"))
    assert touches(page) == [["touchstart", "dial", True]]
    assert errors == []


@PHONE
def test_fingers_still_do_what_they_did(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    step(page, 2)
    finger = Finger(page)
    eye = state(page)["eye"]
    finger.drag([40, 160], [160, 180])
    expect(html(page)).to_have_attribute("data-hand", "idle")
    assert state(page)["eye"]["az"] != eye["az"]
    finger.tap(40, 160)
    assert state(page)["eye"]["az"] != eye["az"], "one tap isn't two"
    finger.tap(40, 160)
    assert state(page)["eye"] == eye, "two taps didn't go back to where the view began"

    # A tap on a guy is a push, however quickly another comes, and never moves the view.
    finger.drag([40, 160], [160, 180])
    step(page, 0.5)
    turned = state(page)["eye"]["az"]
    chest = page.evaluate("__wacky.where(0, 0.45)")
    finger.tap(chest["x"], chest["y"])
    finger.tap(chest["x"], chest["y"])
    assert state(page)["eye"]["az"] == turned

    page.locator("#weatherTab").tap()
    x, y = middle(page, "#dial")
    finger.drag([x, y], [x + 50, y])
    assert state(page)["settings"]["wx"]["wind"] > 60
    assert errors == []


@PHONE
def test_words_are_let_go_of_but_not_the_ones_being_typed(page: Page, site_url, errors):
    start(page, site_url)
    page.evaluate("document.body.style.userSelect = 'text'")
    pick_out(page, "h1")
    page.wait_for_function("getSelection().isCollapsed")
    page.locator("#guysTab").tap()
    word = page.locator("#word")
    word.fill("HELLO")
    word.select_text()
    page.wait_for_timeout(200)  # nothing should come of it
    assert word.evaluate("e => [e.selectionStart, e.selectionEnd]") == [0, 5]
    Finger(page).tap(40, 160)
    expect(word).not_to_be_focused()  # which puts the keyboard away
    assert errors == []
