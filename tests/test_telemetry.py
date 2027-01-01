"""What telemetry.js sends to Sentry: nothing off the production site, and on it
errors, performance and replays, with IP addresses left out.

These tests serve the built site at https://games.michaelwarkentin.com with
Playwright's page.route, give telemetry.js a test DSN and catch every envelope
the Sentry SDK sends. The SDK itself comes from browser.sentry-cdn.com, so the
browser checks its integrity hashes.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import re
import zlib
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import Page, Route, expect

from common import BASE_URL
from fake_leaderboard import WORKER_URL
from fake_survey import FakeBadges
from test_letterfield_survey import open_you

DSN = "https://public@sentry.test/1"
DSN_LINE = re.compile(r"const SENTRY_DSN = '[^']*';")
COUNTERSCALE_LINE = re.compile(r"const COUNTERSCALE_URL = '[^']*';")


def with_test_dsn(text: str) -> str:
    """Point telemetry.js at the fake Sentry below, and switch analytics.js
    off so these tests never count a page view on the real Counterscale."""
    assert DSN_LINE.search(text), "telemetry.js should set SENTRY_DSN"
    text = COUNTERSCALE_LINE.sub("const COUNTERSCALE_URL = '';", text)
    return DSN_LINE.sub(f"const SENTRY_DSN = '{DSN}';", text)


def envelope_items(body: bytes) -> list[tuple[dict, bytes]]:
    """Split an envelope into (item header, payload) pairs."""
    _, _, rest = body.partition(b"\n")
    items = []
    while rest.strip():
        line, _, rest = rest.partition(b"\n")
        header = json.loads(line)
        if "length" in header:
            payload, rest = rest[: header["length"]], rest[header["length"] :].removeprefix(b"\n")
        else:
            payload, _, rest = rest.partition(b"\n")
        items.append((header, payload))
    return items


class FakeSentry:
    """Answers the SDK's POSTs and keeps every envelope."""

    def __init__(self):
        self.bodies: list[bytes] = []

    def handle(self, route: Route) -> None:
        self.bodies.append(route.request.post_data_buffer or b"")
        route.fulfill(status=200, json={}, headers={"Access-Control-Allow-Origin": "*"})

    def items(self, kind: str) -> list[dict]:
        return [
            json.loads(payload)
            for body in self.bodies
            for header, payload in envelope_items(body)
            if header.get("type") == kind
        ]

    def replayed(self) -> list[dict]:
        """Every event of the replays sent so far. Each part comes zipped, after a line that numbers it."""
        parts = [
            payload.partition(b"\n")[2]
            for body in self.bodies
            for header, payload in envelope_items(body)
            if header.get("type") == "replay_recording"
        ]
        return [event for part in parts for event in json.loads(part if part[:1] == b"[" else zlib.decompress(part))]

    def wait_for(self, page: Page, kind: str, count: int = 1) -> list[dict]:
        for _ in range(200):
            if len(self.items(kind)) >= count:
                return self.items(kind)
            page.wait_for_timeout(100)
        pytest.fail(f"expected {count} {kind} item(s), got {self.items(kind)}")


@pytest.fixture
def sentry(page: Page) -> FakeSentry:
    fake = FakeSentry()
    page.route("https://sentry.test/**", fake.handle)
    return fake


@pytest.fixture
def production(page: Page, site_dir: Path) -> str:
    """Serve the built site as the production host, with the test DSN."""

    def handle(route: Route) -> None:
        path = urlparse(route.request.url).path.strip("/") or "index.html"
        file = next((f for f in (site_dir / path, site_dir / f"{path}.html") if f.is_file()), None)
        if file is None:
            route.fulfill(status=404)
            return
        content_type = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        body = file.read_bytes()
        if file.suffix == ".html":
            body = with_test_dsn(body.decode("utf-8")).encode("utf-8")
        route.fulfill(status=200, body=body, content_type=content_type)

    page.route(f"{BASE_URL}/**", handle)
    return BASE_URL


def test_telemetry_does_nothing_on_other_hosts(page: Page, site_url, errors):
    def handle(route: Route) -> None:
        response = route.fetch()
        route.fulfill(response=response, body=with_test_dsn(response.text()))

    page.route(f"{site_url}/letterfield", handle)
    requested: list[str] = []
    page.on("request", lambda request: requested.append(request.url))
    page.goto(f"{site_url}/letterfield", wait_until="networkidle")

    assert [url for url in requested if "sentry" in url] == []
    assert errors == []


