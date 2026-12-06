"""Fogbound's emotes: a few drawings two friends in a room can send each other.

Against the fake of the room (tests/fake_fogbound_room.py), which passes an
emote on to both players as the real one does; the test plays the friend
(friend().emote()). The real room's checks and its wait between a seat's
emotes are tested with it, in worker/test/fogbound.test.js.

#debug's window.__fog.emotes() says how the page's emotes stand: the ones it
has (ids, names), whether the tray is open, whether the button is waiting,
whether one would reach a friend, whether the friend's are shown, and the one
showing on each side (mine, theirs).

Where a test is about time (how long the button waits, how long an emote
shows), the page's clock is the test's to move (stop_the_clock), so nothing
here sleeps.
"""

from __future__ import annotations

import json

import pytest
from playwright.sync_api import Locator, Page, expect

from fake_fogbound_room import EMOTES, ROWS, FakeFogboundRoom, Friend
from fake_leaderboard import API, without_worker

STATE = "window.__fog.state()"
PHONE = pytest.mark.browser_context_args(has_touch=True, is_mobile=True, viewport={"width": 375, "height": 667})
# What screen readers are told each one is, in the tray's order.
NAMES = {
    "ahoy": "Ahoy",
    "shot": "Well shot",
    "close": "Close one",
    "groan": "Oh no",
    "laugh": "Ha ha",
    "gg": "Good game",
}
WAIT_MS = 1800  # between two of a player's emotes: a little longer than the room's 1500 (its EMOTE_MS)
SHOWS_MS = 2500  # how long one shows
THEIRS = ".theirs .emote-pop, #friendEmote .emote-pop"  # wherever a friend's can show

# Counts the notes the page starts (not the ones sounds() renders offline).
COUNT_NOTES = """
(() => {
  window.__notes = 0;
  const make = BaseAudioContext.prototype.createOscillator;
  BaseAudioContext.prototype.createOscillator = function () {
    if (!(this instanceof OfflineAudioContext)) window.__notes += 1;
    return make.call(this);
  };
})();
"""


def html(page: Page) -> Locator:
    return page.locator("html")


def state(page: Page) -> dict:
    return page.evaluate(STATE)


def emotes(page: Page) -> dict:
    return page.evaluate("window.__fog.emotes()")


def stored(page: Page, key: str):
    return json.loads(page.evaluate("key => localStorage.getItem(key)", key) or "null")


def open_fog(page: Page, site_url: str, fake: FakeFogboundRoom, query: str = "") -> None:
    fake.route(page)
    page.goto(f"{site_url}/fogbound?rooms={API}{query}#debug")


