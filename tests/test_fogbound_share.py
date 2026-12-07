"""Sharing a hunt of Fogbound's daily fleet: its shot list, and what Share hands out.

A finished hunt shows its shot list, what each shot found in the order they
were fired and nothing of where, on the menu and on the leaderboard. Share
sends a line of whose fleet it was (the day's admiral) and what it took, and a
link to the share Worker's page for that day and that list (share/src/hunt.js), whose link preview is a card of it:
the card carries the list, so the words don't. Only with no share Worker,
where the link is the game's own and has no card, does the list go in the
words, as rows of pictures.

?share=<url> stands in for SHARE_URL, as it does for Letterfield. #debug's
window.__fog has two hooks for this: shotList() is the finished hunt's list,
and share() the words and link Share would hand out.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from fake_leaderboard import FakeLeaderboard
from test_fogbound_daily import DAY, PHONE, a_new_day, fleet, html, hull, keep, open_game, seed, sink, water

SHARE = "https://share.test"
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123"
PICTURES = "🌊💥⚓"
COPIED = "Copied. Paste it wherever you like."


def marks(ships: list[list[int]], shots: list[int]) -> list[int]:
    """A hunt's shot list, worked out apart from the page: 0 open water, 1 a hit, 2 + n the hit that sank ship n."""
    fired, found = set(), []
    for cell in shots:
        fired.add(cell)
        ship = next((n for n, cells in enumerate(ships) if cell in cells), None)
        found.append(0 if ship is None else 2 + ship if fired.issuperset(ships[ship]) else 1)
    return found


def code_of(found: list[int]) -> str:
    """The list as the link carries it: two shots to a character, an odd one out padded with a 7."""
    padded = found + [7] * (len(found) % 2)
    return "".join(ALPHABET[padded[i] * 8 + padded[i + 1]] for i in range(0, len(padded), 2))


def rows(found: list[int]) -> str:
    """The list as Share's words draw it where no card can: a picture a shot, ten to a row."""
    pictures = [PICTURES[min(mark, 2)] for mark in found]
    return "\n".join("".join(pictures[at : at + 10]) for at in range(0, len(pictures), 10))


def classes(page: Page, selector: str) -> list[str]:
    return page.evaluate(
        "selector => [...document.querySelectorAll(selector + ' i')].map((el) => el.className)", selector
    )


def shared(page: Page) -> dict:
    return page.evaluate("window.__fog.share()")


def sunk(page: Page, misses: int = 3) -> list[int]:
    """Today's fleet, already sunk when the page opens: `misses` shots in open water, then every ship in turn."""
    shots = water(page, misses) + hull(page)
    keep(page, shots)
    return shots


def test_a_sunk_fleets_shot_list_is_on_the_leaderboard_and_the_menu(page: Page, site_url, errors):
    open_game(page, site_url, FakeLeaderboard([seed("ANA", 18)]), query=f"&share={SHARE}")
    # Nothing to share until the fleet is down.
    expect(page.locator("#dailyShareBtn")).to_be_hidden()
    expect(page.locator("#dailyShots")).to_be_hidden()
    assert page.evaluate("window.__fog.shotList()") is None and shared(page) is None

    ships = fleet(page)
    shots = sink(page, misses=3)
    found = marks(ships, shots)
    assert found == [0, 0, 0, 1, 1, 1, 1, 2, 1, 1, 1, 3, 1, 1, 4, 1, 1, 5, 1, 6]
    assert page.evaluate("window.__fog.shotList()") == found

    # The leaderboard comes up with it under what the hunt took.
    expect(html(page)).to_have_attribute("data-board", "open")
    expect(page.locator("#lbResult")).to_have_text("You sank today's fleet in 20 shots.")
    expect(page.locator("#lbShots i")).to_have_count(20)
    expect(page.locator("#lbShots")).to_be_visible()
    wanted = [["miss", "hit", "sunk"][min(mark, 2)] for mark in found]
    assert classes(page, "#lbShots") == wanted
    words = (
        "Shot by shot: 20 shots, 3 in open water. Sank the Flagship on shot 8, the Cruiser on shot 12, "
        "the Frigate on shot 15, the Submarine on shot 18 and the Cutter on shot 20."
    )
    expect(page.locator("#lbShots")).to_have_attribute("aria-label", words)
    expect(page.locator("#lbShots")).to_have_attribute("role", "img")
    expect(page.locator("#lbShareBtn")).to_be_visible()

    # And it stays on the menu, beside the fleet's chart, for as long as the day does.
    page.click("#lbClose")
    page.click("#quitBtn")
    for _ in range(2):  # at once, and when the page is next opened
        expect(html(page)).to_have_attribute("data-screen", "menu")
        expect(page.locator("#dailyResult")).to_have_text("Sunk in 20 shots.")
        assert classes(page, "#dailyShots") == wanted
        expect(page.locator("#dailyShots")).to_have_attribute("aria-label", words)
        expect(page.locator("#dailyShareBtn")).to_be_visible()
        expect(page.locator("#dailyBoardBtn")).to_be_visible()
        page.reload()
    # The list says what each shot found and never where: no square is named in it.
    assert page.evaluate("document.getElementById('dailyShots').innerHTML").count("data-cell") == 0
    assert errors == []