def test_errors_reach_sentry_with_a_replay(page: Page, production, sentry, errors):
    page.add_init_script("Math.random = () => 0")  # inside every sample, however low it's turned for a busy day
    page.goto(f"{production}/funnels-and-buckets")
    page.wait_for_function("window.Sentry?.getClient()")
    assert page.evaluate("!!Sentry.getClient().getIntegrationByName('ReplayCanvas')")

    page.add_script_tag(content="setTimeout(() => { throw new Error('bucket overflow'); });")
    [event] = sentry.wait_for(page, "event")
    # A game never goes idle, so end the page load's trace rather than wait it out.
    page.evaluate("Sentry.getRootSpan(Sentry.getActiveSpan()).end()")
    [spans] = sentry.wait_for(page, "span")
    [replay] = sentry.wait_for(page, "replay_event")

    assert event["exception"]["values"][0]["value"] == "bucket overflow"
    assert event["tags"]["game"] == replay["tags"]["game"] == "funnels-and-buckets"
    assert {span["attributes"]["game"]["value"] for span in spans["items"]} == {"funnels-and-buckets"}
    assert event["release"].startswith("games@")
    assert event["sdk"]["settings"]["infer_ip"] == "never"
    assert event["event_id"] in replay["error_ids"]
    assert any(span.get("is_segment") and span["name"] == "Pageload" for span in spans["items"])
    assert not any(b"{{auto}}" in body for body in sentry.bodies)
    assert errors == ["Uncaught: bucket overflow"], "the SDK shouldn't log errors of its own"


@pytest.mark.parametrize("game", ["underfoot", "wacky-balloon-guys", "wet-paint"])
def test_a_scene_thats_new_every_frame_hands_replays_a_picture_now_and_then(
    page: Page, production, sentry, errors, game
):
    """Copied twice a second, as other games' canvases are, a 3D scene would come to megabytes a minute."""
    page.add_init_script("Math.random = () => 0")  # inside every sample, so the replay is sent as it goes
    page.goto(f"{production}/{game}")
    expect(page.locator("html")).to_have_attribute("data-screen", "playing", timeout=30_000)
    page.wait_for_function("window.Sentry?.getReplay()?.getRecordingMode() === 'session'")
    page.wait_for_timeout(5_000)
    page.evaluate("Sentry.getReplay().flush()")
    sentry.wait_for(page, "replay_event")

    drawn = 9  # rrweb's name for a change to a canvas
    pictures = [
        json.dumps(event["data"]["commands"])
        for event in sentry.replayed()
        if event["type"] == 3 and event["data"]["source"] == drawn
    ]
    assert 1 <= len(pictures) <= 4
    assert all(len(picture) > 2_000 for picture in pictures), "a blank picture"
    assert errors == []


def test_replays_never_show_a_photo_somebody_put_on_a_balloon_guy(page: Page, production, sentry, errors):
    """The photo booth says photos never leave the device. So from when a photo's put on until it's deleted, a replay gets
    no pictures: not of the scene, nor of any tile that shows him, whatever they'd turn out to have in them."""
    page.add_init_script("Math.random = () => 0.001")  # inside every sample, so the replay is sent as it goes

    def pictures() -> dict[str, str]:
        """Every picture sent so far, the scene's and any canvas or image in the page, and how what it came in begins."""
        page.evaluate("Sentry.getReplay().flush()")
        page.wait_for_timeout(1_000)
        return {
            picture: event[:200]
            for event in map(json.dumps, sentry.replayed())
            for picture in re.findall(r'(?:data:image/\w+;base64,|"base64": ")([A-Za-z0-9+/=]{100,})', event)
        }

    def since(before: dict[str, str]) -> list[str]:
        return [event for picture, event in pictures().items() if picture not in before]

    def wait_for_more(before: dict[str, str]) -> None:
        for _ in range(20):
            if since(before):
                return
        pytest.fail("the scene should be in the replay while there's no photo in it")

    def opened() -> None:
        expect(page.locator("html")).to_have_attribute("data-screen", "playing", timeout=30_000)
        page.wait_for_function("window.Sentry?.getReplay()?.getRecordingMode() === 'session'")

    page.goto(f"{production}/wacky-balloon-guys")
    opened()
    wait_for_more({})
    page.click("#designBtn")
    page.click("#faceTab")
    page.click("#addPhoto")
    # The scene waits behind the booth. A picture taken just before can be a while on its way, so let them all arrive.
    before: dict[str, str] = {}
    while (now := pictures()) != before:
        before = now

    face = page.evaluate("""() => {
      const c = Object.assign(document.createElement('canvas'), { width: 600, height: 800 }), x = c.getContext('2d');
      x.fillStyle = 'rgb(255, 0, 255)';
      x.fillRect(0, 0, 600, 800);
      return c.toDataURL('image/png').split(',')[1];
    }""")
    page.set_input_files("#photoFile", {"name": "a.png", "mimeType": "image/png", "buffer": base64.b64decode(face)})
    expect(page.locator("html")).to_have_attribute("data-booth", "placing")
    page.click("#keepShot")
    page.locator(".enough:visible").click()
    expect(page.locator("html")).to_have_attribute("data-booth", "closed")
    page.click("#hairTab")
    page.click("#looksTab")
    page.wait_for_timeout(2_500)  # a picture's due every two seconds
    assert since(before) == []
    kept = page.evaluate("JSON.parse(localStorage.getItem('wacky-balloon-guys:photos'))[0].src.split(',')[1]")

    # A page that opens with one already on a guy is recorded whole as it starts.
    page.click("#doneBtn")
    page.wait_for_function("localStorage.getItem('wacky-balloon-guys:settings').includes('\"outfit\":\"mine\"')")
    # Bringing the photo back holds up a frame here, as it can on a slow phone. The page's timings say what held it up, in
    # the browser's words for it, which for a picture's onload are its whole address.
    page.add_init_script("""{
      const { getImageData } = CanvasRenderingContext2D.prototype;
      CanvasRenderingContext2D.prototype.getImageData = function (...args) {
        for (const until = performance.now() + 200; args[3] === 1 && performance.now() < until; );
        return getImageData.apply(this, args);
      };
    }""")
    page.reload()
    opened()
    page.evaluate("Sentry.getActiveSpan()?.end()")
    page.click("#designBtn")
    page.click("#faceTab")
    page.wait_for_timeout(2_500)
    assert since(before) == []
    assert not any(kept[:200].encode() in body for body in sentry.bodies)
    assert kept[:200] not in json.dumps(sentry.replayed())

    page.click("#binPhoto")
    wait_for_more(before)  # so it was being recorded all along
    assert errors == []


