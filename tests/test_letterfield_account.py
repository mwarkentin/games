"""Letterfield's passkey account, against fakes of the accounts Worker and the survey.

An account remembers which surveyor someone is, sealed in the page, so that
signing in with a passkey brings them back on any device. Passkeys here are
Chromium's stand-in for a phone's (tests/fake_accounts.py), secrets and all.
"""

from __future__ import annotations

import json

import pytest
from playwright.sync_api import Page, Route, expect

from common import ACCOUNTS_URL
from fake_accounts import FakeAccounts, add_passkeys
from fake_leaderboard import Held, blank_constants
from fake_survey import NOW_MS, FakeLinks, FakePlayers, player_id, reply
from test_letterfield_guilds import CODE as COBALT
from test_letterfield_guilds import MINE, in_cobalt
from test_letterfield_linking import OTHER, THEIRS, start
from test_letterfield_survey import SURVEY, eventually, open_you
from test_letterfield_surveyors import KIM, TOKEN
from test_letterfield_sync import start as sync_start
from test_letterfield_sync import words

KEPT = "JSON.parse(localStorage.getItem('games.account'))"


@pytest.fixture
def accounts(page: Page) -> FakeAccounts:
    fake = FakeAccounts()
    page.route(f"{ACCOUNTS_URL}/**", fake.handle)
    return fake


@pytest.fixture
def home(site_url) -> str:
    return site_url.replace("127.0.0.1", "localhost")  # a passkey needs a name, not an address


def is_in(page: Page, state: str) -> None:
    expect(page.locator("html")).to_have_attribute("data-account", state)


def open_card(page: Page):
    open_you(page)
    card = page.locator("#pairCard")
    if page.locator("html").get_attribute("data-pair") == "idle":
        card.get_by_role("button", name="Your account").click()
    return card


def create(page: Page):
    card = open_card(page)
    # A lost passkey is put right on the account's own page, never here.
    expect(card.get_by_role("link", name="Use your recovery code")).to_have_attribute("href", f"{ACCOUNTS_URL}/")
    card.get_by_role("button", name="Create an account").click()
    page.wait_for_function("['in', 'unfinished'].includes(window.__lf.account())")
    if page.evaluate("window.__lf.account()") == "unfinished":  # not every passkey gives its secret as it's made
        card.get_by_role("button", name="Finish setting up").click()
    is_in(page, "in")
    expect(card).to_contain_text("You’re signed in")
    expect(card.get_by_role("link", name="Manage your account")).to_have_attribute("href", f"{ACCOUNTS_URL}/")
    return card


def new_device(page: Page, home: str, token: str = THEIRS, initials: str = "KIM") -> None:
    """The same browser with nothing kept in it but another surveyor: a new device, with the passkeys synced to it."""
    page.goto("about:blank")
    page.goto(f"{home}/colophon")
    page.evaluate(
        """([t, ini]) => { localStorage.clear(); localStorage.setItem('letterfield.coach.v1', '1');
          localStorage.setItem('games.player', t); localStorage.setItem('games.initials', JSON.stringify(ini)); }""",
        [token, initials],
    )
    page.goto(f"{home}/letterfield?survey={SURVEY}#debug")
    page.wait_for_function(f"window.__lf && window.__lf.pid() === '{player_id(token)}'")


def test_creating_one_keeps_who_you_are_sealed(page: Page, home, accounts, errors):
    links = FakeLinks()
    start(page, home, links)
    add_passkeys(page)
    create(page)
    # The account has one thing for the games, and nothing that says what.
    [account] = accounts.accounts.values()
    assert list(account["items"]) == ["games_player"]
    sent = json.dumps(accounts.calls)
    kept = page.evaluate(KEPT)
    assert TOKEN not in sent and kept["key"] not in sent
    assert sorted(kept) == ["checked", "id", "key", "ready", "token"] and kept["ready"]
    # The notes behind it are kept, and in step from now on.
    assert links.players.sent("keep") == [{"token": TOKEN, "on": True}]
    expect(page.locator("html")).to_have_attribute("data-sync", "idle")
    eventually(page, lambda: len(links.players.sent()) >= 1)
    page.locator("#pairCard").get_by_role("button", name="Done").click()
    expect(page.locator('[data-p="account"]')).to_contain_text("Signed in")
    assert errors == []


