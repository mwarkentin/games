"""Underfoot: the colony, what a player can do to it, and the controls.

In #debug the scene holds still until window.__underfoot.step(seconds) moves
it on, so a test sees the same seconds pass however slow the machine is. No
two colonies live the same life, so tests ask for what every one does (they
fetch food, dig, shelter from rain), with time to spare, rather than for what
any one ant does. Surprises are off unless a test wants them.

The tests' browser has no graphics hardware. The page notices and draws a
small picture a few times a second (Render.soft), which is enough here.
"""

from __future__ import annotations

import json
import math

import pytest
from playwright.sync_api import Locator, Page, expect

from page_changes import repeated_no_op_writes

SETTINGS = "underfoot:settings"
COLONY = "underfoot:colony"
QUIET = {"surprises": False}
PHONE = {"width": 375, "height": 740}
HIDE = """hidden => {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  document.dispatchEvent(new Event('visibilitychange'));
}"""


def html(page: Page) -> Locator:
    return page.locator("html")


def start(
    page: Page, site_url: str, settings: dict | None = None, at: str = "#debug", colony: str | None = None
) -> None:
    """Open the page, with these kept settings and this kept colony, and wait for the scene."""
    page.goto(f"{site_url}/robots.txt")
    page.evaluate(
        "kept => Object.entries(kept).forEach(([key, value]) => value && localStorage.setItem(key, value))",
        {SETTINGS: json.dumps(QUIET | (settings or {})), COLONY: colony},
    )
    page.goto(f"{site_url}/underfoot{at}")
    playing(page)


def playing(page: Page) -> None:
    expect(html(page)).to_have_attribute("data-screen", "playing", timeout=30_000)  # shaders take a while without a GPU


def step(page: Page, seconds: float) -> dict:
    return page.evaluate("seconds => __underfoot.step(seconds)", seconds)


def state(page: Page) -> dict:
    return page.evaluate("__underfoot.state()")


def ants(page: Page) -> list[dict]:
    return page.evaluate("__underfoot.ants()")


def until(page: Page, true: str, most: float, every: float = 2) -> dict:
    """Move the scene on until this is true of its state `s`, for `most` seconds at the longest."""
    return page.evaluate(
        """([test, most, every]) => {
          const is = new Function('s', `return ${test}`);
          let s = __underfoot.state();
          for (let t = 0; t < most && !is(s); t += every) s = __underfoot.step(every);
          if (!is(s)) throw new Error(`not in ${most} seconds: ${test} ${JSON.stringify(s)}`);
          return s;
        }""",
        [true, most, every],
    )


def tap(page: Page, at: dict) -> None:
    page.mouse.click(at["x"], at["y"])


def ground(page: Page, x: float, z: float) -> dict:
    """Where a place on the ground is on the screen."""
    return page.evaluate("([x, z]) => __underfoot.ground(x, z)", [x, z])


def face(page: Page, x: float, y: float) -> dict:
    """Where a place on the cut face is on the screen."""
    return page.evaluate("([x, y]) => __underfoot.face(x, y)", [x, y])


def test_the_colony_lives_and_grows_by_itself(page: Page, site_url, errors):
    start(page, site_url)
    before = state(page)
    assert before["ants"] > 40
    assert {c["kind"] for c in before["chambers"]} >= {"royal", "nursery", "larder"}
    after = step(page, 150)
    assert after["ants"] > before["ants"], "no young grew up"
    assert after["dug"] > before["dug"] and after["open"] > before["open"], "nobody dug"
    assert after["gathered"] > before["gathered"], "nobody brought food home"
    assert sum(after["jobs"].values()) == after["ants"] - 1  # everyone has a job but the queen
    for ant in ants(page):
        assert all(math.isfinite(v) for v in ant["p"])
        assert abs(ant["p"][0]) <= 18.5 and -21 < ant["p"][1] < 12 and -23 < ant["p"][2] < 1.5, "left the block"
    assert errors == []


@pytest.mark.parametrize("food", ["crumb", "berry"])
def test_dropped_food_is_found_and_carried_home(page: Page, site_url, errors, food):
    start(page, site_url)
    page.click(f"#hands [data-tool={food}]")
    expect(html(page)).to_have_attribute("data-tool", food)
    had = len(state(page)["food"])
    tap(page, ground(page, -6, -5))
    dropped = state(page)["food"]
    assert len(dropped) == had + 1
    assert dropped[-1]["kind"] == food and math.dist((dropped[-1]["x"], dropped[-1]["z"]), (-6, -5)) < 0.6
    whole = dropped[-1]["amount"]
    until(page, f"!s.food.some((f) => f.kind === '{food}' && Math.abs(f.x + 6) < 1 && f.amount > {whole - 8})", 150)
    page.evaluate("__underfoot.look({ zoom: 0.5 })")
    assert page.evaluate("Math.max(...[-5, -4.5, -4, -3.5].map((x) => __underfoot.scent(x, -3.2)))") > 0, "no trail"
    assert errors == []


def test_a_grub_takes_a_crew(page: Page, site_url, errors):
    start(page, site_url)
    page.click("#hands [data-tool=grub]")
    tap(page, ground(page, -5, -7))
    grub = "s.food.find((f) => f.kind === 'grub')"
    until(page, f"{grub}?.crew >= 4", 150)
    until(page, f"!{grub} || Math.hypot({grub}.x + 5, {grub}.z + 7) > 2", 120)
    assert errors == []


def test_a_stone_is_put_down_and_picked_up(page: Page, site_url):
    start(page, site_url)
    page.click("#hands [data-tool=stone]")
    at = ground(page, 8, -4)
    tap(page, at)
    assert state(page)["stones"] == 1
    step(page, 1.5)  # it falls
    tap(page, at)
    assert state(page)["stones"] == 0
    tap(page, face(page, 8, -10))  # not in the soil
    assert state(page)["stones"] == 0
    expect(page.locator("#hint")).to_have_text("That goes on the ground up top.")