def test_replays_never_show_a_code_that_plays_as_you(page: Page, production, sentry, errors):
    """Letterfield's link codes make whoever has one that surveyor. Replays recorded them
    as text, as a QR code and in an attribute that kept a copy of the card's HTML."""
    # With no clipboard, Copy shows the words themselves, and says them to a screen reader.
    page.add_init_script(
        "Object.defineProperty(navigator, 'clipboard', { value: { writeText: () => Promise.reject() } })"
    )
    page.route(f"{WORKER_URL}/v1/survey/badges", FakeBadges().handle)
    page.add_init_script("localStorage.setItem('letterfield.coach.v1', '1')")
    page.goto(f"{production}/letterfield#debug")
    page.wait_for_function("window.Sentry?.getReplay()?.getRecordingMode()")
    open_you(page)
    card, said, aloud = page.locator("#pairCard"), page.locator("#pairSaid"), page.locator("#findSay")

    card.get_by_role("button", name="Link another device").click()
    qr = card.locator("#pairQr path").get_attribute("d")
    link_code = page.evaluate("window.__lf.pairCode()")
    card.get_by_role("button", name="Copy link").click()
    expect(said).to_contain_text(link_code)
    expect(aloud).to_contain_text(link_code)

    page.evaluate("Sentry.getReplay().flush()")
    sentry.wait_for(page, "replay_event")
    # Snapshots and changes to the page (2 and 3): what a replay shows.
    seen = json.dumps([event for event in sentry.replayed() if event["type"] in (2, 3)])
    assert "Scan this with the other device" in seen, "the replay should have the card, all but its codes"
    leaked = {
        "link code": link_code in seen or f"{link_code[:4]}-{link_code[4:]}" in seen,
        "QR code": qr in seen,
    }
    assert not any(leaked.values()), leaked
    assert errors == []


def test_one_page_sends_only_a_few_of_the_same_error(page: Page, production, sentry, errors):
    """Every error went to Sentry, so a bug that throws every frame, on a busy day, could use up the
    month's quota in minutes and leave nothing to see the next one by."""
    page.goto(f"{production}/funnels-and-buckets")
    page.wait_for_function("window.Sentry?.getClient()")
    # Two errors taking turns, as two bugs in one loop would: Sentry's own Dedupe only drops an
    # error that's the same as the one just before it.
    page.add_script_tag(
        content="for (let i = 0; i < 12; i++) setTimeout(() => { throw new Error(i % 2 ? 'tick' : 'tock'); }, i * 20);"
    )
    sentry.wait_for(page, "event", 6)
    page.wait_for_timeout(800)
    values = [e["exception"]["values"][0]["value"] for e in sentry.items("event")]
    assert values.count("tick") == 3 and values.count("tock") == 3, values
    assert len(errors) == 12  # the page itself still sees every one