def test_the_card_links_to_how_passkeys_work_signed_out_and_in(page: Page, home, accounts, errors):
    start(page, home, FakeLinks(), viewport={"width": 375, "height": 740})
    add_passkeys(page)
    link = open_card(page).get_by_role("link", name="How passkeys work")
    for signed_in in (False, True):
        if signed_in:
            create(page)
        expect(link).to_have_attribute("href", "https://tools.michaelwarkentin.com/passkeys")
        # A tab of its own, so a passkey half made here isn't lost.
        expect(link).to_have_attribute("target", "_blank")
    assert errors == []


def test_signing_in_makes_a_new_device_the_same_surveyor(page: Page, home, accounts, errors):
    links = FakeLinks()
    mine, theirs = words(page, home, 2)
    start(page, home, links, in_cobalt(), guild=MINE)
    page.evaluate("finds => localStorage.setItem('letterfield.finds.v4', finds)", json.dumps([mine]))
    page.reload()
    page.wait_for_function("window.__lf && window.__lf.found.size === 1")
    add_passkeys(page)
    create(page)
    eventually(page, lambda: links.players.players[player_id(TOKEN)]["finds"])

    new_device(page, home)
    page.evaluate("finds => localStorage.setItem('letterfield.finds.v4', finds)", json.dumps([theirs]))
    page.reload()
    page.wait_for_function("window.__lf && window.__lf.found.size === 1")
    open_card(page).get_by_role("button", name="Sign in", exact=True).click()
    page.wait_for_function(f"window.__lf && window.__lf.pid() === '{player_id(TOKEN)}'", timeout=10_000)
    expect(page.locator("#toast")).to_contain_text("Signed in")
    is_in(page, "in")
    # Field notes from both, and the account's initials and guild.
    page.wait_for_function("window.__lf.found.size === 2")
    assert page.evaluate("localStorage.getItem('games.initials')") == '"MLW"'
    assert [g["code"] for g in page.evaluate("window.__lf.myGuilds()")] == [COBALT]
    assert errors == []


def test_a_change_made_before_the_notes_come_doesnt_replace_them(page: Page, home, accounts):
    """A setting changed after signing in, before the first sync had brought the account's surveyor's settings (one
    that failed, here), counted as newer than them, and they were then lost for good."""
    links = FakeLinks()
    start(page, home, links)
    add_passkeys(page)
    create(page)
    players, me = links.players, player_id(TOKEN)
    settings = {"initials": "ZED", "guild": OTHER, "muted": [KIM[0]], "mutedAs": {}, "emotes": True}
    players.add(me, settings=settings, settings_at=5)
    new_device(page, home, initials="QQQ")
    failed = []

    def flaky(route: Route) -> None:
        if route.request.url.endswith("/sync") and not failed:
            failed.append(1)
            return reply(route, {"error": "down"}, 503)
        players.handle(route)

    page.route(f"{SURVEY}/v1/player/**", flaky)
    open_card(page).get_by_role("button", name="Sign in", exact=True).click()
    page.wait_for_function(f"window.__lf && window.__lf.pid() === '{me}'", timeout=10_000)
    expect(page.locator("html")).to_have_attribute("data-sync", "failed", timeout=8000)
    page.locator("#whoEmotes").evaluate("e => e.click()")  # a change here, before theirs have come
    page.evaluate("window.__lf.syncNow()")
    expect(page.locator("#surveyMeName")).to_have_text("ZED", timeout=8000)
    expect(page.locator("html")).to_have_attribute("data-guild", "in")
    assert page.evaluate("window.__lf.muted()") == [KIM[0]]
    page.wait_for_timeout(2500)
    assert players.players[me]["settings"]["initials"] == "ZED"
    assert players.players[me]["settings"]["guild"] == OTHER


