"""Fogbound's admirals: choosing yours, and the two facing each other as a battle begins.

Every fleet sails under an admiral (js/fogbound/admirals.js): yours is chosen
on the menu, the computer's is drawn for each battle, a day's fleet has the
day's, and a friend's is their own.

In #debug the two don't stop to face each other unless a test asks:
__fog.versus(ms, leave) is how long they do and how long they take to part
(0: they don't), and __fog.foe(id) is who commands the computer's next fleet.
state().versus is that moment's state, and state().admirals who's who.
"""

from __future__ import annotations

import json

from playwright.sync_api import Locator, Page, expect

from fake_fogbound_room import ADMIRALS, COLUMNS, ROWS, FakeFogboundRoom
from fake_leaderboard import API
from page_changes import repeated_no_op_writes
from test_fogbound import PHONE, STATE, enemy, fire, html, set_sail, state, stored, theirs

# Two days whose fleets sail under different admirals (fogDailyAdmiral).
VAINGLORY_DAY, VANE_DAY = "2026-12-07", "2026-12-06"


def command_as(page: Page, admiral: str) -> None:
    """Has the page open with this admiral already chosen."""
    prefs = json.dumps({"admiral": admiral})
    page.add_init_script(f"try {{ localStorage.setItem('fogbound.prefs', {json.dumps(prefs)}); }} catch {{}}")


def introductions(page: Page, ms: int = 60_000, leave: int = 0, foe: str | None = None) -> None:
    """Has the admirals face each other as battles begin, for `ms`, and take `leave` to part."""
    page.evaluate("([ms, leave, foe]) => { window.__fog.versus(ms, leave); window.__fog.foe(foe); }", [ms, leave, foe])