def test_send_feedback_reaches_sentry_with_a_replay(page: Page, production, sentry, errors):
    page.goto(f"{production}/funnels-and-buckets")
    page.wait_for_function("window.Sentry?.getClient()")

    page.locator("[data-feedback]").click()
    dialog = page.locator("dialog.games-feedback")
    expect(dialog).to_be_visible()
    # Digits answer bubbles in this game, so typing them checks the form keeps its keys.
    page.keyboard.type("Bucket 3 overflowed at 42")
    dialog.get_by_label("Your email, if you'd like a reply (optional)").fill("player@example.com")
    dialog.get_by_role("button", name="Send").click()

    [feedback] = sentry.wait_for(page, "feedback")
    [replay] = sentry.wait_for(page, "replay_event")
    context = feedback["contexts"]["feedback"]
    assert context["message"] == "Bucket 3 overflowed at 42"
    assert context["contact_email"] == "player@example.com"
    assert context["replay_id"] == replay["replay_id"]
    assert feedback["tags"]["game"] == "funnels-and-buckets"
    expect(dialog).to_be_hidden()
    assert errors == []


def test_reporting_on_github_instead_carries_the_message_and_the_replay(page: Page, production, sentry, errors):
    page.context.route("https://github.com/**", lambda route: route.fulfill(body="", content_type="text/html"))
    page.goto(f"{production}/war")
    page.wait_for_function("window.Sentry?.getClient()")

    page.locator("[data-feedback]").click()
    dialog = page.locator("dialog.games-feedback")
    expect(dialog).to_have_attribute("data-mode", "sentry")
    page.keyboard.type("Cards stuck mid-slam")
    with page.context.expect_page() as opened:
        dialog.get_by_role("link", name="report a bug").click()
    fields = {key: values[0] for key, values in parse_qs(urlparse(opened.value.url).query).items()}

    # Following the link sends the replay so far, for the issue to point to.
    [replay] = sentry.wait_for(page, "replay_event")
    assert fields["what"] == "Cards stuck mid-slam"
    assert f"Sentry replay: {replay['replay_id']}" in fields["details"].splitlines()
    assert sentry.items("feedback") == []
    assert errors == []


def test_errors_before_the_sdk_loads_are_sent_once_it_does(page: Page, production, sentry):
    held: list[Route] = []
    page.route("https://browser.sentry-cdn.com/**", lambda route: held.append(route))
    page.add_init_script("addEventListener('DOMContentLoaded', () => { throw new Error('early'); })")
    page.goto(f"{production}/doodle-chomp", wait_until="domcontentloaded")
    while len(held) < 2:
        page.wait_for_timeout(50)
    assert sentry.bodies == []

    for route in held:
        route.continue_()
    [event] = sentry.wait_for(page, "event")
    assert event["exception"]["values"][0]["value"] == "early"
    assert event["exception"]["values"][0]["mechanism"]["handled"] is False


# Records every listener added to and removed from window, in order.
LISTENER_LOG = """(() => {
  const added = window.added = [], removed = window.removed = [];
  const add = window.addEventListener, remove = window.removeEventListener;
  window.addEventListener = function (type, fn, options) { added.push([type, fn]); return add.call(this, type, fn, options); };
  window.removeEventListener = function (type, fn, options) { removed.push([type, fn]); return remove.call(this, type, fn, options); };
})()"""
# telemetry.js runs first and listens for errors until the SDK arrives: have
# both of those first listeners been taken off again?
STOPPED_KEEPING = """() => {
  const first = ['error', 'unhandledrejection'].map((type) => window.added.find(([t]) => t === type));
  return first.every((pair) => pair && window.removed.some(([t, fn]) => t === pair[0] && fn === pair[1]));
}"""


@pytest.mark.parametrize("blocked", ["bundle.tracing.replay", "replay-canvas", ""])
def test_an_sdk_that_never_arrives_stops_errors_piling_up(page: Page, production, sentry, blocked):
    page.add_init_script(LISTENER_LOG)
    uncaught: list[str] = []
    page.on("pageerror", lambda exc: uncaught.append(str(exc)))
    # A blocker or a failed integrity check stops one script of the SDK, or both.
    page.route(f"https://browser.sentry-cdn.com/**/*{blocked}*", lambda route: route.abort("blockedbyclient"))
    page.goto(f"{production}/doodle-chomp")
    page.wait_for_function(STOPPED_KEEPING, timeout=10000)
    page.wait_for_timeout(300)
    # Nothing tried to start Sentry without its bundle, and nothing was sent.
    assert uncaught == []
    assert page.evaluate("!window.Sentry || !window.Sentry.getClient || !window.Sentry.getClient()")
    assert sentry.bodies == []
