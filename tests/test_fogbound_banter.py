"""Fogbound's admirals in a battle: both faces by the buttons, how they move, and what they say.

Once a battle begins, both admirals stand by the buttons as their portraits
(js/fogbound/admirals.js): each moves in a way of its own while it stands
there, talks while its speech bubble is up, and has a line of its own for a
hit, a ship sunk and a fleet lost, on either side.

#debug's hooks for it: __fog.faces() is how each stands (who, which standing
moves are showing, the mouth's shape, how often it's been painted, whether
they move at all); __fog.says() the line that's up; __fog.banter({ chat,
speech, lead, pace }) the chance a hit gets a line, how long one stays up,
the beat before it and how long faces wait between moves; __fog.say(side,
moment, index) has one say a line now; __fog.lines(id) is all an admiral can
say; __fog.cast(mine, theirs) changes who commands each fleet; __fog.spoke()
is the last line voiced and __fog.voices() how loud each voice is.

They stand the same way on the menu and in the list they're chosen from. In
#debug those are still, as their art, until banter({ gallery: true }) asks,
so tests that compare portraits needn't mind them; faces().gallery says how
they stand: whether the menu's (mine) and the sheet's (pick, list) are moving.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from fake_fogbound_room import ADMIRALS, COLUMNS, ROWS, FakeFogboundRoom, squares
from page_changes import repeated_no_op_writes
from test_fogbound import PHONE, STATE, enemy, fire, html, mine, pause_clock, set_sail, state, theirs
from test_fogbound_admirals import VAINGLORY_DAY, command_as, picture
from test_fogbound_rooms import open_fog, ready, start_room

MOMENTS = ("hit", "struck", "sink", "lost", "win", "lose")
LANDSCAPE = pytest.mark.browser_context_args(has_touch=True, is_mobile=True, viewport={"width": 667, "height": 375})


def banter(page: Page, **how) -> None:
    """Sets how the admirals talk: chat, speech, lead and pace (see the top of this file)."""
    page.evaluate("how => window.__fog.banter(how)", how)


def says(page: Page) -> dict | None:
    return page.evaluate("window.__fog.says()")


def faces(page: Page) -> dict:
    return page.evaluate("window.__fog.faces()")


def lines(page: Page, admiral: str) -> dict:
    return page.evaluate("id => window.__fog.lines(id)", admiral)


def begin(page: Page, site_url: str, you: str = "kettle", them: str = "ironjaw", **how) -> None:
    """A battle against the computer, yours to fire first: you command as `you`, it as `them`."""
    command_as(page, you)
    page.goto(f"{site_url}/fogbound#debug")
    page.evaluate("them => { window.__fog.think(0); window.__fog.foe(them); }", them)
    if how:
        banter(page, **how)
    page.click("#newBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    set_sail(page)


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


def at_rest(page: Page, selector: str) -> None:
    """Waits for whatever is moving on an element to finish, so what's measured is at rest."""
    page.locator(selector).evaluate("el => Promise.all(el.getAnimations().map((a) => a.finished))")


def hide_tab(page: Page, hidden: bool) -> None:
    page.evaluate(
        """hidden => {
          Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
          document.dispatchEvent(new Event('visibilitychange'));
        }""",
        hidden,
    )


