"""Wacky Balloon Guys' designer: a guy's colours, print, build, face, hair and hat, and the photo booth.

The photos here are drawn by the page, never anybody's: a head of one flat
colour on another, so that a test can tell from a colour which photo it's
looking at. tests/test_telemetry.py checks that a photo is never in a session
replay.
"""

from __future__ import annotations

import base64
import json

import pytest
from playwright.sync_api import Locator, Page, expect

from page_changes import repeated_no_op_writes
from test_wacky_balloon_guys import CALM, HIDE, KEY, PHONE, guys, html, start, state, step, watch

PHOTOS = "wacky-balloon-guys:photos"
RED, GREY, BLUE = "rgb(235, 60, 60)", "rgb(150, 150, 150)", "rgb(60, 60, 235)"


def design(page: Page, leaf: str = "looks") -> None:
    """Open the designer at one of its pages."""
    page.click("#designBtn")
    expect(html(page)).to_have_attribute("data-design", "looks")
    if leaf != "looks":
        page.click(f"#{leaf}Tab")
        expect(html(page)).to_have_attribute("data-design", leaf)


def look(page: Page, guy: int = 0) -> dict:
    return state(page)["settings"]["mine"][guy]


def pick(page: Page, row: str, name: str) -> Locator:
    button = page.locator(f"#{row}Tiles [data-pick={name}]")
    button.click()
    return button


def colour(page: Page, up: float, guy: int = 0) -> list[int]:
    """The colour on the screen, `up` of the way from a guy's foot to the top of his head."""
    at = page.evaluate("([guy, up]) => __wacky.where(guy, up)", [guy, up])
    return page.evaluate("({ x, y }) => __wacky.colour(x, y)", at)


def test_a_design_is_worn_and_kept_apart_from_the_ready_made_outfits(page: Page, site_url, errors):
    # With no lettering, so there's only cloth where his colour's looked at.
    start(page, site_url, {"wx": CALM, "count": 2, "outfit": "neon", "word": ""})
    expect(page.locator("#yours")).to_be_hidden()
    design(page)
    expect(page.locator("#presets")).to_be_hidden()  # the designer has the controls to itself
    page.click("#lookTiles [data-look=Clown]")
    page.click("#coloursTab")
    page.click("#swatches [aria-label=Blue]")
    expect(page.locator("#swatches [aria-label=Blue]")).to_have_attribute("aria-pressed", "true")
    page.click("#bodyTab")
    pick(page, "print", "plain")
    expect(page.locator("#printName")).to_have_text("Plain")
    page.click("#faceTab")
    pick(page, "eyes", "stars")
    pick(page, "extras", "specs")
    nose = page.locator("#extrasTiles [data-pick=nose]")
    expect(nose).to_have_attribute("aria-pressed", "true")
    nose.click()
    expect(nose).to_have_attribute("aria-pressed", "false")
    page.click("#hairTab")
    pick(page, "hat", "crown")
    him = look(page)
    assert him["body"] == "#1460d2" and him["print"] == "plain" and him["eyes"] == "stars" and him["hat"] == "crown"
    assert him["extras"] == ["blush", "specs", "bowtie"]
    assert look(page, 1)["body"] == "#ff2d9b", "the other guy is as he was"
    page.click("#looksTab")  # which stands back, to see all of him
    step(page, 4)
    red, green, blue = colour(page, 0.2)
    assert blue > 90 and blue > 1.6 * red, "he's blue"

    page.click("#doneBtn")
    expect(html(page)).to_have_attribute("data-design", "off")
    expect(page.locator("#designBtn")).to_be_focused()
    expect(page.locator("#yours")).to_have_attribute("aria-pressed", "true")
    page.click("#outfits [data-outfit=lot]")  # which leaves the design where it was
    page.wait_for_function("key => JSON.parse(localStorage.getItem(key)).outfit === 'lot'", arg=KEY)
    page.reload()
    expect(html(page)).to_have_attribute("data-screen", "playing", timeout=30_000)
    page.click("#yours")
    assert look(page) == him
    design(page)  # where he stands still
    step(page, 4)
    red, green, blue = colour(page, 0.2)
    assert blue > 1.6 * red
    assert errors == []


