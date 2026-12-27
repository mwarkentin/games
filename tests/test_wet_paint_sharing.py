"""Wet Paint: sharing a painting by a link, opening one, and a passkey for more of them.

tests/fake_paintings.py stands in for the Worker and tests/fake_accounts.py for
the accounts Worker, so what's checked here is the page's side. See
test_wet_paint.py for how the scene holds still in #debug, and
test_wet_paint_paintings.py for paintings kept on the device.
"""

from __future__ import annotations

import gzip
import json
import re

import pytest
from playwright.sync_api import Locator, Page, expect

from common import ACCOUNTS_URL
from fake_accounts import FakeAccounts, add_passkeys
from fake_leaderboard import WORKER_URL, Held, blank_constants
from fake_paintings import FakePaintings
from test_wet_paint import BLUE, PHONE, WHITE, YELLOW, all_of_it, at, drag, glob, html, playing, start, state, step
from test_wet_paint_paintings import kept, records

RED = {"red": 1}
CODE = re.compile(r"^[A-HJKMNP-Z2-9]{12}$")
SHARE_SITE = "https://share.michaelwarkentin.com"
# A phone's share sheet, which keeps what it was given in window.handed. `window.refuse` is how it ends, if not well.
SHEET = """
window.handed = [];
navigator.share = async (what) => {
  if (window.refuse) throw new DOMException('no', window.refuse);
  window.handed.push(what);
};
"""


@pytest.fixture(autouse=True)
def on_a_phone(page: Page):
    page.set_viewport_size(PHONE)


@pytest.fixture
def accounts(page: Page) -> FakeAccounts:
    fake = FakeAccounts()
    page.route(f"{ACCOUNTS_URL}/**", fake.handle)
    return fake


@pytest.fixture
def paintings(page: Page, accounts) -> FakePaintings:
    fake = FakePaintings(accounts)
    page.route(re.compile(re.escape(WORKER_URL) + "/v1/paintings"), fake.handle)
    return fake


@pytest.fixture
def home(site_url) -> str:
    return site_url.replace("127.0.0.1", "localhost")  # a passkey needs a name, not an address


def is_now(page: Page, *states: str) -> None:
    expect(html(page)).to_have_attribute("data-share", re.compile(f"^({'|'.join(states)})$"), timeout=20_000)


def sheet(page: Page) -> Locator:
    page.click("#handoutBtn")
    is_now(page, "ready")
    return page.locator("#handout")


def shut(page: Page) -> None:
    page.click("#handoutShut")
    is_now(page, "closed")


def get_link(page: Page) -> str:
    """With the sheet open, makes a link and gives its code."""
    page.get_by_role("button", name="Get a link").click()
    expect(says(page)).to_have_text("Your link is ready.", timeout=20_000)
    is_now(page, "ready")
    return links(page).first.get_attribute("data-id")


def says(page: Page) -> Locator:
    return page.locator("#handoutSays")


def links(page: Page) -> Locator:
    return page.locator("#links li")


def token(page: Page) -> str:
    return page.evaluate("localStorage.getItem('wet-paint:sharer')")


def packed(size=(22, 28), cells=(32, 40), fill=0.0, **change) -> bytes:
    """A painting as the page packs one: a little red oil all over, `fill` centimetres of it."""
    ranges = [[0, 0]] * 24
    planes = b""
    if fill:
        # Pigments are the first two textures' channels, and kinds the next two's: red's third, oil's first.
        ranges[2] = ranges[8] = [0, fill]
        # Every cell's as high as they go, 4095, written as the step from the cell before along each row: the
        # low bytes of them all, then the high ones.
        row = bytes(cells[0] - 1)
        planes = ((b"\xff" + row) * cells[1] + (b"\x0f" + row) * cells[1]) * 2
    heading = {
        "v": 1,
        "size": size,
        "W": cells[0],
        "H": cells[1],
        "alive": 0,
        "drying": 0,
        "gz": True,
        "ranges": ranges,
    }
    head = json.dumps({**heading, **change}).encode()
    return b"WPNT" + len(head).to_bytes(4, "little") + head + gzip.compress(planes)


