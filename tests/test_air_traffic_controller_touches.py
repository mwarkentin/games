"""Air Traffic Controller: what a phone makes of fingers on the scope (see fingers.py)."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from fingers import PHONE, Finger, middle, pick_out, touches, watch_touches

# Everything in the air, and where it is on the screen: the scope is 20 miles by 25.
FLYING_JS = """() => {
  const r = document.getElementById('scope').getBoundingClientRect();
  return JSON.parse(localStorage.getItem('atc-shift')).ac.filter(a => a.state === 'air')
    .map(a => [a.cs, r.left + (a.x + .5) * r.width / 20, r.top + (a.y + .5) * r.height / 25]);
}"""


def start(page: Page, site_url: str) -> None:
    page.goto(f"{site_url}/air-traffic-controller#debug")
    page.locator("#btnStart").tap()
    expect(page.locator("#overlay")).to_be_hidden()


@PHONE
def test_a_phone_is_left_no_press_to_pick_out_words_with(page: Page, site_url, errors):
    watch_touches(page, "scope")
    start(page, site_url)
    touches(page)
    finger = Finger(page)
    finger.tap(*middle(page, "#scope"))
    finger.tap(*middle(page, "#scope"))
    assert touches(page) == [["touchstart", "scope", True]] * 2, "the phone can still make something of it"
    assert errors == []


@PHONE
def test_a_tap_still_picks_an_aircraft(page: Page, site_url, errors):
    start(page, site_url)
    for _ in range(20):
        others = [it for it in page.evaluate(FLYING_JS) if it[0] != page.evaluate("__atc.sel")]
        if others:
            break
        page.locator("#btnAdvance").tap()
    assert others, "there was never one in the air to pick"
    callsign, x, y = others[0]
    Finger(page).tap(x, y)
    expect(page.locator("#hCs")).to_have_text(callsign)
    assert page.evaluate("__atc.sel") == callsign
    assert errors == []


@PHONE
def test_words_are_let_go_of_in_a_shift_but_a_cards_can_be_copied(page: Page, site_url, errors):
    start(page, site_url)
    page.evaluate("document.body.style.userSelect = 'text'")
    pick_out(page, "#radio")
    page.wait_for_function("getSelection().isCollapsed")
    page.locator("#btnPause").tap()
    expect(page.locator("#paused")).to_be_visible()
    pick_out(page, "#pauseSummary")
    page.wait_for_timeout(200)  # nothing should come of it
    assert page.evaluate("String(getSelection())").strip() == page.locator("#pauseSummary").inner_text().strip() != ""
    assert errors == []