def test_every_choice_can_be_worn(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    design(page)
    for leaf, rows in {
        "body": ["print"],
        "face": ["eyes", "brows", "mouth", "extras"],
        "hair": ["hairdo", "hat"],
    }.items():
        page.click(f"#{leaf}Tab")
        for row in rows:
            tiles = page.locator(f"#{row}Tiles button")
            names = tiles.evaluate_all("tiles => tiles.map((tile) => tile.dataset.pick)")
            assert len(names) >= 6
            for name in names:
                on = page.evaluate(
                    """([row, name]) => {
                      const tile = document.querySelector(`#${row}Tiles [data-pick=${name}]`);
                      if (tile.getAttribute('aria-pressed') === 'false') tile.click();
                      __wacky.step(1 / 60);
                      return tile.getAttribute('aria-pressed');
                    }""",
                    [row, name],
                )
                assert on == "true", f"{row}: {name}"
            blank = tiles.evaluate_all(
                """tiles => tiles.filter((tile) => {
                  const c = tile.querySelector('canvas');
                  return !c.getContext('2d').getImageData(0, 0, c.width, c.height).data.some(Boolean);
                }).map((tile) => tile.dataset.pick)"""
            )
            assert blank == []
    step(page, 2)
    assert guys(page)[0]["highest"] > 4
    assert errors == []


def test_closing_without_a_change_keeps_the_outfit(page: Page, site_url):
    start(page, site_url, {"wx": CALM, "count": 1, "outfit": "winter"})
    design(page)
    page.keyboard.press("Escape")
    expect(html(page)).to_have_attribute("data-design", "off")
    settings = state(page)["settings"]
    assert settings["outfit"] == "winter" and settings["mine"] is None
    expect(page.locator("#yours")).to_be_hidden()


def test_undo_takes_back_one_thing_at_a_time(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    design(page, "body")
    undo = page.locator("#undoBtn")
    expect(undo).to_be_disabled()
    pick(page, "print", "stars")
    # A drag along a slider is one change, however many places it stops.
    page.evaluate("""() => {
      const tall = document.getElementById('tall');
      for (const to of [95, 90, 85, 80]) {
        tall.value = to;
        tall.dispatchEvent(new Event('input', { bubbles: true }));
      }
    }""")
    expect(page.locator("#tallOut")).to_have_text("4.6 m")
    undo.click()
    expect(page.locator("#tallOut")).to_have_text("5.7 m")
    assert look(page)["print"] == "stars"
    undo.click()
    assert look(page)["print"] == "plain"
    expect(undo).to_be_disabled()
    page.click("#looksTab")
    page.click("#dice")
    assert look(page) != look(page, 1)
    undo.click()
    assert look(page)["print"] == "plain"
    assert errors == []


def test_he_is_sewn_to_size_and_still_dances(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    step(page, 1)
    before = guys(page)[0]
    design(page, "body")
    for id_, to in {"tall": "72", "wide": "130", "reach": "50"}.items():
        page.fill(f"#{id_}", to)
    page.wait_for_function("__wacky.guys()[0].height < 4.2")
    assert guys(page)[0]["foot"] == before["foot"]
    expect(page.locator("#wideOut")).to_have_text("65 cm")
    page.click("#doneBtn")
    step(page, 3)
    seen = [look[0] for look in watch(page, 6)]
    assert max(guy["highest"] for guy in seen) > 3.5, "never stood up"
    heads = [guy["head"][0] for guy in seen]
    assert max(heads) - min(heads) > 0.5, "hardly moved"
    assert errors == []


def test_he_stands_still_to_be_dressed(page: Page, site_url):
    """Out of the wind, and with less of his air let out, so that what's chosen can be seen."""
    start(page, site_url, {"wx": {**CALM, "wind": 60, "gust": 0.8}, "count": 1})

    def sway() -> float:
        heads = [look[0]["head"][0] for look in watch(page, 4)]
        return max(heads) - min(heads)

    step(page, 2)
    design(page)
    step(page, 5)
    assert sway() < 1.6  # it's under 1, and over 2.8 once he's back in the wind
    assert guys(page)[0]["highest"] > 5.4
    page.click("#doneBtn")
    step(page, 3)
    assert sway() > 2


def test_his_own_lettering_lasts_until_the_lots_is_changed(page: Page, site_url):
    start(page, site_url, {"wx": CALM, "count": 2, "word": "BIG DEAL"})
    design(page, "body")
    own = page.locator("#ownWord")
    expect(own).to_have_value("BIG")
    own.fill("Zoom")
    page.wait_for_function("__wacky.state().settings.mine[0].word === 'Zoom'")
    page.click("#chips [data-slot='1']")
    expect(own).to_have_value("DEAL")
    page.click("#chips [data-slot='0']")
    expect(own).to_have_value("Zoom")
    page.click("#doneBtn")
    page.fill("#word", "Hot dogs")
    assert look(page)["word"] is None
    design(page, "body")
    expect(own).to_have_value("Hot")


def test_the_guy_is_picked_from_the_row_or_with_a_tap(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 2})
    design(page)
    chosen = page.locator("#chips [aria-pressed=true]")
    expect(chosen).to_have_attribute("aria-label", "The guy in the middle")
    page.click("#another")
    expect(chosen).to_have_attribute("aria-label", "The guy on the right")
    assert len(guys(page)) == 3
    step(page, 4)
    page.click("#lookTiles [data-look=Bee]")
    assert look(page, 2)["print"] == "hoops" and look(page, 0)["print"] != "hoops"

    page.click("#chips [data-slot='0']")
    step(page, 4)
    chest = page.evaluate("__wacky.where(2, 0.5)")
    page.mouse.click(chest["x"], chest["y"])
    expect(chosen).to_have_attribute("aria-label", "The guy on the right")
    page.click("#another")
    page.click("#another")
    expect(page.locator("#another")).to_be_hidden()
    assert len(guys(page)) == 5
    assert errors == []


def test_colours_he_has_nowhere_to_wear_cant_be_picked(page: Page, site_url):
    start(page, site_url, {"wx": CALM, "count": 1, "word": ""})
    design(page, "colours")
    parts = page.locator("#parts button")
    expect(parts.filter(has_text="Letters")).to_be_disabled()
    expect(parts.filter(has_text="Hat")).to_be_disabled()
    page.click("#hairTab")
    pick(page, "hat", "topper")
    page.click("#coloursTab")
    parts.filter(has_text="Hat").click()
    page.evaluate("""() => {
      const dye = document.getElementById('dye');
      dye.value = '#123456';
      dye.dispatchEvent(new Event('input', { bubbles: true }));
    }""")
    assert look(page)["hatC"] == "#123456"
    # The hat goes, and the colours turn to something he still has.
    page.click("#hairTab")
    pick(page, "hat", "none")
    page.click("#coloursTab")
    expect(parts.filter(has_text="Body")).to_have_attribute("aria-pressed", "true")


def test_kept_designs_that_make_no_sense_are_put_right(page: Page, site_url, errors):
    junk = {
        "body": "red; background: url(//example.com)",
        "print": "toString",
        "extras": ["nose", "constructor", 4],
        "tall": 90,
        "wide": None,
        "hat": "__proto__",
        "photo": "gone",
        "word": "Far too long for a chest",
    }
    start(page, site_url, {"wx": CALM, "count": 2, "outfit": "mine", "mine": [junk, "nonsense"]})
    him = look(page)
    assert him["body"] == "#e2201c" and him["print"] == "plain" and him["hat"] == "none" and him["photo"] == ""
    assert him["extras"] == ["nose"] and him["tall"] == 1.15 and him["wide"] == 1 and him["word"] == "Far too "
    assert look(page, 1)["body"] == "#1460d2"
    assert len(state(page)["settings"]["mine"]) == 5
    step(page, 1)

    start(page, site_url, {"wx": CALM, "count": 1, "outfit": "mine"})  # and there aren't any
    assert state(page)["settings"]["outfit"] == "lot"
    assert errors == []


@pytest.mark.parametrize(
    "size",
    [(340, 560), (375, 667), (430, 932), (740, 360), (820, 1180), (1280, 800)],
    ids=lambda size: "x".join(map(str, size)),
)
def test_the_designer_fits_and_leaves_him_in_view(page: Page, site_url, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    start(page, site_url, {"wx": CALM, "count": 5, "shut": False, "tab": "guys"})
    design(page)
    step(page, 4)
    for leaf in ["looks", "colours", "body", "face", "hair"]:
        page.click(f"#{leaf}Tab")
        step(page, 1)
        assert page.evaluate("document.documentElement.scrollWidth") <= size[0]
        spilling = page.evaluate("""() => {
          const panel = document.getElementById('panel').getBoundingClientRect();
          return [...document.querySelectorAll('#designer *')].filter((el) => {
            const box = el.getBoundingClientRect();
            return box.width && !el.closest('.tiles, #parts') && (box.left < panel.left - 0.5 || box.right > panel.right + 0.5);
          }).map((el) => el.id || el.outerHTML.slice(0, 60));
        }""")
        assert spilling == []
        panel = page.locator("#panel").bounding_box()
        for up in [0.97, 0.88] if leaf in ("face", "hair") else [1, 0]:
            at = page.evaluate("up => __wacky.where(0, up)", up)
            assert 0 < at["x"] < size[0] and 0 < at["y"] < size[1]
            assert at["x"] < panel["x"] or at["y"] < panel["y"], f"{leaf}: he's behind the controls"
    for button in page.locator("#crew button:visible").all():
        box = button.bounding_box()
        assert box["width"] >= 34 and box["height"] >= 34


def test_the_designer_on_a_phone_folds_away_and_takes_the_arrow_keys(page: Page, site_url):
    page.set_viewport_size(PHONE)
    start(page, site_url, {"wx": CALM, "count": 1, "tab": "guys"})
    design(page)
    expect(page.locator("#looksTab")).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(page.locator("#coloursTab")).to_be_focused()
    expect(page.locator("#swatches")).to_be_visible()
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    expect(html(page)).to_have_attribute("data-design", "hair")
    page.click("#fold")
    expect(page.locator("#hatTiles")).to_be_hidden()
    expect(page.locator("#doneBtn")).to_be_visible()
    page.click("#fold")
    expect(page.locator("#hatTiles")).to_be_visible()


def test_the_open_designer_writes_only_what_changed(page: Page, site_url):
    start(page, site_url, {"wx": {**CALM, "wind": 40}, "count": 2}, at="")
    design(page, "face")
    assert repeated_no_op_writes(page) == {}


# ---- photos ----


def photo(page: Page, colour: str, behind: str = "rgb(20, 160, 40)", size: tuple[int, int] = (900, 1200)) -> dict:
    """A picture of a head: an oval of one colour where the booth's outline is, with another behind it."""
    data = page.evaluate(
        """([colour, behind, w, h]) => {
          const c = Object.assign(document.createElement('canvas'), { width: w, height: h }), x = c.getContext('2d');
          x.fillStyle = behind;
          x.fillRect(0, 0, w, h);
          x.fillStyle = colour;
          x.beginPath();
          x.roundRect(w / 2 - h * 0.31, h * 0.07, h * 0.62, h, h * 0.3);
          x.fill();
          return c.toDataURL('image/png').split(',')[1];
        }""",
        [colour, behind, *size],
    )
    return {"name": "head.png", "mimeType": "image/png", "buffer": base64.b64decode(data)}


def booth(page: Page) -> None:
    design(page, "face")
    page.click("#addPhoto")
    expect(html(page)).to_have_attribute("data-booth", "choosing")


def put(page: Page, *colours: str) -> None:
    """Choose a photo for each step, as it is."""
    for hue in colours:
        page.set_input_files("#photoFile", photo(page, hue))
        expect(html(page)).to_have_attribute("data-booth", "placing")
        page.click("#keepShot")


def test_three_photos_go_all_the_way_round_his_head(page: Page, site_url, errors):
    start(page, site_url, {"wx": {**CALM, "cloud": 1}, "count": 1})
    booth(page)
    expect(page.locator("#boothTitle")).to_have_text("From the front")
    put(page, GREY, RED, BLUE)  # his left's red, and his right's blue
    expect(html(page)).to_have_attribute("data-booth", "closed")
    expect(page.locator("#booth")).to_be_hidden()
    expect(page.locator("#eyesTiles")).to_be_hidden()  # it has eyes of its own
    expect(page.locator("#extrasTiles")).to_be_visible()  # but glasses still go on it
    step(page, 4)

    def turned(key: str) -> list[int]:
        for _ in range(17):  # a quarter of the way round
            page.locator("#view").press(key)
        step(page, 0.3)
        return colour(page, 0.92)

    front = colour(page, 0.92)
    assert max(front) - min(front) < 60, "grey in front"
    left = turned("ArrowRight")
    assert left[0] > 1.25 * left[2], "red on his left"
    turned("ArrowLeft")
    right = turned("ArrowLeft")
    assert right[2] > 1.25 * right[0], "blue on his right"

    # It's kept in this browser, apart from the settings, and it's still on him next time.
    [kept] = page.evaluate("key => JSON.parse(localStorage.getItem(key))", PHOTOS)
    assert kept["round"] is True and kept["src"].startswith("data:image/jpeg") and len(kept["src"]) < 120_000
    page.click("#doneBtn")
    page.wait_for_function("([key, id]) => localStorage.getItem(key)?.includes(id)", arg=[KEY, kept["id"]])
    page.reload()
    expect(html(page)).to_have_attribute("data-screen", "playing", timeout=30_000)
    assert look(page)["photo"] == kept["id"]
    design(page, "face")
    step(page, 4)
    front = colour(page, 0.92)
    assert max(front) - min(front) < 60
    assert errors == []


def test_one_photo_is_enough_and_deleting_it_leaves_nothing(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 2})
    booth(page)
    put(page, BLUE)
    expect(page.locator("#boothTitle")).to_have_text("Left side")
    page.locator(".enough:visible").click()
    expect(html(page)).to_have_attribute("data-booth", "closed")
    expect(page.locator("#photoName")).to_have_text("A photo")
    step(page, 4)
    red, green, blue = colour(page, 0.92)
    assert blue > 1.5 * red
    # Anyone can wear it, whatever else he starts from.
    page.click("#chips [data-slot='1']")
    page.locator("#photoTiles [data-photo]").last.click()
    page.click("#looksTab")
    page.click("#lookTiles [data-look=Pirate]")
    assert look(page, 0)["photo"] == look(page, 1)["photo"] != ""

    page.click("#faceTab")
    page.click("#binPhoto")
    assert look(page, 0)["photo"] == look(page, 1)["photo"] == ""
    assert page.evaluate("key => localStorage.getItem(key)", PHOTOS) is None
    expect(page.locator("#photoTiles [data-photo]")).to_have_count(1)  # the drawn one
    expect(page.locator("#eyesTiles")).to_be_visible()
    while page.locator("#undoBtn").is_enabled():
        page.click("#undoBtn")
        assert look(page, 0)["photo"] == look(page, 1)["photo"] == "", "Undo brought it back"
    assert errors == []


def test_a_photo_is_moved_to_fit_the_outline(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    booth(page)
    page.set_input_files("#photoFile", photo(page, RED, size=(1600, 900)))  # wide, with a small head in the middle
    expect(html(page)).to_have_attribute("data-booth", "placing")

    def red() -> list[float]:
        """The red there is on the plate: how much of it, and the middle of it."""
        return page.evaluate("""() => {
          const { width: w, height: h } = plate, d = plate.getContext('2d').getImageData(0, 0, w, h).data;
          let n = 0, x = 0, y = 0;
          for (let i = 0; i < w * h; i++) if (d[i * 4] > 180) { n++; x += i % w; y += Math.floor(i / w); }
          return [n / (w * h), x / n, y / n];
        }""")

    box = page.locator("#plateBox").bounding_box()
    middle = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    much, x, y = red()
    page.mouse.move(*middle)
    page.mouse.down()
    page.mouse.move(middle[0] + box["width"] / 6, middle[1], steps=3)
    page.mouse.up()
    assert red()[1] > x + 15
    page.locator("#plateBox").press("ArrowUp")
    page.mouse.wheel(0, 400)
    page.wait_for_function("document.getElementById('photoSize').value < 0")
    page.fill("#photoSize", "0")
    page.fill("#photoTilt", "20")
    page.click("#flipPhoto")
    page.click("#retake")
    expect(html(page)).to_have_attribute("data-booth", "choosing")

    page.set_input_files("#photoFile", {"name": "notes.jpg", "mimeType": "image/jpeg", "buffer": b"not a picture"})
    expect(page.locator("#boothSays")).to_contain_text("couldn’t be read")
    page.click("#shutBooth")
    expect(html(page)).to_have_attribute("data-booth", "closed")
    assert state(page)["photos"] == [] and look(page)["photo"] == ""
    assert errors == []


# A camera that shows a red head, and answers when it's told to. `tracks` has every track it gave out.
CAMERA = """() => {
  window.tracks = [];
  window.answer = null;
  const c = Object.assign(document.createElement('canvas'), { width: 640, height: 480 }), x = c.getContext('2d');
  setInterval(() => {
    x.fillStyle = 'rgb(20, 160, 40)';
    x.fillRect(0, 0, 640, 480);
    x.fillStyle = 'rgb(235, 60, 60)';
    x.fillRect(170, 20, 300, 460);
  }, 50);
  navigator.mediaDevices.getUserMedia = () => new Promise((yes, no) => {
    window.answer = (allowed) => {
      if (!allowed) return no(new DOMException('Permission denied', 'NotAllowedError'));
      const stream = c.captureStream(20);
      tracks.push(...stream.getTracks());
      yes(stream);
    };
  });
}"""
OFF = "tracks.length > 0 && tracks.every((track) => track.readyState === 'ended')"


@pytest.fixture
def camera(page: Page) -> None:
    page.add_init_script(f"({CAMERA})()")


def test_the_camera_counts_down_and_is_off_once_its_done_with(page: Page, site_url, errors, camera):
    start(page, site_url, {"wx": CALM, "count": 1})
    booth(page)
    page.click("#useCamera")
    expect(html(page)).to_have_attribute("data-booth", "asking")
    page.evaluate("answer(true)")
    expect(html(page)).to_have_attribute("data-booth", "live")
    page.click("#snapBtn")
    expect(html(page)).to_have_attribute("data-booth", "counting")
    expect(page.locator("#ticker")).to_have_text("3")
    expect(html(page)).to_have_attribute("data-booth", "placing", timeout=8_000)
    page.click("#keepShot")
    expect(html(page)).to_have_attribute("data-booth", "live")  # still on, for the sides
    assert not page.evaluate(OFF)
    page.locator(".enough:visible").click()
    expect(html(page)).to_have_attribute("data-booth", "closed")
    page.wait_for_function(OFF)
    step(page, 4)
    red, green, blue = colour(page, 0.92)
    assert red > 1.5 * green
    assert errors == []


def test_the_camera_goes_off_whatever_happens(page: Page, site_url, errors, camera):
    start(page, site_url, {"wx": CALM, "count": 1})
    booth(page)
    page.click("#useCamera")
    page.evaluate("answer(false)")
    expect(html(page)).to_have_attribute("data-booth", "choosing")
    expect(page.locator("#boothSays")).to_contain_text("camera isn’t available")

    page.click("#useCamera")
    page.evaluate("answer(true)")
    expect(html(page)).to_have_attribute("data-booth", "live")
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-booth", "choosing")
    page.wait_for_function(OFF)
    page.evaluate(HIDE, False)

    # Closed while it's still asking: a camera that comes on after that is turned off again.
    page.click("#useCamera")
    expect(html(page)).to_have_attribute("data-booth", "asking")
    page.click("#shutBooth")
    expect(html(page)).to_have_attribute("data-booth", "closed")
    page.evaluate("answer(true)")
    page.wait_for_function(f"tracks.length === 2 && {OFF}")
    expect(html(page)).to_have_attribute("data-booth", "closed")
    assert errors == []


def test_a_photo_that_wont_fit_in_storage_is_still_worn(page: Page, site_url, errors):
    start(page, site_url, {"wx": CALM, "count": 1})
    page.evaluate(
        """photos => {
          const { setItem } = Storage.prototype;
          Storage.prototype.setItem = function (key, value) {
            if (key === photos) throw new DOMException('Full', 'QuotaExceededError');
            setItem.call(this, key, value);
          };
        }""",
        PHOTOS,
    )
    booth(page)
    put(page, RED)
    page.locator(".enough:visible").click()
    expect(page.locator("#hint")).to_contain_text("no room")
    assert look(page)["photo"] == state(page)["photos"][0]
    assert errors == []


def test_kept_photos_that_arent_are_left_out(page: Page, site_url, errors):
    page.goto(f"{site_url}/robots.txt")
    junk = [
        {"id": "ok1", "src": "https://example.com/face.jpg"},
        {"id": "../..", "src": "data:image/jpeg;base64,AAAA"},
        {"id": "broken", "src": "data:image/jpeg;base64,AAAA"},
        None,
    ]
    page.evaluate("([key, value]) => localStorage.setItem(key, value)", [PHOTOS, json.dumps(junk)])
    start(page, site_url, {"wx": CALM, "count": 1, "outfit": "mine", "mine": [{"photo": "broken"}]})
    page.wait_for_function("__wacky.state().photos.length === 0")
    step(page, 0.5)
    design(page, "face")
    expect(page.locator("#photoTiles [data-photo]")).to_have_count(1)
    assert errors == []