def test_a_trail_can_be_wiped_away(page: Page, site_url):
    start(page, site_url)
    step(page, 40)
    x, z = page.evaluate(
        """() => {
          const at = [];
          for (let x = -15; x < 15; x += 0.5) for (let z = -15; z < -4; z += 0.5) at.push([x, z]);
          return at.sort((a, b) => __underfoot.scent(...b) - __underfoot.scent(...a))[0];
        }"""
    )
    strength = "([x, z]) => __underfoot.scent(x, z)"
    assert page.evaluate(strength, [x, z]) > 0.05
    page.click("#hands [data-tool=wipe]")
    a, b = ground(page, x - 1, z), ground(page, x + 1, z)
    page.mouse.move(a["x"], a["y"])
    page.mouse.down()
    expect(html(page)).to_have_attribute("data-hand", "using")
    page.mouse.move(b["x"], b["y"], steps=8)
    page.mouse.up()
    expect(html(page)).to_have_attribute("data-hand", "idle")
    assert page.evaluate(strength, [x, z]) == 0


def test_they_dig_where_theyre_told(page: Page, site_url, errors):
    start(page, site_url)
    chambers = len(state(page)["chambers"])
    page.click("#hands [data-tool=dig]")
    tap(page, face(page, 8, -9))
    assert state(page)["works"] >= 1
    after = until(
        page, f"s.chambers.length > {chambers} && s.chambers.some((c) => Math.hypot(c.x - 8, c.y + 9) < 3)", 300, 5
    )
    assert after["dug"] > 10
    tap(page, face(page, 1.9, -4.3))  # the larder
    expect(page.locator("#hint")).to_have_text("They’ve dug that already. Tap solid soil.")
    assert errors == []


def test_water_fills_a_chamber_and_soaks_away(page: Page, site_url, errors):
    start(page, site_url)
    page.click("#hands [data-tool=water]")
    at = face(page, 1.9, -4.3)
    for _ in range(6):
        tap(page, at)
    assert step(page, 0.5)["water"] > 1
    until(page, "s.water < 0.1", 120)
    assert errors == []


def test_rain_sends_the_foragers_home_and_gets_in(page: Page, site_url, errors):
    start(page, site_url)
    step(page, 10)
    out = "ants => ants.filter(a => a.place === 'top').length"
    before = page.evaluate(f"({out})(__underfoot.ants())")
    page.click("#events [data-event=rain]")
    expect(html(page)).to_have_attribute("data-rain", "raining")
    expect(page.locator("#news")).to_have_text("Rain. The foragers run for home.")
    wet = step(page, 25)
    assert wet["water"] > 0.5
    assert page.evaluate(f"({out})(__underfoot.ants())") < before
    page.click("#events [data-event=rain]")  # and stops
    until(page, "s.water < 0.1", 260, 5)
    assert errors == []


@pytest.mark.parametrize(("event", "machine", "away"), [("spider", "spider", "away"), ("ladybug", "ladybug", "away")])
def test_a_visitor_comes_and_goes(page: Page, site_url, errors, event, machine, away):
    start(page, site_url)
    page.click(f"#events [data-event={event}]")
    assert state(page)[machine] != away
    expect(page.locator(f"#events [data-event={event}]")).to_have_attribute("data-on", "")
    page.click(f"#events [data-event={event}]")
    expect(page.locator("#hint")).to_have_text("There’s one here already.")
    until(page, f"s.{machine} === '{away}'", 240, 3)
    assert state(page)["ants"] > 15
    assert errors == []


def test_the_opening_hint_never_covers_an_answer(page: Page, site_url, errors):
    # The opening hint comes 1.4 seconds in, which a slow machine takes to press two buttons: here it waits to be called.
    page.add_init_script("""{
      const later = window.setTimeout;
      window.setTimeout = (what, ms, ...rest) => (ms === 1400 ? ((window.opening = what), 0) : later(what, ms, ...rest));
    }""")
    start(page, site_url)
    for _ in range(2):
        page.click("#events [data-event=ladybug]")
    page.evaluate("opening()")
    expect(page.locator("#hint")).to_have_text("There’s one here already.")
    assert errors == []


def test_red_ants_raid_and_are_met(page: Page, site_url, errors):
    start(page, site_url)
    calm = state(page)["raid"]
    page.click("#events [data-event=raid]")
    red = step(page, 6)
    assert red["raid"] != calm
    assert sum(1 for a in ants(page) if a["side"]) >= 5
    over = until(page, f"s.raid === '{calm}'", 300, 3)
    assert over["ants"] > 10, "a raid mustn't finish a colony"
    assert not [a for a in ants(page) if a["side"]]
    assert errors == []


def test_every_view_is_drawn(page: Page, site_url, errors):
    """Rain, night, the scent view and each visitor have shaders or models of their own."""
    start(page, site_url)
    for event in ("rain", "spider", "raid", "ladybug"):
        page.click(f"#events [data-event={event}]")
    page.click("#smellBtn")
    page.evaluate(
        "__underfoot.hands.put('berry', 5, -5); __underfoot.hands.put('grub', -5, -5); __underfoot.hands.stone(9, -6)"
    )
    for hour in (1, 6, 12, 19):
        page.evaluate(
            "hour => { const h = document.querySelector('#hour'); h.value = hour; h.dispatchEvent(new Event('input')); }",
            hour,
        )
        after = step(page, 3)
    assert after["screen"] == "playing" and 19 <= after["hour"] < 20
    assert errors == []


def test_the_scene_has_grass_soil_and_a_dark_nest(page: Page, site_url):
    def colour(at: dict) -> list[int]:
        return page.evaluate("({ x, y }) => __underfoot.colour(x, y)", at)

    start(page, site_url)
    page.evaluate("__underfoot.look({ az: 0, el: 0.3 })")
    red, green, blue = colour(face(page, 12, -8.5))
    assert red > green > blue and red > 90, "soil in daylight"
    shade = min(sum(colour(face(page, x, -3.9))) for x in (0.8, 1.6, 2.4, 3.2))
    assert shade < 0.8 * (red + green + blue), "a chamber is darker than the soil round it"
    page.evaluate(
        "() => { const h = document.querySelector('#hour'); h.value = 0.5; h.dispatchEvent(new Event('input')); }"
    )
    step(page, 0.1)
    assert sum(colour(face(page, 12, -8.5))) < 0.8 * (red + green + blue), "night"