# ---- what content blockers hide ----


def test_nothing_is_named_as_share_buttons_are(page: Page, home, paintings, accounts, errors):
    """Lists such as Fanboy's Social hide #shareBtn, #sharer and thousands of names like them on every site, and
    this page's share button was missing on an iPhone."""
    start(page, home)
    glob(page, "oil", RED, 11, 14)
    sheet(page)
    get_link(page)
    names = page.evaluate("[...document.querySelectorAll('*')].flatMap(e => [e.id, ...e.classList]).filter(Boolean)")
    assert "handoutBtn" in names
    assert [name for name in names if re.search("shar|social", name, re.I)] == []


# ---- making a link ----


def test_a_link_opens_a_copy_thats_still_wet(page: Page, context, site_url, paintings, errors):
    start(page, site_url)
    glob(page, "oil", RED, 8, 18, 2.5)
    glob(page, "pour", BLUE, 14, 9, 2)
    step(page, 0.3)
    was = all_of_it(page), at(page, 8, 18), at(page, 14, 9)
    sheet(page)
    expect(page.locator("#linksTitle")).to_be_hidden()
    code = get_link(page)
    assert CODE.match(code) and list(paintings.paintings) == [code]
    it = paintings.paintings[code]
    assert it["paint"][:4] == b"WPNT" and it["owner"] == token(page)
    wide = page.evaluate(
        "async (url) => { const p = await createImageBitmap(await (await fetch(url)).blob()); return [p.width, p.height]; }",
        f"{WORKER_URL}/v1/paintings/{code}.jpg",
    )
    assert wide == [1200, 630] and it["picture"][:3] == b"\xff\xd8\xff"
    expect(page.locator("#linksTitle")).to_have_text("Your links: 1 of 5")

    # Someone else opens it: the same paint, and it isn't theirs to keep until they touch it.
    theirs = context.browser.new_context(viewport=PHONE, service_workers="block")
    other = theirs.new_page()
    other.route("**/*", lambda route: route.continue_() if route.request.url.startswith(site_url) else route.abort())
    other.route(re.compile(re.escape(WORKER_URL) + "/v1/paintings"), paintings.handle)
    other.goto(f"{site_url}/wet-paint?painting={code}#debug")
    playing(other)
    expect(other.locator("#hint")).to_contain_text("still wet")
    assert all_of_it(other)["volume"] == pytest.approx(was[0]["volume"], rel=0.02)
    for spot, before in zip([(8, 18), (14, 9)], was[1:], strict=True):
        assert at(other, *spot)["wet"] == pytest.approx(before["wet"], rel=0.02)
        assert at(other, *spot)["colour"] == pytest.approx(before["colour"], abs=4)
    before = at(other, 14, 13)["wet"]
    step(other, 3)
    assert at(other, 14, 13)["wet"] > before + 0.001, "the pouring paint isn't running"
    assert records(other) == [] and f"painting={code}" in other.url
    # Nothing they do reaches the one it came from.
    glob(other, "oil", WHITE, 5, 5)
    kept(other)
    assert len(records(other)) == 1 and "painting" not in other.url and other.url.endswith("/wet-paint#debug")
    assert paintings.paintings[code] is it and at(page, 5, 5)["wet"] < 0.01
    theirs.close()
    assert errors == []