@PHONE
def test_both_admirals_stand_by_the_buttons_through_a_battle(page: Page, site_url, errors):
    page.emulate_media(reduced_motion="reduce")  # still, so what's measured and compared is at rest
    command_as(page, "kettle")
    page.goto(f"{site_url}/fogbound#debug")
    page.evaluate("window.__fog.think(0); window.__fog.foe('ironjaw')")
    page.click("#admiralBtn")  # the list they're chosen from has every face, to compare with
    page.click("#admiralDone")
    page.click("#newBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    # Not while the fleet is arranged: there's nobody to face yet.
    expect(page.locator("#youOfficer")).to_be_hidden()
    expect(page.locator("#themOfficer")).to_be_hidden()

    set_sail(page)
    you, them = page.locator("#youFace"), page.locator("#themFace")
    expect(you).to_be_visible()
    expect(them).to_be_visible()
    expect(you).to_have_attribute("data-shows", "kettle art")
    expect(them).to_have_attribute("data-shows", "ironjaw art")
    expect(page.get_by_role("img", name="Your admiral, Odalys Kettle")).to_be_visible()
    expect(page.get_by_role("img", name="Their admiral, Mako Ironjaw of Ironreef")).to_be_visible()
    # Their portraits, as they're drawn, and theirs turned to face yours.
    assert picture(page, "#youFace") == picture(page, "#myPortrait")
    assert picture(page, "#themFace") == picture(page, '#admiralList [data-admiral="ironjaw"] canvas')
    assert you.evaluate("el => getComputedStyle(el).scale") == "none"
    assert them.evaluate("el => getComputedStyle(el).scale") == "-1 1"
    assert you.evaluate("el => getComputedStyle(el).imageRendering") == "pixelated"

    # A portrait's pixel is a whole number of the screen's: 48 across, at 48 CSS pixels.
    played_on = ("#targetBoard .grid", "#fleetBoard", "#fireBtn", "#menuBtn", "#soundBtn")
    for face in ("#youFace", "#themFace"):
        found = box(page, face)
        assert (found["width"], found["height"]) == (48, 48), face
        assert found["x"] >= 0 and found["x"] + 48 <= 375 and found["y"] >= 0 and found["y"] + 48 <= 667, (face, found)
        for selector in played_on:
            assert not overlap(found, box(page, selector)), f"{face} covers {selector}"
    assert box(page, "#themFace")["y"] < box(page, "#youFace")["y"]  # theirs by their waters, yours by your own
    # And the charts are where they were: both, and the button that fires, on the screen at once.
    fits = "document.documentElement.scrollWidth <= innerWidth && document.getElementById('app').scrollHeight <= innerHeight"
    assert page.evaluate(fits)
    for selector in ("#targetBoard", "#fleetBoard", "#fireBtn"):
        found = box(page, selector)
        assert found["y"] >= 0 and found["y"] + found["height"] <= 667, selector
    assert theirs(page, 0).bounding_box()["width"] >= 32  # as big as they were without the admirals

    # They stay for the end of it, clear of the buttons that come.
    page.evaluate("window.__fog.banter({ chat: 0 })")
    for cell in enemy(page):
        expect(html(page)).to_have_attribute("data-turn", "mine")
        theirs(page, cell).tap()
        page.locator("#fireBtn").tap()
        page.wait_for_function(f"{STATE}.outgoing[{cell}] !== 0")
    expect(html(page)).to_have_attribute("data-screen", "over")
    assert page.evaluate(fits)
    for selector in ("#youFace", "#themFace", "#againBtn", "#quitBtn"):
        found = box(page, selector)
        assert found["y"] >= 0 and found["y"] + found["height"] <= 667, selector
    for face in ("#youFace", "#themFace"):
        for selector in ("#targetBoard .grid", "#fleetBoard", "#againBtn", "#quitBtn"):
            assert not overlap(box(page, face), box(page, selector)), f"{face} covers {selector}"

    # Another game: nobody stands there while the fleet is arranged, and back they come.
    page.locator("#againBtn").tap()
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(page.locator("#youOfficer")).to_be_hidden()
    expect(page.locator("#themOfficer")).to_be_hidden()
    assert errors == []


def test_with_room_for_it_they_face_each_other_across_the_buttons(page: Page, site_url, errors):
    page.set_viewport_size({"width": 1280, "height": 800})
    page.emulate_media(reduced_motion="reduce")
    begin(page, site_url)
    you, them, button = box(page, "#youFace"), box(page, "#themFace"), box(page, "#fireBtn")
    # Twice the size, where the charts are already as big as they get.
    assert (you["width"], you["height"], them["width"], them["height"]) == (96, 96, 96, 96)
    assert theirs(page, 0).bounding_box()["width"] == 46
    assert you["x"] + you["width"] <= button["x"] and button["x"] + button["width"] <= them["x"]
    assert abs(you["y"] - them["y"]) < 1
    for face in (you, them):
        assert face["y"] >= box(page, "#fleetBoard")["y"] + box(page, "#fleetBoard")["height"]
        assert face["y"] + face["height"] <= 800
    assert page.evaluate(
        "document.documentElement.scrollWidth <= innerWidth && document.getElementById('app').scrollHeight <= innerHeight"
    )

    # A shorter window keeps the charts their size and the faces small.
    page.set_viewport_size({"width": 1280, "height": 700})
    assert box(page, "#youFace")["width"] == 48 and box(page, "#themFace")["width"] == 48
    assert theirs(page, 0).bounding_box()["width"] == pytest.approx(45, abs=0.01)
    assert page.evaluate("document.getElementById('app').scrollHeight <= innerHeight")
    assert errors == []


@PHONE
def test_they_stand_there_against_the_days_fleet_and_against_a_friend(page: Page, site_url, errors):
    # The day's fleet sails under the day's admiral.
    command_as(page, "pearl")
    page.goto(f"{site_url}/fogbound?day={VAINGLORY_DAY}#debug")
    page.locator("#dailyBtn").tap()
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(page.locator("#youFace")).to_have_attribute("data-shows", "pearl art")
    expect(page.locator("#themFace")).to_have_attribute("data-shows", "vainglory art")
    for selector in ("#youFace", "#themFace", "#targetBoard", "#huntCount", "#fireBtn"):
        found = box(page, selector)
        assert found["y"] >= 0 and found["y"] + found["height"] <= 667, selector
    assert not overlap(box(page, "#youFace"), box(page, "#huntCount"))

    # A friend, under the one they chose.
    fake = FakeFogboundRoom()
    open_fog(page, site_url, fake)
    start_room(page)
    friend = fake.friend(admiral="hollow").hello()
    expect(page.locator("#themOfficer")).to_be_hidden()  # not till the battle's on
    friend.place()
    ready(page)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(page.locator("#youFace")).to_have_attribute("data-shows", "pearl art")
    expect(page.locator("#themFace")).to_have_attribute("data-shows", "hollow art")
    expect(page.get_by_role("img", name="Their admiral, Morwen Hollow of the Hollow Deep")).to_be_visible()
    for face in ("#youFace", "#themFace"):
        for selector in ("#targetBoard .grid", "#fleetBoard", "#fireBtn", "#emoteBtn", "#roomBtn"):
            assert not overlap(box(page, face), box(page, selector)), f"{face} covers {selector}"
    assert errors == []


def test_each_stands_in_a_way_of_their_own_and_stills_when_nobodys_watching(page: Page, site_url, errors):
    # Flames and steam: two whose standing moves never stop for long.
    begin(page, site_url, you="emberhand", them="kettle", chat=0, pace=0.05)
    assert faces(page)["moving"]
    # Each face is painted again as it moves, and shows something other than its art as it does.
    still = {"you": picture(page, "#myPortrait")}  # the menu's portrait of yours, behind the battle: the art as drawn
    page.wait_for_function("() => { const f = window.__fog.faces(); return f.you.painted > 4 && f.them.painted > 4; }")
    page.wait_for_function("art => document.getElementById('youFace').toDataURL() !== art", arg=still["you"])
    page.wait_for_function("() => window.__fog.faces().you.moves.some(Boolean)")
    page.wait_for_function("() => window.__fog.faces().them.moves.some(Boolean)")
    assert not faces(page)["you"]["talking"] and faces(page)["you"]["mouth"] == 0
    # Moving, they write nothing to the page that was there already.
    assert repeated_no_op_writes(page, seconds=1) == {}

    # With motion reduced each is its portrait, once the page has heard of it, and stays it. A face is its
    # portrait between moves too, so wait for the moves to be put away, not for how it looks.
    page.emulate_media(reduced_motion="reduce")
    page.wait_for_function(
        "() => { const f = window.__fog.faces(); return !f.you.moves.length && !f.them.moves.length; }"
    )
    before = faces(page)
    assert not before["moving"]
    assert picture(page, "#youFace") == still["you"]
    assert repeated_no_op_writes(page, seconds=1) == {}
    assert faces(page) == before
    assert picture(page, "#youFace") == still["you"]

    # Moving again, until nobody's looking at the tab.
    page.emulate_media(reduced_motion="no-preference")
    page.wait_for_function("art => document.getElementById('youFace').toDataURL() !== art", arg=still["you"])
    hide_tab(page, True)
    assert not faces(page)["moving"]
    assert picture(page, "#youFace") == still["you"]
    before = faces(page)
    page.wait_for_timeout(300)
    assert faces(page) == before
    hide_tab(page, False)
    page.wait_for_function("art => document.getElementById('youFace').toDataURL() !== art", arg=still["you"])
    assert errors == []


def test_they_stand_on_the_menu_and_in_the_list_theyre_chosen_from(page: Page, site_url, errors):
    command_as(page, "emberhand")
    page.goto(f"{site_url}/fogbound#debug")

    def gallery() -> dict:
        return faces(page)["gallery"]

    def in_the_list() -> list[str]:
        return page.locator("#admiralList canvas").evaluate_all("canvases => canvases.map((c) => c.toDataURL())")

    moving = "art => document.getElementById('myPortrait').toDataURL() !== art"
    # Until a test asks, in #debug, they're their portraits.
    art = picture(page, "#myPortrait")
    assert not gallery()["menu"] and gallery()["mine"]["moves"] == []
    page.click("#admiralBtn")
    drawn = in_the_list()  # every one of the twenty, as drawn
    assert len(set(drawn)) == len(ADMIRALS) and picture(page, "#pickPortrait") == art
    page.click("#admiralDone")

    # On the menu, yours stands as they do in a battle.
    banter(page, gallery=True, pace=0.05)
    assert gallery()["menu"] and not gallery()["picker"]
    page.wait_for_function(moving, arg=art)
    page.wait_for_function("() => window.__fog.faces().gallery.mine.painted > 3")

    # Open the list: every face in it stands, and the one that's picked, each to a clock of its own.
    page.click("#admiralBtn")
    expect(html(page)).to_have_attribute("data-overlay", "admiral")
    assert gallery()["picker"] and not gallery()["menu"]
    assert [face["id"] for face in gallery()["list"]] == list(ADMIRALS) and gallery()["pick"]["id"] == "emberhand"
    page.wait_for_function(
        "() => { const g = window.__fog.faces().gallery; return g.pick.painted > 3 && g.list.every((face) => face.painted > 3); }"
    )
    page.wait_for_function(
        "drawn => [...document.querySelectorAll('#admiralList canvas')].some((c, i) => c.toDataURL() !== drawn[i])",
        arg=drawn,
    )
    # Not in step: at some moment some of them are mid-move while others stand as they're drawn.
    page.wait_for_function(
        """() => {
          const on = window.__fog.faces().gallery.list.map((face) => face.moves.some(Boolean));
          return on.some(Boolean) && on.some((moving) => !moving);
        }"""
    )
    assert all(not face["talking"] and face["mouth"] == 0 for face in gallery()["list"])  # nobody talks here
    # The menu's own, behind the sheet, has gone back to its portrait and stays it.
    assert picture(page, "#myPortrait") == art
    # Twenty faces moving write nothing to the page that was there already.
    assert repeated_no_op_writes(page, seconds=1) == {}

    # The list works as it did while they move: a tap picks, the arrows walk it, Enter picks.
    kettle = page.get_by_role("button", name="Odalys Kettle of Kettlecombe")
    kettle.click()
    expect(kettle).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#admiral [aria-pressed='true']")).to_have_count(1)
    expect(page.locator("#pickName")).to_have_text("Odalys Kettle")
    expect(page.locator("#pickPortrait")).to_have_attribute("data-shows", "kettle art")
    page.wait_for_function(
        "() => { const pick = window.__fog.faces().gallery.pick; return pick.id === 'kettle' && pick.moves.some(Boolean); }"
    )
    page.keyboard.press("ArrowRight")
    assert page.evaluate("document.activeElement.dataset.admiral") == ADMIRALS[ADMIRALS.index("kettle") + 1]
    page.keyboard.press("Enter")
    expect(page.locator("#pickName")).to_have_text("Tibbs Mackerel")
    kettle.click()

    # Shut, nothing ticks behind it: each is its portrait again, and none is painted while it's shut.
    page.click("#admiralDone")
    expect(html(page)).to_have_attribute("data-overlay", "none")
    assert not gallery()["picker"] and gallery()["menu"]
    assert in_the_list() == drawn
    shut = gallery()
    assert all(face["moves"] == [] for face in shut["list"]) and shut["pick"]["moves"] == []
    page.wait_for_function(
        "art => document.getElementById('myPortrait').toDataURL() !== art", arg=drawn[ADMIRALS.index("kettle")]
    )
    after = gallery()  # the menu's has moved meanwhile; the sheet's haven't been touched
    assert [face["painted"] for face in after["list"]] == [face["painted"] for face in shut["list"]]
    assert after["pick"]["painted"] == shut["pick"]["painted"]

    # With motion reduced nobody moves, on the menu or in the list; nor in a tab nobody's looking at.
    page.emulate_media(reduced_motion="reduce")
    page.wait_for_function(
        "art => document.getElementById('myPortrait').toDataURL() === art", arg=drawn[ADMIRALS.index("kettle")]
    )
    assert not gallery()["menu"]
    page.click("#admiralBtn")
    assert not gallery()["picker"] and in_the_list() == drawn
    still = gallery()
    assert repeated_no_op_writes(page, seconds=1) == {}
    assert gallery() == still and in_the_list() == drawn
    page.emulate_media(reduced_motion="no-preference")
    page.wait_for_function(
        "drawn => [...document.querySelectorAll('#admiralList canvas')].some((c, i) => c.toDataURL() !== drawn[i])",
        arg=drawn,
    )
    hide_tab(page, True)
    assert not gallery()["picker"] and in_the_list() == drawn
    hide_tab(page, False)
    assert gallery()["picker"]
    assert errors == []


def test_a_line_comes_when_the_shot_lands_and_goes_by_itself(page: Page, site_url, errors):
    begin(page, site_url, you="kettle", them="ironjaw", chat=1, speech=900)
    hull = enemy(page)
    page.evaluate("window.__fog.flight(400)")
    expect(html(page)).to_have_attribute("data-speech", "none")
    expect(page.locator("#youSpeech")).to_be_hidden()
    expect(page.locator("#themSpeech")).to_be_hidden()
    pause_clock(page)

    # Yours is in the air: nobody says a word until it lands.
    theirs(page, hull[0]).click()
    expect(html(page)).to_have_attribute("data-flight", "out")
    page.clock.run_for(399)
    expect(html(page)).to_have_attribute("data-speech", "none")
    assert says(page) is None
    page.clock.run_for(1)
    expect(theirs(page, hull[0])).to_have_class("cell hit fresh")

    # It lands, and one of them speaks: whoever didn't speak last, so yours crows about the hit.
    expect(html(page)).to_have_attribute("data-speech", "you")
    said = says(page)
    assert said["by"] == "you" and said["admiral"] == "kettle" and said["moment"] == "hit" and said["then"] is None
    assert said["text"] in lines(page, "kettle")["hit"]
    bubble = page.locator("#youSpeech")
    expect(bubble).to_be_visible()
    expect(bubble).to_have_text(said["text"])
    expect(page.locator("#themSpeech")).to_be_hidden()
    assert faces(page)["you"]["talking"] and not faces(page)["them"]["talking"]
    # It takes no taps, and screen readers hear it once: from the status under the shot's own, not the bubble.
    assert bubble.evaluate("el => getComputedStyle(el).pointerEvents") == "none"
    expect(bubble).to_have_attribute("aria-hidden", "true")
    expect(page.locator("#banterSays")).to_have_text(f"Odalys Kettle: {said['text']}")
    expect(page.locator("#banterSays")).to_have_attribute("aria-live", "polite")
    expect(page.locator("#says")).to_contain_text("a hit!")
    assert (
        page.get_by_text(said["text"], exact=True).count() == 1
        and page.get_by_text(f"Odalys Kettle: {said['text']}").count() == 1
    )
    assert box(page, "#banterSays")["width"] <= 2  # said, not shown

    # Their answer waited its turn behind the shot, not behind the talk: it's in the air while she's still talking.
    expect(html(page)).to_have_attribute("data-flight", "in")
    # Her mouth moves while the bubble's up.
    mouths = set()
    for _ in range(8):
        page.clock.run_for(100)
        mouths.add(faces(page)["you"]["mouth"])
    assert len(mouths) > 1, mouths
    expect(html(page)).to_have_attribute("data-speech", "you")
    # And the line goes by itself, her mouth as it's drawn.
    page.clock.run_for(100)
    expect(html(page)).to_have_attribute("data-speech", "none")
    expect(bubble).to_be_hidden()
    assert says(page) is None
    assert faces(page)["you"]["mouth"] == 0 and not faces(page)["you"]["talking"]
    assert errors == []


def test_misses_say_nothing_and_they_take_turns_over_the_hits(page: Page, site_url, errors):
    begin(page, site_url, you="vane", them="pomfret", chat=1, speech=60_000)
    hull = enemy(page)
    water = [cell for cell in range(100) if cell not in hull]
    page.evaluate(
        "cells => window.__fog.script(cells)", [99, 98, 97, 0]
    )  # the computer misses three times, then hits A1

    # Open water: not a word, from either.
    fire(page, water[0])
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert says(page) is None
    expect(html(page)).to_have_attribute("data-speech", "none")

    # A hit of yours. Theirs spoke last (nobody has yet, and it starts with you), so you crow.
    fire(page, hull[0])
    expect(html(page)).to_have_attribute("data-speech", "you")
    first = says(page)
    assert first["moment"] == "hit" and first["text"] in lines(page, "vane")["hit"]
    # A hit doesn't cut in on someone talking: the next one passes unremarked.
    fire(page, hull[1])
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert says(page) == first

    # Once it's quiet, their hit on you: you spoke last, so it's theirs to crow.
    banter(page, speech=0)
    page.evaluate("window.__fog.say('you', 'hit', 0)")
    expect(html(page)).to_have_attribute("data-speech", "none")
    banter(page, speech=60_000)
    fire(page, water[1])  # they answer with their hit, on A1
    expect(mine(page, 0)).to_have_class("cell ship hit fresh")
    expect(html(page)).to_have_attribute("data-speech", "them")
    theirs_said = says(page)
    assert theirs_said["by"] == "them" and theirs_said["admiral"] == "pomfret" and theirs_said["moment"] == "hit"
    assert theirs_said["text"] in lines(page, "pomfret")["hit"]
    expect(page.locator("#themSpeech")).to_have_text(theirs_said["text"])
    expect(page.locator("#youSpeech")).to_be_hidden()
    expect(page.locator("#banterSays")).to_have_text(f"Osric Pomfret: {theirs_said['text']}")

    # With no chance of a word, a hit gets none.
    banter(page, speech=0)
    page.evaluate("window.__fog.say('them', 'hit', 0)")
    expect(html(page)).to_have_attribute("data-speech", "none")
    banter(page, chat=0, speech=60_000)
    fire(page, hull[2])
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert says(page) is None
    assert errors == []


def test_a_ship_going_down_always_gets_a_word_from_one_side_then_the_other(page: Page, site_url, errors):
    begin(page, site_url, you="mackerel", them="plumduff", chat=0, speech=60_000)
    hull = enemy(page)
    sizes = (5, 4, 3, 3, 2)
    ships = [hull[sum(sizes[:i]) : sum(sizes[: i + 1])] for i in range(5)]
    page.evaluate("cells => window.__fog.script(cells)", [50 + i for i in range(40)])  # the computer finds nothing

    # Hits alone bring nothing here, but the hit that sinks one does: yours crows first.
    for cell in ships[4]:
        fire(page, cell)
    expect(html(page)).to_have_attribute("data-speech", "you")
    assert says(page)["moment"] == "sink" and says(page)["text"] in lines(page, "mackerel")["sink"]

    # The next to go down cuts in on that, and it's the other's turn: theirs, on losing it.
    for cell in ships[3]:
        fire(page, cell)
    expect(html(page)).to_have_attribute("data-speech", "them")
    assert says(page)["moment"] == "lost" and says(page)["text"] in lines(page, "plumduff")["lost"]
    expect(page.locator("#youSpeech")).to_be_hidden()
    expect(page.locator("#themSpeech")).to_have_text(says(page)["text"])

    # No two lines for a moment are the same until all of them have been said.
    told = set()
    for _ in range(3):
        page.evaluate("window.__fog.say('them', 'lost')")
        told.add(says(page)["text"])
    assert len(told | {says(page)["text"]}) >= 2 and told <= set(lines(page, "plumduff")["lost"])
    assert errors == []


def test_the_last_ship_has_them_both_speak_the_winner_first(page: Page, site_url, errors):
    begin(page, site_url, you="barnacle", them="frostlantern", chat=0, speech=1500)
    hull = enemy(page)
    page.evaluate("cells => window.__fog.script(cells)", [50 + i for i in range(40)])
    for cell in hull[:-1]:
        fire(page, cell)
    banter(page, speech=0)
    page.evaluate("window.__fog.say('you', 'hit', 0)")  # whatever was being said about the last ship sunk is done
    expect(html(page)).to_have_attribute("data-speech", "none")
    banter(page, speech=1500)
    fire(page, hull[-1])

    # You sank their fleet: yours crows, with theirs to follow.
    expect(html(page)).to_have_attribute("data-speech", "you")
    won = says(page)
    assert won["moment"] == "win" and won["then"] == "lose" and won["text"] in lines(page, "barnacle")["win"]
    # Then theirs, on losing it, by which time the result is up.
    expect(html(page)).to_have_attribute("data-speech", "them")
    lost = says(page)
    assert lost["by"] == "them" and lost["moment"] == "lose" and lost["then"] is None
    assert lost["text"] in lines(page, "frostlantern")["lose"]
    expect(html(page)).to_have_attribute("data-screen", "over")
    expect(page.locator("#themSpeech")).to_have_text(lost["text"])
    # And then it's quiet.
    expect(html(page)).to_have_attribute("data-speech", "none")
    expect(page.locator("#themSpeech")).to_be_hidden()

    # Another game starts with nobody talking.
    page.evaluate("window.__fog.say('you', 'win', 0)")
    page.click("#againBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(html(page)).to_have_attribute("data-speech", "none")
    expect(page.locator("#banterSays")).to_be_empty()
    assert errors == []


def test_when_your_fleet_is_sunk_theirs_crows_and_yours_takes_it(page: Page, site_url, errors):
    begin(page, site_url, you="brackish", them="maelstrom", chat=0, speech=2500)
    page.evaluate("cells => window.__fog.script(cells)", squares(ROWS))  # the computer knows where every ship is
    water = [cell for cell in range(100) if cell not in enemy(page)]
    for cell in water[:17]:
        if state(page)["phase"] != "playing":
            break
        fire(page, cell)
    expect(html(page)).to_have_attribute("data-screen", "over")
    expect(page.locator("#turnTag")).to_have_text("You lost")
    # Theirs, on winning, has been said or is being; then yours, on losing; then it's quiet.
    expect(page.locator("#themSpeech")).not_to_be_empty()
    assert page.locator("#themSpeech").text_content() in lines(page, "maelstrom")["win"]
    expect(html(page)).to_have_attribute("data-speech", "you")
    lost = says(page)
    assert lost["by"] == "you" and lost["moment"] == "lose" and lost["text"] in lines(page, "brackish")["lose"]
    expect(page.locator("#youSpeech")).to_have_text(lost["text"])
    expect(html(page)).to_have_attribute("data-speech", "none")
    assert errors == []


def test_a_line_isnt_cut_short_by_the_one_before_its_time_running_out(page: Page, site_url, errors):
    begin(page, site_url, chat=0, speech=600)
    pause_clock(page)
    page.evaluate("window.__fog.say('you', 'hit', 0)")
    expect(html(page)).to_have_attribute("data-speech", "you")
    page.clock.run_for(500)
    # Theirs cuts in, a moment before yours was due to go.
    page.evaluate("window.__fog.say('them', 'sink', 1)")
    expect(html(page)).to_have_attribute("data-speech", "them")
    page.clock.run_for(100)  # your line's time is up: it's not your line any more
    expect(html(page)).to_have_attribute("data-speech", "them")
    expect(page.locator("#themSpeech")).to_be_visible()
    page.clock.run_for(499)
    expect(html(page)).to_have_attribute("data-speech", "them")
    page.clock.run_for(1)
    expect(html(page)).to_have_attribute("data-speech", "none")

    # And a line that's up when the game is left goes with it, its time coming to nothing.
    page.evaluate("window.__fog.say('you', 'sink', 0)")
    expect(page.locator("#youSpeech")).to_be_visible()
    page.keyboard.press("Escape")
    page.click("#leaveBtn")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(html(page)).to_have_attribute("data-speech", "none")
    expect(page.locator("#youSpeech")).to_be_hidden()
    expect(page.locator("#banterSays")).to_be_empty()
    page.clock.run_for(5000)
    expect(html(page)).to_have_attribute("data-speech", "none")
    assert errors == []


FITS = """([ids, moments]) => {
  // Every line of every admiral, from both sides: where its bubble is, against what's played on.
  const box = (el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, right: r.right, bottom: r.bottom, w: r.width, h: r.height }; };
  const over = (a, b) => a.w > 0 && b.w > 0 && a.x < b.right && b.x < a.right && a.y < b.bottom && b.y < a.bottom;
  const played = ['#targetBoard .grid', '#fleetBoard', '#fireBtn', '#againBtn', '#quitBtn', '#lbBtn', '#menuBtn', '#soundBtn', '#youFace', '#themFace', '#says']
    .map((selector) => [selector, document.querySelector(selector)]).filter(([, el]) => el && el.getClientRects().length);
  const wrong = [];
  let lines = 0, tallest = 0;
  for (const id of ids) {
    window.__fog.cast(id, id);
    const says = window.__fog.lines(id);
    for (const side of ['you', 'them']) for (const moment of moments) says[moment].forEach((text, index) => {
      window.__fog.say(side, moment, index);
      const bubble = document.getElementById(`${side}Speech`);
      const at = box(bubble);
      lines += 1;
      tallest = Math.max(tallest, at.h);
      if (bubble.hidden || bubble.textContent !== text) wrong.push(`${id} ${side}: "${text}" isn't showing`);
      if (at.x < 0 || at.right > innerWidth || at.y < 0 || at.bottom > innerHeight) wrong.push(`${id} ${side}: "${text}" runs off the screen`);
      for (const [selector, el] of played) if (over(at, box(el))) wrong.push(`${id} ${side}: "${text}" covers ${selector}`);
    });
  }
  return { wrong, lines, tallest };
}"""


def every_line_fits(page: Page) -> dict:
    found = page.evaluate(FITS, [list(ADMIRALS), list(MOMENTS)])
    assert found["wrong"] == [], found["wrong"][:6]
    assert found["lines"] == len(ADMIRALS) * 2 * len(MOMENTS) * 3
    return found


@PHONE
def test_on_a_phone_every_line_fits_and_covers_nothing_thats_played_on(page: Page, site_url, errors):
    page.emulate_media(reduced_motion="reduce")  # the bubbles still show, without the pop: at rest when measured
    begin(page, site_url, chat=0, speech=600_000)
    # Their waters, the squares being aimed at, are never under a bubble; nor are yours, the buttons or the faces.
    every_line_fits(page)
    assert page.evaluate(
        "document.documentElement.scrollWidth <= innerWidth && document.getElementById('app').scrollHeight <= innerHeight"
    )
    # A tap where a bubble is still reaches the game: it takes none itself.
    page.evaluate("window.__fog.cast('pomfret', 'pomfret'); window.__fog.say('them', 'lost', 0)")
    bubble = box(page, "#themSpeech")
    under = page.evaluate(
        "([x, y]) => document.elementFromPoint(x, y).id",
        [bubble["x"] + bubble["width"] / 2, bubble["y"] + bubble["height"] / 2],
    )
    assert under != "themSpeech"
    # It's open water that's aimed at: a tap on a square already aimed at fires, which the shots below don't expect.
    fleet = enemy(page)
    sea = next(cell for cell in range(44, 100) if cell not in fleet)
    theirs(page, sea).tap()
    expect(theirs(page, sea)).to_have_class("cell aim")

    # Nor once the game's over, with the buttons two deep.
    for cell in fleet:
        expect(html(page)).to_have_attribute("data-turn", "mine")
        theirs(page, cell).tap()
        page.locator("#fireBtn").tap()
        page.wait_for_function(f"{STATE}.outgoing[{cell}] !== 0")
    expect(html(page)).to_have_attribute("data-screen", "over")
    every_line_fits(page)
    assert errors == []


@pytest.mark.parametrize("size", [(1280, 800), (1024, 700), (760, 1000)])
def test_on_a_wide_screen_every_line_fits_beside_its_admiral(page: Page, site_url, errors, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.emulate_media(reduced_motion="reduce")
    begin(page, site_url, chat=0, speech=600_000)
    every_line_fits(page)
    # Each talks out over the room under their own chart: yours to the left of you, theirs to the right of them.
    page.evaluate("window.__fog.say('you', 'hit', 0)")
    assert box(page, "#youSpeech")["x"] + box(page, "#youSpeech")["width"] <= box(page, "#youFace")["x"]
    page.evaluate("window.__fog.say('them', 'hit', 0)")
    assert box(page, "#themSpeech")["x"] >= box(page, "#themFace")["x"] + box(page, "#themFace")["width"]
    assert page.evaluate(
        "document.documentElement.scrollWidth <= innerWidth && document.getElementById('app').scrollHeight <= innerHeight"
    )
    for cell in enemy(page):
        fire(page, cell)
    expect(html(page)).to_have_attribute("data-screen", "over")
    every_line_fits(page)
    assert errors == []


@LANDSCAPE
def test_a_phone_on_its_side_has_them_too(page: Page, site_url, errors):
    page.emulate_media(reduced_motion="reduce")
    begin(page, site_url, chat=0, speech=600_000)
    for selector in ("#youFace", "#themFace", "#fireBtn"):
        found = box(page, selector)
        assert found["x"] >= 0 and found["x"] + found["width"] <= 667, selector
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    # The longest thing anyone says stays on the screen and off the buttons and the faces.
    for side in ("you", "them"):
        page.evaluate("side => { window.__fog.cast('pomfret', 'pomfret'); window.__fog.say(side, 'lost', 0); }", side)
        bubble = box(page, f"#{side}Speech")
        assert bubble["x"] >= 0 and bubble["x"] + bubble["width"] <= 667, (side, bubble)
        for selector in ("#fireBtn", "#youFace", "#themFace"):
            assert not overlap(bubble, box(page, selector)), f"{side}'s bubble covers {selector}"
    assert errors == []


def test_with_a_friend_each_page_picks_the_lines_and_nothing_new_crosses_the_wire(page: Page, site_url, errors):
    command_as(page, "seaglass")
    fake = FakeFogboundRoom()
    open_fog(page, site_url, fake)
    banter(page, chat=1, speech=60_000)
    start_room(page)
    friend = fake.friend(admiral="gullwright").hello()
    friend.place()
    ready(page)
    expect(html(page)).to_have_attribute("data-screen", "battle")
    hull = squares(COLUMNS)

    # Your hit on your friend's fleet: one of you has something to say about it.
    fire(page, hull[0])
    expect(html(page)).to_have_attribute("data-speech", "you")
    assert says(page)["text"] in lines(page, "seaglass")["hit"]
    # Their hit on yours, once that's said: it's their admiral's turn, in their admiral's words.
    banter(page, speech=0)
    page.evaluate("window.__fog.say('you', 'hit', 0)")
    expect(html(page)).to_have_attribute("data-speech", "none")
    banter(page, speech=60_000)
    friend.fire(0)
    expect(mine(page, 0)).to_have_class("cell ship hit fresh")
    expect(html(page)).to_have_attribute("data-speech", "them")
    assert says(page)["admiral"] == "gullwright" and says(page)["text"] in lines(page, "gullwright")["hit"]
    expect(page.locator("#themSpeech")).to_have_text(says(page)["text"])

    # All the page ever sent the room is what it sent before there was any talk: no line, no word of one.
    assert {message["t"] for message in fake.received} == {"hello", "place", "fire"}
    for message in fake.received:
        assert set(message) <= {"t", "token", "admiral", "ships", "cell"}, message
    # The bubbles are clear of the emotes' button and of where an emote pops up.
    friend.emote("laugh")
    expect(page.locator(".theirs .emote-pop")).to_be_visible()
    for selector in ("#emoteBtn", ".theirs .emote-pop", "#roomBtn"):
        assert not overlap(box(page, "#themSpeech"), box(page, selector)), selector

    # A friend who leaves takes their admiral along, mid-sentence or not.
    friend.leave()
    expect(html(page)).to_have_attribute("data-screen", "over")
    expect(page.locator("#themOfficer")).to_be_hidden()
    expect(html(page)).to_have_attribute("data-speech", "none")
    expect(page.locator("#youOfficer")).to_be_visible()
    assert errors == []


def test_a_line_is_voiced_in_blips_under_the_sound_switch(page: Page, site_url, errors):
    begin(page, site_url, you="gup", them="rustbeard", chat=0, speech=60_000)
    assert page.evaluate("window.__fog.spoke()") is None
    # The taps that set sail woke the sound: a line is voiced as its admiral's voice, a blip a letter.
    page.evaluate("window.__fog.say('them', 'hit', 0)")
    text = says(page)["text"]
    page.wait_for_function("() => window.__fog.spoke() !== null")
    spoke = page.evaluate("window.__fog.spoke()")
    assert spoke["text"] == text == "HA! FULL STEAM!"
    assert spoke["voice"] == [320, "square", 52]
    assert spoke["blips"] == sum(1 for letter in text if letter.isalnum()) == 11
    page.evaluate("window.__fog.say('you', 'hit', 1)")
    assert page.evaluate("window.__fog.spoke()") == {"voice": [480, "sine", 90], "text": "Blub blub!", "blips": 8}

    # With Sound off, the bubble comes without a sound, and one that's up carries on in silence.
    page.keyboard.press("Escape")
    page.click("#soundSwitch2")
    page.click("#resumeBtn")
    expect(html(page)).to_have_attribute("data-speech", "you")
    page.evaluate("window.__fog.say('them', 'sink', 0)")
    expect(page.locator("#themSpeech")).to_have_text("SCRAP! GOOD SCRAP!")
    assert page.evaluate("window.__fog.spoke()")["text"] == "Blub blub!"
    assert errors == []


def test_every_voice_carries_on_a_phone_speaker_and_sits_under_the_guns(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    sounds = page.evaluate("window.__fog.sounds()")
    voices = page.evaluate("window.__fog.voices()")
    assert set(voices) == set(ADMIRALS)
    for admiral, voice in voices.items():
        # Heard: about as loud as the tick of a ship being moved, on a small speaker too.
        assert voice["loud"] > sounds["tick"]["loud"] * 0.7, (admiral, voice)
        assert voice["small"] > voice["loud"] * 0.6, (admiral, voice)
        # And never in the way of a shot: well under a hit, and a long way under a sinking.
        assert voice["loud"] < sounds["hit"]["loud"] * 0.3, (admiral, voice)
        assert voice["peak"] < 0.5, (admiral, voice)
        assert 0.2 < voice["secs"] < 5, (admiral, voice)
    # No two alike: who's talking can be told with eyes shut.
    assert len({round(voice["loud"], 4) for voice in voices.values()}) > 10
    assert errors == []


def test_talk_doesnt_keep_rewriting_the_page(page: Page, site_url, errors):
    begin(page, site_url, chat=1, speech=1200)
    hull = enemy(page)
    page.evaluate("cells => window.__fog.script(cells)", [50, 51])
    fire(page, hull[0])
    expect(html(page)).to_have_attribute("data-speech", "you")
    # A bubble up, a mouth moving, and then neither: nothing is set to what it already was.
    assert repeated_no_op_writes(page, seconds=2) == {}
    expect(html(page)).to_have_attribute("data-speech", "none")
    assert errors == []
