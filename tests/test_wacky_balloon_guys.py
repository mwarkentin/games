"""Wacky Balloon Guys: the simulation, its weather, and the controls over it.

In #debug the scene holds still until window.__wacky.step(seconds) moves it
on, so a test sees the same seconds pass however slow the machine is. The
guys' dance is chaotic: no two starts lead to the same one, so tests ask for
what every dance has (they stand, they sway, the wind bends them), with room
to spare, rather than for where a guy is.

The tests' browser has no graphics hardware. The page notices and draws a
small picture a few times a second (Render.soft), which is enough here.
"""

from __future__ import annotations

import json
import math

import pytest
from playwright.sync_api import Locator, Page, expect

from page_changes import repeated_no_op_writes

KEY = "wacky-balloon-guys:settings"
CALM = {"wind": 0, "gust": 0, "dir": math.pi / 2, "temp": 20, "hour": 10}  # dir: any wind blows to the right
PHONE = {"width": 375, "height": 740}
HIDE = """hidden => {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  document.dispatchEvent(new Event('visibilitychange'));
}"""


def html(page: Page) -> Locator:
    return page.locator("html")


def start(page: Page, site_url: str, settings: dict | None = None, at: str = "#debug") -> None:
    """Open the page, from these kept settings if there are any, and wait for the scene."""
    if settings is not None:
        page.goto(f"{site_url}/robots.txt")
        page.evaluate("([key, value]) => localStorage.setItem(key, value)", [KEY, json.dumps(settings)])
    page.goto(f"{site_url}/wacky-balloon-guys{at}")
    playing(page)


def playing(page: Page) -> None:
    expect(html(page)).to_have_attribute("data-screen", "playing", timeout=30_000)  # shaders take a while without a GPU


def step(page: Page, seconds: float) -> dict:
    return page.evaluate("seconds => __wacky.step(seconds)", seconds)


def guys(page: Page) -> list[dict]:
    return page.evaluate("__wacky.guys()")


def state(page: Page) -> dict:
    return page.evaluate("__wacky.state()")


def watch(page: Page, seconds: float, every: float = 0.25) -> list[list[dict]]:
    """The guys, looked at every so often as the scene moves on."""
    return page.evaluate(
        "([n, every]) => Array.from({ length: n }, () => { __wacky.step(every); return __wacky.guys(); })",
        [round(seconds / every), every],
    )


def test_the_guys_stand_up_and_dance(page: Page, site_url, errors):
    start(page, site_url)
    step(page, 2)
    seen = watch(page, 6)
    assert len(seen[0]) == 3
    for i in range(3):
        guy = [look[i] for look in seen]
        assert max(g["highest"] for g in guy) > 4.5, "never stood up"
        heads = [g["head"][0] for g in guy]
        assert max(heads) - min(heads) > 1, "hardly moved"
        for g in guy:
            reach = math.dist(g["head"], g["foot"])
            assert reach < g["height"] * 1.25, "came off his blower, or stretched like rubber"
    assert errors == []


