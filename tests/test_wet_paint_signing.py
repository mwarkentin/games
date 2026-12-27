"""Wet Paint: giving a painting a title, signing it, and both going wherever the painting does.

A signature is kept as lines, in tenths of a millimetre from the bottom left of
the corner it's written in, so tests write one with the mouse or the keyboard
and ask `__paint.state().painting` what came of it. Whether it shows is asked
of a saved picture (`in_picture()`). See test_wet_paint.py, and
test_wet_paint_sharing.py for links.
"""

from __future__ import annotations

import base64
import re

import pytest
from playwright.sync_api import Locator, Page, expect

from fake_leaderboard import WORKER_URL
from fake_paintings import FakePaintings, heading_of
from test_wet_paint import BLUE, PHONE, YELLOW, all_of_it, drag, fresh_board, glob, html, playing, start, state, step
from test_wet_paint_paintings import kept, rack, records
from test_wet_paint_paintings import shut as shut_rack
from test_wet_paint_sharing import SHARE_SITE, SHEET, get_link, links, packed, says, sheet
from test_wet_paint_sharing import shut as shut_links

RED = {"red": 1}
CORNER = (900, 360)
TICK = [(0.2, 0.5), (0.4, 0.2), (0.8, 0.9)]  # across and up the corner


@pytest.fixture(autouse=True)
def on_a_phone(page: Page):
    page.set_viewport_size(PHONE)


@pytest.fixture
def paintings(page: Page) -> FakePaintings:
    fake = FakePaintings()
    page.route(re.compile(re.escape(WORKER_URL) + "/v1/paintings"), fake.handle)
    return fake


def is_now(page: Page, what: str) -> None:
    expect(html(page)).to_have_attribute("data-plate", what)


def plate(page: Page) -> Locator:
    page.click("#plateBtn")
    is_now(page, "open")
    return page.locator("#plate")


def done(page: Page) -> None:
    page.click("#plateShut")
    is_now(page, "closed")


def write(page: Page, *path: tuple[float, float]) -> None:
    """A line on the corner through these places, each as how far across it and up it."""
    box = page.locator("#pad").bounding_box()
    places = [(box["x"] + x * box["width"], box["y"] + (1 - y) * box["height"]) for x, y in path]
    page.mouse.move(*places[0])
    page.mouse.down()
    is_now(page, "writing")
    for place in places[1:]:
        page.mouse.move(*place, steps=6)
    page.mouse.up()
    is_now(page, "open")


def cross_out(page: Page) -> None:
    """A thick line through the middle of the corner, to look for in a picture."""
    for up in (0.44, 0.47, 0.5, 0.53, 0.56):
        write(page, (0.1, up), (0.9, up))


def painting(page: Page) -> dict:
    return state(page)["painting"]


def picture(page: Page):
    """Saves a picture, as a player does."""
    page.click("#handoutBtn")
    with page.expect_download() as saving:
        page.click("#saveBtn")
    return saving.value


def in_picture(page: Page, x: float, y: float) -> list[int]:
    """The colour a saved picture has at a place in the corner, across it and up it: the board's 22 by 28 cm, with a
    little of the table all round it."""
    across, up = (0.033 + 0.934 * at for at in ((22 - 9 - 0.6 + x * 9) / 22, (0.6 + y * 3.6) / 28))
    return page.evaluate(
        """async ([data, across, up]) => {
          const picture = await createImageBitmap(await (await fetch('data:image/jpeg;base64,' + data)).blob());
          const to = new OffscreenCanvas(picture.width, picture.height).getContext('2d');
          to.drawImage(picture, 0, 0);
          const [x, y] = [across * picture.width, (1 - up) * picture.height].map(Math.round);
          return [...to.getImageData(x, y, 1, 1).data].slice(0, 3);
        }""",
        [base64.b64encode(picture(page).path().read_bytes()).decode(), across, up],
    )


# ---- a title ----