def begin(page: Page, site_url: str, foe: str | None = "ironjaw", ms: int = 60_000, leave: int = 0) -> Locator:
    """Starts a game against the computer and sets sail, to where the two admirals face each other."""
    page.goto(f"{site_url}/fogbound#debug")
    page.evaluate("window.__fog.think(0)")
    introductions(page, ms, leave, foe)
    page.click("#newBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    expect(html(page)).to_have_attribute("data-versus", "none")
    page.evaluate("ships => window.__fog.place(ships)", ROWS)
    page.click("#readyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    return page.locator("#versus")


def picture(page: Page, selector: str) -> str:
    """What a canvas shows."""
    return page.evaluate("selector => document.querySelector(selector).toDataURL()", selector)


def at_rest(page: Page) -> None:
    """Waits until the two sides and the VS have finished arriving."""
    page.evaluate(
        "() => Promise.all(document.getElementById('versus').getAnimations({ subtree: true }).map((a) => a.finished))"
    )


def test_choose_your_admiral_from_the_list(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    # Until you choose, the first of them commands your fleet.
    expect(page.locator("#myAdmiralName")).to_have_text("Brisa Vane")
    expect(page.locator("#myNation")).to_have_text("Galehaven")
    assert state(page)["admirals"] == {"you": "vane", "them": None}

    page.click("#admiralBtn")
    expect(html(page)).to_have_attribute("data-overlay", "admiral")
    sheet = page.locator("#admiral")
    expect(sheet).to_be_visible()
    choices = sheet.locator("#admiralList button")
    expect(choices).to_have_count(len(ADMIRALS))
    assert choices.evaluate_all("buttons => buttons.map((b) => b.dataset.admiral)") == list(ADMIRALS)
    expect(choices.first).to_have_attribute("aria-pressed", "true")
    expect(choices.first).to_be_focused()
    expect(page.locator("#pickName")).to_have_text("Brisa Vane")

    kojo = sheet.get_by_role("button", name="Kojo Emberhand of the Cinder Isles")
    kojo.click()
    expect(kojo).to_have_attribute("aria-pressed", "true")
    expect(sheet.locator('[aria-pressed="true"]')).to_have_count(1)
    expect(page.locator("#pickName")).to_have_text("Kojo Emberhand")
    expect(page.locator("#pickTitle")).to_have_text("The Long Fuse")
    expect(page.locator("#pickNation")).to_have_text("The Cinder Isles")
    expect(page.locator("#pickLine")).to_have_text("“Light it! Light all of it!”")
    assert picture(page, "#pickPortrait") == picture(page, '#admiralList [data-admiral="emberhand"] canvas')

    page.click("#admiralDone")
    expect(html(page)).to_have_attribute("data-overlay", "none")
    expect(sheet).to_be_hidden()
    expect(page.locator("#admiralBtn")).to_be_focused()
    expect(page.locator("#myAdmiralName")).to_have_text("Kojo Emberhand")
    expect(page.locator("#myNation")).to_have_text("The Cinder Isles")
    assert stored(page, "fogbound.prefs")["admiral"] == "emberhand"

    # The choice is kept.
    page.reload()
    expect(page.locator("#myAdmiralName")).to_have_text("Kojo Emberhand")
    assert state(page)["admirals"]["you"] == "emberhand"
    page.click("#admiralBtn")
    expect(sheet.locator('[aria-pressed="true"]')).to_have_attribute("data-admiral", "emberhand")

    # The arrows walk the list by row and column without choosing, and Enter chooses.
    def focused() -> str:
        return page.evaluate("document.activeElement.dataset.admiral")

    across = choices.evaluate_all("bs => bs.filter((b) => b.offsetTop === bs[0].offsetTop).length")
    assert across > 1 and focused() == "emberhand"
    at = ADMIRALS.index("emberhand")
    for key, step in (("ArrowDown", across), ("ArrowRight", 1), ("ArrowUp", -across), ("ArrowLeft", -1)):
        page.keyboard.press(key)
        at += step
        assert focused() == ADMIRALS[at], key
    page.keyboard.press("End")
    assert focused() == ADMIRALS[-1]
    page.keyboard.press("ArrowDown")  # nowhere further to go
    assert focused() == ADMIRALS[-1]
    page.keyboard.press("Home")
    assert focused() == ADMIRALS[0]
    expect(sheet.locator('[aria-pressed="true"]')).to_have_attribute("data-admiral", "emberhand")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    expect(sheet.locator('[aria-pressed="true"]')).to_have_attribute("data-admiral", ADMIRALS[1])
    expect(page.locator("#pickName")).to_have_text("Osric Pomfret")

    # Escape closes the list too.
    page.keyboard.press("Escape")
    expect(html(page)).to_have_attribute("data-overlay", "none")
    expect(html(page)).to_have_attribute("data-screen", "menu")
    assert errors == []


def test_every_admiral_has_a_face_and_a_flag_of_their_own(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    page.click("#admiralBtn")
    choices = page.locator("#admiralList button")
    faces = [picture(page, f'#admiralList [data-admiral="{admiral}"] canvas') for admiral in ADMIRALS]
    blank = page.evaluate(
        "() => Object.assign(document.createElement('canvas'), { width: 48, height: 48 }).toDataURL()"
    )
    assert len(set(faces)) == len(ADMIRALS) and blank not in faces

    flags, names = [], []
    for i, face in enumerate(faces):
        choices.nth(i).click()
        expect(choices.nth(i)).to_have_attribute("aria-pressed", "true")
        assert picture(page, "#pickPortrait") == face
        flags.append(picture(page, "#pickFlag"))
        names.append(page.locator("#pickName").text_content())
        # Each has something to say, and the menu's card follows the choice.
        assert len(page.locator("#pickLine").text_content().strip("“”")) > 3
        assert picture(page, "#myPortrait") == face
        assert picture(page, "#myFlag") == flags[-1]
    assert len(set(flags)) == len(ADMIRALS) and len(set(names)) == len(ADMIRALS)
    assert errors == []


def test_the_admirals_face_each_other_as_a_battle_begins(page: Page, site_url, errors):
    splash = begin(page, site_url, foe="ironjaw")
    expect(html(page)).to_have_attribute("data-versus", "showing")
    expect(splash).to_be_visible()
    expect(splash).to_be_focused()
    expect(splash).to_have_attribute(
        "aria-label", "Brisa Vane of Galehaven, against Mako Ironjaw of Ironreef. Tap to begin."
    )
    you, them = page.locator("#vsYou"), page.locator("#vsThem")
    expect(you.locator(".vs-role")).to_have_text("You")
    expect(you.locator(".vs-name")).to_have_text("Brisa Vane")
    expect(you.locator(".vs-title")).to_have_text("The Stormcrow")
    expect(you.locator(".vs-nation")).to_have_text("Galehaven")
    expect(you.locator(".vs-line")).to_have_text("“The wind's mine. You can borrow the fog.”")
    expect(them.locator(".vs-role")).to_have_text("The computer")
    expect(them.locator(".vs-name")).to_have_text("Mako Ironjaw")
    expect(them.locator(".vs-title")).to_have_text("The Reef Breaker")
    expect(them.locator(".vs-nation")).to_have_text("Ironreef")
    expect(them.locator(".vs-line")).to_have_text("“I chew hulls.”")
    assert state(page)["admirals"] == {"you": "vane", "them": "ironjaw"}

    # Each has their own face, and theirs is turned to face yours.
    assert picture(page, "#vsYou .portrait") != picture(page, "#vsThem .portrait")
    assert page.evaluate("getComputedStyle(document.querySelector('#vsThem .portrait')).scale") == "-1 1"
    assert page.evaluate("getComputedStyle(document.querySelector('#vsYou .portrait')).scale") == "none"

    # Nothing under them takes a tap or a key, and nothing is written over and over while they wait.
    assert page.evaluate("document.getElementById('app').inert")
    at_rest(page)
    assert repeated_no_op_writes(page, seconds=2) == {}
    assert state(page)["shots"] == 0

    # A tap sends them on their way, and the battle is yours to open.
    splash.click()
    expect(html(page)).to_have_attribute("data-versus", "none")
    expect(splash).to_be_hidden()
    assert not page.evaluate("document.getElementById('app').inert")
    expect(html(page)).to_have_attribute("data-turn", "mine")

    # Each chart flies its admiral's flag.
    expect(page.locator("#theirFlag")).to_be_visible()
    expect(page.locator("#theirFlag")).to_have_attribute("aria-label", "The flag of Ironreef, under Mako Ironjaw")
    assert picture(page, "#theirFlag") == picture(page, "#vsThem .flag")
    assert picture(page, "#mineFlag") == picture(page, "#vsYou .flag")
    fire(page, 99)
    assert state(page)["shots"] == 1
    assert errors == []


def test_a_key_sends_them_on_their_way_and_does_nothing_else(page: Page, site_url, errors):
    begin(page, site_url)
    expect(html(page)).to_have_attribute("data-versus", "showing")
    # Escape would open the menu, and Enter fire, were the battle under them listening.
    page.keyboard.press("Escape")
    expect(html(page)).to_have_attribute("data-versus", "none")
    expect(html(page)).to_have_attribute("data-overlay", "none")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert state(page)["shots"] == 0

    # With them gone, Escape is the battle's again.
    page.keyboard.press("Escape")
    expect(html(page)).to_have_attribute("data-overlay", "pause")
    assert errors == []


def test_they_part_on_their_own_when_their_time_is_up(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    page.evaluate(
        """() => {
          window.__seen = [];
          new MutationObserver(() => window.__seen.push(document.documentElement.dataset.versus))
            .observe(document.documentElement, { attributes: true, attributeFilter: ['data-versus'] });
        }"""
    )
    introductions(page, ms=200, leave=120, foe="pearl")
    page.click("#newBtn")
    set_sail(page)
    page.wait_for_function("window.__seen.length >= 3")
    assert page.evaluate("window.__seen") == ["showing", "leaving", "none"]
    expect(page.locator("#versus")).to_be_hidden()
    assert not page.evaluate("document.getElementById('app').inert")
    fire(page, 99)
    assert errors == []


def test_picking_a_battle_up_again_skips_the_introductions(page: Page, site_url, errors):
    splash = begin(page, site_url, foe="frostlantern")
    expect(html(page)).to_have_attribute("data-versus", "showing")
    splash.click()
    fire(page, 99)
    expect(html(page)).to_have_attribute("data-turn", "mine")

    # The battle keeps the admiral it was fought against, whoever a new one would draw.
    page.reload()
    introductions(page, foe="pearl")
    page.click("#continueBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(html(page)).to_have_attribute("data-versus", "none")
    expect(page.locator("#versus")).to_be_hidden()
    assert state(page)["admirals"]["them"] == "frostlantern"
    expect(page.locator("#theirFlag")).to_have_attribute(
        "aria-label", "The flag of the Floe League, under Yuki Frostlantern"
    )
    assert errors == []


def test_another_battle_brings_another_admiral(page: Page, site_url, errors):
    splash = begin(page, site_url, foe="ironjaw")
    splash.click()
    for cell in enemy(page):
        fire(page, cell)
    expect(html(page)).to_have_attribute("data-screen", "over")
    assert state(page)["admirals"]["them"] == "ironjaw"

    introductions(page, foe="pearl")
    page.click("#againBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    assert state(page)["admirals"]["them"] == "pearl"
    page.evaluate("ships => window.__fog.place(ships)", COLUMNS)
    page.click("#readyBtn")
    expect(html(page)).to_have_attribute("data-versus", "showing")
    expect(page.locator("#vsThem .vs-name")).to_have_text("Nerissa Pearl")
    expect(page.locator("#vsThem .vs-nation")).to_have_text("The Pearl Atolls")
    splash.click()
    expect(html(page)).to_have_attribute("data-versus", "none")
    assert errors == []


def test_the_computer_never_sails_under_your_own_admiral(page: Page, site_url, errors):
    command_as(page, "hollow")
    drawn = set()
    page.goto(f"{site_url}/fogbound#debug")
    for _ in range(8):
        page.reload()  # a fleet still being arranged isn't kept, so this is the menu again
        page.click("#newBtn")
        expect(html(page)).to_have_attribute("data-screen", "placing")
        admirals = state(page)["admirals"]
        assert admirals["you"] == "hollow"
        drawn.add(admirals["them"])
    assert drawn <= set(ADMIRALS) - {"hollow"}, drawn
    assert errors == []


def test_todays_fleet_sails_under_the_days_admiral(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound?day={VAINGLORY_DAY}#debug")
    introductions(page)
    page.click("#dailyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-versus", "showing")
    them = page.locator("#vsThem")
    expect(them.locator(".vs-role")).to_have_text("Today's fleet")
    expect(them.locator(".vs-name")).to_have_text("Ottoline Vainglory")
    expect(them.locator(".vs-nation")).to_have_text("Gildmere")
    page.locator("#versus").click()
    expect(html(page)).to_have_attribute("data-versus", "none")
    theirs(page, 0).click()
    page.wait_for_function(f"{STATE}.outgoing[0] !== 0")

    # A hunt carried on doesn't stop for them again.
    page.reload()
    introductions(page)
    page.click("#dailyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-versus", "none")
    assert state(page)["admirals"]["them"] == "vainglory"

    # Another day's fleet has another's, the same for everyone.
    page.goto(f"{site_url}/fogbound?day={VANE_DAY}#debug")
    page.click("#dailyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    assert state(page)["admirals"]["them"] == "vane"
    assert errors == []


def test_your_friend_sails_under_the_admiral_they_chose(page: Page, site_url, errors):
    command_as(page, "pearl")
    fake = FakeFogboundRoom(first=1)  # the friend fires first
    fake.route(page)
    page.goto(f"{site_url}/fogbound?rooms={API}#debug")
    introductions(page)
    page.click("#newRoomBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    page.click("#inviteDone")
    # The room is told who you command as, and nobody is across the water yet.
    assert fake.wait_for(page, "hello")[0]["admiral"] == "pearl"
    assert state(page)["admirals"] == {"you": "pearl", "them": None}
    expect(page.locator("#theirFlag")).to_be_hidden()

    friend = fake.friend(admiral="frostlantern").hello()
    friend.place()
    page.wait_for_function(f"{STATE}.admirals.them === 'frostlantern'")
    page.evaluate("ships => window.__fog.place(ships)", ROWS)
    page.click("#readyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-versus", "showing")
    expect(page.locator("#vsYou .vs-name")).to_have_text("Nerissa Pearl")
    expect(page.locator("#vsThem .vs-role")).to_have_text("Your friend")
    expect(page.locator("#vsThem .vs-name")).to_have_text("Yuki Frostlantern")

    # Their first shot waits until the two have parted.
    friend.fire(0)
    page.wait_for_function(f"{STATE}.queued === 1")
    assert state(page)["incoming"] == []
    page.locator("#versus").click()
    expect(html(page)).to_have_attribute("data-versus", "none")
    page.wait_for_function(f"{STATE}.incoming.length === 1")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    expect(page.locator("#theirFlag")).to_have_attribute(
        "aria-label", "The flag of the Floe League, under Yuki Frostlantern"
    )
    assert errors == []


def test_a_room_that_names_no_admirals_still_gives_your_friend_one(page: Page, site_url, errors):
    fake = FakeFogboundRoom(admirals=False)  # as a room from before admirals answers
    fake.route(page)
    page.goto(f"{site_url}/fogbound?rooms={API}#debug")
    page.click("#newRoomBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    page.click("#inviteDone")
    assert state(page)["admirals"] == {"you": "vane", "them": None}
    fake.friend(admiral="pearl").hello()
    # One by the room's code, the same every time, and never your own.
    page.wait_for_function(f"{STATE}.admirals.them !== null")
    others = [admiral for admiral in ADMIRALS if admiral != "vane"]
    by_code = others[sum(map(ord, fake.code)) % len(others)]
    assert state(page)["admirals"] == {"you": "vane", "them": by_code}
    assert errors == []


def test_losing_the_room_while_they_face_each_other_takes_them_away(page: Page, site_url, errors):
    fake = FakeFogboundRoom()
    fake.route(page)
    page.goto(f"{site_url}/fogbound?rooms={API}#debug")
    introductions(page)
    page.click("#newRoomBtn")
    expect(html(page)).to_have_attribute("data-screen", "placing")
    page.click("#inviteDone")
    friend = fake.friend(admiral="barnacle").hello()
    friend.place()
    page.evaluate("ships => window.__fog.place(ships)", ROWS)
    page.click("#readyBtn")
    expect(html(page)).to_have_attribute("data-versus", "showing")

    page.clock.install()  # the waits between tries are the test's to skip
    fake.hold = {"hello"}  # the room has stopped answering
    for attempt in range(7):
        fake.drop()
        if attempt < 6:
            page.clock.fast_forward(9000)
            fake.wait_for(page, "hello", attempt + 2)
            expect(html(page)).to_have_attribute("data-versus", "showing")  # still trying, still staring

    # Back on the menu, nobody is staring anyone down, and the menu takes taps.
    expect(html(page)).to_have_attribute("data-screen", "menu")
    expect(html(page)).to_have_attribute("data-versus", "none")
    expect(page.locator("#versus")).to_be_hidden()
    assert not page.evaluate("document.getElementById('menu').inert")
    assert errors == []


@PHONE
def test_on_a_phone_they_fit_the_screen(page: Page, site_url, errors):
    # The longest word in any of their names, against the longest name.
    command_as(page, "frostlantern")
    page.goto(f"{site_url}/fogbound#debug")

    # The list first: all of them at once, five to a row, every face big enough to tap and a whole
    # number of pixels to a pixel, and nothing off the side or the bottom.
    page.locator("#admiralBtn").tap()
    expect(page.locator("#admiral")).to_be_visible()
    boxes = page.locator("#admiralList button").evaluate_all(
        "bs => bs.map((b) => { const r = b.getBoundingClientRect(); return [r.left, r.width, r.height]; })"
    )
    assert len(boxes) == len(ADMIRALS) and len({round(left) for left, _, _ in boxes}) == 5, boxes
    assert min(min(width, height) for _, width, height in boxes) >= 44, boxes
    faces = page.locator("#admiralList canvas").evaluate_all(
        "cs => cs.map((c) => { const r = c.getBoundingClientRect(); return [r.width, r.height]; })"
    )
    assert all(width == height and width % 48 == 0 for width, height in faces), faces
    assert page.evaluate(
        """() => {
          const sheet = document.getElementById('admiral');
          return sheet.scrollHeight <= sheet.clientHeight && document.documentElement.scrollWidth <= innerWidth;
        }"""
    )
    page.locator("#admiralDone").tap()
    expect(html(page)).to_have_attribute("data-overlay", "none")

    introductions(page, foe="vainglory")
    page.locator("#newBtn").tap()
    expect(html(page)).to_have_attribute("data-screen", "placing")
    page.evaluate("ships => window.__fog.place(ships)", ROWS)
    page.locator("#readyBtn").tap()
    expect(html(page)).to_have_attribute("data-versus", "showing")
    at_rest(page)

    width, height = page.viewport_size["width"], page.viewport_size["height"]
    for part in ("#vsYou .portrait", "#vsYou .vs-plate", "#vsThem .portrait", "#vsThem .vs-plate", "#versus .vs-mark"):
        box = page.locator(part).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width, (part, box)
        assert box["y"] >= 0 and box["y"] + box["height"] <= height, (part, box)
    # Yours is in the top half and theirs in the bottom, each a whole number of pixels to a pixel.
    you, them = page.locator("#vsYou .portrait").bounding_box(), page.locator("#vsThem .portrait").bounding_box()
    assert you["y"] + you["height"] < height / 2 < them["y"]
    assert you["width"] % 48 == 0 and you["width"] == you["height"] == them["width"]
    # No name is cut mid-word to fit: two words, two lines at most.
    for side in ("#vsYou", "#vsThem"):
        lines = page.locator(f"{side} .vs-name").evaluate(
            "el => Math.round(el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight))"
        )
        assert lines <= 2, (side, lines)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    # A tap anywhere sends them on their way.
    page.touchscreen.tap(width / 2, height / 2)
    expect(html(page)).to_have_attribute("data-versus", "none")
    expect(html(page)).to_have_attribute("data-turn", "mine")
    assert errors == []