def test_signing_in_keeps_this_devices_guilds_beside_theirs(page: Page, home, accounts, errors):
    links, guilds = FakeLinks(), in_cobalt()
    me = player_id(TOKEN)
    guilds.guilds[COBALT]["members"] = [[player_id(THEIRS), "QQQ", NOW_MS]]
    guilds.guilds[OTHER["code"]] = {"name": OTHER["name"], "tag": OTHER["tag"], "members": [[me, "ZED", NOW_MS]]}
    start(page, home, links, guilds)
    add_passkeys(page)
    create(page)
    settings = {
        "initials": "ZED",
        "guilds": [OTHER],
        "guild": OTHER,
        "labels": {OTHER["code"]: "Climbing"},
        "muted": [],
        "mutedAs": {},
        "emotes": True,
    }
    links.players.add(me, settings=settings, settings_at=5)
    new_device(page, home, initials="QQQ")
    page.evaluate(
        """([guild, labels]) => { localStorage.setItem('letterfield.guilds.v1', JSON.stringify([guild]));
          localStorage.setItem('letterfield.guild-labels.v1', JSON.stringify(labels)); }""",
        [MINE, {COBALT: "Family"}],
    )
    page.reload()
    page.wait_for_function("window.__lf && window.__lf.myGuilds().length === 1")
    guilds.calls.clear()
    open_card(page).get_by_role("button", name="Sign in", exact=True).click()
    page.wait_for_function(f"window.__lf && window.__lf.pid() === '{me}'", timeout=10_000)
    # This device's guild is joined as the surveyor it's become, and its old self leaves...
    assert [(p, b["token"]) for _, p, b in guilds.calls if p.endswith(("/join", "/leave"))] == [
        (f"/{COBALT}/join", TOKEN),
        (f"/{COBALT}/leave", THEIRS),
    ]
    # ...and once the account's surveyor's settings come, it goes beside theirs, and the whole list goes back up.
    expect(page.locator("#surveyMeName")).to_have_text("ZED", timeout=8000)
    page.wait_for_function(
        f"JSON.parse(localStorage.getItem('letterfield.guilds.v1')).map(g => g.code).join() === '{OTHER['code']},{COBALT}'"
    )
    assert page.evaluate("localStorage.getItem('letterfield.guild-merge.v1')") is None
    kept = links.players.players[me]
    eventually(page, lambda: [g["code"] for g in kept["settings"]["guilds"]] == [OTHER["code"], COBALT])
    # Their labels, and this device's for the guild it brought.
    assert kept["settings"]["labels"] == {OTHER["code"]: "Climbing", COBALT: "Family"}
    assert errors == []


def test_a_device_syncing_already_carries_on_when_it_signs_in(page: Page, home, accounts, errors):
    """Turning syncing on where it already was started it over: every find went up again, a batch at a time, and
    the whole backup came back down."""
    mine = words(page, home, 3)
    players = FakePlayers(started=[player_id(TOKEN)])
    links = FakeLinks(players=players)
    sync_start(page, home, players, finds=mine, links=links)
    eventually(page, lambda: len(players.sent()) >= 1)
    page.wait_for_function("window.__lf.sync() === 'idle'")
    at = json.loads(page.evaluate("localStorage.getItem('letterfield.sync.v1')"))["at"]
    assert at > 0
    add_passkeys(page)
    create(page)
    eventually(page, lambda: len(players.sent()) >= 2, timeout_ms=8000)
    again = players.sent()[1]
    assert again["since"] == at and again["finds"] == []
    assert errors == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_devices_cards_buttons_follow_one_rule(page: Page, home, accounts, errors, scheme):
    page.emulate_media(color_scheme=scheme)
    start(page, home, FakeLinks())
    add_passkeys(page)
    card = create(page)
    # Its heading is an eyebrow, 10px, whatever size the card's paragraphs are.
    expect(card.locator(".eyebrow")).to_have_css("font-size", "10px")
    # Filled for the main choice, outlined for the rest, red for the one that deletes, all 40px tall.
    buttons = [card.get_by_role("button", name=n) for n in ("Done", "Sign out", "Delete account")]
    for b, kind in zip(buttons, ("btn", "btn ghost", "btn danger"), strict=True):
        expect(b).to_have_class(kind)
        assert b.bounding_box()["height"] >= 40
    # Red's text is white on the light theme's red, and dark on the dark theme's coral.
    light = scheme == "light"
    expect(buttons[2]).to_have_css("color", "rgb(255, 255, 255)" if light else "rgb(42, 15, 10)")
    # A text input is white in the light theme, so it reads as a field to type in.
    buttons[0].click()
    card.get_by_role("button", name="I have a code").click()
    box = page.locator("#pairInput")
    expect(box).to_have_css("background-color", "rgb(255, 255, 255)" if light else "rgb(15, 23, 26)")
    assert box.bounding_box()["height"] >= 40
    expect(card.get_by_role("button", name="Cancel")).to_have_class("btn ghost")
    assert errors == []


