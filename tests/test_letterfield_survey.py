"""Letterfield's shared survey, against a fake of the sector WebSockets.

?survey= points the game at https://survey.test, which tests/fake_survey.py
answers. The real Sector Durable Object is tested in
worker/test/survey.test.js. The game starts at cell (6, 6), so a desktop
window sees the corner where sectors (0, 0), (-1, 0), (0, -1) and (-1, -1)
meet and joins all four.
"""

from __future__ import annotations

import json
import re
import time

import pytest
from playwright.sync_api import Page, Route, expect

from common import ROOT
from fake_leaderboard import blank_constants, without_worker
from fake_survey import AREA_WORDS, DUMMY_TOKEN, NOW_MS, TURNSTILE_JS, FakePassDesk, FakeSurvey, world_map

SURVEY = "https://survey.test"

# A find's circle flies into the field notes, and the count ticks up as it
# lands: this long, at most, after the find.
LANDS = 10_000


def open_game(page: Page, site_url: str, fake: FakeSurvey | None, query: str = "", own_site_key: bool = False,
              viewport: dict | None = None) -> None:
    """Opens the game, against `fake` if given. Its own Turnstile site key is blanked
    unless `own_site_key` is set or `query` brings one (?turnstile=)."""
    page.set_viewport_size(viewport or {"width": 1280, "height": 900})
    if fake:
        # TURNSTILE_SITE_KEY blanked, so the survey joins without Cloudflare's check: the real
        # key would load challenges.cloudflare.com, which tests never reach. The Turnstile tests
        # below turn it back on with ?turnstile= and a fake widget.
        if not own_site_key and "turnstile=" not in query:
            blank_constants(page, "letterfield", "TURNSTILE_SITE_KEY")
        page.route_web_socket(re.compile(r"^wss://survey\.test/"), fake.handle)
        page.route(f"{SURVEY}/v1/survey/world", fake.handle_world)
        page.route(f"{SURVEY}/v1/survey/surveyors*", fake.handle_list)
        page.goto(f"{site_url}/letterfield?survey={SURVEY}{query}#debug")
    else:
        without_worker(page, site_url, "letterfield")  # SURVEY_URL blanked: playing alone
        page.goto(f"{site_url}/letterfield#debug")
    if page.locator("#coach").is_visible():
        page.click("#coachOk")


def open_notes(page: Page) -> None:
    """Opens the field notes, unless they're already open (docked on a wide screen)."""
    if page.locator("html").get_attribute("data-panel") != "notes":
        page.click("#notesToggle")
    expect(page.locator("html")).to_have_attribute("data-panel", "notes")


def open_people(page: Page) -> None:
    """Opens the surveyors' drawer: the list, with you at the top."""
    if page.locator("#people").is_hidden():
        page.click("#peopleBtn")
    expect(page.locator("#people")).to_be_visible()


def open_you(page: Page) -> None:
    """Opens the surveyors' drawer on your page: your initials, guild, emotes and mutes, and devices."""
    open_people(page)
    if page.locator("#peopleYou").is_hidden():
        page.click("#youRow")
    expect(page.locator("#peopleYou")).to_be_visible()


# The words hidden in the chunk at the origin, and in territory (0, 0), as [w, x, y, d].
HIDDEN_WORDS = "window.__lf.chunk(0, 0).words.map(o => [o.w, o.x, o.y, o.d])"
TERRITORY_WORDS = """() => {
  const out = [];
  for (let cy = 0; cy < 4; cy++) for (let cx = 0; cx < 4; cx++) for (const o of window.__lf.chunk(cx, cy).words) out.push([o.w, o.x, o.y, o.d]);
  return out;
}"""


def hidden_words(page: Page) -> list[list]:
    """The words hidden in the chunk at the origin, as [w, x, y, d]."""
    return page.evaluate(HIDDEN_WORDS)


def known_words(page: Page, site_url: str, js: str = HIDDEN_WORDS) -> list[list]:
    """The words `js` reads (hidden_words by default), read before the test opens the game for real."""
    page.goto(f"{site_url}/letterfield#debug")
    words = page.evaluate(js)
    page.evaluate("localStorage.clear()")
    page.goto("about:blank")
    return words


def universe_count(page: Page, full: str, short: str) -> None:
    """The survey box's count of the universe charted: the total short ("1.1M") on screen, and in full
    for screen readers."""
    expect(page.locator("#surveyLabel")).to_have_text("Universe charted")
    expect(page.locator("#surveyCount [aria-hidden=true]")).to_have_text(short)
    expect(page.locator("#surveyCount .vh")).to_have_text(full)


def not_live(page: Page, state: str, say: str) -> None:
    """Off the survey, the box names itself and says what's wrong, with no count."""
    expect(page.locator("#survey")).to_have_attribute("data-state", state)
    expect(page.locator("#surveyLabel")).to_have_text("Shared survey")
    expect(page.locator("#surveyCount")).to_be_empty()
    expect(page.locator("#surveyText")).to_have_text(say)


def circle(page: Page, word: list) -> None:
    page.evaluate("([w, x, y, d]) => window.__lf.collect(w, x, y, d, false)", word)


def eventually(page: Page, check, timeout_ms: int = 5000) -> None:
    """Waits for the fake to see what the game sent: its handlers run between Playwright calls."""
    for _ in range(timeout_ms // 50):
        if check():
            return
        page.wait_for_timeout(50)
    assert check()


# A surveyor with initials, set before the page loads.
SIGNED = "localStorage.setItem('games.initials', JSON.stringify('MLW'))"
# Fakes a tab hidden (true) or shown again (false).
HIDE = """hidden => {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  document.dispatchEvent(new Event('visibilitychange'));
}"""
# A share sheet that keeps what it's given, in window.__shared.
SHARE_SHEET_INIT = """
  window.__shared = [];
  Object.defineProperty(navigator, 'share', { value: data => { window.__shared.push(data); return Promise.resolve(); }, configurable: true });
"""


def test_without_a_survey_url_the_game_plays_alone(page: Page, site_url, errors):
    sockets = []
    page.on("websocket", lambda ws: sockets.append(ws.url))
    open_game(page, site_url, None)
    circle(page, hidden_words(page)[0])
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    expect(page.locator("#survey")).to_be_hidden()
    expect(page.locator("#signup")).to_be_hidden()  # nothing to sign when playing alone
    expect(page.locator("#tCharted")).to_have_text(re.compile(r"^ · 1/\d+ found$"))
    expect(page.locator("#legendList button.chip").first).to_be_visible()  # on your own, the list gives hints
    assert sockets == []
    assert errors == []


def test_shared_word_list_scrolls_only_sideways(page: Page, site_url, errors):
    from test_letterfield import CHIPS_JS, chips_scroll_only_sideways

    open_game(page, site_url, FakeSurvey())
    expect(page.locator("#legendList span.chip").first).to_be_visible()  # plain labels, no hints
    # Each size waits for the list to catch up with it: a check made straight
    # after a resize would measure the list from before. On a phone, zoomed
    # out enough that the row holds more words than fit across.
    full = "n => document.querySelectorAll('#legendList span.chip').length >= n"
    for phone, size in ((False, {"width": 1280, "height": 900}), (True, {"width": 375, "height": 740})):
        page.set_viewport_size(size)
        # At the origin, not wherever the survey's random spawn put the camera,
        # which on a phone's shorter map (between its bars) can hold too few words.
        page.evaluate("cs => { Object.assign(window.__lf.cam, { x: 6, y: 6, cs }); dispatchEvent(new Event('resize')); }", 12 if phone else 38)
        page.wait_for_function(full, arg=12 if phone else 10)
        page.wait_for_timeout(300)  # and any update still to come
        chips_scroll_only_sideways(page)
    m = page.evaluate(CHIPS_JS)
    assert m["sw"] > m["cw"], m
    assert errors == []

def test_shared_map_shows_other_surveyors_and_their_words(page: Page, site_url, errors):
    words = known_words(page, site_url)
    fake = FakeSurvey(
        claims=[[*words[0], 0, "MRW", NOW_MS - 60_000]],
        presence=[["kid1", "KID", 9.5, 7.0], ["anon", "", 3.0, 4.0]],
    )
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_be_visible()
    # The box keeps to what nothing else says: the universe's count and yours.
    # The title has this territory's, and the Surveyors button who's online.
    universe_count(page, "0 of 1,119,752", "0 of 1.1M")
    expect(page.locator("#surveyText")).to_have_text("0 of them charted first by you")
    assert sorted(fake.sectors) == ["-1,-1", "-1,0", "0,-1", "0,0"]
    expect(page.locator("#tCharted")).to_have_text(re.compile(r"^ · 1/\d+ charted$"))
    eventually(page, lambda: len(fake.sent("me")) == 4 and fake.sent("pos"))
    assert {m["initials"] for m in fake.sent("me")} == {""}
    # Only the sector under the middle of the view hears where the player is.
    assert fake.sent("pos") == [{"t": "pos", "x": 6, "y": 6, "sector": "0,0"}]

    # Circling a word nobody has charted claims it and credits you.
    circle(page, words[1])
    expect(page.locator("#findSay")).to_contain_text(f"{words[1][0]} · First to chart it")  # said, with no note
    expect(page.locator("#toast")).not_to_have_class(re.compile(r"\bshow\b"))
    expect(page.locator("#tCharted")).to_have_text(re.compile(r"^ · 2/\d+ charted$"))
    w, x, y, d = words[1]
    assert fake.sent("claim") == [{"t": "claim", "w": w, "x": x, "y": y, "d": d, "sector": "0,0"}]
    expect(page.locator("#surveyText")).to_contain_text("1 of them charted first by you")
    open_notes(page)
    expect(page.locator("#finds .find-dot.first")).to_have_count(1)  # a ring says charted first

    # Circling a word someone already charted finds nothing new: it's theirs.
    circle(page, words[0])
    expect(page.locator("#toast")).to_contain_text("Already charted by MRW")
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    page.wait_for_timeout(300)
    assert len(fake.sent("claim")) == 1
    assert errors == []


def test_where_you_are_stays_in_your_own_sector_at_its_edge(page: Page, site_url, errors):
    """Just inside a sector's right edge, the position the game sent was rounded across it: the
    sector counted you but left you off its list, and your own badge counted you as someone else."""
    page.add_init_script("localStorage.setItem('letterfield.cam.v1', JSON.stringify({ x: 191.97, y: 6, cs: 38 }))")
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    eventually(page, lambda: any(m["sector"] == "0,0" for m in fake.sent("pos")))
    x = next(m["x"] for m in fake.sent("pos") if m["sector"] == "0,0")
    assert 191 <= x < 192, x
    assert errors == []


def test_a_word_charted_first_shares_where_it_came_in_the_worlds_count(page: Page, site_url, errors):
    word = known_words(page, site_url)[3]
    fake = FakeSurvey(totals={"charted": 412_883, "total": AREA_WORDS, "players": 3_201})
    page.add_init_script(SHARE_SHEET_INIT)
    open_game(page, site_url, fake)
    universe_count(page, "412,883 of 1,119,752", "412,883 of 1.1M")
    circle(page, word)
    expect(page.locator("#findSay")).to_contain_text("First to chart it")
    open_notes(page)
    page.locator("#finds").get_by_role("button", name=f"Share {word[0]}").click()
    pattern = rf"I just found {word[0]} in [A-Z][a-z]+ [A-Z][a-z]+ in Letterfield, before anyone else\. That was word 412,884 of 1,119,752 in the universe\."
    assert re.fullmatch(pattern, page.evaluate("window.__shared[0].text"))
    # The link goes to the share Worker, whose page carries a picture of the word.
    assert page.evaluate("window.__shared[0].url") == f"https://share.michaelwarkentin.com/f/f-{word[0].lower()}-{word[1]}-{word[2]}-{word[3]}"
    # Where it came is kept with the find, so the field notes share it later too.
    page.reload()
    open_notes(page)
    page.locator("#finds").get_by_role("button", name=f"Share {word[0]}").click()
    assert re.fullmatch(pattern, page.evaluate("window.__shared[0].text"))
    assert errors == []


def test_second_to_a_word_hears_who_was_first(page: Page, site_url, errors):
    word = known_words(page, site_url)[2]
    fake = FakeSurvey(taken=[[*word, 0, "SIS", NOW_MS]])
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, word)
    expect(page.locator("#toast")).to_contain_text("Charted by SIS")
    assert page.evaluate("(e => [e.f, e.b])(window.__lf.found.values().next().value)") == [0, "SIS"]
    # It stays in the notes, marked as SIS's, after a reload too.
    page.reload()
    open_notes(page)
    expect(page.locator("#finds .find-meta")).to_have_text("charted by SIS")
    assert errors == []


# However a claim of ours ends, the word stays in the notes: ours (first), someone
# else's ("charted by ZED"), or turned down, unmarked. These are the other ways.
def test_a_word_found_while_joining_and_charted_meanwhile_is_marked_theirs(page: Page, site_url, errors):
    word = known_words(page, site_url)[0]
    fake = FakeSurvey(hold=lambda url: True)
    open_game(page, site_url, fake)
    eventually(page, lambda: len(fake.held) == 4)
    circle(page, word)
    fake.claims = [[*word, 0, "KIM", NOW_MS]]  # KIM charts it before the sector lets us in
    fake.hold = None
    fake.welcome()
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    eventually(page, lambda: page.evaluate("[...window.__lf.found.values()][0].b") == "KIM")
    assert fake.sent("claim") == []  # it was KIM's before ours could go
    assert page.evaluate("window.__lf.outbox()") == []
    open_notes(page)
    expect(page.locator("#finds .find-meta")).to_have_text("charted by KIM")
    assert errors == []


