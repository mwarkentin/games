"""One passkey account for War and Fogbound, and for Letterfield beside them.

js/account/sync.js signs in and keeps what each game has saved in step, against
fakes of the accounts Worker. Passkeys are Chromium's stand-in for a phone's
(tests/fake_accounts.py), so what's sealed is really sealed. A second device is
the same browser with its storage swapped for another's (`Devices`), and the
passkeys synced to it. Letterfield's own card is in test_letterfield_account.py.
"""

from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import Page, expect

from common import ACCOUNTS_URL
from fake_accounts import FakeAccounts, add_passkeys
from fake_leaderboard import Held, blank_constants
from fake_survey import FakeLinks, player_id
from test_letterfield_linking import start as letterfield_start
from test_letterfield_survey import SURVEY, eventually
from test_letterfield_surveyors import TOKEN

DAY = "2026-01-14"
PHONE = pytest.mark.browser_context_args(has_touch=True, is_mobile=True, viewport={"width": 375, "height": 667})
GAMES = ["war", "fogbound"]


@pytest.fixture
def accounts(page: Page) -> FakeAccounts:
    fake = FakeAccounts()
    page.route(f"{ACCOUNTS_URL}/**", fake.handle)
    add_passkeys(page)
    return fake


@pytest.fixture
def home(site_url) -> str:
    return site_url.replace("127.0.0.1", "localhost")  # a passkey needs a name, not an address


class Devices:
    """One browser as several devices: `use(name)` puts this one's storage away and brings out that one's."""

    def __init__(self, page: Page, home: str):
        self.page, self.home, self.now, self.kept = page, home, "", {}

    def use(self, name: str, **storage) -> None:
        self.page.goto(f"{self.home}/colophon")
        self.kept[self.now] = self.page.evaluate("({ ...localStorage })")
        self.now = name
        new = {k.replace("__", ":").replace("_", "."): json.dumps(v) for k, v in storage.items()}
        self.page.evaluate(
            "(all) => { localStorage.clear(); for (const [k, v] of Object.entries(all)) localStorage.setItem(k, v); }",
            {**self.kept.get(name, {}), **new},
        )

    def open(self, game: str, name: str = "", **storage) -> None:
        if name:
            self.use(name, **storage)
        else:
            self.page.goto("about:blank")  # going to where it is already wouldn't load it again
        self.page.goto(f"{self.home}/{game}{'?day=' + DAY if game == 'fogbound' else ''}#debug")
        self.page.wait_for_function("document.documentElement.dataset.screen")


@pytest.fixture
def devices(page: Page, home) -> Devices:
    return Devices(page, home)


def is_in(page: Page, state: str) -> None:
    expect(page.locator("html")).to_have_attribute("data-account", state)


def in_step(page: Page) -> None:
    """Signed in, and nothing left to send or hear."""
    expect(page.locator("html")).to_have_attribute("data-sync", "idle")
    page.wait_for_timeout(150)  # longer than #debug leaves a change waiting
    expect(page.locator("html")).to_have_attribute("data-sync", "idle")


def open_card(page: Page):
    page.locator("#accountBtn").click()
    return page.locator("#accountCard")


def close_card(page: Page) -> None:
    page.locator("#accountDone").click()


def create(page: Page) -> None:
    card = open_card(page)
    card.get_by_role("button", name="Create an account").click()
    page.wait_for_function("['in', 'unfinished'].includes(document.documentElement.dataset.account)")
    if page.locator("html").get_attribute("data-account") == "unfinished":
        card.get_by_role("button", name="Finish setting up").click()
    is_in(page, "in")
    expect(card).to_contain_text("Up to date")
    in_step(page)
    close_card(page)


def sign_in(page: Page) -> None:
    card = open_card(page)
    card.get_by_role("button", name="Sign in", exact=True).click()
    is_in(page, "in")
    expect(card).to_contain_text("Up to date")
    in_step(page)
    close_card(page)


def game_of(at: int, won: bool = True, rival: str = "Ada") -> dict:
    """One of War's recent games, as it keeps them."""
    return {
        "at": at, "mode": "solo", "code": None, "length": "standard", "players": 2, "rivals": [rival],
        "place": 1 if won else 2, "won": won, "shared": False, "cards": 52 if won else 0, "out": 0 if won else 80,
        "battles": 80, "wars": 5, "best": 61.5, "slams": 80, "peak": 0.75,
    }  # fmt: skip