def test_tapping_an_ant_follows_it(page: Page, site_url, errors):
    start(page, site_url)
    step(page, 5)
    page.evaluate("__underfoot.look({ az: 0, el: 0.35, zoom: 0.3, at: [-2, 0, -5] })")
    # one that can be seen, away from the controls
    found = page.evaluate(
        """() => __underfoot.ants().filter((a) => a.place === 'top')
          .map((a) => ({ id: a.id, ...__underfoot.where(a.id) }))
          .filter(({ x, y }) => document.elementFromPoint(x, y)?.id === 'view')"""
    )
    assert found, "nobody's about"
    tap(page, found[0])
    expect(html(page)).to_have_attribute("data-card", "following")
    expect(page.locator("#card")).to_be_visible()
    who = state(page)["eye"]["ant"]
    assert who is not None
    expect(page.locator("#who")).to_contain_text(str(who))
    assert page.locator("#doing").inner_text()
    step(page, 3)
    ant = next(a for a in ants(page) if a["id"] == who)
    assert math.dist(state(page)["eye"]["at"], ant["p"]) < 1, "the view stays with it"
    page.click("#nextAnt")
    assert state(page)["eye"]["ant"] != who
    page.click("#shutCard")
    expect(page.locator("#card")).to_be_hidden()
    expect(html(page)).to_have_attribute("data-card", "shut")
    assert errors == []


def test_dragging_looks_round_and_the_wheel_zooms(page: Page, site_url, errors):
    start(page, site_url)
    before = state(page)["eye"]
    page.mouse.move(400, 500)
    page.mouse.down()
    page.mouse.move(300, 460, steps=6)
    expect(html(page)).to_have_attribute("data-hand", "looking")
    page.mouse.up()
    after = state(page)["eye"]
    assert after["az"] > before["az"] + 0.3
    assert after["el"] < before["el"] - 0.1
    page.mouse.wheel(0, -400)
    page.wait_for_function("was => __underfoot.state().eye.zoom < was - 0.1", arg=after["zoom"])
    assert after["ant"] is None, "a drag isn't a tap"
    assert errors == []


def test_two_fingers_zoom_and_one_left_down_goes_on_looking(browser, site_url):
    context = browser.new_context(viewport=PHONE, has_touch=True, service_workers="block")
    page = context.new_page()
    start(page, site_url)
    finger = """([type, id, x, y]) => document.querySelector('#view').dispatchEvent(new PointerEvent(type,
      { pointerId: id, clientX: x, clientY: y, pointerType: 'touch', button: 0, bubbles: true }))"""
    zoom = state(page)["eye"]["zoom"]
    page.evaluate(finger, ["pointerdown", 11, 150, 300])
    page.evaluate(finger, ["pointerdown", 12, 220, 300])
    expect(html(page)).to_have_attribute("data-hand", "pinching")
    page.evaluate(finger, ["pointermove", 12, 330, 300])
    assert state(page)["eye"]["zoom"] < zoom * 0.7
    page.evaluate(finger, ["pointerup", 12, 330, 300])
    expect(html(page)).to_have_attribute("data-hand", "looking")
    page.evaluate(finger, ["pointerup", 11, 150, 300])
    expect(html(page)).to_have_attribute("data-hand", "idle")
    assert state(page)["eye"]["ant"] is None, "the end of a pinch isn't a tap"
    context.close()


def test_the_keyboard_looks_follows_and_uses_whats_in_hand(page: Page, site_url, errors):
    start(page, site_url)
    page.focus("#view")
    before = state(page)["eye"]
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowUp")
    page.keyboard.press("+")
    after = state(page)["eye"]
    assert after["az"] > before["az"] and after["el"] > before["el"] and after["zoom"] < before["zoom"]
    page.keyboard.press("Space")
    expect(html(page)).to_have_attribute("data-card", "following")
    page.keyboard.press("Escape")
    expect(html(page)).to_have_attribute("data-card", "shut")
    page.click("#hands [data-tool=crumb]")
    had = len(state(page)["food"])
    page.focus("#view")
    page.keyboard.press("Space")
    assert len(state(page)["food"]) == had + 1
    page.click("#hands [data-tool=crumb]")  # put down again
    expect(html(page)).to_have_attribute("data-tool", "look")
    assert errors == []


def test_the_colony_is_still_there_next_time(page: Page, site_url, errors):
    start(page, site_url)
    page.evaluate("__underfoot.hands.stone(9, -6)")
    step(page, 90)
    before = state(page)
    page.evaluate(HIDE, True)  # kept as the tab goes
    page.reload()
    playing(page)
    after = state(page)
    assert after["ants"] == before["ants"]
    assert after["open"] == before["open"]
    assert [c["kind"] for c in after["chambers"]] == [c["kind"] for c in before["chambers"]]
    for a, b in zip(after["chambers"], before["chambers"], strict=True):
        assert math.dist((a["x"], a["y"]), (b["x"], b["y"])) < 0.02
    assert after["stones"] == 1 and after["day"] == before["day"]
    step(page, 20)
    assert errors == []


@pytest.mark.parametrize("broken", ["{", "[]", '{"v":1}', '{"v":1,"dug":"zz","ants":9}'])
def test_a_kept_colony_that_makes_no_sense_makes_way_for_a_new_one(page: Page, site_url, errors, broken):
    start(page, site_url, colony=broken)
    playing(page)
    assert state(page)["ants"] > 40
    assert step(page, 2)["screen"] == "playing"
    assert errors == []


def test_it_works_where_storage_is_blocked(page: Page, site_url, errors):
    page.add_init_script(
        "Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('no', 'SecurityError'); } })"
    )
    page.goto(f"{site_url}/underfoot#debug")
    playing(page)
    assert step(page, 12)["ants"] > 40  # past the time it would be kept
    page.click("#paceBtn")
    assert errors == []


def test_a_new_colony_takes_two_presses(page: Page, site_url):
    page.set_viewport_size({"width": 1280, "height": 860})
    start(page, site_url)
    step(page, 100)
    old = state(page)
    page.click("#anew")
    expect(page.locator("#anew")).to_have_text("Press again to leave this colony behind")
    assert state(page)["dug"] == old["dug"]
    with page.expect_navigation():
        page.click("#anew")
    playing(page)
    new = state(page)
    assert new["day"] == 1 and new["open"] < old["open"]