def test_a_claim_lost_on_the_way_that_someone_else_charted_is_marked_theirs(page: Page, site_url, errors):
    word = known_words(page, site_url)[0]
    page.add_init_script("localStorage.setItem('games.initials', JSON.stringify('MLW'))")
    fake = FakeSurvey(lose="claim")
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, word)
    eventually(page, lambda: len(fake.sent("claim")) == 1)
    fake.claims.append([*word, 0, "KIM", NOW_MS])  # KIM's reached the sector instead
    page.evaluate(HIDE, True)  # switching apps closes every socket
    page.evaluate(HIDE, False)
    eventually(page, lambda: page.evaluate("[...window.__lf.found.values()][0].b") == "KIM")
    assert page.evaluate("[...window.__lf.found.values()][0].f") == 0
    assert len(fake.sent("claim")) == 1  # not sent again: the sector has it, as KIM's
    assert page.evaluate("window.__lf.outbox()") == []
    assert errors == []


def test_a_claim_still_waiting_survives_a_reload(page: Page, site_url, errors):
    word = known_words(page, site_url)[0]
    page.add_init_script(SIGNED)  # a claim read back from storage waits for initials
    fake = FakeSurvey(hold=lambda url: True)  # this visit, the survey never lets us in
    open_game(page, site_url, fake)
    eventually(page, lambda: len(fake.held) == 4)
    circle(page, word)
    assert page.evaluate("window.__lf.outbox()") == [[word[0], "queued"]]
    fake.hold = None
    page.reload()
    # Back, with the survey live: the word circled last time is claimed now, and it's ours.
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    eventually(page, lambda: len(fake.sent("claim")) == 1)
    assert fake.sent("claim")[0]["w"] == word[0]
    eventually(page, lambda: page.evaluate("[...window.__lf.found.values()][0].f") == 1)
    assert page.evaluate("window.__lf.outbox()") == []
    assert errors == []


def test_claims_waiting_in_two_tabs_are_both_kept(page: Page, site_url, errors):
    """Each tab wrote its whole list of waiting claims, so the last to write dropped the other's
    for good: that word stayed in the notes, never claimed."""
    words = known_words(page, site_url)
    page.context.add_init_script(SIGNED)
    fake = FakeSurvey(hold=lambda url: True)  # neither tab gets in
    open_game(page, site_url, fake)
    other = page.context.new_page()
    open_game(other, site_url, fake)
    eventually(page, lambda: len(fake.held) == 8)
    circle(page, words[0])
    # A moment later, as a person would be, the other tab, which sees that write, circles another.
    other.wait_for_function("w => (localStorage.getItem('letterfield.outbox.v1') || '').includes(w)", arg=words[0][0])
    circle(other, words[1])
    # Read where it was last written: another tab sees a write a moment later.
    stored = {o[0] for o in json.loads(other.evaluate("localStorage.getItem('letterfield.outbox.v1')"))}
    assert stored == {words[0][0], words[1][0]}, stored
    # The first tab comes back with the survey live, and claims both.
    other.close()
    fake.hold = None
    page.reload()
    eventually(page, lambda: {m["w"] for m in fake.sent("claim")} == {words[0][0], words[1][0]})
    assert errors == []


def test_circling_a_word_someone_charted_finds_nothing_new(page: Page, site_url, errors):
    words = known_words(page, site_url)
    fake = FakeSurvey(claims=[[*words[0], 0, "MRW", NOW_MS - 60_000]])
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, words[0])
    expect(page.locator("#toast")).to_contain_text(f"{words[0][0]}Already charted by MRW")
    assert page.evaluate("window.__lf.found.size") == 0
    expect(page.locator("#notesBadge")).to_have_text("0")
    # A word nobody has charted is found and claimed as ever.
    circle(page, words[1])
    eventually(page, lambda: len(fake.sent("claim")) == 1)
    assert fake.sent("claim")[0]["w"] == words[1][0]
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    assert errors == []


def test_a_word_someone_charted_can_go_in_the_field_notes(page: Page, site_url, errors):
    words = known_words(page, site_url)
    fake = FakeSurvey(claims=[[*words[0], 0, "MRW", NOW_MS - 60_000]])
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, words[0])
    toast = page.locator("#toast")
    expect(toast).to_contain_text(f"{words[0][0]}Already charted by MRW")
    # The note stays two seconds longer than one offering to share, to be read and then tapped.
    page.wait_for_timeout(7000)
    expect(toast).to_have_class(re.compile(r"\bshow\b"))
    toast.get_by_role("button", name=f"Add {words[0][0]} to your field notes").click()
    expect(toast).not_to_have_class(re.compile(r"\bshow\b"))
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    # It's in the notes as a find of ours, not charted first, and nothing is claimed: it's MRW's.
    assert page.evaluate(f"window.__lf.found.get('{'~'.join(map(str, words[0]))}').f") == 0
    page.wait_for_timeout(300)
    assert fake.sent("claim") == []
    open_notes(page)
    expect(page.locator("#finds .find-meta")).to_have_text("charted by MRW")
    expect(page.locator("#finds .find-dot.first")).to_have_count(0)
    # Circled again, it's already in the notes.
    circle(page, words[0])
    expect(toast).to_contain_text("Already in your notes")
    assert fake.sent("claim") == []
    assert errors == []


def test_a_claim_turned_away_as_too_quick_waits_and_goes_again(page: Page, site_url, errors):
    """A word circled too soon after others (the network's limit is six a minute, bonus words
    included) was dropped: it stayed in the notes, never charted, so its territory could never
    go supernova, while the word list, which leaves out your finds, said nothing was left."""
    words = known_words(page, site_url)
    fake = FakeSurvey(refuse="slow down")
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, words[0])
    eventually(page, lambda: len(fake.sent("claim")) == 1)
    # It waits, quietly, rather than ending there.
    eventually(page, lambda: page.evaluate("window.__lf.outbox()") == [[words[0][0], "queued"]])
    expect(page.locator("#toast")).not_to_contain_text("Too quick")
    assert page.evaluate("window.__lf.found.values().next().value.f") == 0
    # Once the survey takes claims again (here, the next time the sector's joined), it goes, and it's ours.
    fake.refuse = None
    page.evaluate(HIDE, True)
    page.evaluate(HIDE, False)
    eventually(page, lambda: len(fake.sent("claim")) == 2)
    assert fake.sent("claim")[1]["w"] == words[0][0]
    eventually(page, lambda: page.evaluate("window.__lf.found.values().next().value.f") == 1)
    assert page.evaluate("window.__lf.outbox()") == []
    assert errors == []


def test_past_the_daily_limit_says_so_and_keeps_the_word(page: Page, site_url, errors):
    words = known_words(page, site_url)
    page.add_init_script(SIGNED)  # so a word sent again on another day goes signed
    fake = FakeSurvey(refuse="daily limit")
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, words[0])
    expect(page.locator("#toast")).to_contain_text("Today’s charting limit reached · kept in your notes")
    assert page.evaluate("window.__lf.found.size") == 1
    # Rejoining the sector the same day doesn't send it again, only to be turned away.
    page.evaluate(HIDE, True)
    page.evaluate(HIDE, False)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    page.wait_for_timeout(500)
    assert len(fake.sent("claim")) == 1
    # The next day (UTC), in the same tab, it goes when its sector is next joined: it had stayed
    # uncharted until a reload.
    fake.refuse = None
    page.evaluate("() => { const now = Date.now, ahead = 86_400_000; Date.now = () => now() + ahead; }")
    page.evaluate(HIDE, True)
    page.evaluate(HIDE, False)
    eventually(page, lambda: len(fake.sent("claim")) == 2)
    assert fake.sent("claim")[1]["w"] == words[0][0]
    eventually(page, lambda: page.evaluate("window.__lf.found.values().next().value.f") == 1)
    assert errors == []


def test_a_word_past_the_daily_limit_goes_when_the_day_turns_with_the_tab_open(page: Page, site_url, errors):
    """A word turned away for the day's limit waited for its sector's next join, so in a tab left
    open and joined past midnight (UTC) it stayed uncharted until a pan, a reload or the tab hidden."""
    words = known_words(page, site_url)
    page.add_init_script(SIGNED)
    midnight = (int(time.time()) // 86_400 + 1) * 86_400
    page.clock.install(time=midnight - 120)
    fake = FakeSurvey(refuse="daily limit")
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, words[0])
    expect(page.locator("#toast")).to_contain_text("Today’s charting limit reached")
    fake.refuse = None
    page.clock.run_for(60_000)
    page.wait_for_timeout(300)
    assert len(fake.sent("claim")) == 1  # still the same day
    page.clock.run_for(90_000)
    eventually(page, lambda: len(fake.sent("claim")) == 2)
    assert fake.sent("claim")[1]["w"] == words[0][0]
    eventually(page, lambda: page.evaluate("window.__lf.found.values().next().value.f") == 1)
    assert errors == []


def test_queued_claims_wait_past_the_daily_limit(page: Page, site_url, errors):
    """Once the survey said the day's limit was reached, every claim still waiting went anyway, only
    to be turned away too."""
    words = known_words(page, site_url)
    fake = FakeSurvey(refuse="daily limit")
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, words[0])
    expect(page.locator("#toast")).to_contain_text("Today’s charting limit reached")
    page.evaluate(HIDE, True)
    circle(page, words[1])  # it waits for its sector
    page.evaluate(HIDE, False)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    page.wait_for_timeout(500)
    assert len(fake.sent("claim")) == 1
    assert page.evaluate("window.__lf.outbox()") == [[words[1][0], "queued"]]
    assert errors == []


def test_a_find_the_survey_never_got_is_claimed_and_can_set_its_territory_off(page: Page, site_url, errors):
    """A find in the notes that never reached the survey (turned away as too quick, or lost
    with a reload before waiting claims were kept) left its territory one short for good: the
    title said 110/111 charted while the word list said 0 left, and nothing would set it off."""
    words = territory_words(page, site_url)
    last = words[0]
    page.add_init_script(f"""
      localStorage.setItem('games.initials', JSON.stringify('MLW'));
      if (!localStorage.getItem('letterfield.finds.v4'))
        localStorage.setItem('letterfield.finds.v4', JSON.stringify([{json.dumps({"w": last[0], "x": last[1], "y": last[2], "d": last[3], "t": NOW_MS - 86_400_000, "s": 0})}]));
    """)
    fake = FakeSurvey(claims=[[*w, 0, "MRW", NOW_MS - 60_000] for w in words[1:]], lose="claim")
    open_game(page, site_url, fake)
    # Its sector joined, the find goes as a claim of its own; here its answer never comes.
    eventually(page, lambda: [m["w"] for m in fake.sent("claim")] == [last[0]])
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words) - 1}/{len(words)} charted")
    page.click("#listWhole")
    expect(page.locator("#legendCount")).to_have_text("0 left")
    expect(page.locator("#legendList .legend-note")).to_have_text("Every word here is in your notes, one still on its way to the survey.")
    # Next time it goes through: the territory is charted, the last by you.
    fake.lose = None
    page.evaluate(HIDE, True)
    page.evaluate(HIDE, False)
    expect(page.locator("#nova")).to_be_visible(timeout=6000)
    expect(page.locator("#novaText")).to_contain_text("every hidden word charted, the last by you")
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words)}/{len(words)} charted")
    expect(page.locator("#legendList .legend-note")).to_have_text("Every word here is charted.")
    assert page.evaluate(f"window.__lf.found.get('{'~'.join(map(str, last))}').f") == 1
    assert errors == []


def test_an_old_find_waits_for_initials_before_its_claimed(page: Page, site_url, errors):
    """A find from before the survey, kept by a surveyor with no initials, went as a claim as soon as
    its sector was live, while the sign card was still asking for them: charted first with nobody's
    initials, for good."""
    word = known_words(page, site_url)[0]
    page.add_init_script(f"""
      if (!localStorage.getItem('letterfield.finds.v4'))
        localStorage.setItem('letterfield.finds.v4', JSON.stringify([{json.dumps({"w": word[0], "x": word[1], "y": word[2], "d": word[3], "t": NOW_MS - 86_400_000, "s": 0})}]));
    """)
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    expect(page.locator("html")).to_have_attribute("data-intro", "sign")
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    eventually(page, lambda: len(fake.sent("me")) == 4)
    page.wait_for_timeout(500)
    assert fake.sent("claim") == []
    assert page.evaluate("window.__lf.outbox()") == [[word[0], "queued"]]
    # Signed, it goes, after the sector has heard who's signing it.
    page.fill("#signupInitials", "ASD")
    page.click("#signup button")
    eventually(page, lambda: [m["w"] for m in fake.sent("claim")] == [word[0]])
    first = next(i for i, m in enumerate(fake.received) if m["t"] == "claim")
    assert any(m["t"] == "me" and m["initials"] == "ASD" and m["sector"] == "0,0" for m in fake.received[:first])
    assert errors == []


def test_an_old_find_waiting_for_initials_goes_once_another_tab_signs(page: Page, site_url, errors):
    """Only signing here let finds waiting for initials go: initials signed in another tab or game
    (or brought by a linked device) left them waiting until the next reload."""
    word = known_words(page, site_url)[0]
    page.add_init_script(f"""
      if (!localStorage.getItem('letterfield.finds.v4'))
        localStorage.setItem('letterfield.finds.v4', JSON.stringify([{json.dumps({"w": word[0], "x": word[1], "y": word[2], "d": word[3], "t": NOW_MS - 86_400_000, "s": 0})}]));
    """)
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    page.wait_for_timeout(500)
    assert fake.sent("claim") == []
    other = page.context.new_page()
    other.goto(f"{site_url}/")
    other.evaluate("localStorage.setItem('games.initials', JSON.stringify('BOB'))")  # signed in another game
    eventually(page, lambda: [m["w"] for m in fake.sent("claim")] == [word[0]])
    other.close()
    assert errors == []


