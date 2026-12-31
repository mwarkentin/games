"""Underfoot: what a phone makes of fingers on the garden, and on the ant's own controls (see fingers.py)."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from fingers import PHONE, Finger, middle, pick_out, ringed, touches, watch_touches
from test_underfoot import be, ground, html, start, state


@PHONE
def test_a_phone_is_left_no_press_to_pick_out_words_with(page: Page, site_url, errors):
    watch_touches(page, "view", "stick", "act")
    start(page, site_url)
    finger = Finger(page)
    at = ground(page, -5, -7)
    finger.tap(at["x"], at["y"])
    finger.tap(at["x"], at["y"])
    assert touches(page) == [["touchstart", "view", True]] * 2, "the phone can still make something of it"
    expect(page.locator("#view")).to_be_focused()  # so the arrows work, on a tablet with a keyboard
    assert not ringed(page, "#view"), "there's a ring round it all"
    expect(html(page)).to_have_attribute("data-hand", "idle")

    be(page, "forager")
    touches(page)
    finger.tap(*middle(page, "#stick"))
    finger.tap(*middle(page, "#act"))
    finger.tap(*middle(page, "#act"))
    assert touches(page) == [["touchstart", "stick", True], *[["touchstart", "act", True]] * 2]
    expect(page.locator("#view")).to_be_focused()  # so the keys go on walking her
    assert errors == []


@PHONE
def test_fingers_still_do_what_they_did(page: Page, site_url, errors):
    start(page, site_url)
    finger = Finger(page)
    zoom = state(page)["eye"]["zoom"]
    at = ground(page, -5, -7)
    finger.tap(at["x"], at["y"])
    finger.tap(at["x"], at["y"])
    assert state(page)["eye"]["zoom"] < zoom, "two taps didn't go in closer"

    page.locator("#tools [data-tool=crumb], [data-tool=crumb]").first.tap()  # a button's still pressed
    expect(html(page)).to_have_attribute("data-tool", "crumb")

    be(page, "forager")
    # Her button goes in for as long as it's held.
    sunk = "getComputedStyle(document.getElementById('actName')).top"
    up = page.evaluate(sunk)
    finger.send("touchStart", *middle(page, "#act"))
    page.wait_for_function(f"up => {sunk} !== up", arg=up)
    finger.send("touchEnd")
    page.wait_for_function(f"up => {sunk} === up", arg=up)
    page.locator("#leave").tap()
    expect(html(page)).to_have_attribute("data-you", "out")
    assert errors == []


@PHONE
def test_words_are_let_go_of(page: Page, site_url, errors):
    start(page, site_url)
    page.evaluate("document.body.style.userSelect = 'text'")
    pick_out(page, "h1")
    page.wait_for_function("getSelection().isCollapsed")
    assert errors == []


@PHONE
def test_a_touch_starts_the_sound(page: Page, site_url, errors):
    start(page, site_url, {"sound": True})
    expect(html(page)).to_have_attribute("data-sound", "waiting")
    # An iPhone may not count a pointer's going up as a tap, so a touch's end has to do by itself.
    page.evaluate("addEventListener('pointerup', e => e.stopImmediatePropagation(), true)")
    page.evaluate("document.getElementById('view').dispatchEvent(new Event('touchend', { bubbles: true }))")
    expect(html(page)).to_have_attribute("data-sound", "playing")
    assert errors == []
