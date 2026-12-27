"""Wet Paint: paintings kept in the browser, and the sheet for switching between them.

A painting is kept a moment after the last stroke, so `kept()` moves the scene
on until it has been. In #debug nothing moves by itself, so once it says so,
what's kept is just what's on the board. See test_wet_paint.py for the rest.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Locator, Page, expect

from test_wet_paint import (
    BLUE,
    HIDE,
    PHONE,
    WHITE,
    YELLOW,
    all_of_it,
    at,
    drag,
    fresh_board,
    glob,
    html,
    playing,
    pot,
    start,
    state,
    step,
)

RED = {"red": 1}
# What's in the browser's database, less the pictures and the paint.
RECORDS = """() => new Promise((done) => {
  const ask = indexedDB.open('wet-paint', 1);
  ask.onsuccess = () => {
    const all = ask.result.transaction('about').objectStore('about').getAll();
    all.onsuccess = () => {
      ask.result.close();
      done(all.result.map(({ thumb, ...it }) => ({ ...it, thumb: thumb?.byteLength })));
    };
  };
})"""
# Changes the packed paint of one painting, or of all, with a function of its bytes.
SPOIL = """(how) => new Promise((done) => {
  const spoil = eval(how);
  const ask = indexedDB.open('wet-paint', 1);
  ask.onsuccess = () => {
    const work = ask.result.transaction('paint', 'readwrite');
    work.objectStore('paint').openCursor().onsuccess = (e) => {
      const cursor = e.target.result;
      if (!cursor) return;
      cursor.update(spoil(new Uint8Array(cursor.value)));
      cursor.continue();
    };
    work.oncomplete = () => { ask.result.close(); done(); };
  };
})"""
# A browser with no room left: while window.full is set, whatever is written is thrown away for want of space.
FULL = """
const put = IDBObjectStore.prototype.put;
IDBObjectStore.prototype.put = function (...args) {
  const asked = put.apply(this, args);
  if (window.full) asked.addEventListener('success', () => this.transaction.abort());
  return asked;
};
const why = Object.getOwnPropertyDescriptor(IDBTransaction.prototype, 'error').get;
Object.defineProperty(IDBTransaction.prototype, 'error', {
  get() { return window.full ? new DOMException('No room', 'QuotaExceededError') : why.call(this); },
});
"""


@pytest.fixture(autouse=True)
def on_a_phone(page: Page):
    page.set_viewport_size(PHONE)


def kept(page: Page) -> None:
    step(page, 2)
    expect(html(page)).to_have_attribute("data-kept", "clean", timeout=15_000)


def records(page: Page) -> list[dict]:
    return page.evaluate(RECORDS)


def rack(page: Page) -> Locator:
    """Open My paintings, and wait for it to have the one that's open as it is now."""
    page.click("#rackBtn")
    expect(html(page)).to_have_attribute("data-rack", "ready", timeout=15_000)
    expect(html(page)).to_have_attribute("data-kept", "clean", timeout=15_000)
    return page.locator("#paintings li")


def shut(page: Page) -> None:
    expect(html(page)).to_have_attribute("data-rack", "closed", timeout=15_000)