def test_an_account_made_on_another_site_takes_this_surveyor(page: Page, home, accounts, errors):
    start(page, home, FakeLinks())
    add_passkeys(page)
    create(page)
    [account] = accounts.accounts.values()
    account["items"].clear()  # as one made for Road trip weather is
    new_device(page, home)
    card = open_card(page)
    card.get_by_role("button", name="Sign in", exact=True).click()
    is_in(page, "in")
    expect(card).to_contain_text("Signed in.")
    assert page.evaluate("window.__lf.pid()") == player_id(THEIRS)  # still who it was
    assert list(account["items"]) == ["games_player"]
    expect(page.locator("html")).to_have_attribute("data-sync", "idle")
    assert errors == []


def test_a_passkey_that_gives_no_secret_makes_no_account(page: Page, home, accounts, errors):
    start(page, home, FakeLinks())
    add_passkeys(page, prf=False)
    card = open_card(page)
    card.get_by_role("button", name="Create an account").click()
    is_in(page, "unfinished")
    card.get_by_role("button", name="Finish setting up").click()
    expect(card.locator(".pair-err")).to_contain_text("can’t keep your surveyor")
    is_in(page, "out")
    assert accounts.accounts == {} and page.evaluate(KEPT) is None
    assert errors == []


def test_a_passkey_the_account_never_heard_of_can_be_finished(page: Page, home, accounts):
    start(page, home, FakeLinks())
    add_passkeys(page)
    accounts.down.add("passkeys")
    card = open_card(page)
    card.get_by_role("button", name="Create an account").click()
    is_in(page, "unfinished")
    if "passkeys" not in accounts.paths():
        card.get_by_role("button", name="Finish setting up").click()
    expect(card.locator(".pair-err")).to_contain_text("Couldn’t reach your account")
    accounts.down.clear()
    card.get_by_role("button", name="Finish setting up").click()
    is_in(page, "in")
    expect(card).to_contain_text("You’re signed in")


def test_a_surveyor_not_in_it_yet_says_so_and_can_be_tried_again(page: Page, home, accounts):
    links = FakeLinks()
    start(page, home, links)
    add_passkeys(page)
    accounts.down.add("sync")
    card = open_card(page)
    card.get_by_role("button", name="Create an account").click()
    page.wait_for_function("['in', 'unfinished'].includes(window.__lf.account())")
    if page.evaluate("window.__lf.account()") == "unfinished":
        card.get_by_role("button", name="Finish setting up").click()
    expect(card).to_contain_text("your surveyor isn’t in it yet")
    expect(card.locator(".pair-err")).to_contain_text("Couldn’t reach your account")
    expect(page.locator("html")).to_have_attribute("data-sync", "off")
    accounts.down.clear()
    card.get_by_role("button", name="Try again").click()
    expect(card).to_contain_text("You’re signed in")
    expect(card.locator(".pair-err")).to_have_count(0)
    expect(page.locator("html")).to_have_attribute("data-sync", "idle")
    assert links.players.sent("keep") == [{"token": TOKEN, "on": True}]