def test_settings_are_kept(page: Page, site_url):
    page.set_viewport_size(PHONE)
    start(page, site_url)
    page.click("#paceBtn")
    page.click("#smellBtn")
    page.click("#colonyTab")
    page.click("#surprises")
    expect(page.locator("#paceBtn")).to_have_text("3×")
    page.wait_for_function("k => JSON.parse(localStorage.getItem(k) || '{}').surprises === true", arg=SETTINGS)
    page.reload()
    playing(page)
    expect(page.locator("#paceBtn")).to_have_text("3×")
    expect(page.locator("#smellBtn")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#surprises")).to_have_attribute("aria-checked", "true")
    expect(html(page)).to_have_attribute("data-tab", "colony")


def test_the_scene_waits_while_the_tab_is_hidden(page: Page, site_url, errors):
    start(page, site_url)
    page.evaluate("__underfoot.roll()")
    page.wait_for_function("__underfoot.state().time > 0.5")
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-screen", "paused")
    at = state(page)["time"]
    page.wait_for_timeout(600)
    assert state(page)["time"] == at
    page.evaluate(HIDE, False)
    expect(html(page)).to_have_attribute("data-screen", "playing")
    page.wait_for_function("at => __underfoot.state().time > at", arg=at)
    assert errors == []


def test_sound_waits_for_a_tap_and_stops_with_the_tab(page: Page, site_url, errors):
    start(page, site_url, {"sound": True})
    expect(html(page)).to_have_attribute("data-sound", "waiting")
    page.click("#hands [data-tool=dig]")
    expect(html(page)).to_have_attribute("data-sound", "playing")
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-sound", "waiting")
    page.evaluate(HIDE, False)
    expect(html(page)).to_have_attribute("data-sound", "playing")
    page.click("#soundBtn")
    expect(html(page)).to_have_attribute("data-sound", "off")
    assert errors == []


def test_the_controls_fold_away_on_a_phone(page: Page, site_url):
    page.set_viewport_size(PHONE)
    start(page, site_url)
    crumb = page.locator("#hands [data-tool=crumb]")
    expect(crumb).to_be_visible()
    page.click("#fold")
    expect(page.locator("#fold")).to_have_attribute("aria-expanded", "false")
    expect(crumb).to_be_hidden()
    expect(page.locator("#news")).to_be_visible()
    page.click("#fold")
    expect(crumb).to_be_visible()


@pytest.mark.parametrize(
    "size", [(375, 667), (375, 740), (740, 375), (820, 1180), (1280, 800)], ids=lambda s: f"{s[0]}x{s[1]}"
)
def test_the_controls_fit_and_leave_the_nest_in_view(page: Page, site_url, size):
    width, height = size
    page.set_viewport_size({"width": width, "height": height})
    start(page, site_url)
    page.evaluate("Promise.all(document.getAnimations().map((a) => a.finished))")
    page.evaluate("__underfoot.look({})")
    for b in page.locator("#hands button, #events button, #switches button:visible, #be").all():
        box = b.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
        assert box["y"] >= 0 and box["y"] + box["height"] <= height
        assert min(box["width"], box["height"]) >= 44
        words = b.locator("span")
        if words.count():
            assert words.evaluate("e => e.scrollWidth <= e.parentElement.clientWidth"), "the name doesn't fit"
    door, queen = ground(page, -2, -1.5), face(page, 1.5, -9.9)
    for at in (door, queen):
        assert page.evaluate("({ x, y }) => document.elementFromPoint(x, y)?.id", at) == "view"


# ---- being an ant ----


def be(page: Page, mode: str) -> dict:
    """Become an ant in this mode, once the view has got there."""
    page.evaluate("mode => __underfoot.be(mode)", mode)
    you = step(page, 1.5)["you"]
    assert you["mode"] == mode and you["inside"] == 1
    return you


def follow(page: Page, true: str, most: float) -> dict:
    """Play as whoever goes where she's pointed and presses the button when it has something to do, until this is true."""
    return page.evaluate(
        """([test, most]) => {
          const is = new Function('s', `return ${test}`);
          let s = __underfoot.state();
          for (let t = 0; t < most && !is(s); t += 2) {
            s = __underfoot.follow(2);
            if (s.being === 'gone') document.querySelector('#another').click(); // she died, so on with another
          }
          if (!is(s)) throw new Error(`not in ${most} seconds: ${test} ${JSON.stringify(s)}`);
          return s;
        }""",
        [true, most],
    )


def test_an_ant_is_chosen_and_left_again(page: Page, site_url, errors):
    page.set_viewport_size(PHONE)
    start(page, site_url)
    page.click("#be")
    expect(html(page)).to_have_attribute("data-you", "choosing")
    expect(page.locator("#modes button")).to_have_count(5)
    expect(page.locator("#modes button").first).to_be_focused()
    page.click("#notNow")
    expect(html(page)).to_have_attribute("data-you", "out")
    expect(page.locator("#be")).to_be_focused()

    page.click("#be")
    page.click("#modes [data-mode=nurse]")
    expect(html(page)).to_have_attribute("data-you", "walking")
    you = step(page, 1.5)["you"]
    assert you["mode"] == "nurse" and you["inside"] == 1
    expect(page.locator("#youMode")).to_have_text("Nurse")
    expect(page.locator("#youSay")).not_to_be_empty()
    expect(page.locator("#choose")).to_be_hidden()
    expect(page.locator("#name")).to_be_hidden()
    expect(page.locator("#panel")).not_to_be_in_viewport()

    page.click("#leave")
    expect(html(page)).to_have_attribute("data-you", "out")
    expect(page.locator("#being")).to_be_hidden()
    expect(page.locator("#card")).to_be_visible()  # it's still followed, from outside
    assert state(page)["you"] is None
    assert state(page)["eye"]["ant"] == you["id"]
    assert errors == []


def test_the_ant_being_followed_glows(page: Page, site_url, errors):
    start(page, site_url)
    page.focus("#view")
    page.keyboard.press("Space")
    step(page, 1)

    def gold() -> float:
        """How much more red than blue there is, on her and close round her."""
        return page.evaluate(
            """() => {
              const u = __underfoot;
              const { x, y } = u.where(window.followed);
              let sum = 0;
              for (let dx = -12; dx <= 12; dx += 6) for (let dy = -12; dy <= 12; dy += 6) {
                const [r, , b] = u.colour(x + dx, y + dy);
                sum += r - b;
              }
              return sum / 25;
            }"""
        )

    page.evaluate("id => { window.followed = id; }", state(page)["eye"]["ant"])
    glowing = gold()
    page.keyboard.press("Escape")
    assert state(page)["eye"]["ant"] is None
    assert glowing > gold() + 8
    assert errors == []


def test_the_ant_being_followed_can_be_the_one(page: Page, site_url):
    start(page, site_url)
    expect(page.locator("#be")).to_have_text("Be an ant")
    page.focus("#view")
    page.keyboard.press("Space")
    expect(page.locator("#be")).to_have_text("Be this ant")
    followed = state(page)["eye"]["ant"]
    page.click("#be")
    expect(html(page)).to_have_attribute("data-you", "walking")
    assert state(page)["you"]["id"] == followed


def test_each_mode_is_the_right_kind_of_ant(page: Page, site_url, errors):
    start(page, site_url)
    kinds = {a["id"]: a for a in ants(page)}
    ids = {}
    for mode in ("forager", "digger", "nurse", "guard", "queen"):
        you = be(page, mode)
        ant = kinds[you["id"]]
        assert ant["queen"] == (mode == "queen") and ant["major"] == (mode == "guard")
        assert not ant["side"]
        ids[mode] = you["id"]
        expect(page.locator(f"#roles [data-mode={mode}]")).to_have_attribute("aria-pressed", "true")
    # any worker can do any worker's job, so changing between those keeps the same ant
    assert be(page, "digger")["id"] == be(page, "nurse")["id"] == be(page, "forager")["id"]
    assert ids["forager"] == ids["digger"] == ids["nurse"]
    assert errors == []


@pytest.mark.parametrize(
    ("mode", "done", "most"),
    [
        ("forager", "s.did.forager >= 2", 240),
        ("digger", "s.did.digger >= 2", 240),
        ("nurse", "s.did.nurse >= 2", 240),
        ("queen", "s.did.queen >= 2", 120),
    ],
)
def test_following_the_trail_gets_each_job_done(page: Page, site_url, errors, mode, done, most):
    start(page, site_url)
    be(page, mode)
    follow(page, done, most)
    page.evaluate("__underfoot.step(0)")
    expect(page.locator("#youDid")).not_to_be_empty()
    assert errors == []


@pytest.mark.parametrize("event", ["raid", "spider", "ladybug"])
def test_a_guard_sees_trouble_off(page: Page, site_url, errors, event):
    start(page, site_url)
    page.click(f"#events [data-event={event}]")
    be(page, "guard")
    page.evaluate(
        """([event, most]) => {
          let s = __underfoot.state();
          for (let t = 0; t < most && !s.did.guard; t++) {
            s = __underfoot.follow(1, s.ladybug === 'away' ? ['Say hello', 'Climb up'] : ['Say hello']);
            if (s.being === 'gone') document.querySelector('#another').click();
            // the others may see to one before she gets there
            if (s.raid === 'none' && s.spider === 'away' && s.ladybug === 'away')
              document.querySelector(`#events [data-event=${event}]`).click();
          }
          if (!s.did.guard) throw new Error(JSON.stringify(s));
        }""",
        [event, 240],
    )
    assert errors == []


def test_a_grub_is_hauled_home_with_help(page: Page, site_url, errors):
    start(page, site_url)
    page.evaluate("__underfoot.hands.put('grub', 0, -5)")
    be(page, "forager")
    page.evaluate(
        """most => {
          let s = __underfoot.state();
          const there = () => s.food.find((f) => f.kind === 'grub' && !f.cut);
          for (let t = 0; t < most && there(); t++) s = s.you.task === 'haul' ? __underfoot.step(1) : __underfoot.follow(1);
          if (there()) throw new Error(JSON.stringify(s));
        }""",
        200,
    )
    assert errors == []


def test_digging_where_you_like_opens_the_nest(page: Page, site_url):
    start(page, site_url)
    be(page, "digger")
    had = state(page)
    # down in the larder, up against its floor
    larder = next(c for c in had["chambers"] if c["kind"] == "larder")
    now = page.evaluate(
        """({ x, y }) => {
          const { ant } = __underfoot.you;
          Object.assign(ant, { place: 'nest', x, y, a: -Math.PI / 2, carry: null });
          __underfoot.you.go = 1;
          let s = __underfoot.step(2);
          __underfoot.you.go = 0;
          if (s.you.act !== 'Dig') throw new Error(JSON.stringify(s.you));
          __underfoot.you.press();
          return __underfoot.step(1.2);
        }""",
        larder,
    )
    assert now["you"]["carry"] == "soil"
    assert now["open"] > had["open"]


def test_the_trail_never_leaves_her_stuck(page: Page, site_url, errors):
    """From all over a nest that's grown: out with a load of soil, and to somewhere to dig without one."""
    start(page, site_url)
    step(page, 420)  # a new nest has hardly any corners
    be(page, "digger")
    tried, stuck = page.evaluate(
        """() => {
          const u = __underfoot;
          const { you } = u;
          const all = ['Say hello', 'Climb up', 'Dig', 'Eat', 'Pick it up', 'Tip it out'];
          const spots = [];
          for (let x = -14; x < 14; x += 0.6) for (let y = -17; y < -2; y += 0.6) if (u.room(x, y) > 0.26) spots.push([x, y]);
          const stuck = [];
          let tried = 0;
          for (const [x, y] of spots.filter((_, i) => i % Math.ceil(spots.length / 40) === 0)) {
            for (const carry of [{ kind: 'soil', colour: '#80573a', r: 0.15 }, null]) {
              const { ant } = you;
              Object.assign(ant, { place: 'nest', x, y, a: x * 7, v: 0, hp: ant.whole, crop: 1, carry });
              let there = false;
              for (let t = 0; t < 48 && !there; t += 4) {
                const s = u.follow(4, all);
                there = carry ? s.you.place === 'top' : s.you.act === 'Dig' || !you.plan.to || !!you.plan.to.at;
              }
              tried++;
              if (!there) stuck.push([carry ? 'out' : 'in', x, y, ant.x, ant.y, you.plan.say]);
            }
          }
          return [tried, stuck];
        }"""
    )
    assert tried > 40
    assert stuck == []
    assert errors == []


def test_the_trail_leads_right_up_to_what_shes_after(page: Page, site_url, errors):
    """A step or two from a larva it led off to one side, and she went round and round."""
    start(page, site_url)
    step(page, 120)
    be(page, "nurse")
    tried, astray = page.evaluate(
        """() => {
          const { you } = __underfoot;
          const { ant } = you;
          const astray = [];
          let tried = 0;
          const nursery = __underfoot.state().chambers.find((c) => c.kind === 'nursery');
          const at = [nursery.x, nursery.y];
          for (let k = 0; k < 24; k++) {
            const turn = (k / 24) * Math.PI * 2;
            const [x, y] = [at[0] + 1.2 * Math.cos(turn), at[1] + 1.2 * Math.sin(turn)];
            if (__underfoot.room(x, y) < 0.3) continue;
            Object.assign(ant, { place: 'nest', x, y, a: turn + Math.PI });
            you.plan = { say: '', to: { way: you.plan.to?.way ?? null, at }, act: null };
            tried++;
            const [first] = you.path(4);
            if (Math.hypot(first[0] - at[0], first[1] - at[1]) > 1) astray.push([x, y, ...first]);
          }
          return [tried, astray];
        }"""
    )
    assert tried > 5
    assert astray == []
    assert errors == []


def test_the_keyboard_walks_turns_acts_and_leaves(page: Page, site_url, errors):
    start(page, site_url)
    page.click("#be")
    page.click("#modes [data-mode=queen]")
    was = step(page, 1.5)["you"]
    page.keyboard.down("d")
    turned = step(page, 0.4)["you"]
    page.keyboard.up("d")
    assert turned["at"][2] < was["at"][2] - 0.5  # to the right, which is clockwise on the cut face
    page.keyboard.down("ArrowUp")
    walked = step(page, 0.7)["you"]
    page.keyboard.up("ArrowUp")
    assert math.dist(walked["at"][:2], turned["at"][:2]) > 0.1
    brood = step(page, 0.5)["did"]["queen"]
    page.keyboard.press("Space")
    assert step(page, 2.2)["did"]["queen"] == brood + 1
    page.keyboard.press("1")
    assert step(page, 0.1)["you"]["mode"] == "forager"
    page.keyboard.press("Escape")
    expect(html(page)).to_have_attribute("data-you", "out")
    assert errors == []


def test_the_stick_walks_and_a_drag_turns(browser, site_url):
    context = browser.new_context(viewport=PHONE, has_touch=True, is_mobile=True, service_workers="block")
    page = context.new_page()
    start(page, site_url)
    page.locator("#be").tap()
    page.locator("#modes [data-mode=forager]").tap()
    was = step(page, 1.5)["you"]
    touch = context.new_cdp_session(page)
    stick = page.locator("#stick").bounding_box()
    x, y = stick["x"] + stick["width"] / 2, stick["y"] + stick["height"] / 2

    def fingers(kind: str, *points: tuple[float, float, int]) -> None:
        touch.send(
            "Input.dispatchTouchEvent",
            {"type": kind, "touchPoints": [{"x": px, "y": py, "id": i} for px, py, i in points]},
        )

    fingers("touchStart", (x, y, 1))
    fingers("touchMove", (x, y - 50, 1))
    walked = step(page, 0.6)["you"]
    assert walked["at"][:2] != was["at"][:2] or walked["place"] != was["place"]
    # another finger looks round while the first goes on walking
    fingers("touchStart", (x, y - 50, 1), (200, 330, 2))
    fingers("touchMove", (x, y - 50, 1), (260, 330, 2))
    fingers("touchMove", (x, y - 50, 1), (300, 330, 2))
    expect(html(page)).to_have_attribute("data-hand", "looking")
    assert page.evaluate("__underfoot.you.go") > 0.9
    fingers("touchEnd")
    assert page.evaluate("[__underfoot.you.go, __underfoot.you.turn]") == [0, 0]
    expect(html(page)).to_have_attribute("data-hand", "idle")
    context.close()


def test_riding_along_she_gets_on_with_it(page: Page, site_url, errors):
    start(page, site_url)
    you = be(page, "forager")
    page.click("#ride")
    expect(html(page)).to_have_attribute("data-you", "riding")
    expect(page.locator("#ride")).to_have_attribute("aria-pressed", "true")
    rode = step(page, 20)
    assert rode["you"]["id"] == you["id"] and not rode["you"]["led"]
    assert rode["you"]["at"] != you["at"], "she never moved"
    page.keyboard.down("w")  # taking the legs back
    expect(html(page)).to_have_attribute("data-you", "walking")
    page.keyboard.up("w")
    assert state(page)["you"]["led"]
    assert errors == []


def test_the_view_through_her_eyes_is_steady(page: Page, site_url, errors):
    """She twitches as she finds her way, and the ground is all bumps. The view mustn't."""
    start(page, site_url)
    step(page, 60)
    be(page, "digger")

    def shake(frames: list[dict]) -> tuple[float, float]:
        """How far the view is from its own quarter-second average, in degrees, and the most it turns in one frame."""
        off, most = [], 0.0
        for i in range(7, len(frames) - 7):
            near = frames[i - 7 : i + 8]
            if any(f["tipping"] or f["place"] != near[0]["place"] for f in near):
                continue  # through a doorway the whole view tips over
            mean = [sum(f["ahead"][d] for f in near) / 15 for d in range(3)]
            off.append(math.dist(frames[i]["ahead"], mean) ** 2)
            most = max(most, math.dist(frames[i]["ahead"], frames[i - 1]["ahead"]))
        assert len(off) > 100
        return math.degrees((sum(off) / len(off)) ** 0.5), math.degrees(most)

    page.evaluate("__underfoot.you.go = 1")
    walking, _ = shake(page.evaluate("__underfoot.glide(5)"))
    assert walking < 0.4
    page.evaluate("__underfoot.you.go = 0")
    page.click("#ride")
    page.evaluate("__underfoot.glide(1) && 0")
    riding, most = shake(page.evaluate("__underfoot.glide(20)"))
    assert riding < 1.5  # it was over 4
    assert most < 4  # and 7
    assert errors == []


# What's drawn where her load is, at nine points of it. It used to sink into whatever soil was in front of her.
IN_HER_JAWS = """load => {
  const u = __underfoot;
  u.you.ant.carry = load;
  u.step(0.5);
  const { x, y } = u.state().you.holds ?? { x: innerWidth / 2, y: innerHeight * 0.63 };
  const seen = [];
  for (const dx of [-24, 0, 24]) for (const dy of [-24, 0, 24]) seen.push(u.colour(x + dx, y + dy));
  return seen;
}"""


@pytest.mark.parametrize("place", ["top", "nest"])
def test_what_she_carries_is_clear_of_the_ground(page: Page, site_url, errors, place):
    page.set_viewport_size(PHONE)
    start(page, site_url)
    step(page, 5)
    be(page, "digger")
    if place == "top":
        page.evaluate("__underfoot.you.ant.hop('top', -9, -6, -2)")
    step(page, 1)
    seen = page.evaluate(IN_HER_JAWS, {"kind": "food", "colour": "#d8232f"})
    red = [r > 2.2 * g for r, g, _ in seen]
    assert sum(red) >= 7, f"there's something in front of the strawberry: {seen}"  # there's a glint on it, too
    assert errors == []


def test_her_jaws_close_on_what_she_carries(page: Page, site_url, errors):
    start(page, site_url)
    be(page, "forager")

    def gape(load: dict | None) -> float:
        page.evaluate("load => { __underfoot.you.ant.carry = load; }", load)
        frames = [f["gape"] for f in page.evaluate("__underfoot.glide(2)")][60:]
        assert max(frames) - min(frames) < 0.01, "they don't hold still on it"
        return frames[-1]

    seed, crumb, soil = (
        gape(load)
        for load in (
            {"kind": "food", "colour": "#b98a4c"},
            {"kind": "food", "colour": "#d99a4e"},
            {"kind": "soil", "colour": "#80573a", "r": 0.18},
        )
    )
    assert 0 < seed < crumb < soil < 0.4  # as wide as it is, and no wider
    assert errors == []


@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_her_jaws_open_and_shut_by_themselves(page: Page, site_url, errors, motion):
    page.emulate_media(reduced_motion=motion)
    start(page, site_url)
    be(page, "forager")
    page.evaluate("__underfoot.you.ant.meet = 99")  # nobody stops her for a word, or a bite to eat
    frames = [f["gape"] for f in page.evaluate("__underfoot.glide(12)")][60:]
    wide = max(frames) - min(frames)
    if motion == "reduce":
        assert wide < 0.01
    else:
        assert wide > 0.15
        page.click("#ride")
        frames = [f["gape"] for f in page.evaluate("__underfoot.glide(12)")]
        assert max(frames) - min(frames) > 0.15
    assert errors == []


def test_dying_says_how_and_offers_another(page: Page, site_url, errors):
    start(page, site_url)
    first = be(page, "forager")
    page.evaluate("Object.assign(__underfoot.you.ant, { crop: 0, hp: 0 })")
    step(page, 0.5)
    expect(html(page)).to_have_attribute("data-you", "gone")
    expect(page.locator("#goneText")).to_have_text("You ran out of food")
    expect(page.locator("#being")).to_be_hidden()
    page.click("#another")
    expect(html(page)).to_have_attribute("data-you", "walking")
    assert state(page)["you"]["id"] != first["id"]
    page.evaluate("__underfoot.you.ant.hp = 0")
    step(page, 0.5)
    page.keyboard.press("Escape")
    expect(html(page)).to_have_attribute("data-you", "out")
    expect(page.locator("#panel")).to_be_in_viewport()
    assert errors == []


def test_what_she_carries_isnt_lost_when_shes_left(page: Page, site_url, errors):
    start(page, site_url)
    be(page, "nurse")
    follow(page, "s.you.carry === 'brood' || s.you.carry === 'meal'", 200)
    had = state(page)
    page.click("#leave")
    after = step(page, 60)
    carrier = next((a for a in ants(page) if a["id"] == had["you"]["id"]), None)
    assert carrier is None or carrier["task"] != "self", "nobody's telling her what to do"
    assert after["brood"] > 0
    assert errors == []


@pytest.mark.parametrize(
    "size", [(375, 600), (375, 740), (667, 340), (820, 1180), (1000, 600), (1280, 800)], ids=lambda s: f"{s[0]}x{s[1]}"
)
def test_an_ants_controls_fit_without_overlapping(page: Page, site_url, size):
    width, height = size
    page.set_viewport_size({"width": width, "height": height})
    start(page, site_url)
    page.click("#be")
    box = page.locator("#choose").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] >= 0 and box["y"] + box["height"] <= height
    page.click("#modes [data-mode=guard]")
    step(page, 1.5)
    page.evaluate("Promise.all(document.getAnimations().map((a) => a.finished))")
    parts = {}
    for name in ("#badge", "#you", "#stick", "#act", "#ride", "#roles", "#legend", "#switches"):
        box = page.locator(name).bounding_box()
        if box is None:
            assert name == "#legend"  # only where there's a keyboard's worth of room
            continue
        assert box["x"] >= 0 and box["x"] + box["width"] <= width, name
        assert box["y"] >= 0 and box["y"] + box["height"] <= height, name
        parts[name] = box
    for a, one in parts.items():
        for b, two in parts.items():
            apart = (
                one["x"] + one["width"] <= two["x"]
                or two["x"] + two["width"] <= one["x"]
                or one["y"] + one["height"] <= two["y"]
                or two["y"] + two["height"] <= one["y"]
            )
            assert a == b or apart, f"{a} is over {b}"
    for b in page.locator("#roles button, #act, #ride, #leave").all():
        box = b.bounding_box()
        assert min(box["width"], box["height"]) >= 44
    for b in page.locator("#roles span").all():
        assert b.evaluate("e => e.scrollWidth <= e.parentElement.clientWidth"), "the name doesn't fit"