def played(games: int, wins: int, *recent: dict, styles=(0,)) -> dict:
    return {
        "war__stats": {"games": games, "wins": wins, "slams": games * 80, "best": 60 + wins},
        "war__history": list(recent),
        "war__styles": list(styles),
    }


def record(won: int, lost: int, best: int | None = None) -> dict:
    return {"won": won, "lost": lost, "best": best}


# War


def test_wars_wins_on_two_devices_add_up(page: Page, devices, accounts, errors):
    devices.open("war", "phone", **played(5, 3, game_of(3000, rival="Phoebe"), game_of(1000), styles=(0, 2)))
    create(page)
    devices.open("war", "laptop", **played(2, 1, game_of(2000, won=False, rival="Lapsang"), styles=(0, 4)))
    expect(page.locator("#lifetime")).to_contain_text("2 games played, 1 win")
    sign_in(page)
    expect(page.locator("#lifetime")).to_contain_text("7 games played, 4 wins, 560 slams")
    page.click("#historyBtn")
    expect(page.locator("#historyNote")).to_have_text("Your last 3 games on all your devices, newest first.")
    assert [re.search(r"vs ([A-Z][a-z]+)", t)[1] for t in page.locator("#historyList li").all_text_contents()] == [
        "Phoebe",
        "Lapsang",
        "Ada",
    ]
    page.click("#historyDone")
    page.click("#stylesBtn")
    expect(page.locator("#styleList button:not(:disabled)")).to_have_count(3)
    # Another game here: the phone counts it too, once.
    devices.open("war", "phone")
    in_step(page)
    expect(page.locator("#lifetime")).to_contain_text("7 games played, 4 wins")
    devices.open("war", "laptop")
    page.click("#soloBtn")
    page.wait_for_function("window.__war.state().canSlam")
    page.evaluate("window.__war.finish()")
    expect(page.locator("#over")).to_be_visible()
    in_step(page)
    for name in ("phone", "laptop", "phone"):
        devices.open("war", name)
        in_step(page)
        expect(page.locator("#lifetime")).to_contain_text("8 games played")
    assert errors == []


def test_what_the_account_holds_is_sealed_and_named_for_nothing(page: Page, devices, accounts, errors):
    devices.open("war", "phone", **played(5, 3, game_of(3000, rival="Phoebe")))
    create(page)
    devices.open("fogbound", "phone")  # signed in to one is signed in to both
    is_in(page, "in")
    page.click("#admiralBtn")
    page.locator("#admiralList button").nth(4).click()
    page.click("#admiralDone")
    in_step(page)
    [account] = accounts.accounts.values()
    assert sorted(re.sub(r"[0-9a-f]{16}$", "DEVICE", item) for item in account["items"]) == [
        "fogbound_DEVICE",
        "war_DEVICE",
    ]
    kept = json.loads(page.evaluate("localStorage.getItem('games.account')"))
    sent = json.dumps(accounts.calls)
    for secret in ("Phoebe", "wins", "admiral", kept["key"]):
        assert secret not in sent
    assert errors == []


def test_nothing_changes_for_someone_with_no_account(page: Page, devices, accounts, errors):
    devices.open("war", "phone", **played(5, 3, game_of(3000)))
    page.click("#historyBtn")
    expect(page.locator("#historyNote")).to_have_text("Your last 1 game on this device, newest first.")
    devices.open("fogbound")
    page.wait_for_timeout(300)
    assert accounts.calls == []
    assert page.evaluate("[localStorage.getItem('games.device'), localStorage.getItem('war:devices')]") == [None, None]
    assert errors == []


def test_nothing_is_sent_twice(page: Page, devices, accounts):
    devices.open("war", "phone", **played(5, 3))
    create(page)
    accounts.calls.clear()
    devices.open("war")
    in_step(page)
    assert [body["items"] for _, body in accounts.calls] == [[]]


def test_a_long_history_is_cut_to_fit(page: Page, devices, accounts, errors):
    games = [{**game_of(9000 - n), "rivals": ["Łucja 🦊 of the North"] * 3} for n in range(30)]
    devices.open("war", "phone", **played(40, 20, *games))
    create(page)
    [account] = accounts.accounts.values()
    [box] = [item["box"] for item in account["items"].values()]
    assert len(box) <= 8192  # what the accounts Worker takes
    devices.open("war", "laptop")
    sign_in(page)
    page.click("#historyBtn")
    assert page.locator("#historyList li").count() >= 12
    expect(page.locator("#lifetime")).to_contain_text("40 games played")
    assert errors == []