def test_signing_initials_tells_every_sector(page: Page, site_url, errors):
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    open_you(page)
    page.locator("#surveyInitials").press_sequentially("z3ed")
    expect(page.locator("#surveyInitials")).to_have_value("ZED")
    page.click("#surveySign button[type=submit]")
    expect(page.locator("#surveyMeName")).to_have_text("ZED")  # the form gives way to who you are
    expect(page.locator("#surveySign")).to_be_hidden()
    assert page.evaluate("localStorage.getItem('games.initials')") == '"ZED"'  # JSON, as the other games keep it
    signed = lambda: {m["sector"] for m in fake.sent("me") if m["initials"] == "ZED"}  # noqa: E731
    eventually(page, lambda: signed() == {"-1,-1", "-1,0", "0,-1", "0,0"})

    # Next time, the game signs in with them straight away.
    fake.received.clear()
    page.reload()
    open_you(page)
    expect(page.locator("#surveyMe")).to_be_visible()
    expect(page.locator("#surveyMeName")).to_have_text("ZED")
    expect(page.locator("#surveySign")).to_be_hidden()
    expect(page.locator("#signup")).to_be_hidden()
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    eventually(page, lambda: len(fake.sent("me")) == 4)
    assert {m["initials"] for m in fake.sent("me")} == {"ZED"}
    assert errors == []



def test_the_pencil_changes_your_initials(page: Page, site_url, errors):
    fake = FakeSurvey()
    page.add_init_script("localStorage.setItem('games.initials', JSON.stringify('MLW'))")
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    open_you(page)
    expect(page.locator("#surveyMe")).to_have_text(re.compile(r"Surveyor\s*MLW"))
    expect(page.locator("#surveySign")).to_be_hidden()

    # Escape puts the pencil back without changing anything, and leaves the drawer open.
    page.click("#surveyEdit")
    expect(page.locator("#surveyInitials")).to_be_focused()
    expect(page.locator("#surveyInitials")).to_have_value("MLW")
    page.keyboard.press("Escape")
    expect(page.locator("#surveySign")).to_be_hidden()
    expect(page.locator("#surveyEdit")).to_be_focused()
    expect(page.locator("#people")).to_be_visible()

    # Three letters or nothing; then the new ones go to every sector.
    page.click("#surveyEdit")
    page.keyboard.type("zz")
    page.keyboard.press("Enter")
    expect(page.locator("#surveyHint")).to_have_text("Use three letters, A to Z.")
    page.keyboard.type("q")
    page.keyboard.press("Enter")
    expect(page.locator("#surveyMeName")).to_have_text("ZZQ")
    expect(page.locator("#surveyHint")).to_have_text("")
    expect(page.locator("#surveyEdit")).to_be_focused()
    assert page.evaluate("localStorage.getItem('games.initials')") == '"ZZQ"'  # JSON, as the other games keep it
    eventually(page, lambda: {m["sector"] for m in fake.sent("me") if m["initials"] == "ZZQ"} == {"-1,-1", "-1,0", "0,-1", "0,0"})

    # Cancel works the same as Escape.
    page.click("#surveyEdit")
    page.click("#surveyCancel")
    expect(page.locator("#surveyMeName")).to_have_text("ZZQ")
    assert errors == []


# Both ends of a word hidden at the origin, on screen and clear of the cards over the map.
WORD_ENDS = """() => {
  const lf = window.__lf, dock = document.body.classList.contains('docked') ? 340 : 0;
  const at = (x, y) => [(x + .5 - lf.cam.x) * lf.cam.cs + (innerWidth - dock) / 2, (y + .5 - lf.cam.y) * lf.cam.cs + (m => m.getBoundingClientRect().top + m.clientHeight / 2)(document.getElementById('map'))];
  const clear = ([px, py]) => document.elementFromPoint(px, py) === document.querySelector('canvas');
  for (const w of lf.chunk(0, 0).words) {
    const ends = [at(w.x, w.y), at(...lf.wordEnd(w))];
    if (ends.every(clear)) return { word: w.w, ends };
  }
  return null;
}"""


def test_initials_come_before_the_first_word(page: Page, site_url, errors):
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    signup, html = page.locator("#signup"), page.locator("html")
    expect(html).to_have_attribute("data-intro", "sign")
    expect(signup).to_be_visible()
    # One card for a new player: how to play and the initials together.
    expect(page.locator("#signupHow")).to_be_visible()
    expect(page.locator("#signupHow")).to_contain_text("tap a word's first letter, then its last")
    expect(page.locator("#signupKbd")).to_have_text("Shift-drag also circles")
    expect(page.locator("#signupOnly")).to_be_hidden()
    expect(page.locator("#coach")).to_be_hidden()

    # Tapping a word's ends circles nothing yet, and asks again.
    target = page.evaluate(WORD_ENDS)
    assert target, "no hidden word with both ends clear on screen"
    for x, y in target["ends"]:
        page.mouse.click(x, y)
    expect(page.locator("#signupHint")).to_have_text("Initials first, then circle away.")
    expect(page.locator("#signupInitials")).to_be_focused()
    expect(page.locator("#notesBadge")).to_have_text("0")
    expect(html).to_have_attribute("data-intro", "sign")
    assert fake.sent("claim") == []

    # Typing in the card doesn't move the map; three letters sign them.
    cam = page.evaluate("({ ...window.__lf.cam })")
    page.locator("#signupInitials").press_sequentially("as")
    page.click("#signup button")
    expect(page.locator("#signupHint")).to_have_text("Use three letters, A to Z.")
    expect(signup).to_be_visible()
    expect(page.locator("#signupInitials")).to_be_focused()  # back to the box to fix them
    page.keyboard.press("End")
    page.keyboard.type("d")
    page.keyboard.press("Enter")
    expect(signup).to_be_hidden()
    expect(html).to_have_attribute("data-intro", "exploring")  # straight to the map
    expect(page.locator("#coach")).to_be_hidden()  # no second card to dismiss
    expect(page.locator("#toast")).not_to_have_class(re.compile(r"\bshow\b"))  # nor a note after it
    assert page.evaluate("localStorage.getItem('letterfield.coach.v1')") == "1"
    assert page.evaluate("({ ...window.__lf.cam })") == cam
    assert page.evaluate("localStorage.getItem('games.initials')") == '"ASD"'  # JSON, as the other games keep it
    expect(page.locator("#surveyMeName")).to_have_text("ASD")
    eventually(page, lambda: {m["initials"] for m in fake.sent("me")} >= {"ASD"})

    # Now the same taps circle the word.
    for x, y in target["ends"]:
        page.mouse.click(x, y)
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    expect(page.locator("#findSay")).to_contain_text(target["word"])
    eventually(page, lambda: len(fake.sent("claim")) == 1)

    # Next time, straight to the map.
    page.reload()
    expect(html).to_have_attribute("data-intro", "exploring")
    expect(signup).to_be_hidden()
    expect(page.locator("#coach")).to_be_hidden()
    assert errors == []


def test_a_player_who_has_seen_the_tips_is_only_asked_for_initials(page: Page, site_url, errors):
    page.add_init_script("localStorage.setItem('letterfield.coach.v1', '1')")
    open_game(page, site_url, FakeSurvey())
    html = page.locator("html")
    expect(html).to_have_attribute("data-intro", "sign")
    expect(page.locator("#signupOnly")).to_be_visible()
    expect(page.locator("#signupOnly")).to_contain_text("Pick your initials to start.")
    expect(page.locator("#signupHow")).to_be_hidden()
    expect(page.locator("#signupKbd")).to_be_hidden()
    page.fill("#signupInitials", "TIP")
    page.click("#signup button")
    expect(html).to_have_attribute("data-intro", "exploring")
    expect(page.locator("#coach")).to_be_hidden()
    expect(page.locator("#toast")).not_to_have_class(re.compile(r"\bshow\b"))
    assert errors == []


def test_a_player_with_initials_from_another_game_only_sees_how_to_play(page: Page, site_url, errors):
    # games.initials is shared with the other games' leaderboards.
    page.add_init_script("localStorage.setItem('games.initials', JSON.stringify('LBD'))")
    page.set_viewport_size({"width": 1280, "height": 900})
    blank_constants(page, "letterfield", "TURNSTILE_SITE_KEY")
    fake = FakeSurvey()
    page.route_web_socket(re.compile(r"^wss://survey\.test/"), fake.handle)
    page.route(f"{SURVEY}/v1/survey/world", fake.handle_world)
    page.goto(f"{site_url}/letterfield?survey={SURVEY}#debug")
    html = page.locator("html")
    expect(html).to_have_attribute("data-intro", "coach")
    expect(page.locator("#coach")).to_be_visible()
    expect(page.locator("#signup")).to_be_hidden()
    page.click("#coachOk")
    expect(html).to_have_attribute("data-intro", "exploring")
    expect(page.locator("#coach")).to_be_hidden()
    page.reload()
    expect(html).to_have_attribute("data-intro", "exploring")
    assert errors == []


def test_initials_are_shared_with_the_leaderboard_games(page: Page, site_url, errors):
    # Letterfield once kept initials bare (ABC) where the other games keep
    # JSON ("ABC"), so neither could read the other's. Signed here, they
    # read as the leaderboard games read them (their store.get: JSON.parse).
    open_game(page, site_url, FakeSurvey())
    page.fill("#signupInitials", "SHR")
    page.click("#signup button")
    expect(page.locator("html")).to_have_attribute("data-intro", "exploring")
    assert page.evaluate("JSON.parse(localStorage.getItem('games.initials'))") == "SHR"

    # And a leaderboard's, saved as JSON (their store.set), sign Letterfield without asking.
    page.evaluate("localStorage.setItem('games.initials', JSON.stringify('ATC'))")
    page.goto(f"{site_url}/letterfield?survey={SURVEY}#debug")
    expect(page.locator("html")).not_to_have_attribute("data-intro", "sign")
    expect(page.locator("#signup")).to_be_hidden()
    assert errors == []


def test_initials_saved_bare_by_an_earlier_version_still_count(page: Page, site_url, errors):
    page.add_init_script("localStorage.setItem('games.initials', 'OLD'); localStorage.setItem('letterfield.coach.v1', '1')")
    open_game(page, site_url, FakeSurvey())
    expect(page.locator("html")).to_have_attribute("data-intro", "exploring")
    open_notes(page)
    expect(page.locator("#surveyMeName")).to_have_text("OLD")
    assert errors == []


def test_unreachable_survey_says_so_and_the_game_carries_on(page: Page, site_url):
    # Nothing answers: .test names never resolve. Skips the errors fixture,
    # because the browser logs each WebSocket that fails to connect.
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(f"{site_url}/letterfield?survey={SURVEY}#debug")
    page.fill("#signupInitials", "OFF")
    page.click("#signup button")
    not_live(page, "offline", "Survey offline. Your finds still save in this browser.")
    circle(page, hidden_words(page)[0])
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    # The title says so too, where the territory's count would be.
    expect(page.locator("#tCharted")).to_have_text(" · offline")


def test_the_title_says_the_survey_is_joining_until_its_live(page: Page, site_url, errors):
    fake = FakeSurvey(hold=lambda url: True)
    open_game(page, site_url, fake, viewport={"width": 375, "height": 740})
    eventually(page, lambda: fake.held)
    expect(page.locator("#tCharted")).to_have_text(" · joining…")
    fake.hold = None
    fake.welcome()
    # Live, it's this territory's count: on a phone just "0/113", leaving the theme room.
    expect(page.locator("#tCharted [aria-hidden=true]")).to_have_text(re.compile(r"^ · 0/\d+$"))
    expect(page.locator("#tCharted .vh")).to_have_text(re.compile(r"^, 0 of \d+ words charted$"))
    assert errors == []


def test_hidden_tab_leaves_the_survey(page: Page, site_url, errors):
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    page.evaluate(HIDE, True)
    not_live(page, "connecting", "Paused while this tab is hidden.")
    assert page.evaluate("window.__lf.links.size") == 0
    page.evaluate(HIDE, False)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert len(fake.sectors) == 8  # all four sectors, joined twice
    assert errors == []