def test_a_painting_that_hasnt_changed_has_the_link_it_had(page: Page, context, site_url, paintings, errors):
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    kept(page)
    sheet(page)
    code = get_link(page)
    page.get_by_role("button", name="Copy the link", exact=True).click()
    expect(says(page)).to_have_text("Copied the link.")
    assert page.evaluate("navigator.clipboard.readText()") == f"{SHARE_SITE}/p/{code}"
    shut(page)
    step(page, 5)  # it's only dried a little
    sheet(page)
    expect(page.locator("#linkBtn")).to_have_text("Copy the link")
    shut(page)
    glob(page, "oil", YELLOW, 6, 6)
    page.evaluate("__paint.step(0.1, 1 / 30)")
    drag(page, (6, 6), (9, 6))
    sheet(page)
    second = get_link(page)
    assert paintings.of(token(page)) == [second, code]
    expect(links(page)).to_have_count(2)
    # An older one's own button hands out its own.
    links(page).nth(1).get_by_role("button", name=re.compile("^Copy the link from")).click()
    expect(says(page)).to_have_text("Copied the link.")
    assert page.evaluate("navigator.clipboard.readText()").endswith(code)
    assert errors == []


def test_two_tabs_share_as_one(page: Page, context, site_url, paintings, errors):
    other = context.new_page()
    other.set_viewport_size(PHONE)
    other.route(re.compile(re.escape(WORKER_URL) + "/v1/paintings"), paintings.handle)
    for tab in (page, other):
        start(tab, site_url)  # before either has shared a thing
        glob(tab, "oil", RED, 11, 14)
    for tab in (page, other):
        tab.bring_to_front()
        sheet(tab)
        get_link(tab)
    expect(links(other)).to_have_count(2)
    assert len(paintings.of(token(page))) == 2
    assert errors == []


@pytest.mark.browser_context_args(has_touch=True, is_mobile=True)
def test_a_phone_shares_by_its_own_sheet(page: Page, site_url, paintings, errors):
    page.add_init_script(SHEET)
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    sheet(page)
    code = get_link(page)
    assert page.evaluate("handed") == []  # it takes a tap of its own
    page.get_by_role("button", name="Share the link", exact=True).tap()
    page.wait_for_function("handed.length === 1")
    assert page.evaluate("handed") == [{"title": "Wet Paint", "url": f"{SHARE_SITE}/p/{code}"}]
    # Put away without sharing, there's nothing to say. If the phone won't, it's there to copy by hand.
    page.evaluate("refuse = 'AbortError'")
    page.get_by_role("button", name="Share the link", exact=True).tap()
    expect(says(page)).to_have_text("Your link is ready.")
    page.evaluate(
        "refuse = 'NotAllowedError'; navigator.clipboard.writeText = () => Promise.reject(new Error('no')); null"
    )
    page.get_by_role("button", name="Share the link", exact=True).tap()
    expect(says(page)).to_have_text(f"{SHARE_SITE}/p/{code}")
    assert errors == []


def test_nothing_is_asked_of_the_worker_until_somethings_shared(page: Page, site_url, paintings, errors):
    start(page, site_url)
    sheet(page)
    expect(page.locator("#signerNote")).to_contain_text("5 links up at once")
    page.get_by_role("button", name="Get a link").click()
    expect(says(page)).to_contain_text("nothing on it to share")
    is_now(page, "ready")
    assert paintings.calls == [] and token(page) is None
    # A picture is saved from here too, whatever's on it.
    with page.expect_download() as saving:
        page.click("#saveBtn")
    assert saving.value.suggested_filename == "wet-paint.jpg"
    is_now(page, "closed")
    assert errors == []


# ---- how many ----