def test_share_copies_what_the_hunt_took_and_a_link_to_its_card(page: Page, site_url, errors):
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    open_game(page, site_url, FakeLeaderboard(), query=f"&share={SHARE}/")
    found = marks(fleet(page), sunk(page, misses=6))
    link = f"{SHARE}/fogbound/{DAY}/{code_of(found)}"
    # One line and the link: the link's card draws the list, so the words don't repeat it. The line
    # names the day's admiral, whose fleet it was: January 14th's is Osric Pomfret's.
    text = "Fogbound, Jan 14: Pomfret's fleet sunk in 23 shots"
    assert shared(page) == {"text": text, "url": link}
    assert not any(picture in shared(page)["text"] for picture in PICTURES)

    # With a mouse there's no share sheet to open, so the button says what it does.
    expect(page.locator("#dailyShareBtn")).to_have_text("Copy to share")
    expect(page.locator("#dailyShareNote")).to_be_hidden()
    page.click("#dailyShareBtn")
    expect(page.locator("#dailyShareNote")).to_have_text(COPIED)
    assert page.evaluate("navigator.clipboard.readText()") == f"{text}\n{link}"

    # The leaderboard's does the same, and says so beside itself.
    page.evaluate("() => navigator.clipboard.writeText('')")
    page.click("#dailyBoardBtn")
    expect(html(page)).to_have_attribute("data-board", "open")
    expect(page.locator("#lbShareBtn")).to_have_text("Copy to share")
    expect(page.locator("#lbShareNote")).to_be_hidden()
    page.click("#lbShareBtn")
    expect(page.locator("#lbShareNote")).to_have_text(COPIED)
    assert page.evaluate("navigator.clipboard.readText()") == f"{text}\n{link}"

    # A note is about the tap before it: it's gone when the leaderboard is next opened.
    page.click("#lbClose")
    page.click("#dailyBoardBtn")
    expect(page.locator("#lbShareNote")).to_be_hidden()
    assert errors == []


def test_the_words_name_the_admiral_of_the_hunts_own_day(page: Page, site_url, errors):
    """Another day's fleet sails under another admiral: February 28th's under Imara Seaglass."""
    day = "2026-02-28"
    open_game(page, site_url, query=f"&share={SHARE}", day=day)
    shots = water(page, 2) + hull(page)
    keep(page, shots, day)
    found = marks(fleet(page), shots)
    assert shared(page) == {
        "text": "Fogbound, Feb 28: Seaglass's fleet sunk in 19 shots",
        "url": f"{SHARE}/fogbound/{day}/{code_of(found)}",
    }
    assert errors == []