def test_travelling_joins_the_sectors_where_you_land(page: Page, site_url, errors):
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    w, x, y, d = page.evaluate("(({ w, x, y, d }) => [w, x, y, d])(window.__lf.chunk(150, 40).words[0])")
    page.evaluate(f"location.hash = 'f-{w.lower()}-{x}-{y}-{d}'")  # flies there, as a field-notes link does
    home = f"{x // 192},{y // 192}"
    page.wait_for_function(f"window.__lf.links.get('{home}')?.you", timeout=8000)
    eventually(page, lambda: any(m["sector"] == home for m in fake.sent("pos")))
    # Nothing on the way was joined, and the sectors left behind are let go.
    assert all(abs(int(k.split(",")[0])) <= 1 or abs(int(k.split(",")[0]) - x // 192) <= 1 for k in fake.sectors)
    page.wait_for_function(f"[...window.__lf.links.keys()].every(k => Math.abs(+k.split(',')[0] - {x // 192}) <= 1)", timeout=8000)
    assert errors == []


def test_world_counter_ticks_up_as_words_are_charted(page: Page, site_url, errors):
    words = known_words(page, site_url)
    fake = FakeSurvey(totals={"charted": 412_883, "total": AREA_WORDS, "players": 3_201})
    open_game(page, site_url, fake)
    universe_count(page, "412,883 of 1,119,752", "412,883 of 1.1M")
    circle(page, words[3])
    universe_count(page, "412,884 of 1,119,752", "412,884 of 1.1M")
    # The line under the title says what the game is; the panel keeps the count.
    expect(page.locator("#brandSub")).to_have_text("Endless word search")
    assert errors == []


def test_the_universe_map_holds_its_place_until_the_universe_comes(page: Page, site_url, errors):
    """On a returning visit nothing has asked for the universe yet, and the map opened as an empty
    square until it came."""
    fake = FakeSurvey(world=world_map(charted={(0, 0): 60}, players=3))
    open_game(page, site_url, fake)
    # Back another time, where the camera was left: nothing asks for the universe until the map opens.
    page.evaluate("localStorage.setItem('letterfield.cam.v1', JSON.stringify({ x: 6, y: 6, cs: 38 }))")
    held = []
    page.route(f"{SURVEY}/v1/survey/world", lambda route: held.append(route))
    page.reload()
    page.wait_for_function("window.__lf")
    open_notes(page)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    page.wait_for_timeout(300)
    assert held == []  # closed, the box asks for nothing
    page.click("#survey summary")
    eventually(page, lambda: held)
    canvas = page.locator("#worldMap")
    expect(canvas).to_have_class(re.compile(r"\bwaiting\b"))
    assert canvas.evaluate("e => getComputedStyle(e).animationName") == "blink"
    for route in held:
        route.fulfill(json=fake.world, headers={"Access-Control-Allow-Origin": "*"})
    expect(canvas).not_to_have_class(re.compile(r"\bwaiting\b"))
    assert errors == []


def test_world_map_shows_where_people_are_and_flies_there(page: Page, site_url, errors):
    fake = FakeSurvey(world=world_map(charted={(0, 0): 60, (1, 0): 112, (-20, 30): 5},
                                      sectors=[[0, 0, 12], [-5, 7, 45]], players=57))
    open_game(page, site_url, fake)
    open_notes(page)
    # Closed, the box is one row: the map and the log are inside it.
    log = page.locator("#survey a.survey-log")
    expect(page.locator("#worldMap")).to_be_hidden()
    expect(log).to_be_hidden()
    expect(page.locator("#survey summary")).to_have_accessible_name(re.compile(r"Universe map and survey log$"))
    page.click("#survey summary")
    expect(page.locator("#survey")).to_have_attribute("open", "")
    expect(page.locator("#worldMap")).to_be_visible()
    expect(log).to_be_visible()
    expect(log).to_have_attribute("href", "/letterfield-log")
    expect(page.locator("#worldNote")).to_have_text("")  # who's online is the Surveyors button's to say
    universe_count(page, "177 of 1,119,752", "177 of 1.1M")
    # Darker where charted: the territory at the origin is drawn stronger than an untouched one,
    # once the map is drawn (a pixel the paper's colour, never left clear).
    shade = """([tx, ty]) => { const c = document.getElementById('worldMap'), g = c.getContext('2d');
      const cell = c.width / 100, [r, gr, b] = g.getImageData((tx + 48.5) * cell, (ty + 48.5) * cell, 1, 1).data;
      return r + gr + b; }"""
    page.wait_for_function("""() => { const c = document.getElementById('worldMap');
      return c.width > 0 && c.getContext('2d').getImageData(1, 1, 1, 1).data[3] === 255; }""")
    assert page.evaluate(shade, [0, 0]) < page.evaluate(shade, [10, 10])

    # Tapping the map flies to that territory.
    box = page.locator("#worldMap").bounding_box()
    tx, ty = -40, 20
    page.mouse.click(box["x"] + (tx + 48.5) / 100 * box["width"], box["y"] + (ty + 48.5) / 100 * box["height"])
    page.wait_for_function(f"Math.floor(window.__lf.cam.x / 48) === {tx} && Math.floor(window.__lf.cam.y / 48) === {ty}", timeout=8000)
    assert errors == []


def test_new_players_start_where_the_atlas_suggests(page: Page, site_url, errors):
    fake = FakeSurvey(world=world_map(sectors=[[3, -2, 20]], spawn=[3 * 192 + 40, -2 * 192 + 70], players=20))
    open_game(page, site_url, fake)
    page.wait_for_function("window.__lf.links.get('3,-2')?.you")
    cam = page.evaluate("[window.__lf.cam.x, window.__lf.cam.y]")
    assert abs(cam[0] - (3 * 192 + 40.5)) <= 4 and abs(cam[1] - (-2 * 192 + 70.5)) <= 4  # beside the latest claim
    assert "0,0" not in fake.sectors  # it waited to hear where to start before joining

    # A returning player picks up where they left off.
    page.wait_for_timeout(600)  # the camera is saved half a second after it moves
    page.reload()
    page.wait_for_function("window.__lf.links.get('3,-2')?.you")
    assert page.evaluate("Math.floor(window.__lf.cam.x / 192)") == 3
    assert errors == []


def test_new_players_pick_among_the_crowds_by_how_many_each_could_take(page: Page, site_url, errors):
    """Every newcomer was sent to the one biggest crowd with room. Everyone arriving in the same
    few seconds reads the same world map, so a burst of them filled it far past its room
    (worker/bench/spike.js: 607 starting in a sector meant to take 300)."""
    page.add_init_script("Math.random = () => 0.5")  # halfway through the crowds' weights: 1 for the first, 120 the second
    spawns = [[3 * 192 + 40, -2 * 192 + 70, 290, 0], [-1 * 192 + 20, 1 * 192 + 30, 120, 180]]
    fake = FakeSurvey(world=world_map(sectors=[[3, -2, 300], [-1, 1, 120]], spawn=spawns[0][:2], spawns=spawns, players=420))
    open_game(page, site_url, fake)
    page.wait_for_function("window.__lf.links.get('-1,1')?.you")
    assert page.evaluate("[window.__lf.cam.x, window.__lf.cam.y]") == [-1 * 192 + 20.5, 1 * 192 + 30.5]
    assert "3,-2" not in fake.sectors
    assert errors == []


def test_a_newcomer_whose_crowd_is_full_starts_next_door(page: Page, site_url, errors):
    """A newcomer sent to a crowd that filled up before they got there sat in the middle of it,
    surveying alone and told it was crowded, for a minute at a time."""
    spot = [3 * 192 + 40, -2 * 192 + 70]  # 70 cells below the top of sector 3,-2, nearer it than any other edge
    fake = FakeSurvey(world=world_map(sectors=[[3, -2, 300], [2, -2, 40]], spawn=spot, spawns=[[*spot, 290, 10]], players=340),
                      full={"3,-2": "sector"})
    open_game(page, site_url, fake)
    expect(page.locator("#toast")).to_contain_text("That spot is crowded")
    # Next door, in the emptiest neighbour (2,-2 has people in it), through its nearest edge.
    page.wait_for_function("window.__lf.links.get('3,-3')?.m.is('live')")
    # A flight can end a hair to either side of where it was going (-408.00000000000006), by rounding.
    page.wait_for_function("Math.abs(window.__lf.cam.y - (-2 * 192 - 24)) < 0.01")
    assert page.evaluate("Math.floor(window.__lf.cam.x / 192)") == 3
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert fake.sectors.count("3,-2") == 1  # and isn't knocking on the crowded one
    assert errors == []


def test_a_player_who_moved_off_on_their_own_is_left_where_they_are(page: Page, site_url, errors):
    """Moving a newcomer is only for one still where they were sent: a full sector met while
    exploring keeps saying it's crowded, as before."""
    fake = FakeSurvey(full="sector")  # no spot to start from: the origin, as nobody's playing
    open_game(page, site_url, fake)
    not_live(page, "offline", "This part of the map is crowded right now. Keep finding words: they save in this browser, and you’ll join as soon as there’s room.")
    page.wait_for_timeout(1500)
    assert page.evaluate("[window.__lf.cam.x, window.__lf.cam.y]") == [6, 6]
    assert errors == []


def test_a_dropped_socket_comes_back_over_several_seconds_not_all_at_once(page: Page, site_url, errors):
    """A deploy of the Worker drops every socket on every sector at once, and every game came back
    within half a second to a second and a half: the whole survey's crowd arriving together."""
    page.add_init_script("Math.random = () => 0")  # the soonest any game tries again
    page.clock.install()
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    joined = fake.sectors.count("0,0")
    fake.sockets["0,0"].close(code=1012)  # the service restarting
    eventually(page, lambda: page.evaluate("window.__lf.linkStates()['0,0']") == "backoff")
    page.clock.run_for(900)
    assert fake.sectors.count("0,0") == joined  # not yet: a second at the soonest, and up to six
    page.clock.run_for(300)
    eventually(page, lambda: fake.sectors.count("0,0") == joined + 1)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert errors == []


def test_full_sector_says_so(page: Page, site_url, errors):
    fake = FakeSurvey(full="sector")
    open_game(page, site_url, fake)
    not_live(page, "offline", "This part of the map is crowded right now. Keep finding words: they save in this browser, and you’ll join as soon as there’s room.")
    expect(page.locator("#tCharted")).to_have_text(" · crowded")  # where the count would be: too many surveyors here
    circle(page, hidden_words(page)[0])
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    page.wait_for_timeout(1500)
    assert len(fake.sectors) == 4  # and it doesn't keep knocking
    assert errors == []


def test_a_crowded_sector_is_asked_again_only_once_its_minute_is_up(page: Page, site_url, errors):
    """A crowded sector was asked again after exactly 45 s: inside the minute the survey counts
    joins over, so it was only turned away again, and every socket turned away together came
    back together."""
    page.clock.install()
    fake = FakeSurvey(full="sector")
    open_game(page, site_url, fake)
    not_live(page, "offline", "This part of the map is crowded right now. Keep finding words: they save in this browser, and you’ll join as soon as there’s room.")
    assert len(fake.sectors) == 4
    page.clock.run_for(60_000)
    assert len(fake.sectors) == 4  # not inside the minute
    page.clock.run_for(31_000)
    eventually(page, lambda: len(fake.sectors) == 8)
    page.clock.run_for(91_000)
    eventually(page, lambda: len(fake.sectors) == 12)
    assert errors == []


def test_a_full_sector_says_crowded_even_with_its_neighbours_live(page: Page, site_url, errors):
    """The title went by whether any sector was live, so a full one beside live ones said "joining…"."""
    fake = FakeSurvey(full={"0,0": "sector"})  # the one under the camera; its neighbours let us in
    open_game(page, site_url, fake)
    page.wait_for_function("Object.values(window.__lf.linkStates()).includes('live')")
    expect(page.locator("#tCharted")).to_have_text(" · crowded")
    assert errors == []


def test_full_survey_says_so(page: Page, site_url, errors):
    fake = FakeSurvey(full="world")
    open_game(page, site_url, fake)
    not_live(page, "offline", "The survey is crowded right now. Keep finding words: they save in this browser, and you’ll join as soon as there’s room.")
    assert errors == []


def territory_words(page: Page, site_url: str) -> list[list]:
    """Every word hidden in territory (0, 0), read before the test opens the game for real."""
    return known_words(page, site_url, TERRITORY_WORDS)


def test_charting_the_last_word_in_a_territory_sets_it_off(page: Page, site_url, errors):
    words = territory_words(page, site_url)
    fake = FakeSurvey(claims=[[*w, 0, "MRW", NOW_MS - 60_000] for w in words[1:]])
    open_game(page, site_url, fake)
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words) - 1}/{len(words)} charted")
    circle(page, words[0])
    expect(page.locator("#nova")).to_be_visible(timeout=6000)
    expect(page.locator("#novaText")).to_contain_text("every hidden word charted, the last by you")
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words)}/{len(words)} charted")
    assert errors == []


# Territory (-48, -32), at 2280W · 1512N, the universe's westernmost, in sector (-12, -8): a sector
# the game doesn't start in, with the universe's edge just out of view.
FAR = (-48, -32)
FAR_SECTOR = "-12,-8"
FAR_WORDS = """() => {
  const out = [];
  for (let cy = -128; cy < -124; cy++) for (let cx = -192; cx < -188; cx++) for (const o of window.__lf.chunk(cx, cy).words) out.push([o.w, o.x, o.y, o.d]);
  return out;
}"""


def far_out(page: Page, mine: list) -> None:
    """Starts the camera in territory FAR, with `mine` ([w, x, y, d]) in the field notes and initials signed."""
    finds = [{"w": w[0], "x": w[1], "y": w[2], "d": w[3], "t": NOW_MS - 86_400_000, "s": 0} for w in mine]
    page.add_init_script(f"""
      localStorage.setItem('games.initials', JSON.stringify('MLW'));
      localStorage.setItem('letterfield.cam.v1', JSON.stringify({{ x: -2280, y: -1512, cs: 30 }}));
      if (!localStorage.getItem('letterfield.finds.v4')) localStorage.setItem('letterfield.finds.v4', {json.dumps(json.dumps(finds))});
    """)


def test_the_title_counts_what_the_survey_charted(page: Page, site_url, errors):
    """The title once counted your field notes ("110/111 found") where the sector counted every
    word charted, so a territory went supernova a word short of the title: a word someone else
    charted first isn't in your notes unless you add it. It's the sector's count, with your notes
    in its hover."""
    words = known_words(page, site_url, FAR_WORDS)
    assert {(w[1] // 48, w[2] // 48) for w in words} == {FAR}
    last, theirs, yours = words[0], words[1], words[2:]
    far_out(page, yours)
    fake = FakeSurvey(home=FAR_SECTOR, claims=[[*theirs, 0, "ZWW", NOW_MS - 3 * 86_400_000]]
                      + [[*w, 0, "MLW", NOW_MS - 60_000] for w in yours])
    open_game(page, site_url, fake)
    expect(page.locator("#tName")).to_have_text(page.evaluate(f"window.__lf.territoryName{FAR}"))
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words) - 1}/{len(words)} charted")
    expect(page.locator("#tCharted")).to_have_attribute(
        "title", f"{len(words) - 1} of {len(words)} hidden words charted · {len(words) - 2} in your notes")
    circle(page, last)
    expect(page.locator("#nova")).to_be_visible(timeout=6000)
    expect(page.locator("#novaText")).to_contain_text("every hidden word charted, the last by you")
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words)}/{len(words)} charted")
    expect(page.locator("#tCharted")).to_have_attribute(
        "title", f"{len(words)} of {len(words)} hidden words charted · {len(words) - 1} in your notes")
    assert errors == []