def test_a_title_is_kept_with_the_painting(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    plate(page)
    expect(page.locator("#titleIn")).to_have_value("")
    page.get_by_label("Title", exact=True).fill("  Night   Watch ")
    page.keyboard.press("Enter")
    expect(page.locator("#titleIn")).to_have_value("Night Watch")
    done(page)
    kept(page)
    assert [it["title"] for it in records(page)] == ["Night Watch"]
    page.reload()
    playing(page)
    expect(page.locator("#hint")).to_have_text("“Night Watch”, just as you left it.")
    assert painting(page)["title"] == "Night Watch"
    assert picture(page).suggested_filename == "Night Watch.jpg"
    fresh_board(page)
    assert painting(page)["title"] == ""
    glob(page, "oil", BLUE, 11, 14)
    cards = rack(page)
    expect(cards.locator("span")).to_have_text(["Untitled", "Night Watch"])
    expect(cards.nth(0).locator("[data-do=open]")).to_have_accessible_name(
        re.compile("^The painting from .*, open now$")
    )
    expect(cards.nth(1).locator("[data-do=delete]")).to_have_accessible_name("Delete “Night Watch”")
    cards.nth(1).get_by_role("button", name="Copy “Night Watch”").click()
    expect(cards.locator("span")).to_have_text(["Night Watch", "Untitled", "Night Watch"])
    cards.nth(2).get_by_role("button", name="Open “Night Watch”").click()
    shut_rack(page)
    assert painting(page)["title"] == "Night Watch"
    assert errors == []


def test_a_titles_no_longer_than_there_is_room_for(page: Page, site_url, errors):
    start(page, site_url)
    plate(page)
    page.locator("#titleIn").press_sequentially("a: b/c. " + "W" * 60)
    done(page)
    title = painting(page)["title"]
    assert title == "a: b/c. " + "W" * 32
    assert picture(page).suggested_filename == "a b c " + "W" * 32 + ".jpg"
    kept(page)  # a title's worth keeping, whatever's on the board
    page.set_viewport_size({"width": 320, "height": 568})
    card = rack(page).first
    assert card.locator("span").evaluate(
        "e => e.getBoundingClientRect().right <= e.closest('li').getBoundingClientRect().right"
    )
    assert page.locator("#rack").evaluate("e => e.scrollWidth <= e.clientWidth")
    page.click("#rackShut")
    shut_rack(page)
    heading = sheet(page).locator("#handoutTitle")
    expect(heading).to_contain_text(title)
    assert heading.evaluate("e => e.scrollWidth <= e.clientWidth")
    assert page.locator("#handout").evaluate("e => e.scrollWidth <= e.clientWidth")
    page.reload()
    playing(page)
    expect(page.locator("#hint")).to_contain_text(title)
    assert page.locator("#hint").evaluate("e => e.scrollWidth <= e.clientWidth")
    assert errors == []


def test_typing_a_title_touches_nothing_else(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    before, there = state(page), all_of_it(page)
    plate(page)
    page.locator("#titleIn").press_sequentially("Zebra 3 m[]+- z")  # keys that undo, pick tools, sizes and so on
    page.keyboard.press("ArrowLeft")
    step(page, 0.3)
    assert painting(page)["title"] == "Zebra 3 m[]+- z"
    done(page)
    after = state(page)
    assert all_of_it(page)["volume"] == pytest.approx(there["volume"], rel=1e-3)
    assert [after[k] for k in ("tool", "settings", "eye")] == [before[k] for k in ("tool", "settings", "eye")]
    assert errors == []


def test_taking_a_title_away_leaves_it_untitled(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    plate(page)
    page.fill("#titleIn", "Sunrise")
    kept(page)
    page.fill("#titleIn", "")
    done(page)
    kept(page)
    page.reload()
    playing(page)
    expect(page.locator("#hint")).to_have_text("Just as you left it.")
    assert painting(page)["title"] == ""
    assert errors == []


# ---- a signature ----


def test_a_signature_goes_on_the_painting_and_stays_there(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", YELLOW, 6, 20)
    assert min(in_picture(page, 0.5, 0.5)) > 200  # a bare white board
    plate(page)
    page.click("[data-ink=red]")
    cross_out(page)
    done(page)
    signed = painting(page)["signature"]
    assert signed["ink"] == "red" and len(signed["lines"]) == 5
    for line in signed["lines"]:
        assert len(line) == 4, f"a straight line needs only its ends: {line}"
        assert line[0] == pytest.approx(90, abs=6) and line[2] == pytest.approx(810, abs=6)
        assert line[1] == pytest.approx(180, abs=26)
    red, green, blue = in_picture(page, 0.5, 0.5)
    assert red > 120 and max(green, blue) < red - 70, "it isn't in the picture"
    assert min(in_picture(page, 0.5, 0.9)) > 200, "it's all over the corner"
    kept(page)
    page.reload()
    playing(page)
    assert painting(page)["signature"] == signed
    red, green, blue = in_picture(page, 0.5, 0.5)
    assert red > 120 and max(green, blue) < red - 70
    assert errors == []


def test_paint_cant_smudge_a_signature(page: Page, site_url, errors):
    start(page, site_url)
    plate(page)
    page.click("[data-ink=red]")
    cross_out(page)
    done(page)
    signed = painting(page)["signature"]
    glob(page, "oil", BLUE, 15, 2.4, 2)
    drag(page, (13.5, 2.4), (20, 2.4), (14, 2.4))
    assert painting(page)["signature"] == signed
    red, green, blue = in_picture(page, 0.8, 0.5)  # where the paint's thin: it stands out from the board elsewhere
    assert red > 120 and blue < red - 40, "the paint's over it"
    red, green, blue = in_picture(page, 0.5, 0.75)
    assert blue > red + 40, "there's no paint there to go over"
    assert errors == []


def test_a_sharp_corner_and_a_dot(page: Page, site_url, errors):
    start(page, site_url)
    plate(page)
    write(page, *TICK)
    write(page, (0.5, 0.5))
    line, dot = painting(page)["signature"]["lines"]
    assert dot == [450, 180]
    assert 6 <= len(line) <= 12, f"{len(line) // 2} points for three"
    bottom = min(range(1, len(line), 2), key=lambda i: line[i])
    assert (line[bottom - 1], line[bottom]) == (pytest.approx(360, abs=12), pytest.approx(72, abs=12))
    # A line that goes over the edge stops there, and letting go out there doesn't shut the sheet.
    box = page.locator("#pad").bounding_box()
    page.mouse.move(box["x"] + 40, box["y"] + 40)
    page.mouse.down()
    page.mouse.move(2, 2, steps=4)
    page.mouse.up()
    is_now(page, "open")
    x, y = painting(page)["signature"]["lines"][2][-2:]
    assert 0 <= x < 20 and CORNER[1] - 20 < y <= CORNER[1]
    page.mouse.click(2, 2)  # which a click out there does
    is_now(page, "closed")
    assert errors == []


def test_signing_from_the_keyboard(page: Page, site_url, errors):
    start(page, site_url)
    eye = state(page)["eye"]
    plate(page)
    page.locator("#pad").focus()
    page.keyboard.down("ArrowRight")
    step(page, 0.5)
    page.keyboard.up("ArrowRight")
    assert painting(page)["signature"] is None  # that only moved the pen
    page.keyboard.down(" ")
    is_now(page, "writing")
    page.keyboard.down("ArrowRight")
    step(page, 1)
    page.keyboard.up("ArrowRight")
    page.keyboard.down("ArrowUp")
    step(page, 0.3)
    page.keyboard.up("ArrowUp")
    page.keyboard.up(" ")
    is_now(page, "open")
    (line,) = painting(page)["signature"]["lines"]
    assert line[0] == pytest.approx(135 + 130, abs=15) and line[1] == 180
    assert line[-2] == pytest.approx(line[0] + 260, abs=15) and line[-1] == pytest.approx(180 + 78, abs=15)
    assert len(line) == 6
    # Escape in the middle of a line keeps it, and puts the sheet away.
    page.keyboard.down(" ")
    is_now(page, "writing")
    page.keyboard.press("Escape")
    is_now(page, "closed")
    page.keyboard.up(" ")
    assert len(painting(page)["signature"]["lines"]) == 2
    assert state(page)["eye"] == eye, "the arrows turned the table as well"
    expect(page.locator("#plateBtn")).to_be_focused()
    assert errors == []


def test_shutting_the_sheet_in_the_middle_of_a_line(page: Page, site_url, errors):
    start(page, site_url)
    plate(page)
    box = page.locator("#pad").bounding_box()
    page.mouse.move(box["x"] + 40, box["y"] + 40)
    page.mouse.down()
    page.mouse.move(box["x"] + 90, box["y"] + 40, steps=3)
    page.keyboard.press("Escape")
    is_now(page, "closed")
    assert len(painting(page)["signature"]["lines"]) == 1
    # With the button still down, the keyboard can write.
    page.evaluate("document.getElementById('plateBtn').click()")
    is_now(page, "open")
    page.locator("#pad").focus()
    page.keyboard.down(" ")
    is_now(page, "writing")
    page.keyboard.up(" ")
    is_now(page, "open")
    page.mouse.up()
    assert len(painting(page)["signature"]["lines"]) == 2
    assert errors == []


def test_signing_the_next_one_as_the_last(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    plate(page)
    button = page.locator("#signBtn")
    expect(button).to_have_text("Clear")
    expect(button).to_have_attribute("aria-disabled", "true")
    write(page, *TICK)
    signed = painting(page)["signature"]
    button.click()
    assert painting(page)["signature"] is None
    expect(button).to_have_text("Sign as last time")
    done(page)
    page.wait_for_function(
        "JSON.parse(localStorage.getItem('wet-paint:settings') || '{}').signature?.lines.length === 1"
    )
    fresh_board(page, "black")
    page.reload()
    playing(page)
    fresh_board(page, "black")
    plate(page)
    # Black on a black board wouldn't show, so it's white this time.
    expect(page.locator("#inks [aria-pressed=true]")).to_have_text("White")
    page.get_by_role("button", name="Sign as last time").click()
    assert painting(page)["signature"] == {**signed, "ink": "white"}
    page.click("[data-ink=gold]")
    assert painting(page)["signature"] == {**signed, "ink": "gold"}
    expect(button).to_have_text("Clear")
    done(page)
    kept(page)
    (record,) = (it for it in records(page) if it["id"] == painting(page)["id"])
    assert record["signature"] == {**signed, "ink": "gold"}
    fresh_board(page)
    plate(page)
    expect(page.locator("#inks [aria-pressed=true]")).to_have_text("Gold")
    assert errors == []


def test_a_pen_runs_dry_before_a_signature_wont_fit(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    plate(page)
    page.evaluate("""() => {
      const pad = document.getElementById('pad');
      pad.setPointerCapture = () => {};
      const box = pad.getBoundingClientRect();
      const go = (type, x, y) => pad.dispatchEvent(new PointerEvent(type, { pointerId: 1, clientX: box.left + x * box.width, clientY: box.top + y * box.height }));
      for (let i = 0; i < 70; i++) {
        go('pointerdown', .5, .5);
        for (let j = 0; j < 40; j++) go('pointermove', Math.random(), Math.random());
        go('pointerup', .5, .5);
      }
    }""")
    expect(page.locator("#plateSays")).to_contain_text("run dry")
    lines = painting(page)["signature"]["lines"]
    assert 550 < sum(len(line) // 2 for line in lines) <= 600 and len(lines) <= 60
    done(page)
    kept(page)  # it fits in what's kept
    page.reload()
    playing(page)
    assert painting(page)["signature"]["lines"] == lines
    plate(page)
    page.click("#signBtn")
    expect(page.locator("#plateSays")).to_contain_text("Write your name")
    write(page, *TICK)
    assert len(painting(page)["signature"]["lines"]) == 1
    assert errors == []


def test_undo_brings_back_a_title_and_signature_where_nothings_kept(page: Page, site_url, errors):
    page.add_init_script("IDBFactory.prototype.open = () => { throw new DOMException('No', 'SecurityError'); };")
    start(page, site_url)
    expect(html(page)).to_have_attribute("data-kept", "off")
    glob(page, "oil", RED, 11, 14)
    plate(page)
    page.fill("#titleIn", "Sunrise")
    write(page, *TICK)
    signed = painting(page)["signature"]
    done(page)
    before = all_of_it(page)
    fresh_board(page)
    assert (painting(page)["title"], painting(page)["signature"]) == ("", None)
    glob(page, "oil", BLUE, 11, 14)
    page.click("#undoBtn")
    assert painting(page)["title"] == ""
    page.click("#undoBtn")  # and the fresh board
    assert (painting(page)["title"], painting(page)["signature"]) == ("Sunrise", signed)
    assert all_of_it(page) == before
    assert errors == []


# ---- a link ----


def test_a_link_takes_both_along(page: Page, context, site_url, paintings, errors):
    page.add_init_script(SHEET)
    start(page, site_url)
    glob(page, "oil", RED, 8, 18, 2.5)
    plate(page)
    page.fill("#titleIn", "Poppies")
    write(page, *TICK)
    signed = painting(page)["signature"]
    done(page)
    sheet(page)
    expect(page.locator("#handoutTitle")).to_have_text("Share “Poppies”")
    code = get_link(page)
    heading = heading_of(paintings.paintings[code]["paint"])
    assert (heading["title"], heading["signature"]) == ("Poppies", signed)
    expect(links(page).first.locator("span")).to_have_text("Poppies")
    expect(links(page).first.locator("[data-do=remove]")).to_have_accessible_name("Remove the link to “Poppies”")
    # A different title makes a different painting of it, with a link of its own.
    expect(page.locator("#linkBtn")).not_to_have_text("Get a link")
    shut_links(page)
    plate(page)
    page.fill("#titleIn", "More poppies")
    done(page)
    sheet(page)
    get_link(page)
    expect(links(page).locator("span")).to_have_text(["More poppies", "Poppies"])

    theirs = context.browser.new_context(viewport=PHONE, service_workers="block")
    other = theirs.new_page()
    other.route("**/*", lambda route: route.continue_() if route.request.url.startswith(site_url) else route.abort())
    other.route(re.compile(re.escape(WORKER_URL) + "/v1/paintings"), paintings.handle)
    other.goto(f"{site_url}/wet-paint?painting={code}#debug")
    playing(other)
    expect(other.locator("#hint")).to_have_text("This copy of “Poppies” is yours to paint on, and it’s still wet.")
    assert (painting(other)["title"], painting(other)["signature"]) == ("Poppies", signed)
    # Whatever they add, somebody else's signature is never remembered as theirs.
    plate(other)
    write(other, (0.1, 0.1), (0.9, 0.1))
    other.click("[data-ink=red]")
    done(other)
    kept(other)
    assert state(other)["settings"]["signature"] is None
    plate(other)
    other.click("#signBtn")
    expect(other.locator("#signBtn")).to_have_attribute("aria-disabled", "true")
    write(other, *TICK)
    assert state(other)["settings"]["signature"] == painting(other)["signature"]
    theirs.close()
    assert errors == []


@pytest.mark.browser_context_args(has_touch=True, is_mobile=True)
def test_a_phone_is_told_the_title(page: Page, site_url, paintings, errors):
    page.add_init_script(SHEET)
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    plate(page)
    page.fill("#titleIn", "Poppies")
    done(page)
    sheet(page)
    code = get_link(page)
    page.get_by_role("button", name="Share the link", exact=True).tap()
    page.wait_for_function("handed.length === 1")
    assert page.evaluate("handed") == [{"title": "Poppies", "url": f"{SHARE_SITE}/p/{code}"}]
    assert errors == []


def test_a_rude_title_gets_no_link(page: Page, site_url, paintings, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    plate(page)
    page.fill("#titleIn", "Oh shit")
    done(page)
    kept(page)  # what's on this device is nobody else's business
    sheet(page)
    page.get_by_role("button", name="Get a link").click()
    expect(says(page)).to_contain_text("can’t have that title")
    assert paintings.calls == []
    shut_links(page)
    # The Worker has the last word.
    paintings.rude = "Fine by the page"
    plate(page)
    page.fill("#titleIn", paintings.rude)
    done(page)
    sheet(page)
    page.get_by_role("button", name="Get a link").click()
    expect(says(page)).to_contain_text("can’t have that title")
    assert paintings.paintings == {}
    errors[:] = [e for e in errors if "422" not in e]
    assert errors == []


@pytest.mark.parametrize(
    "change",
    [
        {"title": 4},
        {"title": "x" * 41},
        {"title": "one\ntwo"},
        {"signature": "me"},
        {"signature": {"ink": "invisible", "lines": [[1, 1]]}},
        {"signature": {"ink": "red", "lines": [[1, 1, 901, 1]]}},
        {"signature": {"ink": "red", "lines": [[1, 1]] * 61}},
    ],
    ids=["number", "long", "two-lines", "text", "ink", "outside", "many"],
)
def test_a_link_with_nonsense_for_either_isnt_opened(page: Page, site_url, paintings, errors, change):
    code = paintings.add(packed(fill=0.1, **change))
    start(page, site_url, at=f"?painting={code}#debug")
    expect(page.locator("#hint")).to_be_visible()
    assert "still wet" not in page.locator("#hint").inner_text()
    assert painting(page)["title"] == "" and painting(page)["signature"] is None
    assert errors == []


# ---- the sheet ----


@pytest.mark.parametrize("size", [(320, 568), (375, 667), (568, 320), (667, 375), (844, 390), (1280, 800)])
def test_the_sheet_fits_with_the_corner_in_view(page: Page, site_url, size):
    width, height = size
    page.set_viewport_size({"width": width, "height": height})
    start(page, site_url)
    it = plate(page)
    box = it.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] >= 0 and box["y"] + box["height"] <= height
    assert it.evaluate("e => e.scrollWidth <= e.clientWidth")
    for part in ["#titleIn", "#pad", "#signBtn", *[f"[data-ink={ink}]" for ink in ("black", "white", "red", "gold")]]:
        place = page.locator(part).bounding_box()
        assert place["y"] >= box["y"] and place["y"] + place["height"] <= box["y"] + box["height"], part
        assert place["height"] >= 44, part
        assert page.locator(part).evaluate("e => e.scrollWidth <= e.clientWidth"), f"{part}: its words don't fit"
    pad = page.locator("#pad").bounding_box()
    assert pad["width"] / pad["height"] == pytest.approx(CORNER[0] / CORNER[1], rel=0.02)
    write(page, *TICK)
    assert painting(page)["signature"]["lines"][0][:2] == [pytest.approx(180, abs=8), pytest.approx(180, abs=8)]


def test_a_cards_placeholder_is_its_own_size(page: Page, site_url):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    card = rack(page).first
    tall = page.evaluate("""() => {
      const [list, blank] = [document.getElementById('paintings'), document.createElement('li')];
      blank.innerHTML = '<i></i>';
      list.style.alignItems = 'start';
      list.append(blank);
      return blank.getBoundingClientRect().height;
    }""")
    assert tall == pytest.approx(card.bounding_box()["height"], abs=1)