def test_an_ants_view_is_drawn_in_every_place(page: Page, site_url, errors):
    start(page, site_url)
    be(page, "forager")
    page.evaluate(
        """() => {
          const { ant } = __underfoot.you;
          ant.hop('top', 0, -4, -Math.PI / 2);
        }"""
    )
    top = step(page, 1)["you"]
    assert top["place"] == "top" and not top["lid"]
    sky = page.evaluate("__underfoot.colour(innerWidth / 2, innerHeight * 0.12)")
    assert sky[2] > 90, f"no sky: {sky}"
    page.evaluate("__underfoot.you.ant.hop('stem', 0.4, 1, Math.PI / 2)")
    assert step(page, 1)["you"]["place"] == "stem"
    be(page, "queen")
    assert step(page, 0.5)["you"]["lid"], "the galleries have no roof"
    dark = page.evaluate("__underfoot.colour(innerWidth / 2, innerHeight * 0.12)")
    assert sum(dark) < sum(sky) * 0.6, f"it's as bright as day down there: {dark}"
    assert errors == []


def test_being_an_ant_writes_only_what_changed(page: Page, site_url):
    page.set_viewport_size(PHONE)
    start(page, site_url, at="")
    page.click("#be")
    page.click("#modes [data-mode=forager]")
    page.keyboard.down("w")
    assert repeated_no_op_writes(page) == {}