def test_on_a_phone_a_screen_reader_hears_how_many_of_the_charted_words_are_in_your_notes(page: Page, site_url, errors):
    """A phone has no hover, so what the title's hover says goes in what a screen reader reads."""
    words = known_words(page, site_url, FAR_WORDS)
    theirs, yours = words[1], words[2:]
    far_out(page, yours)
    fake = FakeSurvey(home=FAR_SECTOR, claims=[[*theirs, 0, "ZWW", NOW_MS - 3 * 86_400_000]]
                      + [[*w, 0, "MLW", NOW_MS - 60_000] for w in yours])
    open_game(page, site_url, fake, viewport={"width": 375, "height": 740})
    n = len(words)
    expect(page.locator("#tCharted .vh")).to_have_text(f", {n - 1} of {n} words charted, {n - 2} in your notes")
    assert errors == []


def test_the_title_says_the_survey_is_joining_or_offline(page: Page, site_url, errors):
    far_out(page, [])
    fake = FakeSurvey(home=FAR_SECTOR, hold=lambda url: True)
    open_game(page, site_url, fake)
    eventually(page, lambda: any(FAR_SECTOR.replace(",", "/") in ws.url for ws in fake.held))
    expect(page.locator("#tCharted")).to_have_text(" · joining…")
    fake.hold = None
    fake.welcome()
    expect(page.locator("#tCharted")).to_have_text(re.compile(r"^ · 0/\d+ charted$"))
    assert errors == []


def test_a_crowded_sector_says_so_in_the_title(page: Page, site_url, errors):
    far_out(page, [])
    open_game(page, site_url, FakeSurvey(full={FAR_SECTOR: "sector"}))
    expect(page.locator("#tCharted")).to_have_text(" · crowded")
    assert errors == []


def test_someone_else_finishing_a_territory_nearby_sets_it_off_too(page: Page, site_url, errors):
    words = territory_words(page, site_url)
    fake = FakeSurvey(claims=[[*w, 0, "MRW", NOW_MS - 60_000] for w in words[1:]])
    open_game(page, site_url, fake)
    eventually(page, lambda: "0,0" in fake.sockets)
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words) - 1}/{len(words)} charted")
    cam = page.evaluate("({ ...window.__lf.cam })")
    fake.sockets["0,0"].send(json.dumps({"t": "claimed", "c": [*words[0], 0, "SIS", NOW_MS], "by": "someone"}))
    expect(page.locator("#nova")).to_be_visible(timeout=6000)
    expect(page.locator("#novaText")).to_contain_text("the last by SIS")
    # Only your own pulls the camera over to watch.
    assert page.evaluate("({ ...window.__lf.cam })") == cam
    assert errors == []


@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_a_supernova_shows_rather_than_says_unless_motion_is_reduced(page: Page, site_url, errors, motion):
    words = territory_words(page, site_url)
    page.emulate_media(reduced_motion=motion)
    fake = FakeSurvey(claims=[[*w, 0, "MRW", NOW_MS - 60_000] for w in words[1:]])
    open_game(page, site_url, fake)
    eventually(page, lambda: "0,0" in fake.sockets)
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words) - 1}/{len(words)} charted")
    fake.sockets["0,0"].send(json.dumps({"t": "claimed", "c": [*words[0], 0, "SIS", NOW_MS], "by": "someone"}))
    banner = page.locator("#nova")
    expect(banner).to_have_attribute("role", "status")
    expect(page.locator("#novaText")).to_contain_text("the last by SIS", timeout=6000)  # a screen reader still hears it
    box = banner.bounding_box()
    if motion == "reduce":
        assert box["width"] > 200 and box["height"] > 40  # no shockwave to watch, so the words show
    else:
        assert box["width"] <= 1 and box["height"] <= 1
    expect(page.locator("#toast")).to_contain_text("Supernova · kept in your field notes", timeout=8000)
    assert errors == []


def test_a_supernova_you_saw_is_kept_in_your_notes_and_shares_its_card(page: Page, site_url, errors):
    words = territory_words(page, site_url)
    fake = FakeSurvey(claims=[[*w, 0, "MRW", NOW_MS - 60_000] for w in words[1:]])
    page.add_init_script(SHARE_SHEET_INIT)
    open_game(page, site_url, fake)
    eventually(page, lambda: "0,0" in fake.sockets)
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words) - 1}/{len(words)} charted")
    fake.sockets["0,0"].send(json.dumps({"t": "claimed", "c": [*words[0], 0, "SIS", NOW_MS], "by": "someone"}))
    expect(page.locator("#nova")).to_be_visible(timeout=6000)
    # Once the banner has gone, a note offers to share it.
    place = page.evaluate("window.__lf.territoryName(0, 0)")
    toast = page.locator("#toast")
    expect(toast).to_contain_text("Supernova · kept in your field notes", timeout=12000)
    expect(toast).to_contain_text(place)
    toast.locator(".share").click()
    page.wait_for_function("window.__shared.length === 1")
    shared = page.evaluate("window.__shared[0]")
    assert shared["text"] == f"{place} just went supernova in Letterfield’s shared survey: every hidden word charted, the last, {words[0][0]}, by SIS."
    assert shared["url"] == "https://share.michaelwarkentin.com/v/territory/0,0"
    # It's in the field notes, and stays there after a reload.
    open_notes(page)
    row = page.locator("#finds li.nova-row")
    expect(row).to_have_count(1)
    expect(page.locator("#finds li.run:has(li.nova-row) .run-head b")).to_have_text(place)
    expect(row.locator(".find-meta")).to_have_text(f"{words[0][0]} · SIS")
    page.reload()
    open_notes(page)
    expect(page.locator("#finds li.nova-row")).to_have_count(1)
    page.locator("#finds .nova-row .find-share").click()
    page.wait_for_function("window.__shared.length === 1")  # a fresh page: its first share
    assert page.evaluate("window.__shared[0].url") == "https://share.michaelwarkentin.com/v/territory/0,0"
    assert errors == []


def test_a_supernova_far_away_passes_as_a_distant_wave_and_is_kept(page: Page, site_url, errors):
    words = territory_words(page, site_url)
    fake = FakeSurvey(claims=[[*w, 0, "MRW", NOW_MS - 60_000] for w in words[1:]])
    page.add_init_script(SHARE_SHEET_INIT)
    open_game(page, site_url, fake)
    eventually(page, lambda: "0,0" in fake.sockets)
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words) - 1}/{len(words)} charted")
    page.evaluate("window.__lf.cam.x = 600; window.__lf.cam.y = 600")  # more than three territories off
    fake.sockets["0,0"].send(json.dumps({"t": "claimed", "c": [*words[0], 0, "", NOW_MS], "by": "someone"}))
    # No charge and no dimming: its shockwave comes straight in from the side it's on,
    # bursting on the first frame drawn rather than after a charge of NOVA_CHARGE (2.6 s).
    page.wait_for_function("window.__lf.nova()?.distant === true", timeout=3000)
    page.wait_for_function("window.__lf.nova()?.burst === true", timeout=1000)
    toast = page.locator("#toast")
    expect(toast).to_contain_text("Supernova · kept in your field notes", timeout=6000)
    toast.locator(".share").click()
    page.wait_for_function("window.__shared.length === 1")
    assert page.evaluate("window.__shared[0].text").endswith(f"the last, {words[0][0]}.")
    open_notes(page)
    expect(page.locator("#finds .nova-row .find-meta")).to_have_text(words[0][0])
    assert errors == []


# Territory (4, 0) is the top left corner of sector (1, 0), which a view
# centred at (100, 6) doesn't reach: it sees sectors (0, 0) and (0, -1) only,
# two territories off. Sector (0, 0) passes on its supernova.
NEIGHBOUR = (4, 0)
NEAR_CAM = "window.__lf.cam.x = 100; window.__lf.cam.y = 6"
COUNT_NOTES = """() => {
  window.__notes = [];
  new MutationObserver(() => {
    const t = document.getElementById('toast').textContent;
    if (/supernova/i.test(t) && window.__notes.at(-1) !== t) window.__notes.push(t);
  }).observe(document.getElementById('toast'), { childList: true, subtree: true, characterData: true });
}"""


def neighbour_word(page: Page) -> list:
    """A word hidden in territory NEIGHBOUR, as its last."""
    return page.evaluate("window.__lf.chunk(16, 0).words.map(o => [o.w, o.x, o.y, o.d])[0]")


def test_a_supernova_in_a_neighbouring_sector_sweeps_across_the_view(page: Page, site_url, errors):
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    eventually(page, lambda: "0,0" in fake.sockets)
    page.evaluate(NEAR_CAM)
    assert "1,0" not in fake.sockets
    word = neighbour_word(page)
    fake.nova("0,0", *NEIGHBOUR, word, "SIS")
    expect(page.locator("#nova")).to_be_visible(timeout=6000)
    place = page.evaluate("window.__lf.territoryName(4, 0)")
    expect(page.locator("#novaText")).to_have_text(f"{place} · every hidden word charted, the last by SIS")
    assert page.evaluate("[window.__lf.nova()?.rx, window.__lf.nova()?.ry]") == list(NEIGHBOUR)
    # It's a remnant now, though this page holds none of that sector's claims, and in your notes.
    assert "4,0" in page.evaluate("window.__lf.remnants()")
    open_notes(page)
    expect(page.locator("#finds li.nova-row")).to_have_count(1)
    expect(page.locator("#finds .nova-row .find-meta")).to_have_text(f"{word[0]} · SIS")
    assert errors == []


def test_supernovas_further_off_pass_at_most_one_a_minute_and_all_are_kept(page: Page, site_url, errors):
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    eventually(page, lambda: "0,0" in fake.sockets)
    page.evaluate(COUNT_NOTES)
    # From the start at (6, 6), territory (4, 0) is four territories off: its wave passes.
    word = neighbour_word(page)
    fake.nova("0,0", *NEIGHBOUR, word, "SIS")
    page.wait_for_function("window.__lf.nova()?.rx === 4", timeout=3000)
    assert page.evaluate("window.__lf.nova().distant")
    assert "4,0" in page.evaluate("window.__lf.remnants()")
    expect(page.locator("#toast")).to_contain_text("Supernova · kept in your field notes", timeout=6000)
    page.wait_for_function("window.__lf.nova() === null", timeout=6000)
    # Another neighbour passing on the same one changes nothing.
    fake.nova("0,-1", *NEIGHBOUR, word, "SIS")
    # One far across the shared world, from the Atlas, inside the minute: kept, but quietly.
    far = page.evaluate("window.__lf.chunk(200, -120).words.map(o => [o.w, o.x, o.y, o.d])[0]")
    fake.nova("0,0", 50, -30, far, "AMY", ago=4000)
    page.wait_for_timeout(1500)
    assert page.evaluate("window.__lf.nova()") is None
    assert len(page.evaluate("window.__notes")) == 1
    assert sorted(page.evaluate("window.__lf.novas().map(n => n.rx + ',' + n.ry)")) == ["4,0", "50,-30"]
    # A minute on, the next one passes, but not one that went off too long ago to be news.
    page.evaluate("window.__lf.distantAt(-Infinity)")
    old = page.evaluate("window.__lf.chunk(-200, 120).words.map(o => [o.w, o.x, o.y, o.d])[0]")
    fake.nova("0,0", -50, 30, old, "", ago=30_000)
    page.wait_for_timeout(800)
    assert page.evaluate("window.__lf.nova()") is None
    assert len(page.evaluate("window.__lf.novas()")) == 3
    news = page.evaluate("window.__lf.chunk(-200, -120).words.map(o => [o.w, o.x, o.y, o.d])[0]")
    fake.nova("0,0", -50, -30, news, "", ago=9000)
    page.wait_for_function("window.__lf.nova()?.rx === -50", timeout=3000)
    open_notes(page)
    expect(page.locator("#finds li.nova-row")).to_have_count(4)
    assert errors == []


def test_a_distant_supernova_comes_in_from_its_side(page: Page, site_url, errors):
    fake = FakeSurvey()
    open_game(page, site_url, fake, viewport={"width": 390, "height": 844})
    eventually(page, lambda: "0,0" in fake.sockets)
    # Far off to the east, 40 territories away: its wave starts just off the right of the screen.
    word = page.evaluate("window.__lf.chunk(160, 0).words.map(o => [o.w, o.x, o.y, o.d])[0]")
    fake.nova("0,0", 40, 0, word, "", ago=3000)
    page.wait_for_function("window.__lf.nova()?.distant === true", timeout=3000)
    page.wait_for_function("window.__lf.novaWave()?.R > 0", timeout=2000)  # drawn, and on its way
    wave = page.evaluate("window.__lf.novaWave()")
    assert wave["virtual"] and 390 < wave["cx"] < 390 * 3
    page.wait_for_timeout(1200)
    later = page.evaluate("window.__lf.novaWave()")
    assert later["R"] > wave["R"] and later["amp"] > 0  # sweeping across, still strong
    assert errors == []


def test_two_neighbours_passing_on_one_supernova_play_it_once(page: Page, site_url, errors):
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    eventually(page, lambda: "0,0" in fake.sockets and "0,-1" in fake.sockets)
    page.evaluate(NEAR_CAM)
    word = neighbour_word(page)
    fake.nova("0,0", *NEIGHBOUR, word, "SIS")
    expect(page.locator("#nova")).to_be_visible(timeout=6000)
    started = page.evaluate("window.__lf.nova().t0")
    fake.nova("0,-1", *NEIGHBOUR, word, "SIS")
    page.wait_for_timeout(300)
    assert page.evaluate("window.__lf.nova()?.t0") == started
    assert errors == []