def test_it_doesnt_say_the_surveyor_is_missing_while_putting_it_there(page: Page, home, accounts, errors):
    start(page, home, FakeLinks())
    add_passkeys(page)
    held = Held(accounts, lambda request: request.method == "POST" and request.url.endswith("/sync"))
    page.route(f"{ACCOUNTS_URL}/**", held.handle)
    card = open_card(page)
    card.get_by_role("button", name="Create an account").click()
    page.wait_for_function("['in', 'unfinished'].includes(window.__lf.account())")
    if page.evaluate("window.__lf.account()") == "unfinished":
        card.get_by_role("button", name="Finish setting up").click()
    held.wait_for(page)
    expect(card).to_contain_text("Putting your surveyor in your account")
    held.release()
    expect(card).to_contain_text("You’re signed in")
    assert errors == []


def test_a_cancelled_passkey_leaves_things_as_they_were(page: Page, home, accounts, errors):
    start(page, home, FakeLinks())
    page.evaluate(
        "() => { navigator.credentials.get = () => Promise.reject(new DOMException('no', 'NotAllowedError')); }"
    )
    card = open_card(page)
    card.get_by_role("button", name="Sign in", exact=True).click()
    expect(card.locator(".pair-err")).to_contain_text("The passkey wasn’t used")
    is_in(page, "out")
    expect(page.locator("html")).to_have_attribute("data-sync", "off")
    card.get_by_role("button", name="Close").click()
    card.get_by_role("button", name="Your account").click()
    expect(card.locator(".pair-err")).to_have_count(0)  # put away with the card
    assert errors == []


def test_signing_out_leaves_the_surveyor_and_its_notes(page: Page, home, accounts, errors):
    start(page, home, FakeLinks())
    add_passkeys(page)
    card = create(page)
    card.get_by_role("button", name="Sign out").click()
    expect(card).to_contain_text("This device is still your surveyor")
    is_in(page, "out")
    eventually(page, lambda: accounts.sessions == {})
    assert page.evaluate(KEPT) is None and len(accounts.accounts) == 1
    assert page.evaluate("localStorage.getItem('games.player')") == TOKEN
    expect(page.locator("html")).to_have_attribute("data-sync", "idle")
    card.get_by_role("button", name="Sign in", exact=True).click()
    is_in(page, "in")
    assert errors == []


def test_deleting_it_asks_first_and_takes_the_passkey(page: Page, home, accounts, errors):
    links = FakeLinks()
    start(page, home, links)
    add_passkeys(page)
    card = create(page)
    card.get_by_role("button", name="Delete account").click()
    expect(card).to_contain_text("trips it keeps for Road trip weather")
    card.get_by_role("button", name="Keep it").click()
    is_in(page, "in")
    card.get_by_role("button", name="Delete account").click()
    card.get_by_role("button", name="Delete it").click()
    expect(card).to_contain_text("Your account is deleted")
    assert accounts.accounts == {} and page.evaluate(KEPT) is None
    eventually(page, lambda: links.players.sent("keep")[-1] == {"token": TOKEN, "on": False})
    assert page.evaluate("localStorage.getItem('games.player')") == TOKEN
    assert errors == []


def test_stopping_everywhere_takes_the_surveyor_out_of_it(page: Page, home, accounts, errors):
    links = FakeLinks()
    start(page, home, links)
    add_passkeys(page)
    card = create(page)
    card.get_by_role("button", name="Done").click()
    card.get_by_role("button", name="Stop syncing").click()
    expect(card).to_contain_text("Takes your surveyor out of your account too")
    card.get_by_role("button", name="Every device").click()
    is_in(page, "out")
    [account] = accounts.accounts.values()
    eventually(page, lambda: account["items"]["games_player"]["box"] is None and accounts.sessions == {})
    assert player_id(TOKEN) not in links.players.players
    # Signing in after that is starting again.
    card.get_by_role("button", name="Your account").click()
    card.get_by_role("button", name="Sign in", exact=True).click()
    is_in(page, "in")
    assert account["items"]["games_player"]["box"]
    assert errors == []


