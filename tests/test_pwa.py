"""Home-screen apps: each page's manifest and icons, and the offline copies sw.js keeps.

Every other test blocks service workers (see conftest.py); the browser tests
here allow them. The worker's own requests ignore context.set_offline, so
"offline" here means every request to the site is aborted by context.route,
which does see them.
"""

from __future__ import annotations

import base64
import json
import re
import struct
from urllib.parse import urlparse

import pytest
from playwright.sync_api import Browser, BrowserContext, Page

from build_pwa import build_service_worker
from common import (
    HOME_APP,
    ICON_SIZES,
    ROOT,
    app_of,
    extract_meta,
    extract_title,
    game_files,
    generated_pages,
    module_urls,
    music_files,
    own_apps,
)
from fake_leaderboard import stand_in_for_worker
from render_icons import render

GAMES = game_files()
APPS = [*own_apps(), HOME_APP]
# Pages that belong to a game's app rather than having their own (see app_of).
PARTS = [filename for filename in GAMES if filename.removesuffix(".html") not in APPS]
PAGES = [*generated_pages().values(), *(f"/{filename.removesuffix('.html')}" for filename in GAMES)]
# iOS cuts off longer labels under a Home Screen icon.
SHORT_NAME_LIMIT = 12

# The mean difference per channel (0-255) between two images, drawn on canvases.
IMAGE_DIFFERENCE_JS = """async ([a, b]) => {
  const load = (src) => new Promise((resolve, reject) => {
    const img = new Image(); img.onload = () => resolve(img); img.onerror = reject; img.src = src;
  });
  const pixels = (img) => {
    const canvas = document.createElement('canvas');
    canvas.width = img.width; canvas.height = img.height;
    const ctx = canvas.getContext('2d'); ctx.drawImage(img, 0, 0);
    return ctx.getImageData(0, 0, img.width, img.height).data;
  };
  const [p, q] = (await Promise.all([load(a), load(b)])).map(pixels);
  if (p.length !== q.length) return 255;
  let total = 0;
  for (let i = 0; i < p.length; i++) total += Math.abs(p[i] - q[i]);
  return total / p.length;
}"""


def png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    return struct.unpack(">II", data[16:24])