def test_a_dark_page_shares_a_dark_card(page: Page, site_url, errors):
    page.emulate_media(color_scheme="dark")
    open_game(page, site_url, query=f"&share={SHARE}")
    found = marks(fleet(page), sunk(page, misses=0))
    assert len(found) == 17 and 0 not in found
    assert shared(page)["url"] == f"{SHARE}/fogbound/d/{DAY}/{code_of(found)}"
    # An odd shot out is padded in the link, so every list has one address.
    assert code_of(found).endswith("3") and len(code_of(found)) == 9
    page.emulate_media(color_scheme="light")
    assert shared(page)["url"] == f"{SHARE}/fogbound/{DAY}/{code_of(found)}"
    assert errors == []


def test_the_link_is_the_share_workers_or_the_games_own_without_one(page: Page, site_url, errors):
    # As the site is built, shares go to the share Worker.
    open_game(page, site_url, FakeLeaderboard())
    found = marks(fleet(page), sunk(page))
    assert shared(page) == {
        "text": "Fogbound, Jan 14: Pomfret's fleet sunk in 20 shots",
        "url": f"https://share.michaelwarkentin.com/fogbound/{DAY}/{code_of(found)}",
    }

    # With none (a preview that has no share Worker of its own), the link is the game, which has no
    # card to draw the list: so it goes in the words, ten shots to a row.
    page.unroute_all()
    open_game(page, site_url)
    assert page.evaluate("window.__fog.shotList()") == found  # the hunt was kept
    assert rows(found) == "🌊🌊🌊💥💥💥💥⚓💥💥\n💥⚓💥💥⚓💥💥⚓💥⚓"
    assert shared(page) == {
        "text": f"Fogbound, Jan 14: Pomfret's fleet sunk in 20 shots\n{rows(found)}",
        "url": f"{site_url}/fogbound",
    }
    # ?share= is a web address or nothing.
    page.goto(f"{site_url}/fogbound?day={DAY}&share=javascript:alert(1)#debug")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    assert shared(page) == {
        "text": f"Fogbound, Jan 14: Pomfret's fleet sunk in 20 shots\n{rows(found)}",
        "url": f"{site_url}/fogbound",
    }
    assert errors == []


# A share sheet that remembers what it was handed, and ends as the test says.
SHEET = """
window.__sheet = { calls: [], fail: '' };
navigator.share = (data) => {
  window.__sheet.calls.push(data);
  return window.__sheet.fail ? Promise.reject(new DOMException('no', window.__sheet.fail)) : Promise.resolve();
};
"""


@PHONE
def test_a_phone_shares_through_its_share_sheet(page: Page, site_url, errors):
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.add_init_script(SHEET)
    open_game(page, site_url, FakeLeaderboard(), query=f"&share={SHARE}")
    found = marks(fleet(page), sunk(page, misses=6))
    handed = {
        "title": "Fogbound",
        "text": "Fogbound, Jan 14: Pomfret's fleet sunk in 23 shots",
        "url": f"{SHARE}/fogbound/{DAY}/{code_of(found)}",
    }

    expect(page.locator("#dailyShareBtn")).to_have_text("Share")
    page.locator("#dailyShareBtn").tap()
    page.wait_for_function("window.__sheet.calls.length === 1")
    assert page.evaluate("window.__sheet.calls[0]") == handed
    expect(page.locator("#dailyShareNote")).to_be_hidden()  # the sheet says how it went

    # Closing the sheet without sending is no failure, and copies nothing in its place.
    page.evaluate("() => navigator.clipboard.writeText('as it was')")
    page.evaluate("window.__sheet.fail = 'AbortError'")
    page.locator("#dailyShareBtn").tap()
    page.wait_for_function("window.__sheet.calls.length === 2")
    page.evaluate("() => new Promise((done) => setTimeout(done, 50))")
    expect(page.locator("#dailyShareNote")).to_be_hidden()
    assert page.evaluate("navigator.clipboard.readText()") == "as it was"

    # A sheet that won't open leaves it copied instead.
    page.evaluate("window.__sheet.fail = 'NotAllowedError'")
    page.locator("#dailyShareBtn").tap()
    expect(page.locator("#dailyShareNote")).to_have_text(COPIED)
    assert page.evaluate("navigator.clipboard.readText()") == f"{handed['text']}\n{handed['url']}"
    assert errors == []