def test_an_account_gone_elsewhere_is_left_with_a_note(page: Page, home, accounts):
    start(page, home, FakeLinks())
    add_passkeys(page)
    create(page)
    accounts.sessions.clear()
    page.evaluate("window.__lf.checkAccount()")
    is_in(page, "out")
    expect(page.locator("#toast")).to_contain_text("Signed out")
    assert page.evaluate("localStorage.getItem('games.player')") == TOKEN


def test_its_heard_from_once_a_day_and_not_on_every_visit(page: Page, home, accounts, errors):
    start(page, home, FakeLinks())
    add_passkeys(page)
    create(page)
    accounts.calls.clear()
    page.reload()
    page.wait_for_function("window.__lf")
    page.wait_for_timeout(3500)  # past the moment it would ask
    assert accounts.calls == []
    page.evaluate(
        f"localStorage.setItem('games.account', JSON.stringify({{ ...{KEPT}, checked: Date.now() - 86400000 }}))"
    )
    page.reload()
    eventually(page, lambda: accounts.paths() == ["sync"])
    eventually(page, lambda: page.evaluate(f"Date.now() - {KEPT}.checked < 60000"))
    is_in(page, "in")
    assert errors == []


def test_linking_to_another_surveyor_signs_out(page: Page, home, accounts, errors):
    links = FakeLinks({"CDEFGHJK": {"token": THEIRS, "carry": {}}})
    start(page, home, links)
    add_passkeys(page)
    card = create(page)
    card.get_by_role("button", name="Done").click()
    card.get_by_role("button", name="I have a code").click()
    card.locator("#pairInput").fill("CDEFGHJK")
    card.get_by_role("button", name="Link", exact=True).click()
    page.wait_for_function(f"window.__lf && window.__lf.pid() === '{player_id(THEIRS)}'", timeout=10_000)
    is_in(page, "out")
    assert page.evaluate(KEPT) is None
    [account] = accounts.accounts.values()
    assert account["items"]["games_player"]["box"]  # the account still has the surveyor it had
    assert errors == []


@pytest.mark.parametrize("missing", ["address", "passkeys"])
def test_there_is_no_account_without_its_address_or_passkeys(page: Page, home, errors, missing):
    start(page, home, FakeLinks())
    if missing == "address":
        blank_constants(page, "letterfield", "TURNSTILE_SITE_KEY", "ACCOUNTS_URL")
    else:
        page.add_init_script("delete window.PublicKeyCredential")
    page.reload()
    page.wait_for_function("window.__lf")
    open_you(page)
    card = page.locator("#pairCard")
    expect(card.get_by_role("button", name="Link another device")).to_be_visible()
    expect(card.get_by_role("button", name="Your account")).to_have_count(0)
    assert errors == []


def test_the_card_works_from_the_keyboard_on_a_phone(page: Page, home, accounts, errors):
    start(page, home, FakeLinks(), viewport={"width": 375, "height": 740})
    add_passkeys(page)
    card = open_card(page)
    expect(card.get_by_role("button", name="Sign in", exact=True)).to_be_focused()
    page.keyboard.press("Escape")
    expect(card.get_by_role("button", name="Your account")).to_be_focused()
    page.keyboard.press("Enter")
    create(page)
    # Waiting for it left nothing focused behind the card.
    assert page.evaluate("document.querySelector('#pairCard').contains(document.activeElement)")
    card.get_by_role("button", name="Delete account").click()
    expect(card.get_by_role("button", name="Keep it")).to_be_focused()
    assert card.locator(".pair-box").evaluate("(box) => box.scrollWidth <= box.clientWidth")
    page.keyboard.press("Escape")
    expect(page.locator("html")).to_have_attribute("data-pair", "idle")
    is_in(page, "in")
    assert errors == []