def png_url(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode()


@pytest.mark.parametrize("app", APPS)
def test_every_app_has_its_own_icons(app):
    assert (ROOT / "icons" / f"{app}.svg").exists(), f"draw icons/{app}.svg (see scripts/render_icons.py)"
    for size in ICON_SIZES:
        png = ROOT / "icons" / f"{app}-{size}.png"
        assert png.exists(), "run scripts/render_icons.py"
        assert png_size(png.read_bytes()) == (size, size)


@pytest.mark.parametrize("app", APPS)
def test_icons_match_their_svg(page: Page, app):
    svg = (ROOT / "icons" / f"{app}.svg").read_text("utf-8")
    for size in ICON_SIZES:
        fresh = render(page, svg, size)
        committed = (ROOT / "icons" / f"{app}-{size}.png").read_bytes()
        page.set_content("")
        difference = page.evaluate(IMAGE_DIFFERENCE_JS, [png_url(fresh), png_url(committed)])
        assert difference < 1, f"icons/{app}.svg changed: run scripts/render_icons.py"


@pytest.mark.parametrize("filename", [f"{app}.html" for app in APPS if app != HOME_APP])
def test_each_game_is_an_app_of_its_own(site_dir, filename):
    slug = filename.removesuffix(".html")
    source = (ROOT / filename).read_text("utf-8")
    manifest = json.loads((site_dir / "manifests" / f"{slug}.webmanifest").read_text("utf-8"))

    assert manifest["id"] == manifest["start_url"] == manifest["scope"] == f"/{slug}"
    assert manifest["name"] == extract_title(source, slug)
    assert manifest["display"] == "standalone"
    assert len(manifest["short_name"]) <= SHORT_NAME_LIMIT, (
        'add a shorter <meta name="apple-mobile-web-app-title" content="..."> for the Home Screen'
    )
    assert extract_meta(source, "theme-color"), 'add <meta name="theme-color" content="..."> to the <head>'
    assert manifest["theme_color"] == extract_meta(source, "theme-color")
    for icon in manifest["icons"]:
        assert (site_dir / icon["src"].lstrip("/")).exists()

    page = (site_dir / filename).read_text("utf-8")
    head = page[: page.lower().index("</head>")]
    assert head.count('rel="manifest"') == 1
    assert f'<link rel="manifest" href="/manifests/{slug}.webmanifest">' in head
    assert f'<link rel="apple-touch-icon" href="/icons/{slug}-180.png">' in head
    assert head.count("<script data-pwa>") == 1


@pytest.mark.parametrize("filename", PARTS)
def test_a_page_of_a_game_opens_in_that_games_app(site_dir, filename):
    slug = filename.removesuffix(".html")
    app = app_of((ROOT / filename).read_text("utf-8"), slug)
    assert app in APPS, f"games:app names {app!r}, which isn't a game with an app of its own"
    assert not (site_dir / "manifests" / f"{slug}.webmanifest").exists()
    manifest = json.loads((site_dir / "manifests" / f"{app}.webmanifest").read_text("utf-8"))
    # Inside the game's scope, so a Home Screen app opens it in place, with the game's storage.
    assert f"/{slug}".startswith(manifest["scope"])
    page = (site_dir / filename).read_text("utf-8")
    head = page[: page.lower().index("</head>")]
    assert f'<link rel="manifest" href="/manifests/{app}.webmanifest">' in head
    assert f'<link rel="apple-touch-icon" href="/icons/{app}-180.png">' in head
    assert head.count("<script data-pwa>") == 1


def test_letterfields_survey_log_is_part_of_letterfield():
    assert "letterfield-log.html" in PARTS


@pytest.mark.parametrize("filename", generated_pages())
def test_generated_pages_belong_to_the_home_app(site_dir, filename):
    manifest = json.loads((site_dir / "manifests" / f"{HOME_APP}.webmanifest").read_text("utf-8"))
    assert manifest["start_url"] == manifest["scope"] == "/"
    assert len(manifest["short_name"]) <= SHORT_NAME_LIMIT
    page = (site_dir / filename).read_text("utf-8")
    assert f'<link rel="manifest" href="/manifests/{HOME_APP}.webmanifest">' in page
    assert page.count("<script data-pwa>") == 1


def test_service_worker_keeps_every_page_the_modules_and_the_music(site_dir):
    worker = (site_dir / "sw.js").read_text("utf-8")
    pages = json.loads(re.search(r"^const PAGES = (.*);$", worker, re.MULTILINE).group(1))
    assert sorted(pages) == sorted(PAGES)
    music = json.loads(re.search(r"^const MUSIC = (.*);$", worker, re.MULTILINE).group(1))
    assert music == [f"/{name}" for name in music_files()] and music
    modules = json.loads(re.search(r"^const MODULES = (.*);$", worker, re.MULTILINE).group(1))
    assert modules == list(module_urls().values()) and modules
    assert re.search(r'^const VERSION = "[0-9a-f]{16}";$', worker, re.MULTILINE)


def test_build_service_worker_fills_in_version_pages_music_and_modules():
    template = (
        "const VERSION = 'dev';\nconst PAGES = [];\nconst MUSIC = [];\nconst MODULES = [];\n"
        "const PAGE_CACHE = `pages-${VERSION}`;\n"
    )
    assert build_service_worker(template, ["/", "/a"], ["/music/a.mid"], "abc", ["/js/a/b.js?v=12"]) == (
        'const VERSION = "abc";\nconst PAGES = ["/", "/a"];\nconst MUSIC = ["/music/a.mid"];\n'
        'const MODULES = ["/js/a/b.js?v=12"];\nconst PAGE_CACHE = `pages-${VERSION}`;\n'
    )


@pytest.fixture
def sw_context(browser: Browser, browser_context_args) -> BrowserContext:
    """A context that lets sw.js install and answer."""
    context = browser.new_context(**{**browser_context_args, "service_workers": "allow"})
    stand_in_for_worker(context)
    yield context
    context.close()


def install(page: Page, url: str) -> None:
    page.goto(url)
    page.wait_for_function("navigator.serviceWorker.controller !== null")


def go_offline(context: BrowserContext, site_url: str) -> None:
    context.route(f"{site_url}/**", lambda route: route.abort("internetdisconnected"))


def test_every_page_opens_offline_after_visiting_one(sw_context: BrowserContext, site_url):
    page = sw_context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    install(page, f"{site_url}/letterfield")
    go_offline(sw_context, site_url)

    titles = {"/": "games.michaelwarkentin.com", "/colophon": "Colophon · games.michaelwarkentin.com"}
    titles["/changelog/war"] = "War: Slam Edition changelog · games.michaelwarkentin.com"
    titles |= {f"/{f.removesuffix('.html')}": extract_title((ROOT / f).read_text("utf-8"), f) for f in GAMES}
    for path, title in titles.items():
        response = page.goto(f"{site_url}{path}")
        assert response.from_service_worker, path
        assert page.title() == title, path
    # Invite links, .html addresses and the home page's own name are the same pages.
    for path, same_as in {"/war?room=ABCD": "/war", "/letterfield.html": "/letterfield", "/index.html": "/"}.items():
        page.goto(f"{site_url}{path}")
        assert page.title() == titles[same_as], path
    # So does the music, for games that play it.
    for name in music_files():
        size = page.evaluate(f"fetch('/{name}').then((r) => r.arrayBuffer()).then((b) => b.byteLength)")
        assert size == (ROOT / name).stat().st_size, name
    assert errors == []


def test_pages_come_from_the_network_first_and_update_the_offline_copy(sw_context: BrowserContext, site_url):
    page = sw_context.new_page()
    install(page, f"{site_url}/letterfield")

    newer = "<!DOCTYPE html><title>Letterfield, redeployed</title>"
    sw_context.route(f"{site_url}/letterfield", lambda route: route.fulfill(body=newer, content_type="text/html"))
    page.goto(f"{site_url}/letterfield")
    assert page.title() == "Letterfield, redeployed"

    sw_context.unroute(f"{site_url}/letterfield")
    # The copy is saved alongside the page; wait until it lands.
    page.wait_for_function(
        """async () => {
          const name = (await caches.keys()).find((key) => key.startsWith('pages-'));
          const copy = await (await caches.open(name)).match('/letterfield');
          return (await copy.text()).includes('redeployed');
        }"""
    )
    go_offline(sw_context, site_url)
    page.goto(f"{site_url}/letterfield")
    assert page.title() == "Letterfield, redeployed"


def map_drawn(page: Page) -> None:
    """Wait until Letterfield's script has run: its first state is on <html>."""
    page.wait_for_function(
        "document.documentElement.dataset.intro !== undefined && document.querySelector('#map').width > 1"
    )


# Each page whose script imports modules, the modules, and the machine whose
# state on <html> says its script has run.
ACCOUNT = {"/js/account/keys.js", "/js/account/passkeys.js"}  # signing in, which the three share
MODULE_PAGES = {
    "letterfield": ({"/js/letterfield/world.js", "/js/letterfield/achievements.js", *ACCOUNT}, "intro"),
    "war": ({"/js/war/core.js", "/js/war/names.js", *ACCOUNT, "/js/account/sync.js"}, "screen"),
    "fogbound": ({"/js/fogbound/core.js", "/js/fogbound/admirals.js", *ACCOUNT, "/js/account/sync.js"}, "screen"),
}


@pytest.mark.parametrize("game", MODULE_PAGES)
def test_a_game_plays_offline_with_its_modules(sw_context: BrowserContext, site_url, game):
    paths, machine = MODULE_PAGES[game]
    page = sw_context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    install(page, f"{site_url}/")
    go_offline(sw_context, site_url)
    modules = []
    page.on("response", lambda r: modules.append(r) if "/js/" in r.url else None)
    page.goto(f"{site_url}/{game}")
    page.wait_for_function(f"document.documentElement.dataset.{machine} !== undefined")
    assert {urlparse(r.url).path for r in modules} == paths
    assert all(r.from_service_worker and r.ok for r in modules)
    assert [e for e in errors if "ERR_INTERNET_DISCONNECTED" not in e and "Failed to load resource" not in e] == []


def redeployed(site_dir, *, module_ok: bool):
    """letterfield.html as a deploy that changed world.js would serve it: its
    import map and preload link name a new hash, which answers or doesn't."""
    page = (site_dir / "letterfield.html").read_text("utf-8")
    old = module_urls()["/js/letterfield/world.js"]
    new = "/js/letterfield/world.js?v=0123456789"
    page = page.replace(old, new).replace("<title>", "<title>Redeployed ", 1)
    world = (site_dir / "js/letterfield/world.js").read_text("utf-8")

    def fulfil_module(route):
        if module_ok:
            route.fulfill(body=world, content_type="text/javascript")
        else:
            route.fulfill(status=503, body="")

    return page, new, fulfil_module


@pytest.mark.parametrize("module_ok", [True, False])
def test_a_page_is_kept_only_with_the_modules_it_names(sw_context: BrowserContext, site_dir, site_url, module_ok):
    page = sw_context.new_page()
    install(page, f"{site_url}/letterfield")
    body, new, fulfil_module = redeployed(site_dir, module_ok=module_ok)
    sw_context.route(f"{site_url}/letterfield", lambda route: route.fulfill(body=body, content_type="text/html"))
    sw_context.route(f"{site_url}{new}", fulfil_module)
    page.goto(f"{site_url}/letterfield")
    assert page.title().startswith("Redeployed ")
    # The worker keeps the fresh page once its module is kept too, or never.
    keep = """async ([newUrl]) => {
      const name = (await caches.keys()).find((key) => key.startsWith('pages-'));
      const cache = await caches.open(name);
      const copy = await cache.match('/letterfield');
      return [(await copy.text()).includes('<title>Redeployed '), !!(await cache.match(newUrl))];
    }"""
    if module_ok:
        page.wait_for_function(f"({keep})([{json.dumps(new)}]).then(([p, m]) => p && m)")
    else:
        page.wait_for_timeout(1500)
        assert page.evaluate(keep, [new]) == [False, False]
    sw_context.unroute(f"{site_url}/letterfield")
    sw_context.unroute(f"{site_url}{new}")
    go_offline(sw_context, site_url)
    page.goto(f"{site_url}/letterfield")
    # Offline, the kept page always has the module it names: the new pair, or the old one.
    assert page.title().startswith("Redeployed ") == module_ok
    map_drawn(page)


def test_service_worker_leaves_other_requests_alone(sw_context: BrowserContext, site_url):
    page = sw_context.new_page()
    install(page, f"{site_url}/letterfield")
    go_offline(sw_context, site_url)
    with pytest.raises(Exception, match="ERR_INTERNET_DISCONNECTED"):
        page.goto(f"{site_url}/robots.txt")