def test_a_device_set_up_from_an_old_backup_gets_its_games_back(page: Page, devices, accounts, errors):
    devices.open("war", "phone", **played(5, 3, game_of(3000)))
    create(page)
    devices.use("away")
    backup = dict(devices.kept["phone"])
    devices.use("phone", **played(9, 6, game_of(4000), game_of(3000), styles=(0, 5)))
    devices.open("war")
    in_step(page)
    devices.use("away")
    # The same device as it was at 5 games, with one more played since.
    devices.kept["phone"] = backup
    devices.open("war", "phone", **played(6, 3, game_of(5000, won=False), game_of(3000)))
    in_step(page)
    expect(page.locator("#lifetime")).to_contain_text("9 games played, 6 wins")
    page.click("#historyBtn")
    expect(page.locator("#historyList li")).to_have_count(3)
    page.click("#historyDone")
    devices.open("war", "laptop")
    sign_in(page)
    expect(page.locator("#lifetime")).to_contain_text("9 games played, 6 wins")
    assert errors == []


def test_offline_it_shows_what_it_last_heard_and_tries_again(page: Page, devices, accounts):
    devices.open("war", "phone", **played(5, 3))
    create(page)
    devices.open("war", "laptop", **played(2, 1))
    sign_in(page)
    accounts.down.add("sync")
    devices.open("war")
    expect(page.locator("html")).to_have_attribute("data-sync", "failed")
    expect(page.locator("#lifetime")).to_contain_text("7 games played, 4 wins")
    card = page.locator("#accountCard")
    page.click("#accountBtn")
    expect(card).to_contain_text("Couldn’t reach your account just now")
    close_card(page)
    accounts.down.clear()
    page.click("#accountBtn")  # opening it is another try
    expect(card).to_contain_text("Up to date")


def test_a_sync_that_doesnt_get_through_is_tried_again(page: Page, devices, accounts):
    page.clock.install()
    devices.open("war", "phone", **played(5, 3))
    create(page)
    accounts.down.add("sync")
    devices.open("war")
    expect(page.locator("html")).to_have_attribute("data-sync", "failed")
    accounts.down.clear()
    page.clock.fast_forward(61_000)
    expect(page.locator("html")).to_have_attribute("data-sync", "idle")


# Fogbound


def test_fogbounds_record_and_admiral_follow_you(page: Page, devices, accounts, errors):
    devices.open(
        "fogbound", "phone", fogbound_stats={"captain": record(4, 2, 41), "friend": record(1, 0)}, fogbound_prefs={}
    )
    page.click("#admiralBtn")
    page.locator("#admiralList button").nth(6).click()
    page.click("#admiralDone")
    chosen = page.locator("#myAdmiralName").text_content()
    create(page)
    devices.open("fogbound", "laptop", fogbound_stats={"captain": record(1, 3, 37), "friend": record(0, 2)})
    assert page.locator("#myAdmiralName").text_content() != chosen
    sign_in(page)
    expect(page.locator("#levelNote")).to_contain_text("Won 5, lost 5, best win 37 shots.")
    expect(page.locator("#inviteNote")).to_have_text("Against friends: won 1, lost 2.")
    expect(page.locator("#myAdmiralName")).to_have_text(chosen)
    # The newest choice commands on both.
    page.click("#admiralBtn")
    page.locator("#admiralList button").nth(9).click()
    page.click("#admiralDone")
    newer = page.locator("#myAdmiralName").text_content()
    in_step(page)
    devices.open("fogbound", "phone")
    expect(page.locator("#myAdmiralName")).to_have_text(newer)
    expect(page.locator("#levelNote")).to_contain_text("Won 5, lost 5, best win 37 shots.")
    assert errors == []


def fleet(page: Page) -> list[int]:
    return [cell for ship in page.evaluate("window.__fog.dailyFleet()") for cell in ship]


def hunt(shots: list[int], entry: str | None = None) -> dict:
    return {"v": 1, "day": DAY, "shots": shots, "entry": entry, "initials": "ZED" if entry else ""}