def test_a_painting_is_there_after_a_reload_and_still_wet(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", YELLOW, 7, 20)
    glob(page, "pour", BLUE, 14, 10)
    drag(page, (6, 20), (12, 21))
    kept(page)
    places = [(7, 20), (11, 21), (14, 10), (3, 3)]
    before = [at(page, *place) for place in places]
    volume = all_of_it(page)["volume"]
    page.reload()
    playing(page)
    expect(page.locator("#hint")).to_have_text("Just as you left it.")
    assert all_of_it(page)["volume"] == pytest.approx(volume, rel=1e-3)
    for was, now in zip(before, [at(page, *place) for place in places], strict=True):
        assert now["wet"] == pytest.approx(was["wet"], abs=2e-3)
        assert now["dry"] == pytest.approx(was["dry"], abs=2e-3)
        assert now["colour"] == pytest.approx(was["colour"], abs=2)
    expect(page.locator("#undoBtn")).to_be_disabled()  # undo is for what's been done since
    step(page, 2)
    assert at(page, 14, 10)["wet"] < before[2]["wet"] * 0.9, "the pouring paint had dried"
    assert len(records(page)) == 1
    assert errors == []


def test_a_painting_thats_settled_or_dried_opens_as_it_was(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", YELLOW, 7, 20)
    kept(page)
    step(page, 5)  # it's come to rest, and that's kept too
    assert state(page)["painting"]["alive"] <= 0
    expect(html(page)).to_have_attribute("data-kept", "clean", timeout=15_000)
    page.reload()
    playing(page)
    assert at(page, 7, 20)["wet"] > 0.5
    glob(page, "acrylic", BLUE, 14, 10, 0.8)
    page.evaluate("for (let i = 0; i < 70; i++) __paint.step(2, 1 / 5)")
    dried = at(page, 14, 10)
    assert dried["wet"] < 0.01 < dried["dry"]
    kept(page)
    page.reload()
    playing(page)
    now = at(page, 14, 10)
    assert now["dry"] == pytest.approx(dried["dry"], abs=2e-3)
    assert now["colour"] == pytest.approx(dried["colour"], abs=2)
    assert errors == []


def test_it_opens_with_the_last_one_in_place_of_the_paint_to_start_with(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    kept(page)
    volume = all_of_it(page)["volume"]
    page.goto(f"{site_url}/robots.txt")
    page.goto(f"{site_url}/wet-paint")
    playing(page)
    page.wait_for_timeout(1200)  # the opening globs would have been in the air by now
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-kept", "clean")
    [record] = records(page)
    page.goto(f"{site_url}/wet-paint#debug")
    page.reload()
    playing(page)
    assert all_of_it(page)["volume"] == pytest.approx(volume, rel=1e-2)
    assert state(page)["painting"]["id"] == record["id"]
    assert errors == []


def test_only_paint_is_worth_keeping(page: Page, site_url, errors):
    start(page, site_url)
    drag(page, (8, 14), (14, 14))  # a dry finger on a bare board
    step(page, 3)
    expect(html(page)).to_have_attribute("data-kept", "clean")
    assert rack(page).count() == 0
    expect(page.locator("#rackSays")).to_contain_text("Nothing yet")
    page.click("[data-board=black]")
    shut(page)
    assert records(page) == []
    glob(page, "oil", RED, 11, 14)
    page.click("#undoBtn")
    step(page, 3)
    assert records(page) == [], "it kept a painting with nothing in it"
    assert errors == []


def test_the_paint_it_starts_with_is_nobodys_until_its_touched(page: Page, site_url, errors):
    page.goto(f"{site_url}/wet-paint")
    playing(page)
    page.wait_for_timeout(2500)
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-screen", "paused")
    assert records(page) == []
    page.evaluate(HIDE, False)
    playing(page)
    page.mouse.move(180, 220)
    page.mouse.down()
    page.mouse.move(230, 260, steps=5)
    page.mouse.up()
    page.evaluate(HIDE, True)  # and hiding the tab keeps it at once
    expect(html(page)).to_have_attribute("data-kept", "clean", timeout=15_000)
    assert len(records(page)) == 1
    assert errors == []


def test_a_fresh_board_and_back_to_the_one_before(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", YELLOW, 11, 14)
    step(page, 0.1)
    before = at(page, 11, 14)
    fresh_board(page, "black")  # without waiting for it to have been kept
    expect(page.locator("#hint")).to_contain_text("The last one’s in My paintings")
    expect(page.locator("#undoBtn")).to_be_disabled()
    assert all_of_it(page)["volume"] == 0 and max(at(page, 11, 14)["colour"]) < 60
    glob(page, "oil", BLUE, 5, 5)
    step(page, 0.1)
    cards = rack(page)
    expect(cards).to_have_count(2)
    expect(page.locator("#rackSays")).to_contain_text("2 paintings")
    expect(cards.nth(0).locator("small")).to_have_text("Open now")
    expect(cards.nth(1).locator("small")).to_contain_text("Today")
    for card in cards.all():
        page.wait_for_function("img => img.naturalWidth > 0", arg=card.locator("img").element_handle())
    cards.nth(1).get_by_role("button", name=re.compile("^Open")).click()
    shut(page)
    assert at(page, 11, 14)["colour"] == pytest.approx(before["colour"], abs=2)
    assert at(page, 11, 14)["wet"] == pytest.approx(before["wet"], abs=2e-3)
    assert at(page, 5, 5)["wet"] == 0
    cards = rack(page)
    expect(cards.nth(1).locator("small")).to_have_text("Open now")  # looking at one doesn't move it to the front
    cards.nth(1).locator("[data-do=open]").click()  # it's open: there's nothing to do but go back to it
    shut(page)
    assert at(page, 11, 14)["wet"] == pytest.approx(before["wet"], abs=2e-3)
    assert errors == []


def test_a_copy_goes_its_own_way(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", YELLOW, 11, 14)
    cards = rack(page)
    cards.nth(0).get_by_role("button", name=re.compile("^Copy")).click()
    expect(page.locator("#rackSays")).to_contain_text("Copied")
    expect(cards).to_have_count(2)
    expect(cards.nth(1).locator("small")).to_have_text("Open now")
    cards.nth(0).locator("[data-do=open]").click()
    shut(page)
    glob(page, "oil", BLUE, 5, 5)
    kept(page)
    cards = rack(page)
    expect(cards).to_have_count(2)
    cards.nth(1).locator("[data-do=open]").click()
    shut(page)
    assert at(page, 11, 14)["wet"] > 0.5 and at(page, 5, 5)["wet"] == 0
    assert errors == []


def test_deleting_takes_two_presses_on_the_same_one(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", YELLOW, 11, 14)
    fresh_board(page)
    glob(page, "oil", BLUE, 11, 14)
    cards = rack(page)
    expect(cards).to_have_count(2)
    first, last = (cards.nth(i).locator("[data-do=delete]") for i in (0, 1))
    last.click()
    expect(html(page)).to_have_attribute("data-rack", "asking")
    expect(last).to_have_text("Sure?")
    expect(last).to_have_accessible_name(re.compile("^Press again to delete"))
    first.click()  # the other one: it asks about that one now
    expect(last).to_have_text("Delete")
    expect(first).to_have_text("Sure?")
    page.click("#rackTitle")  # and anywhere else is no
    expect(first).to_have_text("Delete")
    expect(html(page)).to_have_attribute("data-rack", "ready")
    expect(page.locator("#rackSays")).to_contain_text("2 paintings")
    expect(cards).to_have_count(2)
    last.click()
    last.click()
    expect(page.locator("#rackSays")).to_have_text("Deleted.")
    expect(cards).to_have_count(1)
    expect(cards.nth(0).locator("[data-do=open]")).to_be_focused()
    assert at(page, 11, 14)["wet"] > 0.5, "it took the one that's open"
    first.click()  # that's the open one, and it goes from the table too
    first.click()
    expect(cards).to_have_count(0)
    expect(page.locator("#rackShut")).to_be_focused()
    page.keyboard.press("Escape")
    shut(page)
    assert all_of_it(page)["volume"] == 0
    assert records(page) == []
    page.reload()
    playing(page)
    assert all_of_it(page)["volume"] == 0
    assert errors == []


def test_what_happens_while_its_being_kept_is_kept_as_well(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", YELLOW, 11, 14)
    page.evaluate("""() => {
      __paint.step(2, 1 / 30);
      const seen = new MutationObserver(() => {
        if (document.documentElement.dataset.kept !== 'saving') return;
        seen.disconnect();
        setTimeout(() => __paint.glob('oil', { cyan: 1 }, 5, 5, 1.4));
      });
      seen.observe(document.documentElement, { attributeFilter: ['data-kept'] });
    }""")
    expect(html(page)).to_have_attribute("data-kept", "changed", timeout=15_000)
    assert at(page, 5, 5)["wet"] > 0.5
    kept(page)
    page.reload()
    playing(page)
    assert at(page, 11, 14)["wet"] > 0.5 and at(page, 5, 5)["wet"] > 0.5
    assert len(records(page)) == 1
    assert errors == []


def test_paint_thats_still_moving_is_kept_now_and_then_and_when_the_tab_is_hidden(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "pour", BLUE, 11, 14)
    kept(page)
    revs = [state(page)["painting"]["rev"]]
    step(page, 5)
    expect(html(page)).to_have_attribute("data-kept", "changed")  # it has run a little further since
    assert state(page)["painting"]["rev"] == revs[0], "it's putting it away all the time"
    step(page, 6)
    expect(html(page)).to_have_attribute("data-kept", "clean", timeout=15_000)
    revs.append(state(page)["painting"]["rev"])
    step(page, 1)
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-kept", "clean", timeout=15_000)
    revs.append(state(page)["painting"]["rev"])
    assert len(set(revs)) == 3
    [record] = records(page)
    assert record["rev"] == revs[-1]
    assert errors == []


def test_two_tabs_with_one_painting_keep_both(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", YELLOW, 11, 14)
    kept(page)
    other = page.context.new_page()
    other.set_viewport_size(PHONE)
    start(other, site_url)
    assert at(other, 11, 14)["wet"] > 0.5
    glob(other, "oil", BLUE, 5, 5)
    kept(other)
    glob(page, "oil", RED, 17, 23)
    kept(page)
    expect(page.locator("#hint")).to_contain_text("changed in another tab")
    assert len(records(page)) == 2
    glob(page, "oil", RED, 5, 23)  # and it goes on being its own
    kept(page)
    assert len(records(page)) == 2
    assert state(page)["painting"]["id"] != state(other)["painting"]["id"]
    # deleted there and painted on here: it's kept too
    cards = rack(other)
    expect(cards).to_have_count(2)
    cards.nth(0).locator("[data-do=delete]").click()
    cards.nth(0).locator("[data-do=delete]").click()
    expect(other.locator("#rackSays")).to_have_text("Deleted.")
    assert len(records(page)) == 1
    glob(page, "oil", WHITE, 11, 5)
    kept(page)
    assert len(records(page)) == 2
    page.reload()
    playing(page)
    assert at(page, 17, 23)["wet"] > 0.5 and at(page, 11, 5)["wet"] > 0.5 and at(page, 5, 5)["wet"] == 0
    assert errors == []


@pytest.mark.parametrize("how", ["throws", "refuses", "hangs"])
def test_a_browser_that_wont_keep_anything(page: Page, site_url, errors, how):
    page.add_init_script(
        {
            "throws": "Object.defineProperty(window, 'indexedDB', { get() { throw new DOMException('No', 'SecurityError'); } });",
            "refuses": """IDBFactory.prototype.open = () => {
              const ask = { error: new DOMException('No', 'InvalidStateError') };
              setTimeout(() => ask.onerror());
              return ask;
            };""",
            "hangs": "IDBFactory.prototype.open = () => ({});",
        }[how]
    )
    start(page, site_url)
    expect(html(page)).to_have_attribute("data-kept", "off")
    glob(page, "oil", YELLOW, 11, 14)
    step(page, 3)
    before = all_of_it(page)
    page.click("#rackBtn")
    expect(html(page)).to_have_attribute("data-rack", "failed")
    expect(page.locator("#rackSays")).to_contain_text("won’t let paintings be kept")
    page.click("[data-board=black]")
    shut(page)
    assert all_of_it(page)["volume"] == 0
    expect(page.locator("#hint")).to_contain_text("Undo brings the last one back")
    page.click("#undoBtn")
    assert all_of_it(page) == before
    assert errors == []


def test_no_room_left(page: Page, site_url, errors):
    page.add_init_script(FULL)
    start(page, site_url)
    glob(page, "oil", YELLOW, 11, 14)
    fresh_board(page)
    glob(page, "oil", BLUE, 5, 5)
    page.evaluate("window.full = true")
    step(page, 2)
    expect(html(page)).to_have_attribute("data-kept", "failed", timeout=15_000)
    expect(page.locator("#hint")).to_contain_text("There’s no room to keep this painting")
    page.click("#rackBtn")
    expect(html(page)).to_have_attribute("data-rack", "ready")
    cards = page.locator("#paintings li")
    expect(cards).to_have_count(1)
    expect(html(page)).to_have_attribute("data-kept", "failed")
    cards.nth(0).locator("[data-do=open]").click()  # which would lose the one that's here
    expect(page.locator("#rackSays")).to_contain_text("no room to keep this painting", timeout=15_000)
    assert at(page, 5, 5)["wet"] > 0.5
    cards.nth(0).locator("[data-do=copy]").click()
    expect(page.locator("#rackSays")).to_contain_text("no room to keep another")
    page.evaluate("window.full = false")
    page.click("#rackShut")
    shut(page)
    step(page, 31)  # it's tried again in a while
    expect(html(page)).to_have_attribute("data-kept", "clean", timeout=15_000)
    assert len(records(page)) == 2
    assert errors == []


def test_paintings_that_cant_be_read_stay_out_of_the_way(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", YELLOW, 11, 14)
    fresh_board(page)
    glob(page, "oil", BLUE, 5, 5)
    kept(page)
    cards = rack(page)
    expect(cards).to_have_count(2)
    for how in [
        "(b) => new ArrayBuffer(0)",
        "(b) => b.slice(0, 200).buffer",  # cut off in its heading
        "(b) => b.slice(0, b.length - 200).buffer",  # and in its paint
        "(b) => (b.fill(7, b.length >> 1), b.buffer)",
        "(b) => 'not a file'",
    ]:
        page.evaluate(SPOIL, how)
        cards.nth(1).locator("[data-do=open]").click()
        expect(page.locator("#rackSays")).to_have_text("That painting couldn’t be opened.", timeout=15_000)
        expect(html(page)).to_have_attribute("data-rack", "ready")
        page.click("#rackTitle")
        assert at(page, 5, 5)["wet"] > 0.5
        glob(page, "oil", RED, 17, 23)  # puts the open one right again
        kept(page)
    page.evaluate(SPOIL, "(b) => new ArrayBuffer(8)")
    page.reload()
    playing(page)
    expect(page.locator("#hint")).to_have_text("Your last painting couldn’t be opened.")
    assert all_of_it(page)["volume"] == 0
    assert rack(page).count() == 2  # they can still be deleted
    assert errors == []


def test_a_painting_keeps_the_shape_of_its_board(page: Page, site_url, errors):
    page.set_viewport_size({"width": 1280, "height": 800})
    start(page, site_url)
    assert state(page)["board"] == [28, 22]
    glob(page, "oil", YELLOW, 25, 14)
    kept(page)
    wet = at(page, 25, 14)["wet"]
    page.set_viewport_size(PHONE)
    fresh_board(page)
    assert state(page)["board"] == [22, 28]
    glob(page, "oil", BLUE, 11, 25)
    step(page, 0.1)
    rack(page).nth(1).locator("[data-do=open]").click()
    shut(page)
    assert state(page)["board"] == [28, 22]
    assert at(page, 25, 14)["wet"] == pytest.approx(wet, abs=2e-3)
    drag(page, (25, 14), (18, 14), (12, 14))  # and it's painted on where the finger is
    assert at(page, 25, 14)["wet"] < wet * 0.8
    page.reload()
    playing(page)
    assert state(page)["board"] == [28, 22]
    assert errors == []


def test_a_finer_board_takes_a_painting_from_a_coarser_one(page: Page, site_url, errors):
    start(page, site_url)
    glob(page, "oil", YELLOW, 7, 20)
    glob(page, "acrylic", BLUE, 14, 10)
    kept(page)
    cells, volume = state(page)["painting"]["cells"], all_of_it(page)["volume"]
    before = [at(page, 7, 20), at(page, 14, 10)]
    # Not to be told it has no graphics hardware, it makes the board it would on a phone.
    page.add_init_script(
        """const get = WebGL2RenderingContext.prototype.getExtension;
        WebGL2RenderingContext.prototype.getExtension = function (name) {
          return name === 'WEBGL_debug_renderer_info' ? null : get.call(this, name);
        };"""
    )
    page.reload()
    playing(page)
    assert state(page)["painting"]["cells"][0] > cells[0] * 2
    assert all_of_it(page)["volume"] == pytest.approx(volume, rel=0.02)
    for was, now in zip(before, [at(page, 7, 20), at(page, 14, 10)], strict=True):
        assert now["wet"] == pytest.approx(was["wet"], rel=0.05)
        assert now["colour"] == pytest.approx(was["colour"], abs=8)
    assert errors == []


def test_losing_the_graphics_loses_no_painting(page: Page, site_url):
    start(page, site_url)
    glob(page, "oil", YELLOW, 11, 14)
    kept(page)
    glob(page, "oil", BLUE, 5, 5)
    page.evaluate(
        """hide => {
      document.getElementById('view').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext();
      eval(`(${hide})`)(true);  // before the page has been told: everything it reads now is nothing
    }""",
        HIDE,
    )
    expect(html(page)).to_have_attribute("data-screen", "failed")
    expect(page.locator("#oopsText")).to_contain_text("Your painting is kept")
    page.evaluate(HIDE, False)
    page.click("#again")
    playing(page)
    assert at(page, 11, 14)["wet"] > 0.5
    assert len(records(page)) == 1


def test_keys_are_for_the_sheet_while_its_open(page: Page, site_url, errors):
    start(page, site_url)
    pot(page, "red").click()
    step(page, 1)
    volume = all_of_it(page)["volume"]
    rack(page)
    expect(page.locator("#rackShut")).to_be_focused()
    page.keyboard.press("z")
    page.keyboard.press("3")
    assert all_of_it(page)["volume"] == volume and state(page)["tool"] == "finger"
    page.keyboard.press("Escape")
    shut(page)
    expect(page.locator("#rackBtn")).to_be_focused()
    page.click("#rackBtn")
    expect(html(page)).to_have_attribute("data-rack", "ready")
    page.mouse.click(4, 400)  # beside the sheet
    shut(page)
    assert errors == []


@pytest.mark.parametrize("size", [(320, 568), (375, 740), (740, 360), (820, 1180), (1280, 800)])
def test_the_sheet_fits(page: Page, site_url, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    start(page, site_url)
    glob(page, "oil", YELLOW, 11, 11)
    cards = rack(page)
    cards.nth(0).locator("[data-do=copy]").click()
    expect(cards).to_have_count(2)
    expect(html(page)).to_have_attribute("data-rack", "ready")
    sheet = page.locator("#rack")
    assert sheet.evaluate("s => s.scrollWidth <= s.clientWidth")
    box = sheet.bounding_box()
    assert (
        box["x"] >= 0 and box["x"] + box["width"] <= size[0] and box["y"] >= 0 and box["y"] + box["height"] <= size[1]
    )
    tops = {card.bounding_box()["y"] for card in cards.all()}
    assert len(tops) == 1, "they're one to a row"
    for button in sheet.get_by_role("button").all():
        assert button.bounding_box()["height"] >= 44
        assert button.evaluate("b => b.scrollWidth <= b.clientWidth"), "its words don't fit"
    button = cards.nth(1).locator("[data-do=delete]")
    button.scroll_into_view_if_needed()
    before = button.bounding_box()
    button.click()
    expect(button).to_have_text("Sure?")
    assert button.bounding_box() == before, "it moved before the second press"