def test_a_handful_and_then_one_has_to_go(page: Page, site_url, paintings, errors):
    paintings.few = 2
    start(page, site_url)
    codes = []
    for x in (5, 9):
        glob(page, "oil", RED, x, 14)
        drag(page, (x, 14), (x, 18))
        sheet(page)
        codes.insert(0, get_link(page))
        shut(page)
    glob(page, "oil", BLUE, 14, 14)
    drag(page, (14, 14), (14, 18))
    sheet(page)
    page.get_by_role("button", name="Get a link").click()
    expect(says(page)).to_contain_text("sign in below")
    is_now(page, "ready")
    errors[:] = [e for e in errors if "409" not in e]
    assert paintings.of(token(page)) == codes
    # Removing takes two presses on the same one.
    remove = links(page).nth(1).locator("[data-do=remove]")
    remove.click()
    is_now(page, "asking")
    expect(remove).to_have_text("Sure?")
    links(page).nth(0).locator("[data-do=remove]").click()
    is_now(page, "asking")
    expect(remove).to_have_text("Remove")
    page.locator("#handoutTitle").click()
    is_now(page, "ready")
    assert len(paintings.paintings) == 2
    remove.click()
    remove.click()
    expect(says(page)).to_contain_text("Removed.")
    expect(links(page)).to_have_count(1)
    assert paintings.of(token(page)) == codes[:1]
    assert page.evaluate("document.activeElement.closest('#links') !== null"), "the focus went with the link"
    get_link(page)
    expect(links(page)).to_have_count(2)
    assert errors == []