def test_without_webgl_2_a_card_says_so_and_takes_the_feedback_link(page: Page, site_url, errors):
    page.add_init_script(
        """const get = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
          return kind === 'webgl2' ? null : get.call(this, kind, ...rest);
        };"""
    )
    page.goto(f"{site_url}/underfoot")
    expect(html(page)).to_have_attribute("data-screen", "failed", timeout=15_000)
    expect(page.locator("#oops")).to_contain_text("WebGL 2")
    expect(page.locator("#oops [data-feedback]")).to_be_visible()
    expect(page.locator("#panel")).to_be_hidden()
    assert errors == []


def test_ants_keep_out_of_one_another(page: Page, site_url, errors):
    """They step aside or climb over. Going straight through, about two in three were inside somebody else at any time."""
    start(page, site_url)
    inside, seen = page.evaluate(
        """() => {
          const u = __underfoot;
          u.step(300); // until there are enough of them to get in each other's way
          // the round parts of an ant: how far along her, how high and how big, for one that's 1 long
          const PARTS = [[0.335, 0.17, 0.105], [0.08, 0.17, 0.065], [-0.25, 0.175, 0.12], [-0.41, 0.175, 0.11]];
          let [inside, seen] = [0, 0];
          for (let n = 0; n < 40; n++) {
            u.step(1);
            const all = u.ants().filter((a) => !a.queen);
            const parts = all.map((a) => PARTS.map(([x, y, r]) => [...a.p.map((p, d) => p + (a.f[d] * x + a.u[d] * y) * a.size), r * a.size]));
            const clash = (a, b) => a.some((p) => b.some((q) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]) < 0.75 * (p[3] + q[3])));
            for (const [i, a] of parts.entries()) if (parts.some((b, j) => i !== j && clash(a, b))) inside++;
            seen += all.length;
          }
          return [inside, seen];
        }"""
    )
    assert seen > 40 * 50
    assert inside / seen < 0.12
    assert errors == []