@pytest.mark.parametrize("first", ["claimed", "nova"])
def test_the_claim_and_a_neighbours_news_of_it_play_it_once(page: Page, site_url, errors, first):
    words = territory_words(page, site_url)
    fake = FakeSurvey(claims=[[*w, 0, "MRW", NOW_MS - 60_000] for w in words[1:]])
    open_game(page, site_url, fake)
    eventually(page, lambda: "0,0" in fake.sockets and "-1,0" in fake.sockets)
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words) - 1}/{len(words)} charted")
    page.evaluate(COUNT_NOTES)
    claimed = json.dumps({"t": "claimed", "c": [*words[0], 0, "SIS", NOW_MS], "by": "someone"})
    send = {"claimed": lambda: fake.sockets["0,0"].send(claimed), "nova": lambda: fake.nova("-1,0", 0, 0, words[0], "SIS")}
    send[first]()
    send["nova" if first == "claimed" else "claimed"]()
    expect(page.locator("#nova")).to_be_visible(timeout=6000)
    started = page.evaluate("window.__lf.nova().t0")
    expect(page.locator("#novaText")).to_contain_text("the last by SIS")
    expect(page.locator("#toast")).to_contain_text("Supernova · kept in your field notes", timeout=12000)
    page.wait_for_timeout(500)
    assert page.evaluate("window.__notes").count(page.evaluate("window.__notes")[0]) == 1
    assert len(page.evaluate("window.__notes")) == 1
    assert page.evaluate("window.__lf.nova()?.t0 ?? null") in (None, started)
    open_notes(page)
    expect(page.locator("#finds li.nova-row")).to_have_count(1)
    assert errors == []


SCREEN_OF = """([x, y]) => {
  const cam = window.__lf.cam, dock = document.body.classList.contains('docked') ? 340 : 0;
  return [(x - cam.x) * cam.cs + (innerWidth - dock) / 2, (y - cam.y) * cam.cs + (m => m.getBoundingClientRect().top + m.clientHeight / 2)(document.getElementById('map'))];
}"""


def test_hovering_names_surveyors_and_who_charted_a_word(page: Page, site_url, errors):
    words = known_words(page, site_url)
    w, x, y, d = words[0]
    fake = FakeSurvey(
        claims=[[*words[0], 0, "MRW", NOW_MS - 60_000]],
        presence=[["kid1", "KID", 9.5, 7.0], ["odd", "<b>", 3.4, 9.2]],
    )
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    peek = page.locator("#peek")
    expect(peek).to_be_hidden()

    # The caret sits in the gap beside the cell in the middle of their view.
    page.mouse.move(*page.evaluate(SCREEN_OF, [10, 7.5]))
    expect(peek).to_be_visible()
    expect(peek).to_have_text("KIDsurveying here · right-click for more")
    page.mouse.move(*page.evaluate(SCREEN_OF, [3, 9.5]))
    expect(peek).to_have_text("A surveyorsurveying here · right-click for more")  # odd initials never reach the page

    # A charted word names who got there first.
    dirs = [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]]
    mid = len(w) // 2
    page.mouse.move(*page.evaluate(SCREEN_OF, [x + dirs[d][0] * mid + .5, y + dirs[d][1] * mid + .5]))
    expect(peek).to_contain_text(f"{w}Charted by MRW")

    # Panning hides it.
    page.mouse.wheel(0, 120)
    expect(peek).to_be_hidden()
    assert errors == []


def test_a_hover_card_beside_the_docked_notes_opens_on_the_map_side(page: Page, site_url, errors):
    open_game(page, site_url, FakeSurvey(presence=[["kid1", "KID", 9.5, 7.0]]))
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert page.evaluate("document.body.classList.contains('docked')")
    # The caret 150px from the map's right edge, where the notes start: room
    # for the card in the window, but not on the map.
    page.evaluate("""() => {
      const lf = window.__lf;
      lf.cam.x = 10 - ((innerWidth - 340) / 2 - 150) / lf.cam.cs;
      lf.cam.y = 7.5;
      dispatchEvent(new Event('resize'));
    }""")
    x, y = page.evaluate(SCREEN_OF, [10, 7.5])
    assert 1280 - 340 - 170 < x < 1280 - 340 - 130
    page.mouse.move(x, y)
    peek = page.locator("#peek")
    expect(peek).to_have_text("KIDsurveying here · right-click for more")
    box = peek.bounding_box()
    assert box["x"] + box["width"] <= x, "it opens to the pointer's left"
    assert box["x"] + box["width"] <= 1280 - 340, "clear of the docked notes"
    assert errors == []


def test_word_list_gives_no_hints_on_the_shared_survey(page: Page, site_url, errors):
    open_game(page, site_url, FakeSurvey())
    expect(page.locator("#survey")).to_be_visible()
    chips = page.locator("#legendList .chip")
    expect(chips.first).to_be_visible()
    # Plain labels: nothing to tap that would show where a word starts.
    expect(page.locator("#legendList button")).to_have_count(0)
    expect(page.locator("#legendList [title]")).to_have_count(0)
    assert errors == []


def test_the_game_joins_the_survey_on_the_worker_by_default(page: Page, site_url, errors):
    # No ?survey=, so the game uses SURVEY_URL: the real Worker, which every
    # test context answers with an empty fake (fake_leaderboard.py).
    # Its Turnstile check is answered by the stand-in too.
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(f"{site_url}/letterfield#debug")
    expect(page.locator("#survey")).to_be_visible()
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    page.wait_for_function("[...window.__lf.links.values()].some(l => l.you)")
    assert errors == []


# ---------- Turnstile (worker/TURNSTILE.md) ----------
# A site key in ?turnstile= turns the check on, against the fake widget and
# pass desk in fake_survey.py. The site key is Cloudflare's invisible
# always-passes test key.

SITE_KEY = "1x00000000000000000000BB"


OVERLAP = """([a, b]) => {
  const r = document.querySelector(a).getBoundingClientRect(), q = document.querySelector(b).getBoundingClientRect();
  return r.width > 0 && q.width > 0 && r.left < q.right && q.left < r.right && r.top < q.bottom && q.top < r.bottom;
}"""
# What a tap at the middle of each of an element's chips lands on: true where it reaches that chip.
TAPS_REACH = """sel => [...document.querySelectorAll(sel)].map(el => {
  const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
  return x < 0 || x >= innerWidth ? true : el.contains(document.elementFromPoint(x, y));  // off screen at the edge itself
})"""


def with_turnstile(page: Page, mode: str = "pass", desk: FakePassDesk | None = None) -> FakePassDesk:
    desk = desk or FakePassDesk()
    page.add_init_script(f"window.__tsMode = {json.dumps(mode)}")
    # The widget's script is the fake every test context serves (stand_in_for_worker in fake_leaderboard.py).
    page.route(f"{SURVEY}/v1/survey/pass", desk.handle)
    return desk


def test_turnstile_stays_off_without_a_site_key(page: Page, site_url, errors):
    scripts = []
    page.on("request", lambda r: scripts.append(r.url) if "challenges.cloudflare.com" in r.url else None)
    fake = FakeSurvey()
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert scripts == []
    assert all("?" not in url for url in fake.urls)
    assert errors == []


def test_the_game_runs_turnstile_with_its_own_site_key(page: Page, site_url, errors):
    # Without ?turnstile=, the game uses the key it was published with.
    key = re.search(r"const TURNSTILE_SITE_KEY = '([^']*)'", (ROOT / "letterfield.html").read_text("utf-8"))[1]
    assert re.fullmatch(r"0x[\w-]{10,}", key), "letterfield.html should carry the widget's public site key"
    desk = with_turnstile(page)
    fake = FakeSurvey()
    open_game(page, site_url, fake, own_site_key=True)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert [r["sitekey"] for r in page.evaluate("window.__tsRenders.map(r => ({ sitekey: r.sitekey }))")] == [key]
    assert desk.tokens == [DUMMY_TOKEN]
    assert errors == []


def test_turnstile_pass_lets_every_sector_in(page: Page, site_url, errors):
    desk = with_turnstile(page)
    fake = FakeSurvey()
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    renders = page.evaluate("window.__tsRenders")
    assert renders == [{"el": "#surveyWidget", "sitekey": SITE_KEY, "action": "survey", "appearance": "interaction-only"}]
    assert desk.tokens == [DUMMY_TOKEN]
    # One check covers all four sectors in view.
    assert sorted(fake.sectors) == ["-1,-1", "-1,0", "0,-1", "0,0"]
    assert all(url.endswith(f"?pass={desk.issued[0]}") for url in fake.urls)
    expect(page.locator("#surveyCheck")).not_to_have_class(re.compile("asking"))

    # A reload, or travelling to new sectors, reuses the pass: no new challenge.
    page.reload()
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    page.evaluate("window.__lf.cam.x = 600; window.__lf.cam.y = 600")
    eventually(page, lambda: "3,3" in fake.sectors, 6000)
    assert page.evaluate("window.__tsRenders") is None  # Turnstile wasn't even loaded
    assert desk.tokens == [DUMMY_TOKEN]
    assert errors == []


def test_turnstile_shows_its_box_only_when_it_wants_a_tap(page: Page, site_url, errors):
    page.add_init_script("localStorage.setItem('games.initials', JSON.stringify('MLW'))")
    with_turnstile(page, "interactive")
    fake = FakeSurvey()
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    expect(page.locator("#surveyCheck")).to_have_class(re.compile("asking"))
    expect(page.locator("#surveyCheck")).to_contain_text("One tap to join the shared survey")
    not_live(page, "connecting", "Checking this is a person, not a bot…")
    for other in ["#bar", "#signup", "#notes"]:
        assert not page.evaluate(OVERLAP, ["#surveyCheck", other]), f"the box covers {other}"
    assert fake.sectors == []
    page.evaluate("window.__tsSolve()")
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    expect(page.locator("#surveyCheck")).not_to_have_class(re.compile("asking"))
    assert errors == []


def test_turnstile_box_keeps_clear_of_the_game_and_goes_once_passed(page: Page, site_url, errors):
    # On a phone, Turnstile's box once stayed over the word legend after "Success!".
    phone = {"width": 375, "height": 667}
    with_turnstile(page, "interactive")
    fake = FakeSurvey()
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}", viewport=phone)
    check = page.locator("#surveyCheck")
    expect(check).to_have_class(re.compile("asking"))
    # A first visit asks one thing at a time: the box waits for the card asking for initials.
    expect(page.locator("#signup")).to_be_visible()
    expect(check).to_be_hidden()
    expect(page.locator(".fake-turnstile")).to_be_hidden()
    page.fill("#signupInitials", "NEW")
    page.click("#signup button")
    expect(page.locator("#signup")).to_be_hidden()
    expect(page.locator(".fake-turnstile")).to_be_visible()
    # While it asks, it's a small panel with its reason, clear of the bottom bar,
    # and of the tools' stack once that's open.
    expect(check.locator("p")).to_be_visible()
    expect(check.locator("p")).to_have_text("One tap to join the shared survey")
    box = check.bounding_box()
    assert box["x"] >= 16 and box["x"] + box["width"] <= phone["width"] - 16
    for other in ["#bar", ".cartouche", "#notesToggle"]:
        assert not page.evaluate(OVERLAP, ["#surveyCheck", other]), f"the box covers {other}"
    page.click("#toolsBtn")
    expect(page.locator("#toolsBtn")).to_have_attribute("aria-expanded", "true")
    page.locator("#toolStack").evaluate("e => Promise.all(e.getAnimations({ subtree: true }).map(a => a.finished))")
    for other in ["#bar", "#toolStack", ".cartouche", "#notesToggle"]:
        assert not page.evaluate(OVERLAP, ["#surveyCheck", other]), f"the box covers {other} with the tools open"
    page.click("#toolsBtn")

    page.evaluate("window.__tsSolve()")
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    expect(page.locator("html")).to_have_attribute("data-pass", "good")
    # "Success!" shows for a moment, then the widget and its box are gone.
    expect(page.locator(".fake-turnstile")).to_have_count(0, timeout=3000)
    assert page.evaluate("window.__tsRemoved") == ["w1"]
    expect(check).not_to_have_class(re.compile("shown|asking"))
    assert check.bounding_box() is None or check.bounding_box()["height"] == 0
    # Every word in the legend takes a tap where it is.
    expect(page.locator("#legendList .chip").first).to_be_visible()
    assert all(page.evaluate(TAPS_REACH, "#legendList .chip"))
    assert errors == []


def test_turnstile_box_goes_when_a_player_already_in_the_survey_is_not_asked(page: Page, site_url, errors):
    # A pass that runs out while the player is in the survey: a check that
    # wants a tap is dropped while passes aren't required, and nothing is left on screen.
    page.add_init_script("""localStorage.setItem('letterfield.surveyPass.v1',
      JSON.stringify({ pass: 'old-pass', expires: Date.now() + 62000 }))""")
    with_turnstile(page, "interactive")
    fake = FakeSurvey()
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}", viewport={"width": 375, "height": 667})
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    expect(page.locator("html")).to_have_attribute("data-pass", "failed", timeout=8000)
    assert page.evaluate("window.__tsRenders.length") == 1
    expect(page.locator(".fake-turnstile")).to_have_count(0)
    expect(page.locator("#surveyCheck")).not_to_have_class(re.compile("shown|asking"))
    assert all(page.evaluate(TAPS_REACH, "#legendList .chip"))
    assert errors == []