def test_todays_hunt_is_carried_on_and_finished_once(page: Page, devices, accounts, errors):
    devices.open("fogbound")
    cells = fleet(page)
    devices.open("fogbound", "phone", fogbound_daily=hunt(cells[:5]))
    create(page)
    devices.open("fogbound", "laptop")
    sign_in(page)
    page.click("#dailyBtn")
    page.wait_for_function("window.__fog.state().shots === 5")
    # All but the last here, as if they'd been fired; then the last.
    devices.open("fogbound", "laptop", fogbound_daily=hunt(cells[:-1]))
    page.click("#dailyBtn")
    square = page.locator(f'#targetBoard .cell[data-cell="{cells[-1]}"]')
    square.click()
    if page.evaluate("window.__fog.state().screen") == "battle" and page.locator("#fireBtn").is_enabled():
        page.locator("#fireBtn").click()
    expect(page.locator("html")).to_have_attribute("data-screen", "over")
    in_step(page)
    devices.open("fogbound", "phone")
    expect(page.locator("#dailyDone")).to_be_visible()  # sunk already: nothing to hunt
    expect(page.locator("#dailyBtn")).to_be_hidden()
    assert page.evaluate("window.__fog.daily().hunt.shots") == cells
    assert errors == []


def test_a_hunt_on_the_leaderboard_isnt_offered_again(page: Page, devices, accounts, errors):
    devices.open("fogbound")
    cells = fleet(page)
    devices.open("fogbound", "phone", fogbound_daily=hunt(cells, "e1"))
    create(page)
    devices.open("fogbound", "laptop", fogbound_daily=hunt([*[c for c in range(100) if c not in cells][:3], *cells]))
    assert page.evaluate("window.__fog.daily().save") != "saved"
    sign_in(page)
    expect(page.locator("html")).to_have_attribute("data-save", "saved")
    expect(page.locator("#dailyNote")).to_contain_text("On the leaderboard as ZED")
    assert page.evaluate("window.__fog.daily().hunt.shots") == cells
    assert errors == []


def test_a_hunt_on_screen_is_left_to_be_played(page: Page, devices, accounts, errors):
    devices.open("fogbound")
    cells = fleet(page)
    devices.open("fogbound", "phone", fogbound_daily=hunt(cells[:6]))
    create(page)
    devices.open("fogbound", "laptop")
    sign_in(page)
    held = Held(accounts, lambda request: request.url.endswith("/sync") and request.method == "POST")
    page.route(f"{ACCOUNTS_URL}/**", held.handle)
    page.evaluate("localStorage.removeItem('fogbound.daily'); localStorage.removeItem('fogbound.devices')")
    devices.open("fogbound")
    held.wait_for(page)
    page.click("#dailyBtn")
    page.wait_for_function("window.__fog.state().screen === 'battle'")
    held.release()
    in_step(page)
    assert page.evaluate("window.__fog.state().shots") == 0  # what came didn't move the battle
    page.click("#menuBtn")
    page.click("#leaveBtn")
    expect(page.locator("html")).to_have_attribute("data-screen", "menu")
    assert page.evaluate("window.__fog.daily().hunt.shots") == cells[:6]
    assert errors == []


# Signing in and out


@pytest.mark.parametrize("game", GAMES)
def test_signing_out_keeps_whats_here(page: Page, devices, accounts, errors, game):
    storage = played(5, 3) if game == "war" else {"fogbound_stats": {"captain": record(4, 2, 41)}}
    devices.open(game, "phone", **storage)
    create(page)
    devices.open(game, "laptop")
    sign_in(page)
    says = page.locator("#lifetime" if game == "war" else "#levelNote")
    expect(says).to_contain_text("5 games played" if game == "war" else "Won 4, lost 2")
    card = open_card(page)
    card.get_by_role("button", name="Sign out").click()
    is_in(page, "out")
    expect(card).to_contain_text("here and in the other games")
    eventually(page, lambda: "sign-out" in accounts.paths() and len(accounts.sessions) == 1)
    close_card(page)
    page.reload()
    is_in(page, "out")
    expect(says).to_contain_text("5 games played" if game == "war" else "Won 4, lost 2")
    # Signing in again doesn't count them twice.
    sign_in(page)
    expect(says).to_contain_text("5 games played" if game == "war" else "Won 4, lost 2")
    assert errors == []


@pytest.mark.parametrize("game", GAMES)
def test_deleting_it_asks_first_and_takes_the_passkey(page: Page, devices, accounts, errors, game):
    devices.open(game, "phone", **played(5, 3))
    create(page)
    card = open_card(page)
    card.get_by_role("button", name="Delete account").click()
    is_in(page, "asking")
    expect(card.get_by_role("button", name="Keep it")).to_be_focused()
    card.get_by_role("button", name="Keep it").click()
    is_in(page, "in")
    card.get_by_role("button", name="Delete account").click()
    card.get_by_role("button", name="Delete it").click()
    is_in(page, "out")
    expect(card).to_contain_text("Your account is deleted")
    assert accounts.accounts == {}
    assert page.evaluate("localStorage.getItem('games.account')") is None
    assert errors == []


