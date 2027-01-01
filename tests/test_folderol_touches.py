"""Folderol: what a phone makes of fingers on the paper (see fingers.py)."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from fingers import PHONE, Finger, pick_out, ringed, touches, watch_touches
from test_folderol import BLACK, at, finish, is_now, marks, start


def on_paper(page: Page, x: float, y: float) -> list[float]:
    box = page.locator("#page").bounding_box()
    return [box["x"] + x * box["width"], box["y"] + y * box["height"]]


# Lends the test the page's own audio.
AUDIO = "window.AudioContext = class extends AudioContext { constructor(...a) { super(...a); window.audio = this; } };"


@PHONE
def test_a_phone_is_left_no_press_to_pick_out_words_with(page: Page, site_url, errors):
    watch_touches(page, "desk")
    start(page, site_url)
    touches(page)
    finger = Finger(page)
    finger.tap(*on_paper(page, 0.3, 0.3))  # two eyes, one straight after the other
    finger.tap(*on_paper(page, 0.35, 0.3))
    assert touches(page) == [["touchstart", "desk", True]] * 2, "the phone can still make something of it"
    assert marks(page) == 2
    assert at(page, "page", 0.3, 0.3) == at(page, "page", 0.35, 0.3) == BLACK
    assert errors == []


@PHONE
def test_fingers_still_do_what_they_did(page: Page, site_url, errors):
    start(page, site_url)
    finger = Finger(page)
    page.locator("#pens label").nth(1).tap()  # which takes the focus from the paper
    expect(page.locator("#page")).not_to_be_focused()
    finger.drag(on_paper(page, 0.2, 0.5), on_paper(page, 0.8, 0.5))
    assert marks(page) == 1
    assert at(page, "page", 0.5, 0.5)[3] == 255, "the line didn't follow the finger"
    expect(page.locator("#page")).to_be_focused()  # so the arrows draw, on a tablet with a keyboard
    assert not ringed(page, "#page"), "there's a ring round the paper"
    page.locator("#undoBtn").tap()  # a button's still pressed
    assert marks(page) == 0
    finger.drag(on_paper(page, 0.2, 0.5), on_paper(page, 0.8, 0.5))
    finish(page)
    expect(page.locator("#passTitle")).to_be_focused()
    page.locator("#unfoldBtn, #nextBtn").first.tap()
    assert errors == []


@PHONE
def test_lifting_a_finger_after_time_ran_out_changes_nothing(page: Page, site_url, errors):
    page.add_init_script(AUDIO)
    start(page, site_url, limit="½")
    finger = Finger(page)
    finger.drag(on_paper(page, 0.2, 0.5), on_paper(page, 0.8, 0.5))
    finger.send("touchStart", *on_paper(page, 0.4, 0.4))
    page.evaluate("__folderol.left(1)")
    is_now(page, "passing")
    page.wait_for_function("audio.state === 'suspended'")  # nothing ticks while it changes hands
    finger.send("touchEnd")
    page.wait_for_timeout(200)  # nothing should come of it
    expect(page.locator("#passTitle")).to_be_focused()
    assert page.evaluate("audio.state") == "suspended"
    assert errors == []


@PHONE
def test_words_are_let_go_of(page: Page, site_url, errors):
    start(page, site_url)
    page.evaluate("document.body.style.userSelect = 'text'")
    pick_out(page, "#turn")
    page.wait_for_function("getSelection().isCollapsed")
    assert errors == []


@PHONE
def test_a_touch_starts_the_ticking_again_after_a_call(page: Page, site_url, errors):
    page.add_init_script(AUDIO)
    start(page, site_url, limit="½")
    page.wait_for_function("window.audio?.state === 'running'")
    page.evaluate("audio.suspend()")
    # An iPhone may not count a pointer's going up as a tap, so a touch's end has to do by itself.
    page.evaluate("addEventListener('pointerup', e => e.stopImmediatePropagation(), true)")
    Finger(page).tap(*on_paper(page, 0.4, 0.4))
    page.wait_for_function("audio.state === 'running'")
    assert errors == []