def test_turnstile_box_asks_a_player_already_in_the_survey_once_passes_are_required(page: Page, site_url, errors):
    # A sector turns the stored pass away: passes are required, so the player is asked to stay, then the box goes.
    page.add_init_script("""localStorage.setItem('letterfield.surveyPass.v1',
      JSON.stringify({ pass: 'old-pass', expires: Date.now() + 1800000 }));
      localStorage.setItem('games.initials', JSON.stringify('MLW'))""")
    with_turnstile(page, "interactive")
    fake = FakeSurvey(refuse_passes={"old-pass"}, require_pass=True)
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}", viewport={"width": 375, "height": 667})
    expect(page.locator("#surveyCheck")).to_have_class(re.compile("asking"))
    expect(page.locator("#surveyCheck p")).to_be_visible()
    for other in ["#bar"]:
        assert not page.evaluate(OVERLAP, ["#surveyCheck", other]), f"the box covers {other}"
    page.evaluate("window.__tsSolve()")
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    expect(page.locator(".fake-turnstile")).to_have_count(0, timeout=3000)
    expect(page.locator("#surveyCheck")).not_to_have_class(re.compile("shown|asking"))
    assert errors == []


def test_refused_pass_gets_a_new_one(page: Page, site_url, errors):
    # A pass from a stored session the Worker no longer takes, as when the player's address changed.
    page.add_init_script("""localStorage.setItem('letterfield.surveyPass.v1',
      JSON.stringify({ pass: 'old-pass', expires: Date.now() + 1800000 }))""")
    desk = with_turnstile(page)
    fake = FakeSurvey(refuse_passes={"old-pass"})
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert desk.tokens == [DUMMY_TOKEN]
    assert any(url.endswith("?pass=old-pass") for url in fake.urls)
    assert fake.urls[-1].endswith(f"?pass={desk.issued[0]}")
    assert errors == []


def test_failed_check_joins_without_a_pass_while_passes_arent_required(page: Page, site_url, errors):
    # With TURNSTILE_REQUIRED off, the Worker takes the join and only counts it.
    with_turnstile(page, "fail")
    fake = FakeSurvey()
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert sorted(fake.sectors) == ["-1,-1", "-1,0", "0,-1", "0,0"]
    assert all("?" not in url for url in fake.urls)
    circle(page, hidden_words(page)[0])
    eventually(page, lambda: len(fake.sent("claim")) == 1)
    assert page.evaluate("window.__tsRenders.length") == 1  # it waits before asking again
    assert errors == []


def test_refused_token_joins_without_a_pass_while_passes_arent_required(page: Page, site_url):
    # Skips the errors fixture: the browser logs the 403.
    desk = with_turnstile(page, desk=FakePassDesk(status=403))
    fake = FakeSurvey()
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert desk.tokens == [DUMMY_TOKEN]
    assert all("?" not in url for url in fake.urls)


def test_blocked_turnstile_joins_without_a_pass_while_passes_arent_required(page: Page, site_url):
    # An ad blocker or a school network that blocks challenges.cloudflare.com.
    # Skips the errors fixture: the browser logs the blocked script.
    page.route(TURNSTILE_JS, lambda route: route.abort("blockedbyclient"))
    fake = FakeSurvey()
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert all("?" not in url for url in fake.urls)


def test_failed_check_leaves_you_surveying_alone_once_passes_are_required(page: Page, site_url, errors):
    with_turnstile(page, "fail")
    fake = FakeSurvey(require_pass=True)
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    not_live(page, "offline",
             "Couldn’t check this is a person, so you’re surveying alone for now. Your finds still save in this browser.")
    circle(page, hidden_words(page)[0])
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    page.wait_for_timeout(2500)
    assert fake.sectors == []
    tried = len(fake.urls)
    assert 1 <= tried <= 4  # one try without a pass per sector in view, then no more knocking
    page.wait_for_timeout(2500)
    assert len(fake.urls) == tried
    assert errors == []


def test_blocked_turnstile_leaves_you_surveying_alone_once_passes_are_required(page: Page, site_url):
    page.route(TURNSTILE_JS, lambda route: route.abort("blockedbyclient"))
    fake = FakeSurvey(require_pass=True)
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    expect(page.locator("#surveyText")).to_contain_text("Couldn’t check this is a person")
    circle(page, hidden_words(page)[0])
    expect(page.locator("#notesBadge")).to_have_text("1", timeout=LANDS)
    assert fake.sectors == []


# ---------- The survey's state machines ----------
# Each sector's link (connecting, open, live, backoff, closed), each of our
# claims (queued, sent, unanswered, answered) and the pass (on <html data-pass>)
# are state machines in the page; window.__lf reports them.


def test_words_circled_while_joining_are_claimed_once_the_sector_is_live(page: Page, site_url, errors):
    words = known_words(page, site_url)[:6]
    # Every sector holds back its hello, and takes claims only as fast as a real one does.
    fake = FakeSurvey(hold=lambda url: True, rate=True)
    open_game(page, site_url, fake)
    eventually(page, lambda: len(fake.held) == 4)
    not_live(page, "connecting", "Joining the survey…")
    for word in words:
        circle(page, word)
    page.wait_for_timeout(300)
    assert fake.sent("claim") == []  # nothing to send them on yet
    fake.hold = None
    fake.welcome()
    # Once the sector's live they all go, as fast as it takes them, and none is turned away.
    eventually(page, lambda: len(fake.sent("claim")) == len(words), 10000)
    assert [m["w"] for m in fake.sent("claim")] == [w[0] for w in words]
    expect(page.locator("#surveyText")).to_contain_text(f"{len(words)} of them charted first by you")
    assert page.evaluate("window.__lf.outbox()") == []
    assert page.evaluate("window.__lf.linkStates()") == {"0,0": "live", "-1,0": "live", "0,-1": "live", "-1,-1": "live"}
    assert errors == []


# Hidden words in the universe and past its edge (in the void, sector 13 east, and the wilds,
# -14 west), and a bonus word near the origin, as [w, x, y, d], read from the map the game imports.
EDGE_WORDS = """async () => {
  const m = await import('/js/letterfield/world.js');
  const hidden = (cx, cy) => { const o = m.chunk(cx, cy).words[0]; return [o.w, o.x, o.y, o.d]; };
  let bonus = null;
  for (let y = 0; y < 96 && !bonus; y++) for (let x = 0; x < 96 && !bonus; x++) for (let d = 0; d < 8 && !bonus; d++) {
    let s = '';
    for (let i = 0; i < 12 && !bonus; i++) {
      s += String.fromCharCode(65 + m.letterAt(x + m.DIRS[d][0] * i, y + m.DIRS[d][1] * i));
      const key = m.keyOf(s, x, y, d);
      if (s.length >= m.STRAY_MIN && m.VOCAB.has(s) && !m.chunk(Math.floor(x / m.CH), Math.floor(y / m.CH)).words.some(p => p.key === key)) bonus = [s, x, y, d];
    }
  }
  return { inside: [hidden(0, 0), hidden(1, 0), hidden(2, 0)], past: [hidden(13 * 16, 0), hidden(-13 * 16 - 1, 5)], bonus };
}"""


def test_your_count_is_the_surveys_own_in_the_universe(page: Page, site_url, errors):
    """The box counts yours as the survey and its log do: hidden words you charted first in the
    universe ("N of them", of its count). Finds past its edge stay in your notes alone, even ones
    charted there before the edge closed, and bonus words are in neither."""
    words = known_words(page, site_url, EDGE_WORDS)
    assert words["bonus"], "no bonus word near the origin"

    def find(w, **more):
        return {"w": w[0], "x": w[1], "y": w[2], "d": w[3], "t": NOW_MS - 86_400_000, "s": 0, **more}

    notes = [find(w, f=1) for w in words["inside"][:2]] + [find(words["inside"][2], b="ZED")]
    notes += [find(w, f=1) for w in words["past"]] + [find(words["bonus"], f=1, s=1)]
    page.add_init_script(
        f"if (!localStorage.getItem('letterfield.finds.v4')) localStorage.setItem('letterfield.finds.v4', {json.dumps(json.dumps(notes))})"
    )
    fake = FakeSurvey(totals={"charted": 999, "total": AREA_WORDS, "players": 1})
    open_game(page, site_url, fake)
    open_notes(page)
    universe_count(page, "999 of 1,119,752", "999 of 1.1M")
    expect(page.locator("#surveyText")).to_have_text("2 of them charted first by you")
    expect(page.locator("#tWords")).to_have_text("6")  # the notes keep every find, bonus words and others' too
    assert errors == []


def test_a_claim_whose_answer_was_lost_with_its_socket_is_still_credited(page: Page, site_url, errors):
    word = known_words(page, site_url)[0]
    page.add_init_script("localStorage.setItem('games.initials', JSON.stringify('ZED'))")
    fake = FakeSurvey(lose="answer")  # the sector keeps the claim, but the socket drops before its answer
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, word)
    eventually(page, lambda: len(fake.claims) == 1)
    assert fake.claims[0][5] == "ZED"
    page.evaluate(HIDE, True)  # switching apps closes every socket
    page.evaluate(HIDE, False)
    expect(page.locator("#surveyText")).to_contain_text("1 of them charted first by you")
    assert page.evaluate("[...window.__lf.found.values()][0].f") == 1
    expect(page.locator("#findSay")).to_contain_text("First to chart it")
    assert len(fake.sent("claim")) == 1  # the sector already had it: not sent again
    assert errors == []


def test_a_claim_whose_answer_was_lost_is_credited_by_the_initials_it_went_with(page: Page, site_url, errors):
    """A claim read back after a reload was settled by the initials signed then, not those it went
    with, so after a link brought new initials our own word was "charted by" our old ones."""
    word = known_words(page, site_url)[0]
    page.add_init_script(
        "if (!sessionStorage.getItem('signed')) { sessionStorage.setItem('signed', '1');"
        " localStorage.setItem('games.initials', JSON.stringify('ZED')); }"
    )
    fake = FakeSurvey(lose="answer")
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, word)
    eventually(page, lambda: len(fake.claims) == 1)
    assert fake.claims[0][5] == "ZED"
    page.evaluate("localStorage.setItem('games.initials', JSON.stringify('ANN'))")  # as a link leaves them
    page.reload()
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    expect(page.locator("#surveyText")).to_contain_text("1 of them charted first by you")
    assert page.evaluate("[...window.__lf.found.values()][0].f") == 1
    assert page.evaluate("[...window.__lf.found.values()][0].b || ''") == ""
    assert errors == []


def test_a_word_circled_in_a_sector_in_view_but_not_joined_joins_it(page: Page, site_url, errors):
    """Zoomed out on a wide screen, six sectors can show but only the four nearest are joined: a
    word circled in another waited, unclaimed, until a pan brought its sector nearer, and someone
    else could chart it meanwhile."""
    page.add_init_script("localStorage.setItem('letterfield.cam.v1', JSON.stringify({ x: 90, y: 0, cs: 9 }))")
    fake = FakeSurvey()
    open_game(page, site_url, fake, viewport={"width": 2560, "height": 1080})
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    eventually(page, lambda: len(fake.sectors) == 4)
    assert "1,0" not in fake.sectors  # in view, at the right, but furthest
    word = page.evaluate("(o => [o.w, o.x, o.y, o.d])(window.__lf.chunk(16, 0).words[0])")
    circle(page, word)
    eventually(page, lambda: "1,0" in fake.sectors)
    eventually(page, lambda: [m["w"] for m in fake.sent("claim")] == [word[0]])
    assert fake.sent("claim")[0]["sector"] == "1,0"
    assert errors == []


def test_a_claim_never_answered_rejoins_its_sector_and_goes_again(page: Page, site_url, errors):
    """With no check that a socket still worked, one that died without closing (the network gone
    with no word to the browser) kept its claims waiting for answers that never came, and still
    said it was live, until the browser gave up on it minutes later."""
    page.clock.install()
    words = known_words(page, site_url)
    fake = FakeSurvey(lose="claim")
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, words[0])
    eventually(page, lambda: len(fake.sent("claim")) == 1)
    page.clock.run_for(10_000)
    assert fake.sectors.count("0,0") == 1  # an answer can take a moment
    fake.lose = None
    page.clock.run_for(8000)
    eventually(page, lambda: fake.sectors.count("0,0") == 2)
    eventually(page, lambda: len(fake.sent("claim")) == 2)
    eventually(page, lambda: page.evaluate("window.__lf.found.values().next().value.f") == 1)
    assert errors == []


def test_a_claim_lost_on_the_way_is_sent_again_when_the_sector_is_rejoined(page: Page, site_url, errors):
    word = known_words(page, site_url)[0]
    fake = FakeSurvey(lose="claim")
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    circle(page, word)
    eventually(page, lambda: len(fake.sent("claim")) == 1)
    fake.lose = None
    page.evaluate(HIDE, True)
    page.evaluate(HIDE, False)
    eventually(page, lambda: len(fake.sent("claim")) == 2)
    expect(page.locator("#findSay")).to_contain_text("First to chart it")
    assert page.evaluate("window.__lf.outbox()") == []
    assert errors == []


def test_the_panel_says_its_joining_while_it_looks_for_where_to_start(page: Page, site_url, errors):
    page.set_viewport_size({"width": 1280, "height": 900})
    blank_constants(page, "letterfield", "TURNSTILE_SITE_KEY")
    fake = FakeSurvey()
    asked: list[Route] = []
    page.route_web_socket(re.compile(r"^wss://survey\.test/"), fake.handle)
    page.route(f"{SURVEY}/v1/survey/world", lambda route: asked.append(route))  # a new player waits to hear where to start
    page.goto(f"{site_url}/letterfield?survey={SURVEY}#debug")
    eventually(page, lambda: asked)
    not_live(page, "connecting", "Joining the survey…")
    fake.handle_world(asked[0])
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert errors == []