def start_room(page: Page) -> None:
    page.click("#newRoomBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(page.locator("#invite")).to_be_visible()
    page.click("#inviteDone")


def join_room(page: Page, code: str = "k7qp") -> None:
    page.fill("#codeInput", code)
    page.click("#joinBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")


def ready(page: Page, ships: list[list[int]] = ROWS) -> None:
    page.evaluate("ships => window.__fog.place(ships)", ships)
    page.click("#readyBtn")


def arranging(page: Page, site_url: str, fake: FakeFogboundRoom) -> Friend:
    """A room with both players in it, arranging their fleets: the page started it."""
    open_fog(page, site_url, fake)
    start_room(page)
    friend = fake.friend().hello()
    expect(page.locator("#emoteBtn")).to_have_attribute("aria-disabled", "false")
    return friend


def battle(page: Page, site_url: str, fake: FakeFogboundRoom) -> Friend:
    """A battle under way: the page started the room, has ROWS and fires first."""
    friend = arranging(page, site_url, fake)
    friend.place()
    ready(page)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    return friend


def send(page: Page, emote: str) -> None:
    """Opens the tray and picks one."""
    page.click("#emoteBtn")
    expect(page.locator("#emoteTray")).to_be_visible()
    page.click(f"#emoteTray button[data-emote={emote}]")


def showing(page: Page, where: str = ".emote-pop") -> int:
    """How many emotes are showing this instant. A check that nothing shows must be made at
    once, after something that arrived later has: expect() would wait, and one that had
    wrongly shown would be gone in its own time."""
    return page.locator(where).count()


def stop_the_clock(page: Page) -> None:
    """From here the page's timers fire only as the test moves time on (page.clock.fast_forward)."""
    page.clock.install()
    page.clock.pause_at(page.evaluate("Date.now()") / 1000 + 1)  # in seconds


def box(page: Page, selector: str) -> dict:
    found = page.locator(selector).bounding_box()
    assert found, f"{selector} isn't showing"
    return found


def overlap(a: dict, b: dict) -> bool:
    return (
        a["x"] < b["x"] + b["width"]
        and b["x"] < a["x"] + a["width"]
        and a["y"] < b["y"] + b["height"]
        and b["y"] < a["y"] + a["height"]
    )


def beside(page: Page, pop: str, title: str) -> None:
    """An emote is on its title's line, just past its last letter."""
    bubble, words = box(page, pop), box(page, title)
    middle = words["y"] + words["height"] / 2
    assert bubble["y"] < middle < bubble["y"] + bubble["height"], (bubble, words)
    assert -2 <= bubble["x"] - (words["x"] + words["width"]) <= 16, (bubble, words)


def test_the_page_draws_the_emotes_the_rules_list(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    arranging(page, site_url, fake)
    # The same ones as the fake passes on, in the rules' order, each with a name and a drawing.
    assert emotes(page)["ids"] == list(EMOTES) == list(NAMES)
    assert emotes(page)["names"] == list(NAMES.values())
    buttons = page.locator("#emoteTray button")
    expect(buttons).to_have_count(len(EMOTES))
    page.click("#emoteBtn")
    for index, (emote, name) in enumerate(NAMES.items()):
        button = buttons.nth(index)
        expect(button).to_have_attribute("data-emote", emote)
        expect(button).to_have_accessible_name(name)
        assert button.inner_text().strip() == ""  # a drawing, not words or emoji
        assert button.locator("svg").evaluate("svg => svg.querySelectorAll('path, circle, ellipse').length") > 0
        assert button.locator("svg text, svg image, svg use").count() == 0
    # No two are the same drawing.
    art = buttons.evaluate_all("all => all.map(b => b.querySelector('svg').innerHTML)")
    assert len(set(art)) == len(EMOTES)
    assert errors == []


def test_the_button_is_there_only_with_a_friend_in_the_room(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    open_fog(page, site_url, fake)
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(page.locator("#emotes")).to_be_hidden()

    # A room with nobody else in it yet: the button is there, and says why it does nothing.
    start_room(page)
    button = page.locator("#emoteBtn")
    expect(button).to_be_visible()
    expect(button).to_have_attribute("aria-disabled", "true")
    expect(button).to_have_accessible_name("Emotes, once your friend is here")
    button.click(force=True)  # Playwright won't click what says it's disabled; a player can
    expect(page.locator("#emoteTray")).to_be_hidden()
    assert emotes(page)["reach"] is False

    friend = fake.friend().hello()
    expect(button).to_have_attribute("aria-disabled", "false")
    expect(button).to_have_accessible_name("Send your friend an emote")
    expect(button).to_have_attribute("aria-expanded", "false")
    button.click()
    expect(page.locator("#emoteTray")).to_be_visible()
    expect(button).to_have_attribute("aria-expanded", "true")

    # A friend who drops off can't see one, so the tray shuts and the button waits for them.
    friend.drop()
    expect(button).to_have_attribute("aria-disabled", "true")
    expect(page.locator("#emoteTray")).to_be_hidden()
    expect(button).to_have_attribute("aria-expanded", "false")
    friend.hello()
    expect(button).to_have_attribute("aria-disabled", "false")
    assert fake.messages("emote") == []
    assert errors == []


def test_sending_one_reaches_the_room_and_shows_by_your_waters(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    arranging(page, site_url, fake)
    before = state(page)
    send(page, "ahoy")
    # Its id and nothing else goes to the room, and the tray shuts behind it.
    assert fake.wait_for(page, "emote") == [{"t": "emote", "id": "ahoy"}]
    expect(page.locator("#emoteTray")).to_be_hidden()
    expect(page.locator("#emoteBtn")).to_be_focused()
    pop = page.locator(".mine .emote-pop")
    expect(pop).to_have_count(1)
    expect(pop).to_have_attribute("data-emote", "ahoy")
    expect(pop).to_be_visible()
    expect(page.locator("#emoteSays")).to_have_text("You: Ahoy")
    assert emotes(page)["mine"] == "ahoy" and emotes(page)["theirs"] is None
    assert showing(page, THEIRS) == 0
    assert state(page) == before  # nothing about the game moved
    assert errors == []


def test_a_friends_emote_shows_by_their_waters_and_is_announced(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    page.emulate_media(reduced_motion="reduce")  # still, so where it is can be measured
    before = state(page)
    says = page.locator("#emoteSays")
    expect(says).to_have_attribute("aria-live", "polite")
    expect(says).to_have_text("")

    friend.emote("shot")
    pop = page.locator(".theirs .emote-pop")
    expect(pop).to_have_count(1)
    expect(pop).to_have_attribute("data-emote", "shot")
    expect(pop).to_be_visible()
    expect(pop.locator("svg")).to_be_visible()
    expect(says).to_have_text("Your friend: Well shot")
    assert says.bounding_box()["width"] <= 2  # said, not shown
    expect(page.locator("#theirTitle")).to_have_text("Your friend's waters")
    beside(page, ".theirs .emote-pop", "#theirTitle")
    assert emotes(page)["theirs"] == "shot" and emotes(page)["mine"] is None

    # Yours shows by your own waters, at the same time as theirs.
    send(page, "laugh")
    expect(page.locator(".mine .emote-pop")).to_have_attribute("data-emote", "laugh")
    expect(says).to_have_text("You: Ha ha")
    beside(page, ".mine .emote-pop", "#myTitle")
    expect(pop).to_have_count(1)

    # Another of theirs takes the place of their last.
    friend.emote("gg")
    expect(pop).to_have_count(1)
    expect(pop).to_have_attribute("data-emote", "gg")
    expect(says).to_have_text("Your friend: Good game")
    assert state(page) == before
    assert errors == []


def test_a_friends_emote_shows_on_the_button_while_fleets_are_arranged(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = arranging(page, site_url, fake)
    page.emulate_media(reduced_motion="reduce")
    # Their waters aren't on screen yet, so there's no title of theirs to show it by.
    expect(page.locator(".theirs")).to_be_hidden()
    friend.emote("ahoy")
    pop = page.locator("#friendEmote .emote-pop")
    expect(pop).to_have_attribute("data-emote", "ahoy")
    expect(pop).to_be_visible()
    expect(page.locator("#emoteSays")).to_have_text("Your friend: Ahoy")
    assert emotes(page)["theirs"] == "ahoy"
    assert overlap(box(page, "#friendEmote .emote-pop"), box(page, "#emoteBtn"))
    assert not overlap(box(page, "#friendEmote .emote-pop"), box(page, "#fleetBoard"))
    assert errors == []


def test_emotes_work_once_the_game_is_over_too(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    fake.end(1)  # the game goes to the friend, and both are still in the room
    fake.send_states()
    expect(html(page)).to_have_attribute("data-screen", "over")
    button = page.locator("#emoteBtn")
    expect(button).to_have_attribute("aria-disabled", "false")
    send(page, "gg")
    assert fake.wait_for(page, "emote") == [{"t": "emote", "id": "gg"}]
    expect(page.locator(".mine .emote-pop")).to_have_attribute("data-emote", "gg")
    friend.emote("gg")
    expect(page.locator(".theirs .emote-pop")).to_have_attribute("data-emote", "gg")
    expect(page.locator("#emoteSays")).to_have_text("Your friend: Good game")

    # Once they've left the room there's nobody to send one to.
    friend.leave()
    expect(button).to_have_attribute("aria-disabled", "true")
    expect(button).to_have_accessible_name("Emotes, once your friend is here")
    assert errors == []


def test_the_button_waits_between_emotes(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    arranging(page, site_url, fake)
    stop_the_clock(page)
    button = page.locator("#emoteBtn")
    send(page, "ahoy")
    fake.wait_for(page, "emote")
    # The room would drop another this soon, so the button won't open its tray.
    expect(button).to_have_attribute("aria-disabled", "true")
    assert emotes(page)["waiting"] is True
    button.click(force=True)  # Playwright won't click what says it's disabled; a player can
    expect(page.locator("#emoteTray")).to_be_hidden()
    page.clock.fast_forward(WAIT_MS - 100)
    expect(button).to_have_attribute("aria-disabled", "true")
    button.click(force=True)
    expect(page.locator("#emoteTray")).to_be_hidden()
    assert len(fake.messages("emote")) == 1

    page.clock.fast_forward(100)
    expect(button).to_have_attribute("aria-disabled", "false")
    assert emotes(page)["waiting"] is False
    send(page, "laugh")
    assert fake.wait_for(page, "emote", 2) == [{"t": "emote", "id": "ahoy"}, {"t": "emote", "id": "laugh"}]
    expect(button).to_have_attribute("aria-disabled", "true")
    assert errors == []


def test_an_emote_goes_after_its_moment_and_only_that_one(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    stop_the_clock(page)
    theirs, mine = page.locator(".theirs .emote-pop"), page.locator(".mine .emote-pop")

    friend.emote("shot")
    expect(theirs).to_have_attribute("data-emote", "shot")
    page.clock.fast_forward(SHOWS_MS - 100)
    expect(theirs).to_have_count(1)
    page.clock.fast_forward(100)
    expect(theirs).to_have_count(0)
    assert emotes(page)["theirs"] is None

    # One that takes another's place keeps its own time: the first one's
    # timer, coming due, mustn't take the second away.
    friend.emote("close")
    expect(theirs).to_have_attribute("data-emote", "close")
    page.clock.fast_forward(2000)
    friend.emote("laugh")
    expect(theirs).to_have_attribute("data-emote", "laugh")
    fake.broadcast({"t": "emote", "by": 0, "id": "groan"})  # and one of yours, a little after
    expect(mine).to_have_attribute("data-emote", "groan")
    page.clock.fast_forward(600)  # the first one's time is up
    expect(theirs).to_have_count(1)
    expect(theirs).to_have_attribute("data-emote", "laugh")
    expect(mine).to_have_count(1)
    page.clock.fast_forward(SHOWS_MS - 600)  # and now the others'
    expect(theirs).to_have_count(0)
    expect(mine).to_have_count(0)
    assert emotes(page)["mine"] is None and emotes(page)["theirs"] is None
    assert errors == []


def test_an_emote_pops_and_with_reduced_motion_only_shows(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    stop_the_clock(page)
    pop = page.locator(".theirs .emote-pop")
    friend.emote("close")
    expect(pop).to_have_attribute("data-emote", "close")
    assert pop.evaluate("e => getComputedStyle(e).animationName") == "emote-pop"
    page.clock.fast_forward(SHOWS_MS)
    expect(pop).to_have_count(0)

    page.emulate_media(reduced_motion="reduce")
    friend.emote("close")
    expect(pop).to_have_attribute("data-emote", "close")
    expect(pop).to_be_visible()
    still = "e => [getComputedStyle(e).animationName, getComputedStyle(e).opacity, e.getAnimations().length]"
    assert pop.evaluate(still) == ["none", "1", 0]
    assert box(page, ".theirs .emote-pop")["width"] >= 24
    expect(page.locator("#emoteSays")).to_have_text("Your friend: Close one")
    # It's still gone in its moment.
    page.clock.fast_forward(SHOWS_MS)
    expect(pop).to_have_count(0)
    assert errors == []


def test_friends_emotes_can_be_switched_off_and_yours_still_go(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    friend.emote("laugh")
    expect(page.locator(".theirs .emote-pop")).to_have_attribute("data-emote", "laugh")

    page.click("#menuBtn")
    switch = page.locator("#emoteSwitch")
    expect(switch).to_be_visible()
    expect(switch).to_have_text("Friend's emotes")
    expect(switch).to_have_attribute("aria-pressed", "true")
    # The last of the sheet's switches.
    assert page.locator("#pause .switch").evaluate_all("all => all.map(b => b.id)")[-1] == "emoteSwitch"
    switch.click()
    expect(switch).to_have_attribute("aria-pressed", "false")
    assert stored(page, "fogbound.prefs")["emotes"] is False
    assert showing(page, THEIRS) == 0  # the one that was showing goes too
    page.click("#resumeBtn")

    # Theirs don't show and aren't said; yours go as before, and show.
    friend.emote("gg")
    send(page, "shot")
    assert fake.wait_for(page, "emote") == [{"t": "emote", "id": "shot"}]
    expect(page.locator(".mine .emote-pop")).to_have_attribute("data-emote", "shot")
    expect(page.locator("#emoteSays")).to_have_text("You: Well shot")
    assert showing(page, THEIRS) == 0 and showing(page) == 1
    assert emotes(page)["friends"] is False and emotes(page)["theirs"] is None

    # It's remembered: back in the room after a reload, theirs still don't show.
    fake.route(page)
    page.reload()
    expect(html(page)).to_have_attribute("data-screen", "menu")
    page.click("#joinBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(page.locator("#emoteBtn")).to_have_attribute("aria-disabled", "false")
    friend.emote("ahoy")
    fake.broadcast({"t": "emote", "by": 0, "id": "close"})
    expect(page.locator(".mine .emote-pop")).to_have_attribute("data-emote", "close")
    assert showing(page, THEIRS) == 0

    # Switched back on, they show again.
    page.click("#menuBtn")
    expect(switch).to_have_attribute("aria-pressed", "false")
    switch.click()
    expect(switch).to_have_attribute("aria-pressed", "true")
    assert stored(page, "fogbound.prefs")["emotes"] is True
    page.click("#resumeBtn")
    friend.emote("ahoy")
    expect(page.locator(".theirs .emote-pop")).to_have_attribute("data-emote", "ahoy")
    assert errors == []


def test_an_emote_the_room_drops_isnt_shown_as_sent(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    arranging(page, site_url, fake)
    stop_the_clock(page)
    fake.hold = {"emote"}  # the room takes it and says nothing, as it does with one too soon
    send(page, "ahoy")
    fake.wait_for(page, "emote")
    expect(page.locator("#emoteBtn")).to_have_attribute("aria-disabled", "true")
    fake.held.clear()
    fake.hold = set()
    # Something the room does say arrives, and still nothing of the emote shows.
    fake.send_states()
    page.clock.fast_forward(WAIT_MS)
    expect(page.locator("#emoteBtn")).to_have_attribute("aria-disabled", "false")
    expect(page.locator(".emote-pop")).to_have_count(0)
    expect(page.locator("#emoteSays")).to_have_text("")
    assert errors == []


def test_only_emotes_the_page_knows_are_shown(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    battle(page, site_url, fake)
    for odd in (
        {"t": "emote", "by": 1, "id": "<img src=x onerror=alert(1)>"},
        {"t": "emote", "by": 1, "id": "constructor"},
        {"t": "emote", "by": 1},
        {"t": "emote", "by": 2, "id": "ahoy"},
        {"t": "emote", "id": "ahoy"},
        {"t": "emote", "by": 1, "id": ["ahoy"]},
    ):
        fake.broadcast(odd)
    fake.broadcast({"t": "emote", "by": 0, "id": "ahoy"})  # in order, so the rest have been read by now
    expect(page.locator(".mine .emote-pop")).to_have_attribute("data-emote", "ahoy")
    assert showing(page) == 1
    expect(page.locator("#emoteSays")).to_have_text("You: Ahoy")
    assert page.locator("img").count() == 0
    assert errors == []


def test_the_tray_works_from_the_keyboard(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    battle(page, site_url, fake)
    button, tray = page.locator("#emoteBtn"), page.locator("#emoteTray")
    button.focus()
    page.keyboard.press("Enter")
    expect(tray).to_be_visible()
    expect(tray.locator("button[data-emote=ahoy]")).to_be_focused()

    # While it's open the keys are the tray's: arrows move along it and round
    # its ends rather than aiming, and Escape shuts it rather than pausing.
    page.keyboard.press("ArrowRight")
    expect(tray.locator("button[data-emote=shot]")).to_be_focused()
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    expect(tray.locator("button[data-emote=gg]")).to_be_focused()
    assert state(page)["aim"] is None
    page.keyboard.press("Escape")
    expect(tray).to_be_hidden()
    expect(button).to_be_focused()
    expect(button).to_have_attribute("aria-expanded", "false")
    expect(html(page)).to_have_attribute("data-overlay", "none")
    assert fake.messages("emote") == []

    # Enter on one sends it, and focus goes back to the button.
    page.keyboard.press("Enter")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    assert fake.wait_for(page, "emote") == [{"t": "emote", "id": "shot"}]
    expect(tray).to_be_hidden()
    expect(button).to_be_focused()
    expect(page.locator(".mine .emote-pop")).to_have_attribute("data-emote", "shot")

    # Shut, the keys are the game's again: Escape pauses.
    page.keyboard.press("Escape")
    expect(html(page)).to_have_attribute("data-overlay", "pause")
    assert errors == []


def test_focus_or_a_tap_elsewhere_shuts_the_tray(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    battle(page, site_url, fake)
    tray = page.locator("#emoteTray")
    page.click("#emoteBtn")
    expect(tray).to_be_visible()
    page.click("#turnTag")
    expect(tray).to_be_hidden()

    page.click("#emoteBtn")
    expect(tray).to_be_visible()
    page.click("#emoteBtn")  # the button shuts it too
    expect(tray).to_be_hidden()

    page.click("#emoteBtn")
    expect(tray.locator("button[data-emote=ahoy]")).to_be_focused()
    page.keyboard.press("Shift+Tab")  # back to the button: still open
    expect(page.locator("#emoteBtn")).to_be_focused()
    expect(tray).to_be_visible()
    page.keyboard.press("Shift+Tab")  # and out of it
    expect(tray).to_be_hidden()
    assert fake.messages("emote") == []
    assert errors == []


@PHONE
def test_on_a_phone_the_tray_and_the_emotes_cover_nothing_thats_played_on(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = arranging(page, site_url, fake)
    page.emulate_media(reduced_motion="reduce")  # still, so what's measured is at rest
    fits = "document.documentElement.scrollWidth <= innerWidth && document.documentElement.scrollHeight <= innerHeight"

    def clear_of(what: str, played_on: tuple[str, ...]) -> None:
        mark = box(page, what)
        assert mark["x"] >= 0 and mark["x"] + mark["width"] <= 375 and mark["y"] >= 0, (what, mark)
        for selector in played_on:
            assert not overlap(mark, box(page, selector)), f"{what} covers {selector}"

    # Arranging: the button, its open tray and both sides' emotes keep off the grid and its buttons.
    placing = ("#fleetBoard", "#shuffleBtn", "#turnBtn", "#readyBtn", "#menuBtn", "#roomBtn", "#soundBtn")
    assert box(page, "#emoteBtn")["width"] >= 44 and box(page, "#emoteBtn")["height"] >= 44
    clear_of("#emoteBtn", placing)
    page.locator("#emoteBtn").tap()
    expect(page.locator("#emoteTray")).to_be_visible()
    clear_of("#emoteTray", placing)
    # The line of words it lies over steps out of sight, rather than poke out round it, and is still read out.
    words = "getComputedStyle(document.getElementById('says')).color"
    assert overlap(box(page, "#emoteTray"), box(page, "#says"))
    assert page.evaluate(words) == "rgba(0, 0, 0, 0)"
    assert page.locator("#says").inner_text().strip()
    for emote in EMOTES:  # each big enough for a thumb
        size = box(page, f"#emoteTray button[data-emote={emote}]")
        assert size["width"] >= 40 and size["height"] >= 44, (emote, size)
    assert page.evaluate(fits)
    page.locator("#emoteTray button[data-emote=ahoy]").tap()
    assert fake.wait_for(page, "emote") == [{"t": "emote", "id": "ahoy"}]
    expect(page.locator("#emoteTray")).to_be_hidden()
    assert page.evaluate(words) != "rgba(0, 0, 0, 0)"
    friend.emote("ahoy")
    expect(page.locator("#friendEmote .emote-pop")).to_be_visible()
    clear_of(".mine .emote-pop", placing)
    clear_of("#friendEmote .emote-pop", placing)
    beside(page, ".mine .emote-pop", "#myTitle")
    assert page.evaluate(fits)

    # In battle: off both charts and the Fire button.
    friend.place()
    ready(page)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    battle_on = ("#targetBoard", "#fleetBoard", "#fireBtn", "#menuBtn", "#roomBtn", "#soundBtn")
    clear_of("#emoteBtn", battle_on)
    fake.broadcast({"t": "emote", "by": 0, "id": "groan"})
    friend.emote("shot")
    expect(page.locator(".theirs .emote-pop")).to_be_visible()
    expect(page.locator(".mine .emote-pop")).to_have_attribute("data-emote", "groan")
    clear_of(".theirs .emote-pop", battle_on)
    clear_of(".mine .emote-pop", battle_on)
    beside(page, ".theirs .emote-pop", "#theirTitle")
    beside(page, ".mine .emote-pop", "#myTitle")
    page.wait_for_function("!window.__fog.emotes().waiting")
    page.locator("#emoteBtn").tap()
    expect(page.locator("#emoteTray")).to_be_visible()
    clear_of("#emoteTray", battle_on)
    assert page.evaluate(fits)
    # A tap on the chart shuts the tray, and is still a tap on the chart.
    page.locator('#targetBoard .cell[data-cell="44"]').tap()
    expect(page.locator("#emoteTray")).to_be_hidden()
    expect(page.locator('#targetBoard .cell[data-cell="44"]')).to_have_class("cell aim")
    assert errors == []


def test_a_friends_emote_ticks_unless_sound_is_off(page: Page, site_url, errors):
    page.add_init_script(COUNT_NOTES)
    fake = FakeFogboundRoom()
    friend = battle(page, site_url, fake)
    notes = page.evaluate("window.__notes")
    friend.emote("ahoy")
    page.wait_for_function("n => window.__notes === n + 1", arg=notes)
    # Yours makes no sound of its own.
    fake.broadcast({"t": "emote", "by": 0, "id": "ahoy"})
    expect(page.locator(".mine .emote-pop")).to_be_visible()
    assert page.evaluate("window.__notes") == notes + 1

    page.click("#soundBtn")  # off, with no tick
    expect(page.locator("#soundBtn")).to_have_attribute("aria-pressed", "false")
    assert page.evaluate("window.__notes") == notes + 1
    friend.emote("gg")
    expect(page.locator(".theirs .emote-pop")).to_have_attribute("data-emote", "gg")
    fake.broadcast({"t": "emote", "by": 0, "id": "gg"})
    expect(page.locator(".mine .emote-pop")).to_have_attribute("data-emote", "gg")
    assert page.evaluate("window.__notes") == notes + 1
    assert errors == []


def test_nothing_of_emotes_shows_against_the_computer(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    open_fog(page, site_url, fake)
    page.evaluate("window.__fog.think(0)")
    page.click("#newBtn")
    expect(html(page)).to_have_attribute("data-session", "solo")
    expect(page.locator("#emotes")).to_be_hidden()
    ready(page)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(page.locator("#emotes")).to_be_hidden()
    expect(page.locator(".emote-pop")).to_have_count(0)
    assert emotes(page)["reach"] is False
    page.click("#menuBtn")
    expect(page.locator("#pause")).to_be_visible()
    expect(page.locator("#soundSwitch2")).to_be_visible()
    expect(page.locator("#emoteSwitch")).to_be_hidden()
    assert fake.messages("emote") == []
    assert errors == []


def test_a_rooms_emotes_dont_follow_you_out_of_it(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    friend = arranging(page, site_url, fake)
    friend.emote("laugh")
    send(page, "ahoy")
    expect(page.locator("#friendEmote .emote-pop")).to_have_count(1)
    expect(page.locator(".mine .emote-pop")).to_have_count(1)

    page.click("#menuBtn")
    page.click("#leaveBtn")
    expect(html(page)).to_have_attribute("data-session", "none")
    assert showing(page) == 0
    expect(page.locator("#emotes")).to_be_hidden()
    expect(page.locator("#emoteSays")).to_have_text("")

    # Then a game against the computer: no button, and nothing left of the room's.
    page.evaluate("window.__fog.think(0)")
    page.click("#newBtn")
    expect(html(page)).to_have_attribute("data-session", "solo")
    expect(page.locator("#emotes")).to_be_hidden()
    expect(page.locator(".emote-pop")).to_have_count(0)
    assert errors == []


def test_with_rooms_switched_off_there_are_no_emotes(page: Page, site_url, errors):
    without_worker(page, site_url, "fogbound")
    page.goto(f"{site_url}/fogbound#debug")
    expect(page.locator("#friends")).to_be_hidden()
    expect(page.locator("#emotes")).to_be_hidden()
    page.evaluate("window.__fog.think(0)")
    page.click("#newBtn")
    ready(page)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(page.locator("#emotes")).to_be_hidden()
    page.click("#menuBtn")
    expect(page.locator("#emoteSwitch")).to_be_hidden()
    assert errors == []