def test_a_slow_screen_still_gets_a_picture_into_the_replay(page: Page, site_url, errors):
    """One is due every two seconds. Counted in game time, which slow frames hold back, that came to ten or more."""
    page.add_init_script(
        "const raf = requestAnimationFrame.bind(window); window.requestAnimationFrame = (f) => setTimeout(() => raf(f), 500)"
    )
    page.goto(f"{site_url}/underfoot")
    expect(html(page)).to_have_attribute("data-screen", "playing", timeout=30_000)
    page.wait_for_timeout(1_000)
    pictures = page.evaluate(
        """async () => {
          let pictures = 0;
          const canvas = { snapshot: async () => void pictures++ };
          window.Sentry = { getReplay: () => ({ getRecordingMode: () => 'session' }), getClient: () => ({ getIntegrationByName: () => canvas }) };
          await new Promise((done) => setTimeout(done, 5000));
          return pictures;
        }"""
    )
    assert 2 <= pictures <= 4
    assert errors == []


def test_nobody_gets_in_her_eyes(page: Page, site_url, errors):
    """The view is from above her head, where one climbing past would fill it."""
    start(page, site_url)
    step(page, 300)
    close, seen = page.evaluate(
        """() => {
          const u = __underfoot;
          const PARTS = [[0.335, 0.17, 0.105], [0.08, 0.17, 0.065], [-0.25, 0.175, 0.12], [-0.41, 0.175, 0.11]];
          const LOAD = [0.55, 0.17, 0.09];
          let [close, seen] = [0, 0];
          for (let k = 0; k < 12; k++) {
            u.be(['forager', 'digger', 'nurse'][k % 3]);
            document.querySelector('#ride').click();
            for (let n = 0; n < 60; n++) {
              u.step(0.2);
              const all = u.ants();
              const you = all.find((a) => a.id === u.you.ant.id);
              if (!you || you.task === 'haul' || you.task === 'mob') continue; // the view's from further back
              const eye = you.p.map((p, d) => p + (you.u[d] * 0.46 + you.f[d] * 0.1) * you.size);
              const by = (a, [x, y, r]) => Math.hypot(...eye.map((e, d) => a.p[d] + (a.f[d] * x + a.u[d] * y) * a.size - e)) - r * a.size;
              seen++;
              if (all.some((a) => a !== you && (a.carry ? [...PARTS, LOAD] : PARTS).some((part) => by(a, part) < 0.1))) close++;
            }
            document.querySelector('#leave').click();
          }
          return [close, seen];
        }"""
    )
    assert seen > 300
    assert close / seen < 0.03
    assert errors == []