def test_live_before_the_universes_count_comes_the_box_still_counts_yours(page: Page, site_url, errors):
    """A sector just woken may have no word of the universe's totals to send: live, the box names
    itself without a count until one comes, and still says how many you charted first."""
    page.add_init_script("localStorage.setItem('letterfield.cam.v1', JSON.stringify({ x: 6, y: 6, cs: 38 }))")
    fake = FakeSurvey()  # no totals, and a returning surveyor asks for no universe
    open_game(page, site_url, fake)
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    expect(page.locator("#surveyLabel")).to_have_text("Shared survey")
    expect(page.locator("#surveyCount")).to_be_empty()
    expect(page.locator("#surveyText")).to_have_text("0 words charted first by you")
    fake.sockets["0,0"].send(json.dumps({"t": "world", "charted": 52_311, "total": AREA_WORDS, "players": 9}))
    universe_count(page, "52,311 of 1,119,752", "52,311 of 1.1M")
    assert errors == []


def test_the_boxs_dot_pulses_while_joining_unless_motion_is_reduced(page: Page, site_url, errors):
    fake = FakeSurvey(hold=lambda url: True)
    open_game(page, site_url, fake)
    eventually(page, lambda: fake.held)
    dot = page.locator("#survey .survey-glyph .dot")
    animation = "e => getComputedStyle(e).animationName"
    expect(page.locator("#survey")).to_have_attribute("data-state", "connecting")
    assert dot.evaluate(animation) == "blink"
    page.emulate_media(reduced_motion="reduce")
    assert dot.evaluate(animation) == "none"
    page.emulate_media(reduced_motion="no-preference")
    fake.hold = None
    fake.welcome()
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert dot.evaluate(animation) == "none"  # solid once live
    assert errors == []


def test_a_device_clock_an_hour_fast_gets_one_pass_and_joins(page: Page, site_url, errors):
    # The Worker gives a pass's end on its own clock; this device's says an hour later.
    page.clock.install(time=time.time() + 3600)
    desk = with_turnstile(page)
    fake = FakeSurvey()
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    page.wait_for_timeout(2500)
    assert len(desk.issued) == 1, "one pass covers the hour, whatever the device's clock says"
    assert page.evaluate("window.__tsRenders.length") == 1
    assert all(url.endswith(f"?pass={desk.issued[0]}") for url in fake.urls)
    expect(page.locator("html")).to_have_attribute("data-pass", "good")
    assert errors == []


def test_a_late_refusal_of_an_old_pass_leaves_the_new_one_alone(page: Page, site_url, errors):
    # A stored pass the Worker no longer takes: every sector refuses it, but sector 0,0's refusal
    # comes back only after the new pass is in and the other sectors have joined with it.
    page.add_init_script("""localStorage.setItem('letterfield.surveyPass.v1',
      JSON.stringify({ pass: 'old-pass', expires: Date.now() + 1800000 }))""")
    desk = with_turnstile(page)
    fake = FakeSurvey(refuse_passes={"old-pass"}, hold=lambda url: url.endswith("/0/0?pass=old-pass"))
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    eventually(page, lambda: len(fake.held) == 1 and len(desk.issued) == 1 and len(fake.sectors) == 3)
    fake.hold = None
    fake.welcome()
    page.wait_for_function("window.__lf.links.get('0,0')?.you", timeout=5000)
    assert page.evaluate("JSON.parse(localStorage.getItem('letterfield.surveyPass.v1')).pass") == desk.issued[0]
    assert len(desk.issued) == 1, "no second challenge"
    assert fake.urls[-1].endswith(f"/0/0?pass={desk.issued[0]}")
    expect(page.locator("html")).to_have_attribute("data-pass", "good")
    assert errors == []


def test_a_check_nobody_taps_goes_away_and_isnt_asked_for_while_in_the_survey(page: Page, site_url, errors):
    page.clock.install()
    desk = with_turnstile(page, "interactive")
    fake = FakeSurvey()
    open_game(page, site_url, fake, f"&turnstile={SITE_KEY}")
    expect(page.locator("#surveyCheck")).to_have_class(re.compile("asking"))
    page.clock.fast_forward("02:01")  # nobody taps
    expect(page.locator("#surveyCheck")).not_to_have_class(re.compile("asking"))
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")  # joined without a pass
    assert page.evaluate("window.__tsRemoved") == ["w1"], "the widget goes with its try"
    expect(page.locator("html")).to_have_attribute("data-pass", "failed")
    # Asked again later, a tap isn't asked for while the player is already in the survey.
    page.clock.fast_forward("00:33")
    page.wait_for_function("window.__tsRenders.length === 2", timeout=5000)
    page.wait_for_function("window.__tsRemoved && window.__tsRemoved.length === 2", timeout=5000)
    expect(page.locator("#surveyCheck")).not_to_have_class(re.compile("asking"))
    expect(page.locator("#survey")).to_have_attribute("data-state", "live")
    assert desk.tokens == []
    assert errors == []


def test_word_list_leaves_out_words_anyone_has_charted(page: Page, site_url, errors):
    words = territory_words(page, site_url)
    near = [w for w in words if 0 <= w[1] < 12 and 0 <= w[2] < 12]  # the chunk the map opens on
    free = near[::2]
    fake = FakeSurvey(claims=[[*w, 0, "MRW", NOW_MS - 60_000] for w in words if w not in free])
    open_game(page, site_url, fake)
    eventually(page, lambda: "0,0" in fake.sockets)
    expect(page.locator("#tCharted")).to_have_text(f" · {len(words) - len(free)}/{len(words)} charted")
    chips = page.locator("#legendList .chip")

    # In view, none of the charted ones (words of the territories beside it
    # may show too).
    expect(chips.first).to_be_visible()
    named = chips.all_inner_texts()
    charted = {w[0] for w in words} - {w[0] for w in free}
    assert not charted & set(named), named
    assert {w[0] for w in free} & set(named), named
    # The count is of every such word in view; the list names the nearest 14.
    left = int(page.locator("#legendCount").inner_text().split()[0])
    assert left == len(named) if len(named) < 14 else left >= 14, (left, named)

    # Across the territory, the same.
    page.click("#listWhole")
    expect(chips).to_have_text(sorted(w[0] for w in free))
    expect(page.locator("#legendCount")).to_have_text(f"{len(free)} left")

    # A word someone charts just now drops out, and so does one you circle.
    fake.sockets["0,0"].send(json.dumps({"t": "claimed", "c": [*free[0], 0, "SIS", NOW_MS], "by": "someone"}))
    expect(chips).to_have_text(sorted(w[0] for w in free[1:]))
    for w in free[1:]:
        circle(page, w)
    expect(chips).to_have_count(0)
    expect(page.locator("#legendList .legend-note")).to_have_text("Every word here is charted.")
    assert errors == []


NOTES_LAYOUT_JS = """() => {
  const box = el => el.getBoundingClientRect();
  const notes = document.getElementById('notes'), filters = document.getElementById('filters');
  const lis = [...document.querySelectorAll('#finds > li')];
  return {
    survey: box(document.getElementById('survey')).toJSON(),
    filters: box(filters).toJSON(),
    // Every section's content fits its box: none is squashed below its content's height.
    squashed: [...notes.children].filter(el => !el.hidden && el.id !== 'finds' && el.scrollHeight > el.clientHeight + 1).map(el => el.id || el.className),
    chip: box(filters.querySelector('.filter')).height,
    first: box(lis[0]).toJSON(), last: box(lis[lis.length - 1]).toJSON(),
    notes: box(notes).toJSON(), n: document.querySelectorAll('#finds li.row').length,
  };
}"""


def fill_notes(page: Page, count: int = 40) -> None:
    """Circles `count` words from the chunks around the start, across several themes."""
    page.evaluate("""(count) => {
      let n = 0;
      for (let r = 0; n < count && r < 4; r++)
        for (let cx = -r; cx <= r; cx++) for (let cy = -r; cy <= r; cy++) {
          if (Math.max(Math.abs(cx), Math.abs(cy)) !== r) continue;
          for (const o of window.__lf.chunk(cx, cy).words) {
            if (n >= count) return;
            window.__lf.collect(o.w, o.x, o.y, o.d, false); n++;
          }
        }
    }""", count)


def notes_sections_keep_their_height(page: Page) -> dict:
    """No section of the drawer is squashed or overlaps the next; returns the measures."""
    m = page.evaluate(NOTES_LAYOUT_JS)
    assert m["n"] >= 30, m
    # The theme chips keep their full height instead of being squashed to a sliver...
    assert m["squashed"] == [], m
    assert m["chip"] >= 24 and m["filters"]["height"] >= m["chip"], m
    # ...and nothing overlaps the section below it.
    assert m["survey"]["bottom"] <= m["filters"]["top"] + 0.5, m
    assert m["filters"]["bottom"] <= m["first"]["top"] + 0.5, m
    return m


def test_field_notes_scroll_whole_on_a_phone_with_the_survey(page: Page, site_url, errors):
    open_game(page, site_url, FakeSurvey(), viewport={"width": 375, "height": 812})
    fill_notes(page)
    open_notes(page)
    expect(page.locator("#survey")).to_be_visible()
    expect(page.locator("#filters .filter").nth(2)).to_be_attached()
    page.wait_for_timeout(400)  # the drawer slides up
    notes_sections_keep_their_height(page)

    # An up-and-down scroll over the theme chips scrolls the drawer, not the row;
    # a sideways one scrolls the row.
    scroll = "() => [document.getElementById('notes').scrollTop, document.getElementById('filters').scrollTop, document.getElementById('filters').scrollLeft]"
    page.hover("#filters .filter >> nth=1")
    page.mouse.wheel(0, 200)
    eventually(page, lambda: page.evaluate(scroll)[0] > 0)
    assert page.evaluate(scroll)[1] == 0
    page.evaluate("document.getElementById('notes').scrollTop = 0")
    page.hover("#filters .filter >> nth=1")
    page.mouse.wheel(200, 0)
    eventually(page, lambda: page.evaluate(scroll)[2] > 0)
    assert page.evaluate(scroll)[0] == 0

    # The drawer scrolls down to the last find, and the feedback line under it,
    # with the theme chips held at its top.
    page.evaluate("document.getElementById('filters').scrollLeft = 0; document.getElementById('notes').scrollTop = 1e6")
    page.wait_for_timeout(100)
    m = page.evaluate(NOTES_LAYOUT_JS)
    assert m["last"]["bottom"] <= m["notes"]["bottom"], m
    expect(page.locator("#notesFoot")).to_be_in_viewport()
    assert abs(m["filters"]["top"] - m["notes"]["top"]) <= 1, m
    expect(page.locator("#filters .filter").first).to_be_in_viewport()

    # Docked beside the map on a computer, the same.
    page.evaluate("document.getElementById('notes').scrollTop = 0")
    page.set_viewport_size({"width": 1280, "height": 900})
    page.wait_for_timeout(400)
    notes_sections_keep_their_height(page)
    assert errors == []


@pytest.mark.parametrize("size", [(375, 740), (1280, 900)], ids=["phone", "desktop"])
def test_a_note_never_covers_the_box_for_your_initials(page: Page, site_url, errors, size):
    words = known_words(page, site_url)
    fake = FakeSurvey(claims=[[*words[0], 0, "MRW", NOW_MS - 60_000]])
    open_game(page, site_url, fake, viewport={"width": size[0], "height": size[1]})
    expect(page.locator("#signup")).to_be_visible()
    circle(page, words[0])
    expect(page.locator("#toast")).to_have_class(re.compile(r"\bshow\b"))
    page.wait_for_timeout(300)  # its slide in
    toast, box = page.locator("#toast").bounding_box(), page.locator("#signup").bounding_box()
    apart = (toast["y"] >= box["y"] + box["height"] or toast["y"] + toast["height"] <= box["y"]
             or toast["x"] >= box["x"] + box["width"] or toast["x"] + toast["width"] <= box["x"])
    assert apart, (toast, box)
    assert errors == []


def test_a_territory_charted_in_full_is_a_remnant(page: Page, site_url, errors):
    words = territory_words(page, site_url)
    # All but one charted: not yet.
    fake = FakeSurvey(claims=[[w, x, y, d, 0, "ZED", NOW_MS - 1000 + i] for i, (w, x, y, d) in enumerate(words[1:])])
    open_game(page, site_url, fake)
    page.wait_for_function(f"window.__lf.claims.size >= {len(words) - 1}")
    assert page.evaluate("window.__lf.remnants()") == []
    page.goto("about:blank")
    fake = FakeSurvey(claims=[[w, x, y, d, 0, "ZED", NOW_MS - 1000 + i] for i, (w, x, y, d) in enumerate(words)])
    open_game(page, site_url, fake)
    page.wait_for_function(f"window.__lf.claims.size >= {len(words)}")
    assert page.evaluate("window.__lf.remnants()") == ["0,0"]
    assert errors == []


def test_the_world_map_shows_territories_charted_in_full_far_afield(page: Page, site_url, errors):
    page.goto(f"{site_url}/letterfield#debug")
    total = page.evaluate("(() => { let t = 0; for (let cy = 80; cy < 84; cy++) for (let cx = -40; cx < -36; cx++) t += window.__lf.chunk(cx, cy).words.length; return t; })()")
    page.goto("about:blank")
    fake = FakeSurvey(world=world_map(charted={(-10, 20): total, (-11, 20): total - 1}))
    open_game(page, site_url, fake)
    open_notes(page)
    page.click("#survey summary")
    page.wait_for_function("window.__lf.remnants().length > 0")
    assert page.evaluate("window.__lf.remnants()") == ["-10,20"]
    assert errors == []