def test_an_account_gone_elsewhere_is_left(page: Page, devices, accounts):
    devices.open("war", "phone", **played(5, 3))
    create(page)
    accounts.sessions.clear()
    devices.open("war")
    is_in(page, "out")
    expect(page.locator("#lifetime")).to_contain_text("5 games played")


@pytest.mark.parametrize("game", GAMES)
def test_a_cancelled_passkey_leaves_things_as_they_were(page: Page, devices, accounts, errors, game):
    devices.open(game, "phone")
    page.evaluate(
        "() => { navigator.credentials.get = async () => { throw new DOMException('no', 'NotAllowedError'); }; }"
    )
    card = open_card(page)
    card.get_by_role("button", name="Sign in", exact=True).click()
    expect(card.locator(".account-error")).to_contain_text("The passkey wasn’t used")
    is_in(page, "out")
    expect(card.get_by_role("button", name="Sign in", exact=True)).to_be_focused()
    assert errors == []


@pytest.mark.parametrize("game", GAMES)
@pytest.mark.parametrize("missing", ["address", "passkeys"])
def test_there_is_no_account_without_its_address_or_passkeys(page: Page, devices, errors, game, missing):
    if missing == "address":
        blank_constants(page, game, "ACCOUNTS_URL")
    else:
        page.add_init_script("delete window.PublicKeyCredential")
    devices.open(game)
    expect(page.locator("[data-feedback]").first).to_be_visible()
    expect(page.locator("#accountBtn")).to_be_hidden()
    assert errors == []


@PHONE
@pytest.mark.parametrize("game", GAMES)
def test_the_card_works_from_the_keyboard_and_fits_a_phone(page: Page, devices, accounts, errors, game):
    devices.open(game, "phone")
    page.locator("#accountBtn").focus()
    page.keyboard.press("Enter")
    card = page.locator("#accountCard")
    # A lost passkey is put right on the account's own page, never in a game.
    expect(card.get_by_role("link", name="Use your recovery code")).to_have_attribute("href", f"{ACCOUNTS_URL}/")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    card.get_by_role("button", name="Create an account").focus()
    page.keyboard.press("Enter")
    page.wait_for_function("['in', 'unfinished'].includes(document.documentElement.dataset.account)")
    if page.locator("html").get_attribute("data-account") == "unfinished":
        card.get_by_role("button", name="Finish setting up").press("Enter")
    is_in(page, "in")
    in_step(page)
    expect(card.get_by_role("link", name="Manage your account")).to_have_attribute("href", f"{ACCOUNTS_URL}/")
    assert page.evaluate("document.querySelector('#accountCard').contains(document.activeElement)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for button in card.get_by_role("button").all():
        box = button.bounding_box()
        assert box["height"] >= 44 and box["x"] >= 0 and box["x"] + box["width"] <= 375
    page.keyboard.press("Escape")
    expect(page.locator("html")).to_have_attribute("data-overlay", "none")
    assert errors == []


# Letterfield, signed in to from another game


def test_signing_in_from_war_makes_letterfield_the_accounts_surveyor(page: Page, home, devices, accounts, errors):
    links = FakeLinks()
    letterfield_start(page, home, links)
    # The surveyor goes into an account made in War as Letterfield is next opened.
    devices.open("war")
    create(page)
    [account] = accounts.accounts.values()
    assert "games_player" not in account["items"]
    page.goto(f"{home}/letterfield?survey={SURVEY}#debug")
    eventually(page, lambda: "games_player" in account["items"])
    eventually(page, lambda: page.evaluate("JSON.parse(localStorage.getItem('games.account')).ready"))
    assert links.players.sent("keep") == [{"token": TOKEN, "on": True}]
    # A new device signs in from War, and is that surveyor once Letterfield is opened there.
    theirs = "f" * 32
    devices.use("laptop", games_initials="KIM", letterfield_coach_v1=1)
    page.evaluate("t => localStorage.setItem('games.player', t)", theirs)
    devices.open("war")
    sign_in(page)
    assert page.evaluate("localStorage.getItem('games.player')") == theirs  # not War's to change
    page.goto(f"{home}/letterfield?survey={SURVEY}#debug")
    page.wait_for_function(f"window.__lf && window.__lf.pid() === '{player_id(TOKEN)}'")
    is_in(page, "in")
    expect(page.locator("#toast")).to_contain_text("Signed in")
    eventually(page, lambda: page.evaluate("JSON.parse(localStorage.getItem('games.account')).ready"))
    assert errors == []