def test_removing_the_link_to_whats_on_the_table_means_a_new_one(page: Page, site_url, paintings, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    sheet(page)
    code = get_link(page)
    for _ in range(2):
        links(page).first.locator("[data-do=remove]").click()
    expect(says(page)).to_contain_text("Removed.")
    expect(page.locator("#linksTitle")).to_be_hidden()
    assert get_link(page) != code
    assert errors == []


def test_a_passkey_makes_room_for_more(page: Page, home, paintings, accounts, errors):
    add_passkeys(page)
    paintings.few = 1
    start(page, home)
    glob(page, "oil", RED, 11, 14)
    sheet(page)
    first = get_link(page)
    page.locator("#accountCard").get_by_role("button", name="Create an account").click()
    expect(html(page)).to_have_attribute("data-account", "in")
    expect(page.locator("#linksTitle")).to_have_text("Your links: 1 of 50")
    expect(page.locator("#signerNote")).to_contain_text("You can have 50 links up at once")
    expect(page.locator("#signerTitle")).to_have_text("Your account")
    account = next(iter(accounts.accounts))
    assert paintings.of(account) == [first]  # what this browser had shared came along
    shut(page)
    drag(page, (11, 14), (11, 18))
    sheet(page)
    second = get_link(page)
    assert paintings.of(account) == [second, first]
    # The account is told nothing of the painting, and the games' Worker nothing but a pass.
    assert accounts.accounts[account]["items"] == {}
    assert {path for path, _ in accounts.calls} <= {"passkeys/start", "passkeys", "passes", "sync"}

    # Another device signed in to it has them too, and signing out leaves them there.
    page.evaluate(
        "() => { const t = localStorage.getItem('games.account'); localStorage.clear(); localStorage.setItem('games.account', t); }"
    )
    page.reload()
    playing(page)
    sheet(page)
    expect(links(page)).to_have_count(2)
    page.locator("#accountCard").get_by_role("button", name="Sign out").click()
    expect(html(page)).to_have_attribute("data-account", "out")
    expect(links(page)).to_have_count(0)
    is_now(page, "ready")
    assert paintings.of(account) == [second, first]
    assert errors == []


def test_signed_out_from_somewhere_else(page: Page, home, paintings, accounts, errors):
    add_passkeys(page)
    start(page, home)
    glob(page, "oil", RED, 11, 14)
    sheet(page)
    page.locator("#accountCard").get_by_role("button", name="Create an account").click()
    expect(page.locator("#accountCard")).to_contain_text("Up to date")
    is_now(page, "ready")
    accounts.sessions.clear()
    page.get_by_role("button", name="Get a link").click()
    expect(html(page)).to_have_attribute("data-account", "out")
    expect(says(page)).to_have_text("You’re signed out here. Sign in again below.")
    is_now(page, "ready")
    assert paintings.paintings == {}
    get_link(page)  # as someone who isn't signed in
    assert len(paintings.paintings) == 1
    assert [e for e in errors if "401" not in e] == []


# ---- when it goes wrong ----


@pytest.mark.parametrize(
    "status, words", [(0, "Check you’re online"), (413, "too big"), (429, "Try again later"), (503, "Try again later")]
)
def test_a_link_that_cant_be_made(page: Page, site_url, paintings, errors, status, words):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    sheet(page)
    paintings.status, paintings.down = status, not status
    page.get_by_role("button", name="Get a link").click()
    expect(says(page)).to_contain_text(words, timeout=20_000)
    is_now(page, "ready")
    expect(page.locator("#linkBtn")).to_have_text("Get a link")
    paintings.status, paintings.down = 0, False
    get_link(page)
    shut(page)
    # And a list that can't be had, which a link can still be made without.
    drag(page, (11, 14), (11, 18))
    paintings.down = True
    page.click("#handoutBtn")
    is_now(page, "failed")
    expect(says(page)).to_contain_text("Check you’re online")
    paintings.down = False
    get_link(page)
    expect(links(page)).to_have_count(2)
    assert [e for e in errors if "Failed to load resource" not in e and "net::ERR_FAILED" not in e] == []


def test_whats_pressed_while_a_link_is_being_made(page: Page, site_url, paintings, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    sheet(page)
    get_link(page)
    shut(page)
    drag(page, (11, 14), (11, 18))
    sheet(page)
    held = Held(paintings, lambda request: request.url.endswith("/v1/paintings"))
    page.route(f"{WORKER_URL}/v1/paintings", held.handle)
    button = page.locator("#linkBtn")
    button.click()
    held.wait_for(page)
    expect(button).to_have_text("Making a link…")
    button.click(force=True)
    links(page).first.locator("[data-do=remove]").click(force=True)
    is_now(page, "making")  # neither does anything
    # Shut meanwhile, it's said on the scene when it's done, and nothing opens by itself.
    shut(page)
    held.release()
    expect(page.locator("#hint")).to_have_text("Your link is ready.")
    is_now(page, "closed")
    assert len(paintings.paintings) == 2
    sheet(page)
    expect(button).to_have_text("Copy the link")
    expect(links(page)).to_have_count(2)
    assert errors == []


# ---- opening one ----


def test_a_link_that_goes_nowhere_leaves_your_own_painting(page: Page, site_url, paintings, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    kept(page)
    for link, words in [("ABCDEFGHJK23", "no painting at that link"), ("nonsense", "no painting at that link")]:
        page.goto(f"{site_url}/wet-paint?painting={link}#debug")
        playing(page)
        expect(page.locator("#hint")).to_contain_text(words)
        assert at(page, 11, 14)["wet"] > 0.3, "it isn't the last painting"
        assert "painting=" not in page.url
    paintings.down = True
    page.goto(f"{site_url}/wet-paint?painting=ABCDEFGHJK23#debug")
    playing(page)
    expect(page.locator("#hint")).to_contain_text("Check you’re online")
    assert [e for e in errors if "Failed to load resource" not in e and "net::ERR_FAILED" not in e] == []


def test_a_link_leaves_your_last_painting_as_the_one_that_opens(page: Page, site_url, paintings, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    kept(page)
    code = paintings.add(packed(fill=0.5))
    page.goto(f"{site_url}/wet-paint?painting={code}#debug")
    playing(page)
    assert at(page, 4, 4)["wet"] == pytest.approx(0.5, rel=0.05)
    # Looked at and left alone, it's still only a link, which Share hands on.
    sheet(page)
    expect(page.locator("#linkBtn")).to_have_text("Copy the link")
    shut(page)
    assert len(records(page)) == 1
    page.goto(f"{site_url}/wet-paint#debug")
    playing(page)
    assert at(page, 4, 4)["wet"] < 0.01 and at(page, 11, 14)["wet"] > 0.3
    assert errors == []


@pytest.mark.parametrize(
    "file",
    [
        b"",
        b"hello",
        b"\xff\xd8\xff" + bytes(500),
        packed(v=2),
        packed(cells=(2048, 2048)),
        packed(size=(79, 79)),
        packed(ranges=[[0, 1]] * 23),
        packed(ranges=[[0, 1e9]] * 24),
        packed(alive=None),
        packed(ranges=[[0, 1]] * 24),  # says there's more than there is
        packed(fill=0.5)[:-20],
        packed()[:-20] + gzip.compress(bytes(50_000_000)),  # and one that unpacks to far more than it says
    ],
    ids=lambda file: f"{len(file)} bytes",
)
def test_a_strangers_file_that_isnt_a_painting(page: Page, site_url, paintings, errors, file):
    code = paintings.add(file)
    page.goto(f"{site_url}/wet-paint?painting={code}#debug")
    playing(page)
    expect(page.locator("#hint")).to_contain_text("couldn’t be opened")
    assert all_of_it(page)["volume"] == 0
    glob(page, "oil", RED, 11, 14)
    kept(page)
    assert errors == []


# ---- the sheet itself ----


def test_with_no_worker_theres_only_the_picture(page: Page, site_url, errors):
    blank_constants(page, "wet-paint", "PAINTINGS_URL", "SHARE_URL", "ACCOUNTS_URL")
    page.goto(f"{site_url}/wet-paint?painting=ABCDEFGHJK23#debug")
    playing(page)
    page.click("#handoutBtn")
    is_now(page, "ready")
    for hidden in ("#linkBtn", "#links", "#signer", "#handoutSays"):
        expect(page.locator(hidden)).to_be_hidden()
    with page.expect_download():
        page.click("#saveBtn")
    assert errors == []


def test_with_no_share_worker_a_link_is_the_pages_own(page: Page, context, site_url, paintings, errors):
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    blank_constants(page, "wet-paint", "SHARE_URL")
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    sheet(page)
    code = get_link(page)
    page.click("#linkBtn")
    expect(says(page)).to_have_text("Copied the link.")
    link = page.evaluate("navigator.clipboard.readText()")
    assert link == f"{site_url}/wet-paint?painting={code}"
    page.goto(link)
    playing(page)
    expect(page.locator("#hint")).to_contain_text("still wet")
    assert errors == []


def test_keys_and_a_press_outside(page: Page, site_url, paintings, errors):
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    kept(page)
    sheet(page)
    before = state(page)["globs"], all_of_it(page)["volume"]
    page.keyboard.press("1")
    page.keyboard.press("Escape")
    is_now(page, "closed")
    sheet(page)
    page.mouse.click(4, 300)
    is_now(page, "closed")
    assert (state(page)["globs"], all_of_it(page)["volume"]) == before
    # From the keyboard alone, the button that's pressed keeps the focus.
    page.focus("#handoutBtn")
    page.keyboard.press("Enter")
    is_now(page, "ready")
    page.focus("#linkBtn")
    page.keyboard.press("Enter")
    expect(says(page)).to_have_text("Your link is ready.", timeout=20_000)
    assert page.evaluate("document.activeElement.id") == "linkBtn"
    assert errors == []


@pytest.mark.parametrize("size", [(320, 568), (375, 740), (740, 375), (1280, 800)], ids=lambda s: f"{s[0]}x{s[1]}")
def test_the_sheet_fits(page: Page, site_url, paintings, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    start(page, site_url)
    glob(page, "oil", RED, 11, 14)
    box = sheet(page)
    get_link(page)
    fits = "e => e.scrollWidth <= e.clientWidth"
    assert box.evaluate(fits)
    for button in box.locator("button:visible").all():
        assert button.evaluate(fits), button.inner_text()
        assert button.bounding_box()["height"] >= 43.5, button.inner_text()
    page.locator("#accountCard button").first.scroll_into_view_if_needed()
    expect(page.locator("#accountCard button").first).to_be_in_viewport()
