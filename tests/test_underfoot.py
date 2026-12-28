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
    for b in page.locator("#hands button, #events button, #switches button").all():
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