def test_a_clipboard_out_of_reach_shows_the_link_instead(page: Page, site_url, errors):
    open_game(page, site_url, query=f"&share={SHARE}")
    found = marks(fleet(page), sunk(page))
    page.evaluate("() => { navigator.clipboard.writeText = () => Promise.reject(new Error('no clipboard here')); }")
    page.click("#dailyShareBtn")
    expect(page.locator("#dailyShareNote")).to_have_text(
        f"Couldn't copy it. The link is {SHARE}/fogbound/{DAY}/{code_of(found)}"
    )
    # With no leaderboard, Share has the row to itself.
    expect(page.locator("#dailyBoardBtn")).to_be_hidden()
    assert errors == []


def test_a_new_days_fleet_takes_the_share_away(page: Page, site_url, errors):
    open_game(page, site_url, query=f"&share={SHARE}")
    sunk(page)
    # A copy that's slow to land, held here until the test lets it go.
    page.evaluate("() => { navigator.clipboard.writeText = () => new Promise((done) => { window.__copied = done; }); }")
    page.click("#dailyShareBtn")
    page.wait_for_function("typeof window.__copied === 'function'")

    a_new_day(page)
    expect(page.locator("#dailyBtn")).to_be_visible()
    expect(page.locator("#dailyShareBtn")).to_be_hidden()
    expect(page.locator("#dailyShots")).to_be_hidden()
    assert shared(page) is None

    # The copy lands after the hunt it was of has gone: nothing is said about it under the new fleet.
    page.evaluate("window.__copied()")
    page.evaluate("() => new Promise((done) => setTimeout(done, 50))")
    expect(page.locator("#dailyShareNote")).to_be_hidden()
    assert errors == []


@PHONE
@pytest.mark.parametrize("misses", [0, 83])
def test_the_shot_list_and_share_fit_a_phone(page: Page, site_url, errors, misses):
    """From the fewest shots there can be to every square of the grid."""
    open_game(page, site_url, FakeLeaderboard([seed("ANA", 18)]), query=f"&share={SHARE}")
    sunk(page, misses)
    no_sideways = "document.documentElement.scrollWidth <= window.innerWidth"

    def inside(selector: str, frame: str | None = None) -> None:
        box = page.locator(selector).bounding_box()
        left, right = 0, 375
        if frame:
            outer = page.locator(frame).bounding_box()
            left, right = outer["x"], outer["x"] + outer["width"]
        assert box["x"] >= left - 0.5 and box["x"] + box["width"] <= right + 0.5, f"{selector}: {box}"

    expect(page.locator("#dailyShots i")).to_have_count(17 + misses)
    assert page.evaluate(no_sideways)
    for part in ("#dailyShots", "#dailyShareBtn", "#dailyBoardBtn", "#dailyChart"):
        inside(part, "#daily")
    # Ten shots to a row, each a mark big enough to tell from its neighbours.
    tops = page.evaluate(
        "[...document.querySelectorAll('#dailyShots i')].map((el) => Math.round(el.getBoundingClientRect().top))"
    )
    assert len(set(tops)) == -(-(17 + misses) // 10) and tops.count(tops[0]) == 10
    assert page.evaluate("document.querySelector('#dailyShots i').getBoundingClientRect().width") >= 8

    page.locator("#dailyBoardBtn").tap()
    expect(html(page)).to_have_attribute("data-board", "open")
    expect(page.locator("#lbShots i")).to_have_count(17 + misses)
    assert page.evaluate(no_sideways)
    for part in ("#lbShots", "#lbShareBtn"):
        inside(part, "#lb .card")
    # The button's words stay inside it.
    assert page.evaluate(
        "(() => { const b = document.getElementById('lbShareBtn'); return b.scrollWidth <= b.clientWidth + 1; })()"
    )
    assert errors == []
