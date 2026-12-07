"""Fogbound's sea: the waves, wind and bell buoy heard between shots, made in the page.

It has a switch of its own, under Sound, and a state of its own on <html>
(data-sea): off, waiting (wanted, but there's no audio yet or nobody's
looking) or playing. #debug gives window.__fog.sea() (the sea that's playing,
its seed and how many seconds of it are written), sea(seed) to choose the
next one's seed, and seaLevels(seed, secs), which renders a sea offline and
says how loud it is second by second.
"""

from __future__ import annotations

import json
from itertools import groupby

import pytest
from playwright.sync_api import Locator, Page, expect

from page_changes import repeated_no_op_writes

HIDE = """hidden => {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  document.dispatchEvent(new Event('visibilitychange'));
}"""


def html(page: Page) -> Locator:
    return page.locator("html")


def sea(page: Page) -> dict | None:
    return page.evaluate("window.__fog.sea()")


def prefs(page: Page) -> dict:
    return json.loads(page.evaluate("localStorage.getItem('fogbound.prefs')") or "{}")


def test_the_sea_starts_with_the_first_tap_and_has_a_switch_of_its_own(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    # It's wanted from the start, but no audio plays before the player's first tap.
    expect(html(page)).to_have_attribute("data-sea", "waiting")
    expect(page.locator("#seaSwitch")).to_have_attribute("aria-pressed", "true")
    assert sea(page) is None

    page.click("#levels button[data-level=cadet]")
    expect(html(page)).to_have_attribute("data-sea", "playing")
    first = sea(page)
    assert first["written"] >= 10  # set down ten seconds ahead

    # Its own switch stops it, and leaves the other sounds on.
    page.click("#seaSwitch")
    expect(html(page)).to_have_attribute("data-sea", "off")
    expect(page.locator("#seaSwitch")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#soundSwitch")).to_have_attribute("aria-pressed", "true")
    assert sea(page) is None and prefs(page)["sea"] is False and prefs(page)["sound"] is True

    # It's remembered.
    page.reload()
    expect(page.locator("#seaSwitch")).to_have_attribute("aria-pressed", "false")
    page.click("#levels button[data-level=captain]")
    expect(html(page)).to_have_attribute("data-sea", "off")

    # Back on, it's a new sea, not the last one again.
    page.click("#seaSwitch")
    expect(html(page)).to_have_attribute("data-sea", "playing")
    assert sea(page)["seed"] != first["seed"] and prefs(page)["sea"] is True
    assert errors == []


def test_sound_off_silences_the_sea_too(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    page.click("#levels button[data-level=cadet]")
    expect(html(page)).to_have_attribute("data-sea", "playing")

    # Sound is every sound: off, there's no sea to switch.
    page.click("#soundSwitch")
    expect(html(page)).to_have_attribute("data-sea", "off")
    expect(page.locator("#seaSwitch")).to_be_disabled()
    expect(page.locator("#seaSwitch")).to_have_attribute("aria-pressed", "true")  # still wanted, once there's sound
    assert sea(page) is None

    page.click("#soundSwitch")
    expect(html(page)).to_have_attribute("data-sea", "playing")
    expect(page.locator("#seaSwitch")).to_be_enabled()

    # The same from the speaker in the corner of a game, and the switches in its pause sheet.
    page.evaluate("window.__fog.think(0)")
    page.click("#newBtn")
    page.click("#soundBtn")
    expect(html(page)).to_have_attribute("data-sea", "off")
    page.click("#soundBtn")
    expect(html(page)).to_have_attribute("data-sea", "playing")
    page.click("#menuBtn")
    expect(page.locator("#seaSwitch2")).to_have_attribute("aria-pressed", "true")
    page.click("#seaSwitch2")
    expect(html(page)).to_have_attribute("data-sea", "off")
    expect(page.locator("#seaSwitch2")).to_have_attribute("aria-pressed", "false")
    assert errors == []


def test_the_sea_waits_while_nobodys_looking_and_keeps_being_written_while_it_plays(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    page.evaluate("window.__fog.sea(4242)")  # the next sea starts from this seed
    page.click("#levels button[data-level=cadet]")
    expect(html(page)).to_have_attribute("data-sea", "playing")
    assert sea(page)["seed"] == 4242

    # It's written a few seconds ahead for as long as it plays.
    written = sea(page)["written"]
    page.wait_for_function("written => window.__fog.sea().written > written + 1.5", arg=written)

    # A hidden tab is quiet, and nothing more is written for it.
    page.evaluate(HIDE, True)
    expect(html(page)).to_have_attribute("data-sea", "waiting")
    assert sea(page) is None
    page.evaluate(HIDE, False)
    expect(html(page)).to_have_attribute("data-sea", "playing")
    assert sea(page)["written"] >= 10
    assert errors == []


def test_one_seed_is_always_the_same_sea(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    once = page.evaluate("window.__fog.seaLevels(7, 20)")["seconds"]
    again = page.evaluate("window.__fog.seaLevels(7, 20)")["seconds"]
    other = page.evaluate("window.__fog.seaLevels(8, 20)")["seconds"]
    assert again == pytest.approx(once, abs=1e-4)
    assert max(abs(a - b) for a, b in zip(once, other, strict=True)) > 0.004, (once, other)
    assert errors == []


def test_the_sea_sits_under_every_shot_and_carries_on_a_phone_speaker(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    sounds = page.evaluate("window.__fog.sounds()")
    for seed in (1, 20261206, 4000000000):
        level = page.evaluate("seed => window.__fog.seaLevels(seed, 45)", seed)
        seconds = level.pop("seconds")
        assert level["peak"] < 0.5, level
        # At its loudest it's well under a splash, the quietest thing a shot does...
        assert level["loud"] < sounds["miss"]["loud"] * 0.45, (level, sounds["miss"])
        # ...and it never drops away to nothing once it has come up, on a small speaker either.
        assert level["quiet"] > 0.008 and level["smallQuiet"] > 0.006, level
        assert level["small"] > level["loud"] / 2, level
        # It moves: waves come and go, so the seconds aren't all alike.
        assert max(seconds[4:]) > 2 * min(seconds[4:]), seconds
        assert seconds[0] < seconds[3]  # it comes up out of nothing
    assert errors == []


def test_waves_come_a_few_at_a_time_with_the_water_nearly_still_between(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    for seed in (1, 20261206, 4000000000):
        seconds = page.evaluate("seed => window.__fog.seaLevels(seed, 60)", seed)["seconds"][4:]
        # Each stretch of seconds that's within half of the loudest one, or isn't, and how long it lasts.
        stretches = [(loud, len(list(run))) for loud, run in groupby(second > max(seconds) / 2 for second in seconds)]
        waves = [length for loud, length in stretches if loud]
        lulls = [length for loud, length in stretches if not loud]
        # A wave is a moment, not a wash that never stops: most of the time the sea is well under its loudest...
        assert sum(waves) < len(seconds) / 2, seconds
        # ...with a lull between two sets of waves that lasts a while...
        assert max(lulls) >= 6, seconds
        # ...and they keep coming.
        assert len(waves) >= 5, seconds
    assert errors == []


def test_a_battle_with_the_sea_playing_doesnt_keep_rewriting_the_page(page: Page, site_url, errors):
    page.goto(f"{site_url}/fogbound#debug")
    page.evaluate("window.__fog.think(0)")
    page.click("#newBtn")
    page.click("#readyBtn")
    expect(html(page)).to_have_attribute("data-screen", "battle")
    expect(html(page)).to_have_attribute("data-sea", "playing")
    assert repeated_no_op_writes(page, seconds=3) == {}
    assert errors == []