def test_a_guy_falls_when_his_blower_stops_and_gets_up_when_its_back(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    step(page, 2)
    assert guys(page)[0]["pressure"] > 150
    page.fill("#fan", "0")
    expect(page.locator("#fanOut")).to_have_text("Off")
    step(page, 6)
    assert guys(page)[0]["highest"] < 2.2  # a heap on his blower
    page.fill("#fan", "100")
    assert max(look[0]["highest"] for look in watch(page, 6)) > 4
    assert errors == []


def test_wind_bends_him_over(page: Page, site_url):
    def lean(wind: float) -> float:
        start(page, site_url, {"wx": {**CALM, "wind": wind}, "count": 1})
        step(page, 2)
        seen = watch(page, 12)  # long enough that no one swing of his decides it
        return sum(guy["head"][0] - guy["foot"][0] for (guy,) in seen) / len(seen)

    assert abs(lean(0)) < 1.5 < lean(60)  # metres, to the right


def test_every_weather_is_drawn(page: Page, site_url, errors):
    """Rain, snow, the twister and the bolt each have shaders of their own, first compiled when they're needed."""
    start(page, site_url)
    names = page.locator("#presets button").all_inner_texts()
    assert len(names) == 9
    for name in names:
        page.click(f"#presets button[data-preset='{name}']")
        expect(page.locator("#presets button[aria-pressed=true]")).to_have_text(name)
        step(page, 1.5)
    page.click("#pressBtn")
    page.click("#boltBtn")
    after = step(page, 0.2)
    assert after["screen"] == "playing" and after["weather"]["strikes"] >= 1
    assert page.locator("#blowerPa").inner_text().endswith(" Pa")
    assert errors == []


def test_the_scene_looks_like_a_car_lot_with_a_red_guy_in_it(page: Page, site_url):
    def colour(x: float, y: float) -> list[int]:
        return page.evaluate("([x, y]) => __wacky.colour(x, y)", [x, y])

    start(page, site_url, {"wx": {**CALM, "cloud": 0}, "count": 1})
    step(page, 2)
    red, green, blue = colour(20, 90)
    assert blue > red + 40 and blue > 120, "a clear sky"
    at = page.evaluate("__wacky.where(0, 0.12)")  # his ankles, below the lettering
    red, green, blue = colour(at["x"], at["y"])
    assert red > 120 and red > 2 * green and red > 2 * blue, "the middle guy is red"

    page.click("#presets button[data-preset='Night shift']")
    step(page, 4)
    assert max(colour(20, 90)) < 90, "a night sky"


def test_weather_is_kept_by_the_ground_and_the_sliders_say_what_they_do(page: Page, site_url):
    start(page, site_url, {"wx": CALM, "count": 1})
    page.click("#presets button[data-preset='Blizzard']")
    expect(page.locator("#rainName")).to_have_text("Snow")
    expect(page.locator("#tempOut")).to_have_text("−9 °C")
    expect(page.locator("#rainOut")).to_have_text("Whiteout")
    assert step(page, 6)["weather"]["snowCover"] > 0.15

    page.fill("#temp", "20")
    expect(page.locator("#rainName")).to_have_text("Rain")
    expect(page.locator("#rainOut")).to_have_text("Torrential")
    expect(page.locator("#presets button[aria-pressed=true]")).to_have_count(0)  # it isn't the preset any more
    weather = step(page, 6)["weather"]
    assert weather["wet"] > 0.5 and weather["puddle"] > 0.05
    page.fill("#rain", "0")
    assert step(page, 10)["weather"]["wet"] < weather["wet"]


def test_the_wind_dial_takes_a_drag_or_the_arrow_keys(page: Page, site_url):
    start(page, site_url, {"wx": CALM, "count": 1})
    dial = page.locator("#dial")
    expect(page.locator("#windName")).to_have_text("Calm")
    box = dial.bounding_box()
    middle = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(*middle)
    page.mouse.down()
    page.mouse.move(middle[0] + box["width"] * 0.4, middle[1], steps=3)
    page.mouse.up()
    blowing = state(page)["settings"]["wx"]
    assert blowing["wind"] > 60
    assert "to the right" in dial.get_attribute("aria-valuetext")

    dial.press("ArrowDown")
    assert state(page)["settings"]["wx"]["wind"] == blowing["wind"] - 3
    dial.press("ArrowRight")
    assert state(page)["settings"]["wx"]["dir"] > blowing["dir"]
    # Up on the dial is away from the eye, so turning the view turns the arrow.
    before = page.locator("#arm").get_attribute("d")
    page.locator("#view").press("ArrowRight")
    step(page, 0.1)
    assert page.locator("#arm").get_attribute("d") != before


def test_dragging_a_guy_pulls_him_and_dragging_the_sky_looks_round(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    step(page, 2)
    chest = page.evaluate("__wacky.where(0, 0.45)")
    page.mouse.move(chest["x"], chest["y"])
    expect(html(page)).to_have_attribute("data-hand", "idle")
    page.mouse.down()
    expect(html(page)).to_have_attribute("data-hand", "pulling")
    page.mouse.move(chest["x"] - 200, chest["y"], steps=4)
    step(page, 0.7)
    assert page.evaluate("__wacky.where(0, 0.45)")["x"] < chest["x"] - 60
    page.mouse.up()
    expect(html(page)).to_have_attribute("data-hand", "idle")

    eye = state(page)["eye"]
    page.mouse.move(60, 200)
    page.mouse.down()
    expect(html(page)).to_have_attribute("data-hand", "looking")
    page.mouse.move(260, 240, steps=4)
    page.mouse.up()
    expect(html(page)).to_have_attribute("data-hand", "idle")
    turned = state(page)["eye"]
    assert turned["az"] < eye["az"] - 0.5 and turned["el"] > eye["el"]
    page.mouse.wheel(0, -300)
    page.wait_for_function("zoom => __wacky.state().eye.zoom < zoom", arg=eye["zoom"])
    page.mouse.dblclick(60, 200)
    assert state(page)["eye"] == eye
    assert errors == []


def test_two_fingers_zoom_and_one_left_down_goes_on_looking(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    step(page, 1)

    def finger(kind: str, which: int, x: float, y: float) -> None:
        page.evaluate(
            """([kind, pointerId, clientX, clientY]) => document.getElementById('view').dispatchEvent(
                 new PointerEvent(kind, { pointerId, clientX, clientY, pointerType: 'touch', bubbles: true }))""",
            [kind, which, x, y],
        )

    hand = html(page)
    finger("pointerdown", 1, 40, 200)
    expect(hand).to_have_attribute("data-hand", "looking")
    finger("pointerdown", 2, 140, 200)
    expect(hand).to_have_attribute("data-hand", "pinching")
    before = state(page)["eye"]["zoom"]
    finger("pointermove", 2, 240, 200)  # twice as far apart: twice as close
    assert state(page)["eye"]["zoom"] == pytest.approx(before / 2)
    finger("pointerup", 1, 40, 200)
    expect(hand).to_have_attribute("data-hand", "looking")
    turned = state(page)["eye"]["az"]
    finger("pointermove", 2, 300, 200)
    assert state(page)["eye"]["az"] < turned
    finger("pointercancel", 2, 300, 200)
    expect(hand).to_have_attribute("data-hand", "idle")
    finger("pointerup", 2, 300, 200)  # a finger that's already gone
    expect(hand).to_have_attribute("data-hand", "idle")
    assert errors == []


@pytest.mark.parametrize("how", ["tap", "key"])
def test_a_tap_or_the_space_bar_pushes_a_guy(page: Page, site_url, how):
    start(page, site_url, {"wx": CALM, "count": 1})
    step(page, 2)
    chest = page.evaluate("__wacky.where(0, 0.6)")
    before = guys(page)[0]["overall"]
    if how == "tap":
        page.mouse.click(chest["x"], chest["y"])
    else:
        page.locator("#view").press("Space")
    pushed = guys(page)[0]["overall"]
    # Metres a second, away from the eye, for all of him: bent double, it can be his head that's in front of his
    # chest, and gets the push. The weakest of a thousand taps was 0.3.
    assert pushed[2] < before[2] - 0.15
    expect(html(page)).to_have_attribute("data-hand", "idle")


@pytest.mark.parametrize("closer", [1, 0.25])
def test_a_click_anywhere_on_him_reaches_him(page: Page, site_url, errors, closer):
    """A click counted within 9 pixels of a corner of his cloth. On a big screen, or zoomed in, the corners are
    further apart than that, so clicks in between, squarely on him, went through him and turned the view instead."""
    page.set_viewport_size({"width": 2560, "height": 1440})
    start(page, site_url, {"wx": CALM, "count": 1})
    step(page, 2)
    if closer < 1:
        page.evaluate(
            """by => document.getElementById('view').dispatchEvent(
                 new WheelEvent('wheel', { deltaY: Math.log(by) / 0.0011, cancelable: true }))""",
            closer,
        )
    # Up his front, down the middle and a little to each side, at moments of the dance; each click says what it did.
    # So does one in each corner of the view, off the controls.
    did, corners = page.evaluate(
        """() => {
      const view = document.getElementById('view'), did = [], corners = [];
      const click = (x, y) => {
        const at = { pointerId: 1, pointerType: 'mouse', clientX: x, clientY: y, bubbles: true };
        view.dispatchEvent(new PointerEvent('pointerdown', at));
        const hand = document.documentElement.dataset.hand;
        view.dispatchEvent(new PointerEvent('pointercancel', at));
        return hand;
      };
      for (let n = 0; n < 12; n++) {
        __wacky.step(0.35);
        for (let up = 0.2; up < 0.9; up += 0.03) for (const side of [-12, 0, 12]) {
          const { x: middle, y } = __wacky.where(0, up), x = middle + side;
          if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) continue;
          did.push(click(x, y));
        }
        for (const [x, y] of [[200, 200], [2000, 200], [200, 1240], [2400, 1240]]) corners.push(click(x, y));
      }
      return [did, corners];
    }"""
    )
    assert len(did) > 50
    assert did.count("pulling") == len(did), f"{did.count('looking')} of {len(did)} missed him"
    # Well clear of him, it's still the sky. Zoomed in, he swings through any one corner now and then, but never most of
    # them for long: in 1,600 moments he was never in more than 13 of 48 running.
    assert corners.count("looking") > len(corners) / 2, f"{corners.count('pulling')} of {len(corners)} caught him"
    assert errors == []


def test_a_direct_hit_trips_the_breaker_for_a_moment(page: Page, site_url):
    start(page, site_url, {"wx": CALM, "count": 1})
    step(page, 2)
    full = guys(page)[0]["pressure"]
    page.evaluate("Math.random = () => 0.3")  # near, not far
    page.click("#boltBtn")
    expect(page.locator("#hint")).to_have_text("Direct hit! That tripped the breaker.")
    dark = step(page, 0.8)
    assert dark["weather"]["power"] < 0.1
    assert guys(page)[0]["pressure"] < full * 0.7
    assert step(page, 4)["weather"]["power"] > 0.9
    assert max(look[0]["pressure"] for look in watch(page, 2)) > full * 0.7


@pytest.mark.browser_context_args(reduced_motion="reduce")
def test_lightning_doesnt_flash_hard_with_reduced_motion(page: Page, site_url):
    start(page, site_url, {"wx": CALM, "count": 1})
    page.evaluate("Math.random = () => 0.3")
    page.click("#boltBtn")
    flashes = page.evaluate("Array.from({ length: 20 }, () => __wacky.step(1 / 30).weather.flash)")
    assert 0 < max(flashes) < 1
    assert all(later <= sooner for sooner, later in zip(flashes, flashes[1:], strict=False)), "it flickered"


def test_the_scene_waits_while_the_tab_is_hidden(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    page.evaluate("__wacky.roll()")
    page.wait_for_function("__wacky.state().time > 0.2")
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-screen", "paused")
    at = state(page)["time"]
    page.wait_for_timeout(400)
    assert state(page)["time"] == at

    page.evaluate(HIDE, False)
    expect(html(page)).to_have_attribute("data-screen", "playing")
    page.wait_for_function("at => __wacky.state().time > at + 0.1", arg=at)
    # Hidden and shown again and again, there's still only the one loop.
    for hidden in [True, False] * 5:
        page.evaluate(HIDE, hidden)
    passed = page.evaluate("""async () => {
      const at = performance.now(), from = __wacky.state().time;
      await new Promise((done) => setTimeout(done, 1200));
      return (__wacky.state().time - from) / ((performance.now() - at) / 1000);
    }""")
    assert 0 < passed < 1.3  # seconds in the scene to each real one
    assert errors == []


def test_settings_are_kept(page: Page, site_url):
    start(page, site_url)
    page.click("#presets button[data-preset='Golden hour']")
    page.click("#more")
    page.fill("#word", "Free hugs")
    page.click("#outfits button[data-outfit=neon]")
    page.click("#slowBtn")
    page.wait_for_function(
        "key => { const s = JSON.parse(localStorage.getItem(key)); return s?.slow && s.word === 'Free hugs'; }", arg=KEY
    )
    page.reload()
    playing(page)
    expect(page.locator("#presets button[aria-pressed=true]")).to_have_text("Golden hour")
    expect(page.locator("#hourOut")).to_have_text("8:05 pm")
    expect(page.locator("#count")).to_have_text("4")
    expect(page.locator("#word")).to_have_value("Free hugs")
    expect(page.locator("#outfits button[data-outfit=neon]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#slowBtn")).to_have_attribute("aria-pressed", "false")  # slow motion is for the moment
    assert len(guys(page)) == 4


def test_kept_settings_that_make_no_sense_are_put_right(page: Page, site_url, errors):
    junk = {
        "wx": {"wind": "gale", "hour": 99, "temp": -400, "rain": None},
        "preset": "Monsoon",
        "count": 40,
        "outfit": "constructor",
        "word": 5,
        "tab": "nowhere",
    }
    start(page, site_url, junk)
    settings = step(page, 0.5)["settings"]
    assert settings["count"] == 5 and settings["outfit"] == "lot" and settings["word"] == "5"
    assert settings["wx"]["wind"] == 9 and settings["wx"]["hour"] == 23.99 and settings["wx"]["temp"] == -20
    assert settings["preset"] == ""
    expect(html(page)).to_have_attribute("data-tab", "weather")
    assert errors == []


def test_sound_waits_for_a_tap_and_stops_with_the_tab(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    expect(html(page)).to_have_attribute("data-sound", "off")
    page.click("#soundBtn")
    expect(html(page)).to_have_attribute("data-sound", "playing")
    expect(page.locator("#soundBtn")).to_have_attribute("aria-pressed", "true")
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-sound", "waiting")
    page.evaluate(HIDE, False)
    expect(html(page)).to_have_attribute("data-sound", "playing")

    # It's remembered, but nothing sounds until somebody taps.
    page.wait_for_function("key => JSON.parse(localStorage.getItem(key))?.sound === true", arg=KEY)
    page.reload()
    playing(page)
    expect(html(page)).to_have_attribute("data-sound", "waiting")
    page.click("#gustBtn")
    expect(html(page)).to_have_attribute("data-sound", "playing")
    page.click("#soundBtn")
    expect(html(page)).to_have_attribute("data-sound", "off")
    assert errors == []


def test_the_controls_fold_away_on_a_phone(page: Page, site_url):
    page.set_viewport_size(PHONE)
    start(page, site_url, {"wx": CALM, "count": 1})
    # One page of them at a time.
    expect(page.locator("#dial")).to_be_visible()
    expect(page.locator("#hour")).to_be_hidden()
    page.click("#skyTab")
    expect(html(page)).to_have_attribute("data-tab", "sky")
    expect(page.locator("#hour")).to_be_visible()
    expect(page.locator("#dial")).to_be_hidden()
    page.locator("#skyTab").press("ArrowRight")
    expect(page.locator("#guysTab")).to_be_focused()
    expect(page.locator("#word")).to_be_visible()

    fold = page.locator("#fold")
    page.click("#fold")
    expect(fold).to_have_attribute("aria-expanded", "false")
    page.wait_for_function("document.getElementById('panel').getAnimations().length === 0")
    assert fold.bounding_box()["y"] > PHONE["height"] - 100
    expect(page.locator("#word")).to_be_hidden()  # nor can the Tab key find it
    expect(page.locator("#presets button").first).to_be_visible()
    page.click("#fold")
    expect(fold).to_have_attribute("aria-expanded", "true")


@pytest.mark.parametrize(
    "size",
    [(340, 560), (375, 667), (430, 932), (740, 360), (820, 1180), (1280, 800)],
    ids=lambda size: "x".join(map(str, size)),
)
def test_the_controls_fit_and_leave_the_guys_in_view(page: Page, site_url, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    start(page, site_url, {"wx": CALM, "count": 1, "fan": 1})
    step(page, 3)
    for tab in ["guys", "sky", "weather"]:
        if page.locator("#tabs").is_visible():
            page.click(f"#{tab}Tab")
        assert page.evaluate("document.documentElement.scrollWidth") <= size[0]
        spilling = page.evaluate("""() => {
          const panel = document.getElementById('panel').getBoundingClientRect();
          return [...document.querySelectorAll('#panel .pane *')].filter((el) => {
            const box = el.getBoundingClientRect();
            return box.width && (box.left < panel.left - 0.5 || box.right > panel.right + 0.5);
          }).map((el) => el.id || el.outerHTML.slice(0, 60));
        }""")
        assert spilling == []
    step(page, 1)
    panel = page.locator("#panel").bounding_box()
    foot = page.evaluate("__wacky.where(0, 0)")
    assert 0 < foot["x"] < size[0] and 0 < foot["y"] < size[1]
    beside, above = foot["x"] < panel["x"], foot["y"] < panel["y"]
    assert beside or above, "he's behind the controls"


def test_the_controls_are_there_before_the_scene_is(page: Page, site_url):
    """Setting up the graphics takes a moment. The controls don't wait for it, and nothing moves when it's done."""
    page.set_viewport_size(PHONE)
    page.add_init_script("window.requestAnimationFrame = () => 0")  # so the scene never starts
    page.goto(f"{site_url}/wacky-balloon-guys")
    expect(html(page)).to_have_attribute("data-screen", "starting")
    expect(page.locator("#tempOut")).to_have_text("22 °C")
    expect(page.locator("#presets button[aria-pressed=true]")).to_have_text("Perfect day")
    hint, panel = page.locator("#hint").bounding_box(), page.locator("#panel").bounding_box()
    assert panel["y"] - 40 < hint["y"] + hint["height"] < panel["y"]
    page.fill("#temp", "5")  # a change made this early is kept for when it does
    expect(page.locator("#tempOut")).to_have_text("5 °C")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_controls_follow_the_devices_colours(page: Page, site_url, scheme):
    page.emulate_media(color_scheme=scheme)
    page.goto(f"{site_url}/wacky-balloon-guys#debug")
    panel = page.evaluate("getComputedStyle(document.getElementById('panel')).backgroundColor")
    assert panel == {"light": "rgb(255, 198, 41)", "dark": "rgb(28, 26, 22)"}[scheme]


def test_without_webgl_2_a_card_says_so_and_takes_the_feedback_link(page: Page, site_url, errors):
    page.add_init_script("""{
      const { getContext } = HTMLCanvasElement.prototype;
      HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
        return kind === 'webgl2' ? null : getContext.call(this, kind, ...rest);
      };
    }""")
    page.goto(f"{site_url}/wacky-balloon-guys")
    expect(html(page)).to_have_attribute("data-screen", "failed")
    card = page.locator("#oops")
    expect(card).to_contain_text("WebGL 2")
    expect(card.get_by_role("link", name="Send feedback")).to_be_visible()
    expect(card.get_by_role("button", name="Try again")).to_be_hidden()  # it'd only fail again
    expect(page.locator("#panel")).to_be_hidden()
    assert errors == []


def test_a_slow_screen_still_gets_a_picture_into_the_replay(page: Page, site_url, errors):
    """One is due every two seconds. Counted in the scene's time, which slow frames hold back, that came to ten or more."""
    page.add_init_script(
        "const raf = requestAnimationFrame.bind(window); window.requestAnimationFrame = (f) => setTimeout(() => raf(f), 500)"
    )
    start(page, site_url, at="")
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


def test_losing_the_graphics_offers_to_start_again(page: Page, site_url):
    start(page, site_url, {"wx": CALM, "count": 1})
    page.evaluate(
        "document.getElementById('view').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext()"
    )
    expect(html(page)).to_have_attribute("data-screen", "failed")
    expect(page.locator("#panel")).to_be_hidden()
    page.click("#again")
    playing(page)
    expect(page.locator("#panel")).to_be_visible()


def test_the_pressure_view_writes_only_what_changed(page: Page, site_url):
    """tests/test_games.py watches the page as it opens; this is with every readout showing, in a gale."""
    start(page, site_url, {"wx": {**CALM, "wind": 70, "gust": 1}, "count": 2, "press": True}, at="")
    expect(page.locator("#gauge")).to_be_visible()
    assert repeated_no_op_writes(page) == {}
