"""Letterfield: what a phone makes of fingers on the map (see fingers.py)."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from fake_leaderboard import without_worker
from fake_survey import FakeSurvey
from fingers import PHONE, Finger, pick_out, ringed, touches, watch_touches
from test_letterfield_survey import LANDS, open_game, open_notes
from test_letterfield_timelapse import fake_log, open_timelapse

# A hidden word whose first and last letters are both on open map, and where those are on the screen.
WORD_JS = """() => {
  const { cam, chunk, mapWidth } = window.__lf, map = document.getElementById('map'), box = map.getBoundingClientRect();
  const dirs = [[1,0],[1,1],[0,1],[-1,1],[-1,0],[-1,-1],[0,-1],[1,-1]];
  const screen = (x, y) => [(x + .5 - cam.x) * cam.cs + mapWidth() / 2, (y + .5 - cam.y) * cam.cs + box.top + box.height / 2];
  for (const { w, x, y, d } of chunk(0, 0).words) {
    const n = w.length - 1, ends = [screen(x, y), screen(x + dirs[d][0] * n, y + dirs[d][1] * n)];
    if (ends.every(at => document.elementFromPoint(...at) === map)) return { word: w, ends };
  }
}"""


def alone(page: Page, site_url: str) -> None:
    """The game on its own, past the welcome card."""
    without_worker(page, site_url, "letterfield")
    page.goto(f"{site_url}/letterfield#debug")
    page.locator("#coachOk").tap()
    expect(page.locator("#coach")).to_be_hidden()
    expect(page.locator("#legendList .chip").first).to_be_visible()


@PHONE
def test_a_word_is_circled_with_nothing_left_for_the_phone_to_pick_out(page: Page, site_url, errors):
    watch_touches(page, "map")
    alone(page, site_url)
    target = page.evaluate(WORD_JS)
    assert target, "no word with both ends on open map"
    touches(page)
    finger = Finger(page)
    for end in target["ends"]:  # one tap straight after another
        finger.tap(*end)
    assert touches(page) == [["touchstart", "map", True]] * 2, "the phone can still make something of it"
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    expect(page.locator("#map")).to_be_focused()  # so the keys work, on a tablet with a keyboard
    assert not ringed(page, "#map"), "there's a ring round it all"
    assert errors == []


@PHONE
def test_a_tap_that_asks_for_initials_leaves_them_ready_to_type(page: Page, site_url, errors):
    open_game(page, site_url, FakeSurvey(), viewport={"width": 375, "height": 740})
    expect(page.locator("html")).to_have_attribute("data-intro", "sign")
    x, y = page.evaluate("""() => {
      const map = document.getElementById('map');
      for (let y = innerHeight - 60; y > 60; y -= 20) if (document.elementFromPoint(190, y) === map) return [190, y];
    }""")
    Finger(page).tap(x, y)
    expect(page.locator("#signupHint")).to_have_text("Initials first, then circle away.")
    page.wait_for_timeout(300)  # long enough for the end of the tap to take it away again
    expect(page.locator("#signupInitials")).to_be_focused()
    assert errors == []


@PHONE
def test_words_are_let_go_of_unless_theyre_there_to_copy(page: Page, site_url, errors):
    alone(page, site_url)
    pick_out(page, "h1")
    page.wait_for_function("getSelection().isCollapsed")
    target = page.evaluate(WORD_JS)
    for end in target["ends"]:
        Finger(page).tap(*end)
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    open_notes(page)
    pick_out(page, "#finds")
    page.wait_for_timeout(200)  # nothing should come of it
    assert target["word"] in page.evaluate("String(getSelection())")
    assert errors == []


@PHONE
def test_the_timelapses_map_takes_its_touches_too(page: Page, site_url, errors):
    watch_touches(page, "map")
    open_timelapse(page, site_url, fake_log())
    page.wait_for_function("__tl.loaded.days === 3")
    touches(page)
    Finger(page).tap(187, 330)
    assert touches(page) == [["touchstart", "map", True]]
    assert errors == []