def test_nobody_sets_off_to_nowhere(page: Page, site_url, errors):
    """One who'd never been out before, sent to help with food that was gone by the time she came, vanished."""
    start(page, site_url)
    tried, gone = page.evaluate(
        """() => {
          const u = __underfoot;
          const gone = [];
          const them = u.ants().filter((a) => !a.queen && !a.major && !a.side).map((a) => a.id);
          for (const id of them) {
            u.be('nurse', id);
            document.querySelector('#ride').click();
            const { ant } = u.you;
            Object.assign(ant, { place: 'top', x: 9, y: -9, carry: null, food: null });
            ant.do('search');
            u.step(0.5);
            if (!Number.isFinite(ant.x + ant.y + ant.a)) gone.push(id);
            document.querySelector('#leave').click();
          }
          return [them.length, gone];
        }"""
    )
    assert tried > 10
    assert gone == []
    assert errors == []


def test_moving_the_scene_on_leaves_nothing_waiting_to_be_drawn(page: Page, site_url, errors):
    """Tests that moved it on hundreds of times left the graphics so far behind that the next page couldn't start."""
    start(page, site_url)
    drawn, behind = page.evaluate(
        """async () => {
          const gl = document.querySelector('#view').getContext('webgl2');
          const { drawElementsInstanced } = gl;
          let drawn = 0;
          gl.drawElementsInstanced = function (...of) { drawn++; return drawElementsInstanced.apply(this, of); };
          __underfoot.step(0);
          await 0;
          const once = drawn;
          for (let i = 0; i < 200; i++) __underfoot.step(0);
          await 0;
          return [once, drawn - once];
        }"""
    )
    assert drawn > 0
    assert behind == drawn  # one picture, not two hundred
    assert errors == []


def test_losing_the_graphics_offers_to_start_again(page: Page, site_url):
    start(page, site_url)
    page.evaluate(
        "document.querySelector('#view').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext()"
    )
    expect(html(page)).to_have_attribute("data-screen", "failed")
    page.click("#again")
    playing(page)


def test_it_writes_only_what_changed(page: Page, site_url):
    page.set_viewport_size({"width": 1280, "height": 860})
    start(page, site_url, at="")
    page.focus("#view")
    page.keyboard.press("Space")
    assert repeated_no_op_writes(page) == {}
