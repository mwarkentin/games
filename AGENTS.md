# AGENTS.md

This repo is the source of [games.michaelwarkentin.com](https://games.michaelwarkentin.com):
small browser games, served by a Worker's static assets (`site/`, see
Serving the site) and deployed on every push to `main`. Its
sibling, [mwarkentin/tools](https://github.com/mwarkentin/tools), holds
utilities; games live here so they get their own origin and their own rules.

## Layout

- `*.html` at the top level: one file per game. The filename is the URL:
  `foo.html` is served at `/foo`. A page that belongs to a game rather than
  being one, like `letterfield-log.html` (the survey's history), is built and
  tested the same way but says `<meta name="games:app" content="letterfield">`:
  it joins that game's home-screen app, so it needs no icon or manifest of
  its own and its path must start with the game's (see `app_of` in
  `scripts/common.py`). `letterfield-timelapse.html`, the survey replayed on
  a map, is another. The log's way back to the map, "← Letterfield", steps
  back in the tab's history when the tab came from the map, so the map comes
  back as it was (`data-back`, and the helper beside it in the log), and the
  map keeps its place whenever an entry of its is come back to; links into
  the log open it at its start. The timelapse's "← Log" steps back the same
  way when the tab came from the log, so the log comes back at its view.
  `tests/test_letterfield_back_links.py` checks all of this. `letterfield-soundtrack.html`, the game's music as an album
  (see The soundtrack album), is another, linked from the music player in
  the game's tools, and its own "← Letterfield" steps back the same way.
- `js/<game>/`: modules a game's page imports (see Modules): Letterfield's
  map, `js/letterfield/world.js` (its themes and the code that lays out every
  letter), and its achievements' rules and badges,
  `js/letterfield/achievements.js`; War's rules, `js/war/core.js`, and its
  check on players' names, `js/war/names.js`, which Wet Paint's titles go
  through too; Fogbound's rules,
  `js/fogbound/core.js`, and its admirals, `js/fogbound/admirals.js`; what a
  packed painting is, and how many can be shared, `js/wet-paint/painting.js`.
  The Workers import them too, so each is written once. `js/account/` is every
  game's: signing in with a passkey, and keeping War and Fogbound in step
  (see Accounts).
- `README.md`: the game list. The build turns it into `index.html`.
- `changelog/`: each game's changelog for players, `<game>.md`, which the
  build turns into `/changelog/<game>` (see Changelogs).
- `build.sh` and `scripts/`: assemble the site in `_site/` (never committed).
  The build also generates `index.html`, `colophon.html`, the changelog
  pages, `sitemap.xml`, `games.json`, each page's web app manifest,
  `404.html` and `_headers` (each path's caching, see Serving the site), so
  don't create those by hand. Games are published as committed, apart from
  link-preview tags, `telemetry.js`, `feedback.js`, `analytics.js`, the
  home-screen app links and, for a page that imports modules, an import map
  (see below).
- `TIP_URL` in `scripts/common.py`: the Stripe Payment Link for tips. Once
  it's set, the header of the home page, colophon and changelogs link to it
  as "Tip jar", tagged with `client_reference_id=games-home`,
  `games-colophon` or `games-changelog` so each payment shows where it came
  from. Games themselves get no link, since they own the whole screen.
- `telemetry.js`: error reporting, performance and session replays through
  Sentry. The build inlines it into every game's `<head>`.
- `feedback.js`: the "Send feedback" dialog (see Feedback). The build inlines
  it into every game's `<head>`.
- `analytics.js`: page views through Counterscale. The build inlines it into
  every page's `<head>`, the home page, colophon and changelogs included.
- `sw.js`: the service worker that keeps every page working offline. The
  build fills in its list of pages and a version.
- `previews/`: link-preview images, `<game>.jpg` at 1200×630 (see Link
  previews).
- `icons/`: each app's icon, drawn as `<app>.svg` and rendered to the PNGs
  beside it by `scripts/render_icons.py`.
- `music/`: public-domain MIDI files that games play, with a README of where
  each came from. The build publishes them as they are.
- `albums/letterfield/`: the soundtrack album's art, drawn as SVG with its
  letters as outlines by `scripts/draw_album_art.py`. `scripts/render_album.py`
  records the album into `_album/` (never committed) from the game's own
  music (see The soundtrack album).
- `tests/`: pytest with Playwright.
- `worker/`: the leaderboard API, a Cloudflare Worker with a D1 database,
  which also keeps the paintings people share from Wet Paint, and runs War's
  and Fogbound's multiplayer rooms and Letterfield's shared survey as Durable
  Objects (see `worker/SURVEY.md`, and
  `worker/TURNSTILE.md` for its optional bot check). It deploys through its own
  workflow and is never part of the site. Every pull request gets a Worker
  Preview of it, built from its branch (see Previews below, and in
  `worker/README.md`).
- `share/`: the `games-share` Worker, which draws link-preview cards for
  shared Letterfield finds and Fogbound hunts, and the page a shared painting's
  link opens (see Share cards). It deploys through its own
  workflow, has the repo's one npm dependency, and is never part of the site.
- `preview/`: the `games-preview` Worker, which has no code and serves each
  pull request's build of the site as a Worker Preview (see Previews). It's
  never deployed to production.
- `site/`: the `games-site` Worker, which has no code either and serves the
  live site, in place of GitHub Pages (see Serving the site).

## Rules for every game

- One `.html` file with inline `<style>` and vanilla JavaScript. No React,
  no JSX, no npm, no build step: the page runs as it is from any static
  server. A game can run to thousands of lines; keep it in its page, apart
  from code a Worker runs too, which is a module in `js/<game>/` that both
  import, never a copy (see Modules).
- Load libraries from `cdn.jsdelivr.net` or `cdnjs.cloudflare.com`, pinned
  to an exact version. Fonts may come from Google Fonts, with a system font
  later in every `font-family` so the game still works without them. The
  only other hosts are `browser.sentry-cdn.com`, for `telemetry.js`,
  Counterscale's own address, for `analytics.js`, and
  `challenges.cloudflare.com`, for Turnstile on Letterfield's shared survey
  (loaded only once `TURNSTILE_SITE_KEY` is set, never cached by `sw.js`;
  see `worker/TURNSTILE.md`). Cloudflare also adds its Web Analytics beacon
  to every page it serves, outside the build (see Analytics).
- Phone first: playable at 375px wide in portrait with touch alone (an
  on-screen pad, taps or swipes), and with a keyboard on a computer. No
  sideways scrolling. Inputs, textareas and selects use `font-size: 16px`
  or larger so iOS doesn't zoom.
- A canvas that's tapped or dragged on takes its touches, and so does anything
  else that's dabbed at or dragged, like a stick or a dial (`takeTouches()` in
  Wet Paint, Underfoot, Wacky Balloon Guys and Folderol; Letterfield's map and
  Air Traffic Controller's scope do it by hand). Without that an iPhone takes a
  press straight after a tap for picking out words, and pops up "Search Web"
  over the nearest, whatever `user-select` says. It means a tap there is never a
  `click` or a `dblclick`, so go by `pointerup`, start sound by `touchend` too,
  and move the focus yourself. Leave what's only pressed, like a button, alone.
  `tests/fingers.py` has real touches to test it with, in each game's
  `tests/test_<game>_touches.py`.
- The game owns the whole screen: use `viewport-fit=cover` and keep
  controls clear of `env(safe-area-inset-*)`.
- Respect `prefers-reduced-motion` and `prefers-color-scheme`. Give sound an
  off switch, and start audio only after the player's first tap or key.
- Music gets an off switch of its own, apart from sound effects. Play it
  from MIDI files in `music/` on voices made in the page, as War does (its
  Music section): notes, not recordings, so it's small and works offline.
  Only public-domain or CC0 pieces, each listed in `music/README.md` with
  its source at a fixed commit; `tests/test_music.py` checks.
  Ambient music with no tune to score, like Letterfield's drones and pads,
  can instead be generated in the page with the Web Audio API, still with
  no audio files, and so can a piece composed for the game itself, like
  Letterfield's Lantern, whose notes are written into the page, or
  Hinterland, the one piece Letterfield plays in the wilds (Dripstone's cave
  drips replace the music in the void), and Fogbound's sea (waves, wind, a
  bell buoy), with a "Sea sounds" switch of its own that Sound off silences
  too. A generated
  piece takes a seed for every choice it makes (a new one each time it
  plays), so it can be recorded the same way twice.
- Pause when the tab is hidden (`visibilitychange`) if the game runs on a
  timer.
- Anything a page loads gets a placeholder its own size ahead of time
  (numbers, a chart, a list, a name), so nothing jumps as it arrives: a still
  block under `prefers-reduced-motion`, a gentle pulse otherwise. Draw what
  the page already knows, from its address or storage, at once.
- Give players one "Send feedback" link marked `data-feedback` (see
  Feedback, under Telemetry).
- Keep scores and settings in `localStorage`, with keys prefixed by the
  game's name: every game on this site shares one origin. Global
  leaderboards go through the leaderboard Worker (see below), never straight
  from the page to a database.
- The `<head>` has a `<title>`, a viewport meta tag and a one-sentence
  `<meta name="description" content="...">`. The index and colophon show
  that description.
- The `<head>` also has a `<meta name="theme-color">` matching the game's
  background (a light and a dark one if it has both, light first). If the
  title is longer than 12 characters, add
  `<meta name="apple-mobile-web-app-title" content="...">` with a shorter
  name for the Home Screen.
- Don't put "share" or "social" in an element's `id` or class. Content
  blockers' lists hide thousands of such names on every site (`#shareBtn`,
  `.share-row`), so the button is simply missing for whoever runs one.
  `tests/test_build.py` checks, and lists the names from before this rule that
  those lists leave alone.
- Keep each mode the game can be in (its screens, a save in flight, a
  connection) in an explicit state machine, not in flags (see State
  machines).

## State machines

A game is always in one of a few modes: on the menu, playing, paused or
over; a score offered, saving or saved; a socket connecting, open or
reconnecting. The bugs that hurt players most have come from modes kept
implicitly, spread over booleans, `hidden` attributes and the order things
happen in, where a timer, a reply or a key press lands after the player has
moved on. So a mode with more than two states, or one that waiting work
(timers, fetches, sockets) can move, lives in an explicit state machine:

```js
const Screen = machine('screen', {
  menu: ['playing'],
  playing: ['paused', 'ending'],
  paused: ['playing', 'menu'],
  ending: ['over'],
  over: ['playing', 'menu'],
}, 'menu', { onMove: showScreen });
```

- `machine()` is a few lines kept between `BEGIN STATE MACHINE` and `END
  STATE MACHINE` markers, the same in every page that uses it.
  `tests/test_state_machines.py` checks the copies match and that the helper
  keeps its promises, so change every copy together.
- The table is the one place to see how a game flows. `go(to)` makes a
  listed move and nothing else. Any other move is a bug: it's refused with a
  console error, which fails the tests, while the player carries on.
- Guard a move by the states it may start from, then make it:
  `if (!Screen.is('paused')) return;` and then `Screen.go('playing')`. Read
  the state with `is()` or `.state`, never a flag of your own.
- Derive what follows from the state in `onMove`, in one place: which
  overlay shows, which layer is `inert` (only the top one takes focus and
  taps), the wake lock. Don't toggle those wherever the state changes.
- Anything that waits checks nothing moved before it acts: keep
  `const at = Machine.seq`, and give up if `Machine.seq !== at` when the
  timer fires or the reply comes back, or check `is()` for the state it
  expects.
- The state shows as a `data-` attribute on `<html>`, named after the
  machine: `<html data-screen="over" data-save="offered">`. CSS can style
  by it, and tests and agents can read it without knowing the code:
  `expect(page.locator("html")).to_have_attribute("data-screen", "over")`.
  A machine for one element of many passes `el` to show it there instead,
  or `el: null` for nowhere. Debug hooks report each machine's state too.
- A fix for a state machine bug comes with a test that fails without it,
  failing at the bug itself rather than at a missing `data-` attribute.
  `Held` in `tests/fake_leaderboard.py` holds back replies to answer them
  later in any order, for testing what a page does while a request is out
  (set its `holding` or `match` as the test goes to choose which). Remember
  the page's 30-second cache of scores: hold from the start, or a list it
  already has never asks. For sockets, the fakes in `tests/` hold or drop
  messages from the test itself: a blocking `WebSocketRoute` call, such as
  `close()`, inside a `route_web_socket` handler spins forever.
- Leave alone modes that are fine as they are: a single boolean, a
  countdown in game time, a request counter that keeps only the newest
  reply, a render that checks its run number after each await.

The machines each page keeps:

| Page | Machine (`data-` name) | States |
|---|---|---|
| `air-traffic-controller.html` | `screen` | menu, playing, paused, ending, report, board |
| | `save` (the shift report's offer) | none, checking, ineligible, offered, saving, saved |
| `doodle-chomp.html` | `screen` | menu, play, paused, message, clearing, over |
| | `save` (the game-over card's offer) | none, checking, ineligible, offered, saving, saved |
| | `board` (the high-score screen) | closed, open |
| `funnels-and-buckets.html` | `screen` | menu, playing, paused, ending, over |
| | `save` (the game-over card's offer) | none, checking, ineligible, offered, saving, saved |
| | `board` (the leaderboard screen) | closed, open |
| `letterfield.html` | `intro` (the card over the map at the start) | link, sign, coach, exploring |
| | `panel` (what's open from the corner, one at a time) | none, tools, people, notes |
| | `pass` (the survey's Turnstile pass) | off, none, loading, checking, asking, sending, good, failed |
| | `link` (each sector's socket; `el: null`, see `__lf.linkStates()`) | connecting, open, live, backoff, closed |
| | `claim` (each claim of ours; `el: null`, see `__lf.outbox()`) | queued, sent, unanswered, first, theirs, refused |
| | `define` (each found word's meaning; `el: null`, see `__lf.definitions()`) | loading, ready, none, failed |
| | `who` (the list of surveyors) | closed, loading, ready, refreshing, failed |
| | `peoplePage` (the Surveyors drawer's page) | list, you |
| | `guild` (your guilds, up to five) | out, naming, making, invited, joining, in, confirming, leaving |
| | `pair` (linking another device) | idle, making, showing, used, entering, redeeming, done, failed, stop, stopping, account |
| | `pairCode` (a link code made here, watched until used) | none, making, waiting, used, gone |
| | `account` (signing in with a passkey) | out, making, unfinished, finishing, signing, in, asking, deleting, done |
| | `sync` (keeping linked devices in step) | off, idle, syncing, failed |
| | `notesPage` (the field notes drawer's page) | finds, marks |
| | `music` (the music player in the tools) | off, waiting, playing, paused |
| | `zone` (where the view is, on the survey) | inside, void, wilds |
| `letterfield-log.html` | `log` (what the page shows) | loading, ready, refreshing, stale, failed |
| | `span` (where the log starts, which ‹ stops at) | asking, known, failed |
| | `define` (each word's meaning; `el: null`, see `__log.definitions()`) | loading, ready, none, failed |
| `letterfield-timelapse.html` | `tl` (the replay) | loading, empty, failed, paused, playing, waiting |
| | `rec` (saving a video) | off, preparing, recording, done, failed |
| `letterfield-soundtrack.html` | `player` (the album's tracks) | off, idle, playing, paused, failed |
| `fogbound.html` | `screen` | menu, placing, battle, ending, over |
| | `save` (a sunk daily fleet's offer) | none, checking, ineligible, offered, saving, saved |
| | `board` (the leaderboard's sheet) | closed, open |
| | `overlay` (the sheet over the game) | none, pause, help, invite, admiral, account |
| | `account` (signing in with a passkey; see Accounts) | out, making, unfinished, finishing, signing, in, asking, deleting |
| | `sync` (keeping your devices in step) | off, idle, syncing, failed |
| | `versus` (the two admirals, face to face as a battle begins) | none, showing, leaving |
| | `speech` (which admiral is talking, in a battle) | none, you, them |
| | `sea` (the sea's sounds between shots) | off, waiting, playing |
| | `turn` (whose shot it is; sent is yours, on its way) | none, mine, sent, theirs |
| | `session` (what the page plays through) | none, joining, solo, room |
| | `conn` (a room's WebSocket) | off, connecting, open, retrying |
| | `flight` (a shot in the air; out is yours, in theirs) | none, out, in |
| `war.html` | `screen` | menu, lobby, table, ending, over |
| | `overlay` (what covers the screen) | none, pause, invite, styles, history, account |
| | `account` (signing in with a passkey; see Accounts) | out, making, unfinished, finishing, signing, in, asking, deleting |
| | `sync` (keeping your devices in step) | off, idle, syncing, failed |
| | `session` (what the page plays through) | none, joining, solo, room |
| | `conn` (a room's WebSocket) | off, connecting, open, retrying |
| | `spoils` (the show for a war won) | none, haul, report, lite, leaving |
| `folderol.html` | `screen` | menu, drawing, folding (the page closing up), passing (it's changing hands), unfolding, whole |
| `underfoot.html` | `screen` | starting, playing, paused (the tab's hidden), failed |
| | `hand` (what the fingers on the scene are doing) | idle, looking, using (a tool that's dragged), pinching |
| | `tool` (what a tap does) | look, crumb, berry, grub, stone, water, dig, wipe |
| | `tab` (the page of controls that's up, on a phone) | tools, colony |
| | `card` (the ant being followed) | shut, following, gone (it died) |
| | `sound` | off, waiting, playing |
| | `rain` | dry, raining |
| | `raid` (the red ants) | none, marching, fleeing |
| | `spider` | away, coming, hunting, pouncing, eating, leaving |
| | `ladybug` | away, arriving, grazing, leaving |
| | `you` (being one of the ants) | out, choosing, walking (the player has the legs), riding (she does as she likes), gone (she died) |
| `wacky-balloon-guys.html` | `screen` | starting, playing, paused (the tab's hidden), failed |
| | `hand` (what the fingers on the scene are doing) | idle, pulling, looking, pinching |
| | `tab` (the page of controls that's up, on a phone) | weather, sky, guys |
| | `design` (the designer's page that's up) | off, looks, colours, body, face, hair |
| | `booth` (the photo booth) | closed, choosing, opening (a file), asking (for the camera), live, counting, placing |
| | `sound` | off, waiting, playing |
| `wet-paint.html` | `screen` | starting, playing, paused (the tab's hidden), failed |
| | `hand` (what the fingers on the scene are doing) | idle, holding (a glob from its pot), working, tipping, looking, panning (going along a board that's zoomed in), pinching |
| | `tool` (what's in hand) | finger, brush, knife, comb, tube, dryer, tip, dropper |
| | `tilt` (tipping the board by tilting the phone) | off, asking (whether the page may know how it's held), listening, feeling |
| | `sound` | off, waiting, playing |
| | `glob` (each one off its pot; `el: null`, see `__paint.state()`) | held, falling, landing, gone |
| | `kept` (whether the painting on the table is saved) | opening, off (nothing can be kept here), clean, changed, saving, failed |
| | `plate` (the sheet for a painting's title and signature) | closed, open, writing (the pen's on the corner) |
| | `rack` (the My paintings sheet) | closed, loading, ready, asking (one more press deletes one), busy, failed |
| | `share` (the Share sheet, and the links in it) | closed, loading, ready, asking (one more press removes one), making, removing, failed (they can't be listed) |
| | `account` (signing in with a passkey; see Accounts) | out, making, unfinished, finishing, signing, in, asking, deleting |
| | `sync` (that account) | off, idle, syncing, failed |

The Worker keeps its modes the same way, without the page helper: a
declared table of states and moves, one function that makes every move,
and a state read from what's stored, so an object woken from hibernation,
or a record saved by an earlier version, comes back in the state it left.
War rooms keep theirs in `worker/src/war.js`: `ROOM_MOVES` (absent, lobby,
playing, paused, over) and `ROOM_MESSAGES` (which messages each state
takes), with `roomState()`, `go()` and `deadline()`, outside the War core.
A refused move logs an error, and `worker/test/war.test.js` fails on it.
Fogbound rooms keep theirs the same way in `worker/src/fogbound.js`
(absent, placing, playing, over), and `worker/test/fogbound.test.js` fails on
a refused move.
Anything a woken object must still know lives in storage or a socket's
attachment, never only in a field. Something an object only knows once
another has told it, like a sector's list of addresses past the daily cap,
treats "not known since waking" as a state of its own, never as "none".
And work that waited (an alarm, another object's reply, a message that
arrives after its moment) checks the state it expects before it acts: an
alarm works out `deadline()` again, and a slam for a stage already played
out is dropped.

## Modules

Signing in with a passkey is a module too, for a reason of its own: several
games' pages run it, and copies that ever differed would lock people out
(`js/account/`, see Accounts). Otherwise, a game's page holds its markup, its
style and its code, with one exception:
code that a Worker runs too, like Letterfield's map (the Worker checks a
claimed word is really there) and its achievements' rules (the Worker signs
badges by them), or War's rules (rooms play by them) and its name check,
or Fogbound's rules (rooms answer every shot by them) and its admirals
(rooms keep only one they know), or what a packed painting is in Wet Paint
(the Worker keeps nothing else).
That lives once, as a module in `js/<game>/`, imported by
the page and the Workers alike. Before, each was copied word for word into
the Worker and kept in step by tests that read the page as text; a module
retires the copy and the test.

- **In the page,** the script that imports one is `<script type="module">`,
  importing by plain relative path:
  `import { chunk } from './js/letterfield/world.js';`. So the page runs
  from any static server with nothing built, as before:
  `python3 -m http.server` at the top of the repo, then `/letterfield.html`.
  (Modules don't load from `file://`.) A module script is strict and has
  its own scope: its names aren't the window's, as a classic script's are.
  Letterfield's code was already inside `(() => { ... })()`, so nothing
  changed there; War's `#debug` lends the window the few names its tests
  reach into (`S`, `deck`...), beside `window.__war`.
- **In a Worker,** a relative import from `worker/src/` or `share/src/`
  (`'../../js/letterfield/world.js'`); wrangler bundles it. A module has no
  DOM and no state beyond caches, so node:test imports it as it is.
- **On the site,** the build (`inject_modules` in `scripts/common.py`) gives
  each page that imports modules an import map naming each module by a hash
  of its contents (`/js/letterfield/world.js?v=1a2b3c4d5e`), and a
  `modulepreload` link for each, so they download alongside the page rather
  than one after another. A page and its modules then always come from the
  same deploy: the page names the exact copies it was built with, and a
  deploy that changes one module changes that one's address alone, so the
  others stay cached (a deploy of Letterfield's game code leaves the 140 KB
  of themes in the browser). `sw.js` keeps every module by its hashed
  address, and keeps a page's fresh copy only once the modules it names are
  kept too, so an offline page never imports a module that isn't there.
  Browsers without import maps (Safari before 16.4) load the plain paths:
  they work online, without the offline copies.
- **Its tests** are its game's (`scripts/select_tests.py`), and the Workers'
  tests run on every pull request. A change to a module the Workers import
  also deploys and previews them (the `paths` of `leaderboard.yml` and
  `share.yml`, and `preview.yml`): add a new folder in `js/` there.
- **Not everything big belongs in a module.** Splitting a page by section
  doesn't avoid merge conflicts: separate files would have spared none of
  the 73 conflicts between Letterfield's recent pull requests, which all
  fell within one section (see `docs/split-js.md`). And most of a game's
  sections assign each other's variables, which an import can't do. Keep
  the rest in the page.

## Changelogs

The colophon shows every commit, for whoever works on the games. Each game's
changelog, `changelog/<game>.md`, is for players: what changed that they'd
notice, in a sentence or two each, without file names or internals. A page
that belongs to a game, like `letterfield-log.html`, goes in that game's.

```markdown
## 2026-11-06

- Music from public-domain scores, with its own off switch.

## 2026-11-03

- Seven deck themes to pick from.
```

A day is the date the change reached the site (when it merged to `main`),
newest first and one heading a day. Changes still switched off on the site,
like a leaderboard before its URL is set, wait for the day they're switched
on. `scripts/build_changelog.py` builds `/changelog/<game>` from it, and
fails the build on text before the first day, a heading that isn't a date,
an empty day or days out of order. The home page's recent dates and the
colophon link to it. `tests/test_changelog.py` checks every game has one.

## Telemetry

`telemetry.js` sends errors, performance traces and session replays to
Sentry. It does nothing until `SENTRY_DSN` is set, and only runs on
games.michaelwarkentin.com, so local previews and tests send nothing. It
loads Sentry's SDK from `browser.sentry-cdn.com`, pinned to a version with
an integrity hash; to update it, change both URLs and both hashes
(`curl -s <url> | openssl dgst -sha384 -binary | openssl base64 -A`).

Everything it sends is labelled with the game's name, taken from the URL: a
`game` tag on errors and replays, and a `game` attribute on trace spans.
Filter on that rather than splitting games into projects or environments.

Replays show what was on screen, canvases and leaderboards included, with
text inputs masked. Every page load sends its trace and one session in ten
its replay (`TRACES` and `REPLAYS`, which `worker/VIRAL.md` says when to
turn down), a session with an error always keeps its replay, and one page
load sends at most 25 errors, 3 of any one message, so a bug that throws
every frame can't use up the month's quota. To hide something else from replays, give it the
`sentry-mask` class. Anything that lets someone play as the player (a
link code) needs it, wherever it can show, a screen reader's status included. That class only hides text: a picture, like a QR code, takes
`sentry-block`, and an attribute is recorded as it is, so never put a code, or
HTML that holds one, in a `data-` attribute. Never load something private through a `data:` address either: the
page's timings can send the address of whatever was slow. IP addresses aren't sent. `tests/test_telemetry.py`
serves the site under its real hostname to check that it reports errors
with a replay and never sends anything from elsewhere.

A replay copies each canvas twice a second and sends the copies that changed.
That suits a board that's mostly still, but a 3D scene is new every frame, and
Wacky Balloon Guys' came to 4 to 7 MB a minute, with every player's phone
copying the whole screen to make them. So a page like that has
`<meta name="games:replay-canvas" content="manual">` in its `<head>`, which
stops the copying, and hands over a picture itself every couple of seconds,
straight after drawing it (`showReplay()` there): under 1 MB a minute. It hands
over nothing while a guy has somebody's photo on him (see Wacky Balloon Guys).

### Feedback

Every game has one "Send feedback" link, somewhere a player finds it
without it covering the game (the menu, or Letterfield's field notes):

```html
Found a bug or have an idea? <a href="https://github.com/mwarkentin/games/issues/new/choose" target="_blank" rel="noopener" data-feedback>Send feedback</a>
```

Without JavaScript it goes to the repo's issue forms
(`.github/ISSUE_TEMPLATE/`). With it, `feedback.js` opens a dialog instead,
which keeps its keys, taps and clicks from reaching the game:

- **Once Sentry's SDK has loaded,** it's a form that sends the message and
  an optional email to Sentry's User Feedback with the replay's last minute
  (`Sentry.captureFeedback`, in every CDN bundle). Sentry's own feedback
  button isn't used: games own the whole screen.
- **Either way,** it links to the Bug and Idea forms, filled in through the
  URL by their fields' ids: the game (the page's `<title>` up to any colon),
  the device and browser, and details (the address without its query string,
  which can hold invite codes, each machine's state, the window, the version
  and the user agent). From the Sentry form, the links also carry what was
  typed and the replay's id, and send the replay so far. GitHub only fills
  in text fields, so the forms ask for the game as text, not from a list.

A click meant for a new tab goes straight to the issue forms. The header of
the home page, colophon and changelogs links to them as "Feedback".
`tests/test_feedback.py` checks the dialog and that the forms have the
fields it fills in; `tests/test_build.py` that every game has the link;
`tests/test_telemetry.py` the Sentry form.

## Analytics

`analytics.js` counts page views with
[Counterscale](https://counterscale.dev), which runs on our Cloudflare
account (installed with its own CLI, not from this repo). It does nothing
until `COUNTERSCALE_URL` is set, and only runs on games.michaelwarkentin.com.
It loads Counterscale's tracker from jsDelivr with an integrity hash, so to
update it change the version and the hash together (the same `openssl`
command as for Sentry's SDK), and keep it on the version the Counterscale
install runs.

Each page view sends the page's path, never its query string or fragment
(which can hold group invite codes), and the other site a visitor came from
as its origin only; moves within the site have no referrer. Counterscale adds
the browser and device from the user agent and the country from the IP
address, which it doesn't keep, and sets no cookies. The tracker's own
defaults would read a referrer and UTM tags from the query string and watch
`history.pushState`, so keep passing it `url`, `referrer` and
`autoTrackPageviews: false`. `tests/test_analytics.py` checks all of this
against a fake Counterscale.

Cloudflare Web Analytics runs too, on trial as an alternative to
Counterscale: its automatic setup puts a beacon from
`static.cloudflareinsights.com` into every page Cloudflare serves to a
browser, with no cookies. It's on purpose, so don't remove it. It isn't in
the built pages, so local runs, tests and previews don't have it. It's
switched off in Cloudflare's dashboard, not here. Whichever of the two
loses the trial goes.

## Home-screen apps

Every page can be added to a phone's Home Screen and keeps working offline.
`scripts/build_pwa.py` gives each game a manifest of its own
(`/manifests/<game>.webmanifest`, scoped to the game), so adding a game makes
an app that opens straight into it. The home page and colophon share one for
the whole site (`index`), which opens at the game list. Names, descriptions
and colors come from each game's `<head>`.

The build links each page to its manifest and icons and registers `sw.js`.
It stores every page, the modules in `js/` (see Modules), and the music in
`music/`, when it installs. After that, pages come from the network first
and fall back to the stored copy when the network fails or takes more than
four seconds; modules and music come from the stored copy. Google Fonts are
stored too. Nothing else goes through it, so the leaderboard, War's rooms,
Sentry and Counterscale behave as they would without it. A hash of the
pages, modules and music is the worker's version, so each deploy refreshes
every stored copy. It works the same on GitHub Pages and on `games-site`
(see Serving the site): the origin and addresses don't change, so stored
copies carry over, and `sw.js` is never cached long by either.

Each app's icon is `icons/<app>.svg`, a full-bleed 512×512 square with
everything that matters inside the middle circle (radius 205), drawn with
shapes rather than text. Run `uv run scripts/render_icons.py` after drawing
or changing one and commit the PNGs: the deploy has no browser to render
them, and `tests/test_pwa.py` fails if they're out of date. A game without
an icon is deployed with the site's.

The other tests block service workers so `page.route` sees every request;
`tests/test_pwa.py` allows them. A service worker's own requests ignore
`context.set_offline`, so to test offline, abort the site's requests with
`context.route`.

iPhones keep a Home Screen app's `localStorage` apart from Safari's, so
scores, groups and initials saved in Safari don't carry over to it.

## Serving the site

The `games-site` Worker (`site/wrangler.toml`) serves the live site: the
same `_site/` as static assets, with no code. `site/README.md` has the
details, the checks and rolling back.

- **Deploys:** `.github/workflows/site.yml` deploys it on every push to
  `main` while the repository variable `SITE_ON_WORKERS` is `true`.
  - GitHub Pages (`pages.yml`) still deploys the same build, as the
    fallback for a week or two after the move on 2026-11-27, then goes.
  - Agents never change DNS, infra or the variable.
- **The domain:** a Workers route on the proxied `games` record, made in
  mwarkentin/infra. Keep `routes` out of `site/wrangler.toml`, so wrangler
  leaves the route alone.
- **Addresses** follow `html_handling = "auto-trailing-slash"`:
  - `/war` serves `war.html`, as on Pages.
  - `/war.html` and `/war/` redirect to `/war`, keeping the query string,
    where Pages answered the first itself.
  - Keep linking pages by their plain address.
  - Anything else is a 404 with `404.html`.
- **Caching** is `_headers`, built by `scripts/build_headers.py`:
  - Pages, modules and `sw.js` are checked on every load.
  - Manifests and `games.json` keep ten minutes.
  - Icons, previews and music keep a week.
  - Pages also get their charset in `Content-Type`.
  - A new kind of file in `_site/` needs a rule there.
  - A path in two rules for one header gets both values joined, which
    `tests/test_site_worker.py` stops.
- **Tests:** `tests/test_site_worker.py` serves the built site through
  `wrangler dev` with `site/wrangler.toml` and checks addresses, redirects,
  404s, headers and that the service worker installs. It needs Node 22 and
  npx (the pytest jobs set up Node); in a sandbox that blocks
  `registry.npmjs.org` it fails at start-up.
- `preview/wrangler.toml` has the same `[assets]` rules, and a test keeps
  them equal, so each pull request's preview serves as the live site does.

## Link previews

The build adds Open Graph and Twitter card tags to every page
(`inject_social` in `scripts/common.py`), so a link shared in Slack,
iMessage, Bluesky, Mastodon, Threads or Reddit shows a card. The title and
description come from the page's own `<head>`, and every URL is absolute,
built from `BASE_URL`.

- A game with `previews/<game>.jpg` gets a large card with that image. Make
  it 1200×630 and under 300 KB, since WhatsApp shows no image for bigger
  ones; `tests/test_build.py` checks both. Each game's is a screenshot taken
  mid-play at 2× with the game's real fonts, then scaled down. Shoot at a
  1200×630 window, or a wider one of the same shape (War's is 1440×756) if
  the game is cramped at that height.
- A game without one gets a small card with its 512px icon. The home page
  and colophon use `previews/index.jpg` if there is one, or the site's icon.
- A page in another game's app shares that game's preview, unless it has one
  of its own, `previews/<page>.jpg`, like the soundtrack's, drawn from its
  cover by `scripts/draw_album_art.py`.
- A page that writes its own `og:title` keeps its own tags.

### Share cards

A page's preview is fixed, and a Letterfield find's word lives in the
`#fragment`, which no server sees. So a shared find links to the share
Worker instead (`share/`, at `share.michaelwarkentin.com`): a small page whose
`og:image` is a card it draws of that word, which sends people on to
`/letterfield#f-…`. `docs/link-previews.md` has the research and decisions
behind it, and `share/README.md` how it works.

- A `SHARE_URL` constant in `letterfield.html` holds the Worker's address.
  While it's empty, Share hands out the game's own fragment link.
  `?share=<url>` overrides it for tests. A dark page hands out `/f/d/…`, so
  the card follows the sharer's theme.
- A shared achievement links to `/a/<id>` (`/a/d/<id>` dark), a card of its
  badge, which sends people on to `/letterfield#a-<id>`, the Achievements page
  at that badge (see "Share cards" in `worker/ACHIEVEMENTS.md`). The badges'
  drawings, names and groups are in `js/letterfield/achievements.js`, which
  the game and the share Worker both import.
- The survey log's views (a surveyor's, theme's, guild's or territory's page, and
  the Supernovas tab) have cards too, at `/v/…`: `letterfield-log.html` has a `SHARE_URL` of its own,
  and while it's empty Share links to the page and attaches the page's own
  picture. Their numbers come from the leaderboard Worker's log answers,
  through a service binding (`LOG` in `share/wrangler.toml`), and their
  addresses pin the period by its first day and its UTC hours, so the page's
  `viewPath()` and `share/src/view.js` must agree. The Supernovas card
  (`/v/novas/…`) counts the period's supernovas from `/v1/survey/log/novas/…`
  and shows the latest ones' last words. A guild's name rides along as
  `?name=<a>-<b>-<c>` on its `/v/` address and on the link to its page, so a
  guild with no words yet, which the log has no name for, is still named.
- A sunk daily fleet in Fogbound shares its shot list (see Fogbound's daily
  fleet, under Leaderboards), with a link to `/fogbound/<day>/<code>`
  (`/fogbound/d/…` dark): a card of how many shots it took and the list,
  drawn from the address alone (`share/src/hunt.js`), which sends people on
  to `/fogbound`. `fogbound.html` has a `SHARE_URL` of its own, and while
  it's empty Share links to the game. There's a card for every way a hunt
  can go, so none is kept in R2: only at the edge, by a hash of its drawing.
- A painting shared from Wet Paint links to `/p/<id>`, a page headed by its title
  (`<id>.json` on the leaderboard Worker), if it has one, and whose picture is
  the one the game made as it was shared (`<id>.jpg` on the leaderboard Worker,
  `API_URL` in `share/wrangler.toml`), so nothing's drawn here. It sends people
  on to `/wet-paint?painting=<id>`. With no `SHARE_URL`, that's the link.
- The Worker checks the word is on the map with `worker/src/`'s own code,
  asks the word's sector who charted it and the Atlas how much of the shared
  map is charted (internal paths on the leaderboard Worker's Durable
  Objects), and draws the card with `@resvg/resvg-wasm`. Its colours are
  `letterfield.html`'s; `share/test/card.test.js` checks they still match.
  Cards are kept for good by the state they show, so when what they say
  changes, raise `CARD_WORDS` in `share/src/card.js` and they're drawn again.
- A pull request that changes `share/` gets a Worker Preview of it (see
  Previews), and `scripts/point_preview.py` points `SHARE_URL` at that,
  whose pages send people to the site preview. Other previews blank
  `SHARE_URL`, so their shares stay on the preview. `without_worker()`
  blanks it too.

## Previews

Every pull request gets its own copy of the whole site, built from its
branch, at `https://pr-<number>-games-preview.mwarkentin.workers.dev`, so
it can be played on a phone before merging. The **Preview** workflow
(`.github/workflows/preview.yml`) makes it on each push, comments on the pull
request with its link and the games the pull request changes (one comment,
kept up to date), and deletes it when the pull request closes.

- **Hosting:** a [Worker Preview](https://developers.cloudflare.com/workers/previews/)
  of `games-preview` (`preview/wrangler.toml`), a Worker with nothing but
  static assets: the workflow runs `build.sh`, then `wrangler preview` uploads
  `_site/`. `/war` serves `war.html`, as on GitHub Pages, by the same asset
  rules as `games-site` (see Serving the site), `_headers` and 404 page
  included, so a preview shows what the live site would. It uses the same
  Cloudflare token as the leaderboard Worker.
- **Its own URLs:** `scripts/point_preview.py` rewrites the built site so the
  live site's address (link previews, the sitemap, the game list) becomes
  the preview's. Games need nothing for this; just keep naming the Worker
  by its full URL (`WORKER_URL` in `scripts/common.py`). It also puts a
  yellow strip atop the preview's home page, colophon and changelogs naming the pull
  request and commit, linked to the pull request; games get none, but
  every page's `<title>` starts with "PR <number> · ", so a game's tab
  says it's a preview too.
- **The Worker:** every pull request also gets a Worker Preview of the
  leaderboard Worker, built from its branch and made first, at
  `https://pr-<number>-games-leaderboard.mwarkentin.workers.dev`, and
  `point_preview.py --worker` points every address of the Worker in the games
  at it (`LEADERBOARD_URL`, `ROOMS_URL`, Letterfield's `SURVEY_URL` and
  `DEFINE_URL`, and Wet Paint's `PAINTINGS_URL`), so the preview's leaderboards,
  War's rooms, Letterfield's survey, log and definitions and Wet Paint's links
  run against the pull request's own Worker. Paintings shared from a preview go
  to a bucket of the previews' own, which drops them after 30 days.
  That Preview also allows the site preview's origin in `ALLOWED_ORIGINS`,
  passed with `--var` for that Preview only; `wrangler.toml` doesn't change.
  Production's Worker only answers the live site, so a preview never points
  at it: if the Worker Preview can't be made, the site preview isn't either.
  Worker Previews take turns only when their branch brings database
  migrations, which go on the Previews' shared databases (see Previews in
  `worker/README.md`); every other pull request's is made at once.
- **Accounts:** `point_preview.py` points each game's `ACCOUNTS_URL` at the
  accounts Worker's copy for previews, so passkeys and accounts made in a
  preview are test ones. The live one answers the live sites only.
- **The share Worker:** a pull request whose branch changes `share/`,
  `worker/src/`, `js/letterfield/`, `js/fogbound/` or `js/wet-paint/` (whose code it bundles), or `preview.yml`, from `main`'s, or
  that's labelled `worker-preview`, gets a Worker Preview of `games-share`
  too, at `https://pr-<number>-games-share.mwarkentin.workers.dev`, made
  alongside the leaderboard's, and `point_preview.py --share` points
  Letterfield's, Fogbound's and Wet Paint's `SHARE_URL` at it. It's `main` it compares against, not the
  pull request's base, so one stacked on another pull request's branch gets
  one when that branch changes the share Worker. Adding the label makes the
  previews again, with a share Preview. Its `SITE_URL` is the site preview and its
  `API_URL` the leaderboard's Preview, passed with `--var`, so its pages send people
  back there and show the pictures of paintings shared there; its other bindings are
  `[previews]` in `share/wrangler.toml` (the previews' R2 bucket and rate
  limit, no survey, so its cards leave their charting lines off). The
  comment links to it with an example card of a find and of a hunt. Without one, the preview blanks
  `SHARE_URL`, so Share hands out the game's own link.
- **Apart from the live site:** each preview is its own origin, so its
  `localStorage`, service worker and offline copy are its own. Telemetry and
  analytics check the hostname, so they stay off. Turnstile's widget doesn't
  allow preview hostnames, so the survey joins without a pass, which Worker
  Previews accept.
- Pull requests from forks get no secrets and no previews. Locally, the
  same build serves with `cd preview && npx wrangler@4.151.0 dev` after
  `uv run ./build.sh`.

## Games that started as claude.ai artifacts

An artifact may call `window.claude` for shared storage or sign-in. That
never exists on this site, and games here don't need to run as artifacts
any more, so drop such calls when bringing one over and keep its state in
`localStorage`. Shared high scores go through the leaderboard Worker
instead (see below). When bringing a new artifact over:

1. Read it with the Artifact tool, then move the `<title>`, `<link>` and
   first `<style>` tags the artifact service leaves at the top of `<body>`
   into a proper `<head>`, and add the description.
2. Drop `<meta name="claude:viewport-fit-sides">`; nothing here reads it.
3. Put the artifact's URL in the commit message so the colophon links back
   to it.

## The soundtrack album

Letterfield's music is also an album, `letterfield-soundtrack.html`: the four
pieces that take turns, each in a longer cut, a supernova between them, and
the two heard only past the universe's edge, Hinterland (the wilds) and
Dripstone (the void), with notes on how each is made, to play or download.
Tracks are numbered in their files' names, so a new one goes at the end,
never between, and the files people have linked to keep their names.

- **Recorded from the game:** `scripts/render_album.py` plays the game's own
  music in headless Chromium (`letterfield.html#debug`, whose `__lf` hands
  over the pieces in `musicTracks`, the places' own in `placeTracks`,
  `audioOut` and the sound effects), each piece from a fixed
  seed into an `OfflineAudioContext`, scheduled as the game schedules it and
  through the same compressor and limiter. Each track is a cut in `TRACKS`:
  where it stops and fades, in the piece's own bars, or in seconds for a
  piece with none (Hinterland's phrases, Dripstone's drips), chosen for its
  seed so the cut ends between phrases or drops. It serves the page from
  here with its Worker addresses blanked and refuses every other host, so it
  never reaches production. Renders are the same every time to about a
  millionth of full scale (Chromium sums three or more signals meeting at a
  node in no fixed order), so the MP3s' bytes can differ from one run to the
  next.
- **One level:** ffmpeg measures each track by EBU R128 and brings it to
  −17 LUFS, unless its true peak would pass −1.5 dBTP (so Dripstone, nearly
  all silence, stays well under the rest rather than having its quiet
  raised), then encodes LAME VBR
  (V2) MP3s at 44.1 kHz with ID3v2.3 tags and the 1400px cover, 24-bit FLACs
  with the 3000px cover for stores, and a zip. It prints each track's length,
  loudness and size, writes them to `_album/album.json`, and warns when the
  page's lengths and sizes aren't the render's.
- **Its files aren't in git.** They're in a public Cloudflare R2 bucket,
  `games-media`, under `letterfield/`, on `media.michaelwarkentin.com`
  (made by OpenTofu in mwarkentin/infra; no CORS needed, since audio
  elements and downloads don't ask for it), which is the page's `ALBUM_URL`.
  `uv run scripts/render_album.py --upload` puts `_album/web/` there, each
  file with its type, a day's caching and, for downloads, the name it's
  saved as (`Content-Disposition`, since browsers ignore a link's `download`
  attribute on another origin). It needs `CLOUDFLARE_ACCOUNT_ID` and the
  bucket's upload token (`tofu output -raw games_media_upload_token` in
  infra) as `CLOUDFLARE_API_TOKEN`, or `npx wrangler login`. The files are
  cached for a day, so a re-render that must show at once goes under a new
  prefix (`letterfield/v2/`, in `PREFIX` and `ALBUM_URL` both). Adding a
  track changes every MP3 (their tags count the tracks) and the zip, so
  upload them all. With
  `ALBUM_URL` empty, the page lists the tracks without players or
  downloads, and `?album=<url>` overrides it for tests. `sw.js` stores only
  pages and `music/*.mid`, so the MP3s always come from the network.
- **The art** is `albums/letterfield/`: the cover (a corner of the map, each
  piece circled in a territory of a theme that has its word, and Night Sky
  going supernova), the back and the link preview, drawn by
  `scripts/draw_album_art.py` with every letter an outline from the game's
  fonts, so rendering them needs no fonts or network. It also puts the cover
  into the page, inline, so it shows offline.
- **Credit and licence:** Michael Warkentin, and CC BY 4.0 for the
  recordings and their art (the code that makes them is the repo's, Apache
  2.0). `ARTIST`, `LICENSE` and `COPYRIGHT` in the script put them in the
  tags, the zip's `LICENSE.txt` and on the back; the page says so too.
- `tests/test_letterfield_soundtrack.py` renders a few seconds of every track
  with the script's own code, and checks the page against `TRACKS` and the
  cover; it fakes the recordings with a short tone.

## Leaderboards

Global high scores live in the Worker under `worker/`, which checks every
score before saving it. Funnels & Buckets, Doodle Chomp, Air Traffic
Controller and Fogbound's daily fleet (below) take part like this:

- A `LEADERBOARD_URL` constant holds the Worker's URL. While it's empty the
  leaderboard stays hidden, so a game works the same without it.
  `?leaderboard=<url>` overrides it for local testing and for tests.
- `GET /v1/scores?game=<game>&scope=<*|group code>&difficulty=<d|all>&mode=<m|all>&since=<ms>`
  reads the top 10 for a view. `POST /v1/scores` saves three-letter initials
  with the score, enough detail for the Worker's plausibility check, the
  player's group codes and whether it also goes on the public board. Send
  POSTs as JSON with `Content-Type: text/plain` to avoid a CORS preflight.
- Every score is kept, and views cover Today, This week, This month or All
  time (This week by default). The page sends `since`, the start of the
  period in the player's own time zone (Monday for weeks), on views and on
  saves, so the reply ranks the score for that period too.
- Split scores so they compare fairly (Funnels & Buckets files them by
  number range as difficulty and extra easy as mode; Air Traffic Controller
  by shift and the slowest radar sweep used), and keep practice variants off
  the board. Offer views that narrow to either or show all. A game without
  a points score encodes its ranking in one (see Air Traffic Controller in
  `GAMES`).
- Groups are private boards shared by a four-character code: `POST
  /v1/groups` starts one and `GET /v1/groups/<code>` looks one up. A
  group's name goes through the same word filter as War's players
  (`nameIsKind()`, see Multiplayer rooms), and a name that fails gets a 400
  the page shows as it is. Invite
  links are `?join=<code>`. Groups work across games, so the joined groups
  (`games.groups`), the player's initials (`games.initials`) and their
  public-board choice (`games.public`) are shared `localStorage` keys
  without a game prefix.
- If the Worker can't be reached, say so in one line and let the game carry
  on.
- Add the game's difficulties, modes and a `check()` to `GAMES` in
  `worker/src/leaderboard.js`, with tests in `worker/test/`. Game tests fake
  the API with Playwright's `page.route` and `tests/fake_leaderboard.py`; see
  `tests/test_doodle_chomp_leaderboard.py`. Every test's browser context
  also answers the real Worker's URL (`WORKER_URL` there) with an empty
  fake, so no test touches real scores; `without_worker()` serves a game
  with its URL blanked, to test it without a leaderboard.
- The Worker answers at `https://api.games.michaelwarkentin.com`, a custom
  domain made by OpenTofu in mwarkentin/infra (`worker_domains.tf`), and
  still at `https://games-leaderboard.mwarkentin.workers.dev`. Keep `routes`
  out of `worker/wrangler.toml`: with routes there, wrangler would own the
  Worker's domains and drop that one. Its credentials (the
  `CLOUDFLARE_API_TOKEN` and `IP_SALT` secrets and the
  `CLOUDFLARE_ACCOUNT_ID` variable) are made and set by OpenTofu in
  mwarkentin/infra, live only there, in GitHub and in Cloudflare, and never
  in this repo.

Fogbound's daily fleet ("Today's fleet" on its menu) is one fleet a day, the
same for everyone, hunted with nobody firing back: the fewest shots wins.

- The day is the UTC date, `YYYY-MM-DD`, and its fleet is
  `fogDailyFleet(day)` in `js/fogbound/core.js`, worked out from the date
  alone, so the page and the Worker agree without telling each other. A
  change to it, or to how `fogRandomFleet` lays a fleet out, changes every
  day's fleet, today's included; `worker/test/leaderboard.test.js` keeps one.
- It's hunted once a day. The page keeps the hunt in `localStorage`
  (`fogbound.daily`: the day and the shots so far, finished or not), carries
  it on after a reload, shows a finished one on the menu in place of a way
  to play, and drops one from an earlier day. `SoloRoom` runs it, told to
  `hunt`, so the page plays it by the same messages as any other game, and
  it leaves a battle kept against the computer, and the wins and losses,
  alone. It works the same with no leaderboard.
- The page sends the day and its shots in order, and the Worker lays out
  the fleet itself and plays them over (`GAMES.fogbound`): squares of the
  grid, none twice, the last one sinking the last ship and none before it,
  for today or yesterday (UTC). `score` is 101 less the shots, so fewer
  ranks higher, and `level` is the shots, which is what players are shown,
  never the score.
- Its periods are UTC's, not the player's own time zone's, because the fleet
  changes for everyone at once: Today, which its leaderboard opens on,
  starts at midnight UTC, and weeks on Monday. The Worker files a hunt under
  its fleet's day (`filedAt`), so one that finished just after midnight
  stays off the next day's board.
- Its two machines are `save` and `board`. The leaderboard asks the Worker
  nothing until it's opened or a fleet is sunk, so the menu loads nothing.
- A sunk fleet shows its shot list, on the menu and on the leaderboard: what
  each shot found in the order they were fired (open water, a hit, or the
  hit that sank a ship) and never where, so it can be shared while everyone
  else is still after the same fleet. Never share the chart, or anything
  else that says where a shot fell. `fogShotList()` in
  `js/fogbound/core.js` makes the list and `fogShotListCode()` packs it into
  a link, which the share Worker reads back with `fogCodeShotList()` (see
  Share cards). Share hands out a line of whose fleet it was and what the
  hunt took ("Ironjaw's fleet sunk in 23 shots": the day's admiral, by their
  last name) and the link, whose card carries the list, so the list isn't
  sent twice: through the share sheet on a phone, and by copying anywhere
  else. Only with no share Worker, where the link is the game's and has no
  card, does the list ride along in the words, as rows of pictures.
  `__fog.shotList()` and `__fog.share()` say what it would hand out;
  `tests/test_fogbound_share.py` uses both.
- `#debug` honours `?day=<YYYY-MM-DD>`, and `__fog.day(d)` changes the day
  as a test goes; `tests/test_fogbound_daily.py` uses both, with
  `__fog.dailyFleet(d)` for where a day's ships are.

## Multiplayer rooms

War plays live with friends through the same Worker: each room is a Durable
Object that holds the game and every player's WebSocket (`worker/src/war.js`).
Fogbound's rooms follow, below.

- A `ROOMS_URL` constant holds the Worker's URL. While it's empty, playing
  with friends stays hidden and the game is solo only. `?rooms=<url>`
  overrides it for local testing and for tests.
- The room is in charge: it deals, waits for slams and plays every battle,
  and the page only shows what it's told. Solo games run the same rules in
  the page. The rules are `js/war/core.js`, which `war.html` and
  `worker/src/war.js` both import (see Modules).
- Players' names go through a word filter, `nameIsKind()` in
  `js/war/names.js`, which leaderboard groups' names go through too
  (`worker/src/leaderboard.js` imports it, as do `war.html` and
  `worker/src/war.js`). Titles of paintings shared from Wet Paint do as well, a
  word at a time (`titleIsKind()`). The page checks a name before it asks for a room, and the room refuses
  one that fails. Words that turn up inside ordinary names (ass in Cassandra, shit in
  Yamashita) count only on their own, so add a word to `NAME_ANYWHERE` only
  if no name hides it, and add an ordinary name that does to the test of
  names that get through.
- A slam says which card it turns over, so cards show face up as they're
  played. A game can be slow, with no clock: the room waits for everyone
  connected, and the host can flip over the cards of anyone holding it up.
  Each player's winnings stay beside their deck until they pick them up
  (see `worker/README.md`).
- Rooms have four-character codes from the same alphabet as groups, and
  invite links are `?room=<code>`. Players rejoin their seat with a random
  token kept in `localStorage` (`war:token`).
- Game tests fake a room with Playwright's `page.route_web_socket` and
  `tests/fake_war_room.py`; see `tests/test_war_rooms.py`.

Fogbound plays a friend the same way, two to a room (`worker/src/fogbound.js`,
"Fogbound rooms" in `worker/README.md`), with a `ROOMS_URL` and `?rooms=`
of its own, the same codes and `?room=<code>` invite links, and a token in
`localStorage` (`fogbound.token`) for taking a seat back.

- The room keeps both fleets and answers every shot. A page is told its own
  fleet, what its shots found and the ships it has sunk, and the other fleet
  only once the game is over, so nobody reads it out of their browser.
- Friends can send each other emotes: one of a fixed set of drawings, named
  by an id in `FOG.EMOTES` (`js/fogbound/core.js`), never text. The page
  sends `{ t: 'emote', id }` and the room, once it has checked the id and
  that the sender has a seat, tells both players `{ t: 'emote', by, id }`,
  whatever the game is doing: it stores nothing and changes nothing.
  Anything else it drops without a word, and a seat's second emote within
  1.5 seconds (`EMOTE_MS`) too: when a seat last sent one is kept in its
  sockets' attachments, so a woken room still knows. The page's button
  waits a little longer (1.8 seconds), since the room counts from when each
  reaches it and one can travel faster than the one before. The page draws
  them, shows one for a moment beside its sender's waters and says it in a
  polite live region, and "Friend's emotes" in the pause sheet hides the
  friend's (`emotes` in `fogbound.prefs`). The tray is a boolean, not a
  machine, and an emote's timer removes only itself. Never against the
  computer.
  `tests/test_fogbound_emotes.py` checks the page's side.
- Games against the computer speak the same messages: `SoloRoom` in the page
  stands in for the room, with the rules both import from
  `js/fogbound/core.js`, so the page plays the two the same way.
- There's no clock. A room waits for whoever's turn it is, a player who
  drops off takes their seat back, and leaving mid-battle gives the game to
  the other player.
- A shot on its way (`turn` is `sent`) is given up on only when the socket
  that carried it has gone: the room sends its state for other reasons too,
  and one arriving first mustn't hand the turn back for a second shot.
- A shot is shown in the air before the page acts on its answer (`flight`),
  and whatever the room says next waits its turn behind it, so nothing on
  screen runs ahead of the shell. A game that's left drops what was waiting.
  It's all show, drawn in `#fx` from what the room already said: with
  reduced motion, or the tab hidden, a shot just lands. In `#debug` a flight
  is a blink, and `__fog.flight(ms)` sets it; a test that stops the clock to
  hold a shot in the air can't use `wait_for_function`, which polls on it.
- Game tests fake a room with `tests/fake_fogbound_room.py`, which plays the
  friend from the test (`friend()`); see `tests/test_fogbound_rooms.py`.

Every Fogbound fleet sails under an admiral, one of the twenty in
`js/fogbound/admirals.js`: a name, a title, a nation, a line to say, a flag
and a portrait, each picture rows of letters that the page paints a pixel
apiece (`portray()`), so there are no image files and they work offline.
Each also has how they move, how they sound and what they say in a battle
(below), all in that file.

- Yours is chosen on the menu (the `admiral` sheet) and kept in
  `fogbound.prefs`. The computer's is drawn for each battle, never yours, and
  kept with the battle; a day's fleet has the day's (`fogDailyAdmiral`: each
  draws a number for the day and the highest sails, so a new admiral takes
  only the days they win); a friend's is their own, sent in `hello` and
  handed back in the state's `seats`, where the room keeps only an id it
  knows (`fogAdmiral`). A friend whose room says nothing of it gets one by
  the room's code.
- The two face each other as a battle begins (`versus`): on setting sail,
  and on a hunt not yet begun, never on a battle picked up again. Whatever
  the room says meanwhile waits behind them, as it does behind a shot in the
  air, the computer holds its fire, and a tap or any key sends them on their
  way. It's all show: with reduced motion they don't slide in or out.
- They're original characters. Don't model a new one, or redraw one, on
  somebody else's character, and keep flags clear of real countries'. A new
  one goes at the end of the list, and an id never changes: saved games,
  rooms and players' choices name them by it.
- A portrait is 48 by 48 and looks to its right; the page turns the other
  side's to face yours. Show one at a whole number of screen pixels to each
  of its own (multiples of 48 CSS pixels are safe on every screen), as the
  list they're chosen from does, five to a row.
  `worker/test/fogbound.test.js` checks every picture is whole, uses only its
  own inks and is nobody else's.
- In `#debug` they don't stop to face each other unless a test asks:
  `__fog.versus(ms, leave)` is how long they do and how long they take to
  part, and `__fog.foe(id)` who commands the computer's next fleet; see
  `tests/test_fogbound_admirals.py`.

Both admirals stand by the buttons for the whole of a battle (`.deck`),
against the computer, a day's fleet or a friend, and not while a fleet is
arranged. `tests/test_fogbound_banter.py` checks all of this.

- **Where they stand.** On a phone held upright, yours is beside the Fire
  button and theirs up by their waters, in room the button had to spare: the
  charts are where and as big as they were, so a change here mustn't cost
  them a pixel. With both charts side by side they face each other across
  the buttons, at 96 pixels once the window is tall enough that the charts
  are already as big as they get (`min-height: 760px`), and 48 otherwise.
- **How they move** is data: `stand` and `talk`, lists of patches over the
  art (`[x, y, ...rows]`, in the admiral's own inks; a dot clears a pixel and
  a space leaves it), which `fogPortrait()` lays over the portrait. `stand`
  is what they do by themselves (a blink, a flame, steam off the tea), each
  move on for `on` milliseconds and away for `off`; `talk` is the mouth's
  shapes, which play while their bubble is up. Every face is drawn
  differently, so each has its own: there's no shared overlay. A standing
  move keeps off the mouth's pixels. A face is painted only when what it
  shows changes, and a timer waits for the next change, so nothing is
  written while it's still (`repeated_no_op_writes`). With reduced motion,
  or the tab hidden, each is its art and nothing runs.
- **What they say** is `says`: at least three lines each for `FOG_MOMENTS`
  (hit, struck, sink, lost, win, lose), 40 characters at most, so one fits a
  bubble on a phone. A miss says nothing. A hit gets a line some of the time
  and never over someone talking, a ship sunk always does, and the last
  ship has them both speak, whoever sank it first. Otherwise they take
  turns. Write every line fresh, in that admiral's voice, friendly enough
  for a child: nothing from, or winking at, anybody else's character.
- **A bubble** shows a beat after the shot lands, never ahead of the shell,
  and holds nothing up: what the room says next waits behind the flight, not
  the talk. It takes no taps, sits by the buttons over nothing that's played
  on, and goes by itself. The `speech` machine is who's talking, and a
  line's timer checks `Speech.seq`, so one cut in on can't end the line that
  cut in. Screen readers hear a line once, from a polite status
  (`#banterSays`) set after the shot's own; the bubbles are hidden from them.
- **With a friend** each page picks the lines itself from what it already
  knows (both admirals, and what the shot did), so the two pages may show
  different ones: no line, and nothing new, goes to the room.
- **A voice** is `voice`: a pitch, a wave and milliseconds a letter.
  `Sound.speak` plays a line as a blip a letter, with the gaps between words
  left silent, under the Sound switch and quieter than any shot.
- **Where they're chosen** they stand the same way (`stand` only, nobody
  talks there): yours on the menu, and in the `admiral` sheet the one picked
  and all twenty of the list, each to a clock of its own on the one timer.
  Only where they can be seen: the list's stop when the sheet shuts, and the
  menu's under any sheet, so nothing ticks behind one. In `#debug` these are
  still, as their art, so tests that compare portraits needn't mind them,
  until `__fog.banter({ gallery: true })` asks; `__fog.faces().gallery` says
  how they stand.
- In `#debug`, `__fog.faces()` is how each stands, `__fog.says()` the line
  that's up, `__fog.banter({ chat, speech, lead, pace })` the chance a hit
  gets a line, how long one stays up, the beat before it and how long faces
  wait between moves, `__fog.say(side, moment, index)` has one of them speak,
  and `__fog.cast(mine, theirs)` changes who commands each fleet.

## Accounts

A passkey account keeps what a player has saved on every device they sign in
on. It's optional everywhere: nothing asks for it, and every game plays the
same without. It's one account with tools.michaelwarkentin.com, kept by the
accounts Worker in mwarkentin/tools (its `accounts/README.md`), which only ever
holds boxes sealed in the page. War, Fogbound, Letterfield and Wet Paint have it
so far.

- **One sign-in for every game.** They share an origin, so `games.account` in
  `localStorage` (this device's session and the games' key) signs in all of
  them at once, and signing out of one signs out of all.
- **`js/account/`** is the code: `keys.js`, a copy of the original that must
  never change; `passkeys.js`, making and using passkeys, for every game; and
  `sync.js`, the card, its two machines and the syncing, for War and Fogbound.
  Letterfield brings a surveyor, guilds and notes along too, so its card and
  its syncing are its own ("A passkey account" in `worker/SURVEY.md`).
- **Looking after the account** (its passkeys, its recovery code, signing out a
  lost phone) is the accounts Worker's own page, at `ACCOUNTS_URL`, which each
  card links to as "Manage your account". It holds the account's own key, so
  never do any of that in a game.
- **`ACCOUNTS_URL`** in each page is the Worker's address. Empty hides the
  account, and so does a browser without passkeys. No query string overrides
  it, since a link could then ask someone for their passkey.
- **Each device writes only its own item,** `<game>_<device>`, holding what was
  done on that device: War's record, newest games and power-ups, Fogbound's
  record, admiral and hunt. The page adds the devices up to show them, so wins
  on two devices played apart both count, and hearing of one twice changes
  nothing. Never write a sum back into a device's own record (`war:stats`,
  `fogbound.stats`): it would be counted again. The others' items are kept in
  `war:devices` and `fogbound.devices`, so sums show offline and stay after
  signing out.
- **What isn't a count** is merged by a rule that gives every device the same
  answer: power-ups are all kept, the newest choice of admiral wins, and of two
  hunts for one day, the one on the leaderboard, then one that's finished, then
  the one with more shots. A hunt already on screen is left to be played.
- **Wet Paint keeps nothing in it.** Signing in there only says whose a shared
  painting is, so it uses `keepInStep()` for the card and the machines, with no
  item. The page asks the accounts Worker for a pass, good once and for five
  minutes, and hands it to the leaderboard Worker, which redeems it for a name
  for that account that's good nowhere else (`whoIs()` in
  `worker/src/paintings.js`; "Passes" in that repo's `accounts/README.md`). So
  that Worker never sees a session, and can't tell which account it is. Anything
  else a Worker must know someone's signed in for can do the same. When an
  account is deleted, from any site or by the yearly tidy-up, the accounts Worker
  has its shared paintings deleted first.
- **An item is at most about 6 KB,** so War's leaves its oldest games off to
  fit (`fits`). Ids aren't sealed, so they say nothing but the game and a random
  name for the device (`games.device`, made when someone first signs in).
- **Letterfield's surveyor** is settled by Letterfield alone. Another game
  signs in and leaves `ready` false, and the next time Letterfield opens it puts
  its surveyor in the account, or becomes the one the account names, bringing
  this device's notes and guilds along. No other game changes `games.player`.
- **Never** send the account anything it can read, or keep the account's own
  key in `localStorage`.
- `tests/test_account_sync.py` plays two devices in one browser against
  `tests/fake_accounts.py`, and `worker/test/account-keys.test.js` checks the
  keys. To give another game an account, start from `keepInStep()` in `sync.js`.

## Letterfield's shared survey

Letterfield charts one shared map through the same Worker: a Durable Object
per sector of the map, plus an Atlas for the world's totals
(`worker/src/survey.js`; `worker/SURVEY.md` has the design and its costs).

- A `SURVEY_URL` constant holds the Worker's URL. While it's empty,
  Letterfield is single-player and connects nowhere. `?survey=<url>`
  overrides it for local testing and for tests.
- The map (its themes and the code that lays out every letter) is
  `js/letterfield/world.js`, which the game and the Workers all import, so
  the Worker checks a claimed word against the very map the game draws.
  `MAP_VERSION` there says which map it is: a change that redraws the map
  raises it (`worker/test/survey.test.js` keeps a digest of each).
- The survey stops at the universe's edge, sectors -12 to 12 each way (`AREA`
  in `worker/src/survey.js`, `SURVEY_AREA` in the game). Past it, a sector
  wide all round, is the void, where loose letters drift and nothing can be
  circled, and beyond that the wilds, where words are found alone. The game
  joins no sector out there (its `zone` machine), the Worker turns a join
  away, and the log keeps nothing from there; finds made out there stay in
  the finder's field notes ("The edge, the void and the wilds" in
  `worker/SURVEY.md`). Playing alone, the map has no edge.
- What happens when a crowd arrives at once (a link on a news site's front
  page), the knobs, what to watch and what not to do on the day are in
  `worker/VIRAL.md`. Every Worker deploy drops every socket and empties the
  Atlas's memory, so don't deploy one mid-spike; `js/letterfield/**`
  deploys it too.
- Its list of surveyors and their emotes are `worker/src/survey-social.js`
  ("Surveyors and emotes" in `worker/SURVEY.md`), and its guilds
  `worker/src/survey-guild.js`, a Durable Object per guild ("Guilds").
  Players are named by a hash of a random token the game keeps
  (`games.player`, shared by every game like `games.initials`), never their address; emotes are a fixed set of
  drawings, guild names are words from fixed lists, and nothing anyone else
  sees is free text (a player's own labels for their guilds sync between
  their devices, and nobody else ever sees them). A surveyor can be in up to
  five guilds. Guild invite links are `?guild=<code>`.
- Another device becomes the same player with a one-time code
  (`worker/src/players.js`, "One player, several devices" in
  `worker/SURVEY.md`), shown as a QR code, a `?link=<code>` link and eight
  characters to type. It carries the token, initials, guild and mutes, and
  starts a Player (a Durable Object per player) that keeps the linked
  devices' field notes, supernovas and settings in step ("Syncing linked
  devices"). Nothing syncs for a player who never linked a device.
- A passkey account does it with nothing to keep ("A passkey account" in
  `worker/SURVEY.md`). It's shared with tools.michaelwarkentin.com and kept by
  the accounts Worker in mwarkentin/tools, whose address is `ACCOUNTS_URL`
  (empty hides it; no query string overrides it). It holds the player's token,
  sealed in the page. Never send it anything it can read, never keep the
  account's own key in `localStorage`, and never change what's between `BEGIN
  KEYS` and `END KEYS` in `js/account/keys.js`, a copy of that repo's
  `accounts/keys.js`: it locks people out. Signing in to War or Fogbound signs
  Letterfield in too (see Accounts).
- Game tests fake the survey with `page.route_web_socket` and
  `tests/fake_survey.py`; see `tests/test_letterfield_survey.py`, and
  `tests/test_letterfield_surveyors.py` for the list and emotes,
  `tests/test_letterfield_guilds.py` for guilds,
  `tests/test_letterfield_linking.py` for linking devices,
  `tests/test_letterfield_sync.py` for syncing them, and
  `tests/test_letterfield_account.py` for the account, with
  `tests/fake_accounts.py` and Chromium's stand-in for passkeys. The real
  Worker's stand-in answers the survey with an empty fake too, and its
  Turnstile check with a fake widget and pass, so no test reaches
  challenges.cloudflare.com. `without_worker()` blanks `SURVEY_URL` along
  with the other URLs.

## Letterfield's definitions

A word in the field notes opens to what it means, through the same Worker
(`worker/src/define.js`; "Letterfield's definitions" in `worker/README.md`),
which looks it up once on Wiktionary or Wikipedia and keeps it in D1, so the
page loads nothing from a new host.

- A `DEFINE_URL` constant holds the Worker's URL; `?define=<url>`
  overrides it. While it's empty, an entry only links out to Wiktionary and
  Wikipedia searches.
- Only words already found or charted: the game asks only from a find's
  entry, and the survey log (`letterfield-log.html`, with a `DEFINE_URL` of
  its own) only from a word's row, since every word there is charted and its
  meaning gives nothing away. Nothing on the map, the toast or the legend
  shows a meaning.
- Show the source's link and CC BY-SA 4.0 beside the text, and put the
  Worker's text in the page as text, never HTML.
- Game tests fake it with `page.route` and `tests/fake_definitions.py`
  (`tests/test_letterfield_definitions.py`, and
  `tests/test_letterfield_log_definitions.py` for the log); the real
  Worker's stand-in answers it too.

## Letterfield's achievements

Achievements, their badges and days surveyed are worked out from the field
notes and supernovas seen, then latched in `letterfield.marks.v1`
(`worker/ACHIEVEMENTS.md` has the catalog and the design). Their page is in
the notes drawer (`notesPage`), and their note is a kind of its own,
`achievement`, which `letterfield.quiet.v1` can quieten; a day that counts
has a quieter note, `day`, which it can quieten apart.

- The rules are `js/letterfield/achievements.js` (`achievementsCore`, with
  the badges' art), which the game and `worker/src/achievements.js` both
  import.
- A surveyor can show one badge to others, on their caret's hover card and
  menu. The Worker signs it only from finds the sectors signed (each claim's
  answer is followed by a receipt, `{t: 'signed'}`), or, until
  `TRUSTED_UNTIL`, on the game's word for achievements from before signing.
  The few no find can prove (the catalog's `u` and `l`) it always signs on
  the game's word.
  Keys come from `IP_SALT`.
- A surveyor's caret menu is their card: every badge signed for them and
  when they began surveying, never a streak ("Profile cards"). The Worker
  signs it with their badges, and their sector checks it and adds it to
  presence. It names badges by their place in the core's catalog, so new
  achievements go at the end of it.
- Achievements, the longest streak, the badge shown and the card sync
  through the Player with the notes.
- Every test's browser starts with achievement and day notes quietened
  (`QUIET_ACHIEVEMENTS` in `tests/conftest.py`), so a test's first finds
  bring no note they aren't about, and answers the fake survey's
  `/v1/survey/badges` with none; `tests/test_letterfield_achievements.py`
  turns notes back on, and fakes receipts, badges and cards with
  `FakeSurvey(sign=True)` and `FakeBadges(cards=True)`.

## Letterfield's words

One name for each idea, in the game, the survey log, the timelapse, share
cards and the changelog, so players never wonder whether two words mean two
things. Use these in everything a player reads (code can keep its own
names, like `region` or `stray`):

| Idea | Say | Not |
|---|---|---|
| Playing on one map together | the shared survey ("the survey" once that's clear) | |
| Someone playing it | surveyor | player |
| The area charted together | the universe (its map: "Universe map") | the shared world, the shared map, World |
| Where it ends | the edge of the universe | the boundary, the border |
| The sector-wide ring past it, with no grid | the void | the gap, the edge zone |
| The map beyond the void, off the survey | the wilds | outside, far away, past the edge (once you mean the wilds) |
| A theme's patch of the map | territory | region, sector, area |
| The people in a guild | members | mates |
| Your list of words | field notes ("your notes" after that) | |
| A word in them | a find | |
| The words a territory hides | hidden words | words alone, where it matters |
| A real word turned up by chance | bonus word | stray, found by chance |
| Being first to a word on the survey | charted first; someone else's is "charted by ZED" | claimed |
| Circling a word alone | found | charted |
| The three letters | initials, which sign your words | name, tag |
| The map played back | timelapse | replay |
| The log's lists of the most charted | top lists | rankings |

And the names of the tools: Map centre, Last find, the Effects and Music
sliders. A survey that can't take more people here is "crowded", and a
period still running is "so far", never "live". Never show internal words
like sector, Atlas, claim or pass.

## Folderol

`folderol.html` is the drawing game sometimes called exquisite corpse, for
several people sharing one device: each draws on a folded sheet, seeing only
the edge of the drawing before. It has no score and talks to no server.

- **Nobody sees more than the edge.** The next player gets a tenth (`PEEK`) of
  the last drawing, `edgeOf()` the side it goes on from, in a canvas of its own
  (`#peek`) that holds nothing else, and no drawing shows at all while the device changes hands
  (`passing`). A page opened again starts at the menu, never at the paper.
- **It ends either way:** at a set number of drawings (`goal`), or, at 0, when
  they say that's everyone. Any hand-over from the second on offers to unfold
  it, so a set number can stop early too, and `MOST` is where the paper runs
  out.
- **It unfolds down, up, left or right, or at random** (`way`, one of `WAYS` or
  `any`). Each drawing keeps the way to the next (`to`), settled as it's dealt so
  that whoever draws it knows which edge will be seen, and where each one goes in
  the picture is only ever worked out from those (`places()`, `plan()`). At
  random it turns whenever it can. `wayOn()` never goes over another drawing, nor
  anywhere without a clear run out in some direction, which is what stops it
  shutting itself in. Two drawings that touch without being folded together get
  a line between them.
- **A drawing can have a time limit** (`limit`, in seconds, 0 for none; `left`,
  in milliseconds, for the one on the table). The clock runs only while someone's
  drawing and the page is showing (`runClock()`), so never while it changes
  hands. At nothing left it's `foldOver()`, as if they'd pressed Done, and
  `timesUp()` is how the hand-over knows. Nobody goes back to a drawing whose
  time ran out, unless it's blank, which gets another go.
- **The last five seconds** (`TICKS`) count down across the paper (`#count`),
  over the drawing so that no amount of ink hides it, and faint enough to draw
  through. They tick too (`tick()`), the game's only
  sound. The switch is beside the minutes on the menu, there only when there's a
  limit, and kept in `folderol:sound`. The audio is made by the press that starts
  a drawing, and stopped when the drawing's over, so an idle page does no work
  for it. With no limit there's never any.
- **A drawing is its lines, not a picture:** each mark is a pen (or `RUBBER`, or
  `WIPE` for a clear), a width and points, in thousandths of the paper's width,
  so it's drawn again at any size. What crosses a fold is cut off exactly at
  it, so a line carried on from the edge meets the one before.
- **The paper takes the screen's shape** as a game starts (`shape()`) and keeps
  it, however the device is turned after that.
- **It's kept** in `localStorage` (`folderol:game`), one picture at a time, with
  lines packed as text (`pack()`). `revive()` trusts none of it, and a game from
  before there were limits has none, and from before there were ways goes down. The format has a version (`v`), and pens are kept by their place in `PENS`, so add new ones
  at the end. Starting another asks first, unless this one's been saved.
- **The menu's creature** is three heads, bodies and legs (`h0` to `l2` in the
  page's `<defs>`), each 600 by 300. Necks cross the first fold from 255 to 345
  and waists the second from 215 to 385, so any three fit together. The
  wordmark is outlines from three typefaces (Chango, Monoton and Ultra, all
  under open licences), one to each fold.
- **`#debug`** stops the creature changing by itself. `__folderol.state()` says
  how the game stands, `at()` the colour at a place on a canvas, `pace()` how
  fast folds move, `left()` sets the milliseconds left on the clock, `tick()`
  is a tick's samples, and `wayOn()` picks the next way, given those before.

## Underfoot

`underfoot.html` is a simulation with no score: an ant colony in a block of
earth with its front cut away, drawn with WebGL 2 and no library.

- **Nobody's in charge.** Each ant goes by what's around her: the scent on the
  ground (`Top.trail`, `Top.alarm`), the smell of the queen, the brood and the
  digging in the nest (`Nest`), and whoever she bumps into. What she's doing is
  `a.task`, a function of that name in `DO`; what she tends to do is `a.job`,
  which `Colony.sort()` shares out by what's needed. So a new thing to do is a
  new task, never an order given to the whole colony.
- **Two places.** In the nest an ant is at `x`, `y` on the cut face, and up top
  at `x`, `z`, kept in her `y`. The nest is a grid of squares, dug or not, and
  its rooms and galleries are planned (`Nest.extend`) before anyone digs them.
- **A step is a thirtieth of a second** (`STEP`), whatever the frame rate, and
  the picture is drawn between the last two. Speed is more steps a frame, up to
  `MOST_STEPS`.
- **It has to hold up by itself.** Someone may leave it running for an hour, so
  after changing a rule watch 20 minutes of it at eight times: the colony should
  grow to a couple of hundred and stay fed, with nobody stuck in a wall, and
  still be there after a raid, a spider and a downpour.
- **Ants keep out of one another** (`Touch`). Each is a line from her tail to her
  head, or to the front of what she's carrying, with a thickness. One ahead is
  steered round (`a.veer`, `a.brake`), one that touches is pushed aside, and where
  there's no room she's climbed over (`a.fore`, `a.rear`). Nobody climbs over the
  player's ant or moves the queen, and others keep clear of where the player sees
  from (`shy`), which is above her head.
  - **Take pushes and lifts gently:** one that isn't smoothed shows as a twitch, and
    from the player's ant as a shaking view.
  - **It changes how a colony does,** not only how it looks. Ants who go round one
    another take longer over everything, so births, fights and floods all shift.
    After changing it, compare 20 minutes with surprises on, over several seeds,
    with the version before. In water nobody steps aside, or they drown.
- **The player can be an ant** (`You`, and the page's side of it, `Being` and
  `Sight`). While they are, `You.step()` takes the place of `DO` for that one
  ant (`You.has(a)`), and everything else treats her as it treats the rest: she
  gets hungry, bitten and drowned, but never dies of old age. Riding along, she's
  back on `DO` with the view still behind her eyes.
  - **What to do next** is a plan, `{ say, to, act }`: a line for the player, which
    way that is (`way`, a field the ants use themselves, or `at`, a place), and
    what the button does. `trouble()` comes first, then whatever's in her jaws
    (`CARRYING`), then the mode's own (`JOB`), and `aside()` fills in the button
    when none of them needs it. A new thing to do goes in one of those.
  - **Never leave a plan that can't be followed.** The dial and the yellow drops
    come from `You.path()`, and `__underfoot.follow(seconds)` plays by nothing
    else, so a mode it can't finish is one a player can't.
  - **The nest has no roof** from outside, since it's cut open. From an ant's eyes
    the cut face is drawn twice, the second time bulging out as a lid (`uLid`),
    and light falls off with distance (`uSelf`).
  - **The view is steadier than she is.** `lookOut()` turns soon after she does,
    takes the ground's bumps slowly, and riding along follows only where she's
    been heading, so never draw straight from her heading. `Trail` keeps the drops
    still on the ground, since the way under them is worked out square by square.
  - **Her own feelers, jaws and load** are `Stage.own`, placed by where she's
    looking, never by the ground. With `Stage.hers` set they're drawn in front of
    everything else (`seen()` in the shaders), so soil can't cut into them however
    close it is. `Jaws` opens and shuts them, and `gripped()` says how wide each kind
    of load is, so give a new kind its width there or they'll miss it.
  - **Never draw `time * speed` when the speed changes:** late in a colony's life a
    small change of speed is a leap. Add it up as it goes, like `a.waved`.
  - **Leaving** hands whatever she's carrying back to her own rules (`release`), so
    an egg isn't lost.
- **The colony is kept** in `localStorage` (`underfoot:colony`), every ten
  seconds and as the tab goes. `kept()` packs it and `revive()` reads it, trusting
  nothing: what makes no sense makes way for a new colony. People have colonies
  in it, so a change to the format has to go on reading the old one (`v`).
- **Without graphics hardware** (`Render.soft`: a virtual machine, or the tests'
  browser) the picture is small and goes without the lens's blur. Don't
  judge how it looks by a test's screenshot.
- **`#debug`** holds the scene still, with the same luck every time.
  `__underfoot.step(seconds)` moves it on by that much at once, however slow the
  machine, and `roll()` lets it run by itself. However many steps a script takes,
  one picture is drawn, as it ends: drawing each left hundreds waiting for the
  graphics, and the next test's page couldn't start until they were done.
  `state()` and `ants()` say how things stand, `ground()`, `face()` and
  `where()` where they are on the screen, `hands` does what the tools do, and
  `look()` points the view. `be(mode)` becomes an ant, `follow(seconds)` plays
  her as she's told to, `glide(seconds)`
  says which way the view faced in every frame, and `you` is what steers her.
- **Tests ask for what every colony does** (food is fetched, rain is sheltered
  from), with time to spare, never for what one ant does: any change to the
  rules changes everybody's life from then on.

## Wacky Balloon Guys

`wacky-balloon-guys.html` is a simulation rather than a game with a score.
Nothing in it is animated by hand: each guy is a sheet of cloth and the air in
it, and it's all drawn with WebGL 2 and no library.

- **The physics** runs 960 steps a second whatever the frame rate. The air is
  a row of chambers up the tube, and where the tube folds it can't get past, so
  it builds up below and throws him straight again: that's the dance. The
  constants are tuned to each other, so change one at a time, then watch every
  weather for a good while. What goes wrong is mostly a buzz, or a guy who
  flies apart a minute later.
- **Without graphics hardware** (`Render.soft`: a virtual machine, or the
  tests' browser, in CI too) the processor draws every pixel, so the picture
  is about 110,000 of them, ten times a second. Don't judge how it looks by a
  test's screenshot.
- **`#debug`** holds the scene still. `__wacky.step(seconds)` moves it on by
  that much at once and draws it, however slow the machine, and `roll()` lets
  it run by itself. `state()`, `guys()`, `where()` and `colour()` say how it
  stands.
- **The dance is chaotic,** so a test asks for what every dance has (they
  stand, they sway, the wind bends them), with room to spare, never for where
  a guy is.
- **Shaders compile when they're first used,** so a mistake in the snow's only
  shows in the snow. `test_every_weather_is_drawn` goes through them all.
- **A look** is everything a guy wears: names from the lists `PRINTS`, `EYES`,
  `BROWS`, `MOUTHS`, `EXTRAS`, `HAIR` and `HATS`, colours, and three sizes
  (`tall`, `wide`, `reach`). The ready-made outfits are looks too, so there's
  one way to dress anybody (`paintOutfit()` for the cloth, `strands()` for the
  hair, `Render` for the hat).
  - **A new print, face, hairdo or hat** is another entry in its list, and gets
    its tile in the designer by itself. People have looks kept by those names
    (`mine` in the settings), so never rename one. `tidyLook()` trusts nothing
    that was kept.
  - **A size is sewn in,** so changing one makes a new guy (`Sim.make()`) who
    takes over where the old one was (`takeOver()`). The limits in `SEWN` are as
    far as the physics stays steady. Change one, then watch its corners (tall
    and thin, short and wide) in a gale and a twister.
  - **He's sheltered while he's designed** (`Sim.sheltered`): out of the wind,
    with less of his air let out, so he stands still enough to see.
- **The photo booth** puts a face on one from a photo of the front, and maybe the
  sides, lined up with an outline (`PLATE`) and wrapped round his head
  (`unroll()`).
  - **A photo never leaves the device.** It's kept in `localStorage`
    (`wacky-balloon-guys:photos`), a small picture of a head and nothing of the
    photo it came from. Anything that can show one has the `sentry-block` class,
    the scene's own canvas included while anybody wears one, so replays leave it
    out. Nor may one ever be an address: an `<img>`'s `src`, a `fetch()`, a
    style. A browser names what held up a slow frame by it, the whole of a
    `data:` address included, and Sentry's page timings send that name.
    `test_replays_never_show_a_photo_somebody_put_on_a_balloon_guy` checks both.
  - **The camera goes off** whenever the booth isn't showing it: closed, done
    with, the tab hidden, or allowed only after the booth was shut.
  - **Tests draw their faces.** Never put a photo of a person in the repo.

## Wet Paint

`wet-paint.html` is a toy with no score: paint, simulated on the graphics chip
with WebGL 2 and no library.

- **What's stored** is a grid over the board, with two sets of numbers at each
  cell of it: centimetres of each of eight pigments, and centimetres of each of
  five kinds of paint (`KINDS`) that carry them. Pigments decide the colour and
  kinds decide how it moves, so any mixture of both works with no case of its
  own. A step moves paint, and mustn't make or lose any: `__paint.all()` adds it
  up. Drying is the only thing that takes it off the wet layer.
- **Units are real:** centimetres, grams and seconds, with each kind's
  viscosity and how hard it must be pushed before it moves (`thick` and
  `holds`). The About page works its facts out from them.
- **Colour is a spectrum,** twelve bands of it. Each pigment has how much light
  it absorbs and scatters in each, and Kubelka and Munk's formula turns a
  mixture into a colour. Never blend paint as red, green and blue: yellow and
  blue would come out grey. `colourOf()` and the shaders' `cover()` are the same
  sum, so change them together.
- **A new pigment** needs a ninth place in the textures. A new pot doesn't:
  it's a recipe in `POTS`.
- **Shaders fold constants.** `a * a - 1. + 1e-9` compiled to nothing and drew a
  black board, so keep a small number well clear of what it's added to.
- **Boards come in three sizes** (`BIGS`), and `Sim.vast` is true of any that's
  bigger than a regular one. All of a huge board is too much to work out at every
  step, so on those only the box where paint could be moving is (`Sim.near`), and
  the one where it could be drying (`Sim.damp`). A regular board has no boxes.
  - **Anything that touches the paint says where,** with `rouse()` or `touch()`. Both
    copies of the wet paint have to agree outside `near`, and of the dry outside
    `damp`, or old paint flickers back.
  - **What's out of sight is painted later** (`Sim.late`), and what's drawn is only
    as much of the board as the screen shows (`Show.sight()`).
  - **The view** is `Eye.over`, how far it is from the middle of the board.
    `zoomAt()` is how a pinch, the wheel and a drag all move it, and `#map` shows
    where that is once it's zoomed in past `CLOSE`.
  - `MOST_CELLS` and `MOST_PAINT` in `js/wet-paint/painting.js` leave room for a huge
    board on a computer, and the Worker keeps to them too.
- **A pattern's lines are cells that paint can't be on** (`PATTERNS` draws them,
  `linesOf()` finds the shapes between). They're marked in a channel of the dry
  paint's second texture, so they're kept, undone and shared with it, and an older
  painting has none there.
  - **A tool or a glob touches only the shape it starts in** (`uOnly`). A shape too
    small to put a finger in is filled in as line.
  - **Paint is pushed against lines all the time,** and the smooth way of moving it
    (Catmull and Rom's curve, in `MOVE`) loses some whenever it's squeezed. So with
    a pattern each cell's paint is shared out over those it lands on instead, and
    working it is done by `SWAP`: neither can make or lose any. That only reaches
    the next cell, so whatever pushes paint further goes in several goes (`times()`).
  - **A new pattern** is another entry in `PATTERNS`, drawn in centimetres from the
    luck it's given, in one solid ink. Leave shapes big enough to paint in, and none
    that takes up half of the board: `tests/test_wet_paint_boards.py` checks.
- **Tipping** is `lean`, by a drag or the arrows, and `Tilt`, by the phone's own
  tilt. Both are in the screen's terms, and `tipBoard()` turns them to the board's
  and adds them up in `Sim.tip`, which is what pushes the paint.
  - **With Tip in hand the phone is the board,** at the angle it's really held, with
    no finger on it. So its tilt never leans the picture (`Show.tip` is the drag
    alone), which glides to right above the board meanwhile (`goAbove()`), and the
    light goes by only some of it (`SWAY`), or a board held to be read would be dark.
  - **Paint can run with nobody touching the page.** So a sheet over the board holds
    it flat, a page that opens with Tip in hand waits for a touch (`picked`), and
    while it runs (`running`) the painting is kept now and then and the screen stays on.
  - **The browser may have to be asked** (`requestPermission()`), and only from a
    tap: Safari each time the page opens, and Chrome if it's set to. A no turns it
    off (`tilt` in the settings) until Tip is pressed twice, and a question that's
    waved away isn't asked again by touching the board.
  - **It listens only with Tip in hand,** since the sensors use the battery, and
    only where a finger is the main pointer.
  - Tests are `tests/test_wet_paint_tilting.py`, which send the sensor's events
    themselves.
- **What's painted or dragged on takes its touches** (`takeTouches()`: the board,
  the map and the signature's pad; see Rules for every game). Tests are
  `tests/test_wet_paint_touches.py`.
- **Without graphics hardware** (`Show.soft`: a virtual machine, or the tests'
  browser) the grid is a third as fine and the picture half as sharp. Don't
  judge how it looks by a test's screenshot.
- **Paintings are kept** in the browser as they're made, in IndexedDB
  (`wet-paint`: `about` has a record and a small picture of each, `paint` the
  paint itself), and the last one opens with the page (`wet-paint:open`). Nothing
  goes to a server unless it's shared (below).
  - **It's the paint that's kept,** all six textures, not a picture, so it's
    still wet. `pack()` keeps each channel's numbers as square roots in 4,096
    steps, gzipped: a phone's board covered in paint is about 1 MB and a
    computer's 1.7 MB, where the numbers as they are would be 9 and 14.
  - **The format has a version** (`v`), and people have paintings in it. A
    change to it, to the order of `PIGMENTS` or `KINDS`, or to what a texture's
    channel means, has to go on reading the old ones. `unpack()` trusts nothing
    in a file.
  - **A board keeps its shape and size** wherever it's opened, but its grid is
    this device's (`Sim.shape()`), so a painting from a finer one is resampled.
  - **What a packed painting is** is `readHeading()` in `js/wet-paint/painting.js`,
    which the Worker checks one by too before it keeps it. It says how much a file
    may unpack to, and `unpack()` stops there.
  - **`Keep` puts it away** a second after the hand lifts, when the paint
    settles, now and then while it dries, and at once when the tab's hidden,
    reading the textures in one go and packing them a few milliseconds at a
    time. Whatever changes the painting by hand calls `Keep.edit()`. The paint
    it starts with isn't kept until somebody touches it, nor is a bare board.
  - **Nothing takes a painting's place until it's kept** (`Keep.settle()`), and
    everything that reads or writes them goes through `inTurn()`. Two tabs with
    one painting end up with two (`rev`).
- **A title and a signature** go on the painting on the table (`mine`), and are
  kept as they're written, with no confirming. Both are optional, in a kept
  painting's record and in its heading (`tidyTitle()` and `isSignature()` in
  `js/wet-paint/painting.js`), so they go with a copy, a link and a picture.
  - **A signature is lines, not paint:** `{ink, lines}`, in tenths of a millimetre
    from the bottom left of the corner it's in (`CORNER`, `INSET`). The board's
    shader draws it over whatever is there, so paint can't smudge it, and undo
    leaves it alone. Changing those units or the corner moves everybody's.
  - **It has a size,** `MOST_LINES` and `MOST_POINTS`, so that a heading always has
    room for it. `thin()` drops the points a line doesn't need as it's finished,
    and past the most, the pen's run dry.
  - **The next painting can be signed the same** from `signature` in the settings.
    One that came with somebody else's link (`mine.theirs`) is never kept there.
  - **Titles are checked** (`titleIsKind()`) only when a painting's shared, first
    in the page and then by the Worker, since nobody else sees them until then.
  - Tests are `tests/test_wet_paint_signing.py`.
- **Sharing** puts a painting on the leaderboard Worker for anyone with its link
  (`worker/src/paintings.js`; "Wet Paint's paintings" in `worker/README.md` has
  the API, the limits and how to take one down). A link opens a copy, as wet as it
  was, and what's done to one never reaches the other.
  - `PAINTINGS_URL` is the Worker (empty hides links, and leaves Share only the
    picture to save), `SHARE_URL` the share Worker, and `ACCOUNTS_URL` the
    accounts Worker. No query string overrides them: `?painting=<id>`, which is
    what a link comes to, would come from a stranger.
  - **Whose a link is:** this browser's, by a random token (`wet-paint:sharer`),
    or an account's (see Accounts). A browser can have 5 up at once and an account
    50 (`FEW` and `MANY`), and the Worker does the counting. What a browser has
    shared goes to the account when it signs in.
  - **A copy opened from a link** is nobody's until it's touched, like the paint
    the page starts with: it isn't kept, the address goes on opening it, and Share
    hands the same link on. Once it's kept, `remember()` takes `?painting=` out of
    the address. `wet-paint:open` is still the player's own last painting until then.
  - **A painting that hasn't changed** gets the link it already has
    (`handyLink()`), so sharing it twice doesn't use up two.
  - **Making a link doesn't open the share sheet.** Phones only allow that
    straight after a tap, and the upload comes between, so the button becomes
    "Share the link" and takes one more.
  - **No element is named for sharing** (its sheet is `#handout`), since content
    blockers hide such names (see Rules for every game).
  - Tests are `tests/test_wet_paint_sharing.py`, with `tests/fake_paintings.py` for
    the Worker.
- **`#debug`** starts with a bare board, or the last painting, and holds the
  scene still. `__paint.step(seconds)` moves it on by that much at once, however
  slow the machine, and `roll()` lets it run by itself. `glob()` puts paint down,
  `at()` says what's at a place, `where()` where that is on the screen, and
  `state()` how the page stands.

## Adding or changing a game

1. Create or update `foo.html` following the rules above.
2. Link it from `README.md` under the right heading:
   `- [Title](https://games.michaelwarkentin.com/foo): what it is`, with
   the same title as the page's `<title>` up to any colon, and give the game
   its "Send feedback" link (see Feedback).
3. Note anything a player would notice in `changelog/foo.md`, under the day
   it reaches the site (see Changelogs). A new game's first day says it's
   here.
4. Draw its icon as `icons/foo.svg` and run `uv run scripts/render_icons.py`
   (see Home-screen apps). Optionally add `previews/foo.jpg` for a large
   link preview (see Link previews).
5. Add `tests/test_foo.py` that starts the game and plays a little: press
   Start, make a move, check the score or board changed. A debug hook such
   as Funnels & Buckets' `#debug` / `window.__fb` makes this much easier.
   `tests/test_games.py` already smoke-tests every game.
6. Run `uv run pytest` and `scripts/lint.sh`, and make sure both pass.
7. In the commit message, say what changed and include the URL of the chat,
   artifact or agent session behind it.

## Commands

```sh
uv run playwright install chromium   # once
uv run pytest -n auto                # builds the site into a temp dir, then tests it over every CPU
uv run pytest                        # the same, one test at a time
node --disable-warning=ExperimentalWarning --test "worker/test/*.test.js"   # the leaderboard Worker
(cd share && npm ci) && node --disable-warning=ExperimentalWarning --test "share/test/*.test.js"   # the share Worker
uv run ./build.sh && python3 -m http.server -d _site 8000   # preview the real site
uv run scripts/render_icons.py       # after drawing or changing an icon
uv run scripts/render_album.py       # record Letterfield's soundtrack into _album/ (needs ffmpeg)
uv run scripts/render_album.py --upload   # then put it in its R2 bucket (needs a token that can write there)
uv run --with fonttools --with uharfbuzz scripts/draw_album_art.py   # after changing the album's art
scripts/lint.sh                      # lint everything, as CI does
scripts/lint.sh --fix                # fix and format what can be, then lint
uv run --only-group lint prek install   # once per clone: lint and fix staged files on each commit
```

The smoke tests load every game at phone and desktop sizes and fail on
console errors, uncaught exceptions, failed requests, sideways scrolling or
text inputs under 16px. They also check the `<head>` metadata, CDN version
pins and the README link.

### Linting

`scripts/lint.sh` runs one tool per language, each pinned to an exact
version, and CI's `lint` job (in `.github/workflows/test.yml`) runs it on
every push and pull request, in about 15 seconds. It fails on what it
finds; it never pushes fixes, since a push made with the workflow's token
starts no checks of its own and would race the sessions pushing to the same
branch. Fixes happen before the commit instead, with prek (below).

- **Python** (`scripts/`, `tests/`, `share/scripts/`): ruff, which lints
  (pyflakes, bugbear, sorted imports, modern syntax) and formats at 120
  columns. Its version and rules are in `pyproject.toml`.
- **JavaScript** (`worker/`, `share/`, `js/`, the scripts the build inlines
  and every game's inline `<script>`): Biome, through `npx`, so the games still
  need no npm. Only its rules that catch bugs are on (`biome.jsonc`):
  undeclared names, unused variables and imports, impossible conditions.
  Its formatter is off, because it would rewrite nearly every line of the
  games. For a name used on purpose that it flags, write
  `// biome-ignore lint/<group>/<rule>: <why>` above it.
- **Shell:** shellcheck on `build.sh` and the scripts beside it, and actionlint
  on the workflows, which also runs shellcheck on their `run:` steps. Both
  report warnings and errors, not style.
- **Markdown, HTML and CSS** aren't linted. The build already checks the
  changelogs, and the smoke tests check what matters in each page.

ruff, shellcheck, actionlint and prek are the `lint` group in `pyproject.toml`, apart
from `dev`, so the pytest jobs don't install them. Biome's version is in
`scripts/lint.sh` and `biome.jsonc`'s `$schema`; change both together. The
files that open pull requests change are listed under `[tool.ruff.format]
exclude` (and in `per-file-ignores`) and left unformatted, so they don't
conflict. Once a file's pull requests have merged, take it off the list and
run `scripts/lint.sh --fix`.

**Before each commit,** [prek](https://github.com/j178/prek)'s git hook runs
`scripts/lint.sh --fix` on the staged files (`.pre-commit-config.yaml`). If
it changes a file, the commit stops: look at the change, `git add` it and
commit again. If it finds something it can't fix, fix that and commit again.
Don't skip it with `--no-verify`; CI's `lint` job, which `test` requires,
would only fail later.

- **On your computer,** install the hook once per clone:
  `uv run --only-group lint prek install`.
- **In a Claude Code cloud session,** the clone is fresh and has no hook, so
  `.claude/hooks/session-start.sh` (a SessionStart hook in
  `.claude/settings.json`) installs the lint group and the hook when the
  session starts, and skips both once they're there. It does nothing on
  your own computer.

### Tests in parallel

The suite takes about 20 minutes one test at a time, mostly in real game
time (War's battles, animations), so `-n auto` runs it on
[pytest-xdist](https://pytest-xdist.readthedocs.io) workers, one per CPU.
CI (`.github/workflows/test.yml`) goes further: pytest-split cuts it into
up to three shards of about equal time, each a job of its own on four
workers, and a job named `test` passes once every shard, the lint job and
the two Workers' node tests have (see Merging). A pull request
runs only the tests its changes need (`scripts/select_tests.py`): one that
only changes Letterfield runs Letterfield's tests and the ones covering
every game, not War's. A branch pushed before it has a pull request runs
what its changes from `main` need, the same way, and its later pushes
leave testing to the pull request. `main` always runs them all. So:

- **Every test must pass alongside others,** in any order and in any worker.
  Keep state in the test's own page, context or `tmp_path`, never in a
  module-level variable, a fixed port or a file in the repo. The site is
  built once per run (`site_dir` in `tests/conftest.py`, under a lock) and
  is read-only.
- **Libraries from jsDelivr** are fetched once per worker and tried again when
  refused (`from_cdn` in `tests/conftest.py`), since it sometimes answers
  with a bot check. A test that wants one to fail routes it itself.
- **Measure what's at rest.** A busy machine runs pages slower, so a test
  that reads a size or position while something is still moving fails now
  and then. Wait for the animations on what's measured to finish (`e =>
  Promise.all(e.getAnimations().map(a => a.finished))`) or for the state
  the page reaches, never a fixed time.
- **`.test_durations`** holds each test's time, for splitting the shards
  evenly. New tests count as the average until it's refreshed, so refresh
  it now and then, or when the shards' times drift apart:
  `uv run pytest -n auto --store-durations`, and commit it.
- **A game's tests** are the files named for one of its pages
  (`tests/test_war_rooms.py` is War's) and any other test file that loads
  one, found by its address in the file (`/war`, `"war"`, `war.html`). Its
  modules in `js/<game>/` count as its pages do. A
  test named for no game runs for every game's pull request, and a change
  to anything shared (`scripts/`, the fakes, `feedback.js`, the workflow)
  runs the whole suite. Name a test file for its game, and give a page it
  loads by its plain address, so it's picked.
- **Files no test reads** (`worker/`, `share/`, `preview/`, `docs/`,
  `AGENTS.md`) don't count: a pull request of only those runs no pytest.
  A test that starts reading one needs it taken out of `UNREAD` in
  `scripts/select_tests.py`.

In a Claude Code on the web sandbox, the default network policy can block
`cdn.jsdelivr.net`, `cdnjs.cloudflare.com`, `fonts.googleapis.com`,
`fonts.gstatic.com`, `browser.sentry-cdn.com`, `cdn.playwright.dev` and
`registry.npmjs.org` (for `wrangler`, the share Worker and Biome). A test failing with
`Failed: https://...` for one of those hosts means the sandbox can't reach
it, not that the game is broken. Ask for those hosts to be allowed. CI has
full network access.

## Merging

`main` takes a pull request only once its `test` check has passed: a
ruleset made by OpenTofu in mwarkentin/infra requires it, from GitHub
Actions. That one check stands for the whole Test workflow, since the jobs
under it change from one pull request to the next (`pytest (1/3)` is there
or not, by what the plan picks), so never require a shard by name.

- **It always reports.** `test` passes once every job the plan wanted has,
  and fails if one failed or was cancelled, so a pull request of only docs
  or only the Workers, which runs no pytest, still gets its answer. A run
  cancelled by a newer push leaves the old commit cancelled; the new one
  gets its own. A pull request from a fork runs it too, once its workflows
  are approved, without secrets, which no test needs.
- **Only pull requests make it.** A branch's push runs call the same job
  `test (push)`, because the push run of a branch with an open pull request
  skips everything and passes at once, and under the same name on the same
  commit it would let the pull request merge before its own run finished.
- **Not up to date.** A branch needn't have the latest `main` to merge:
  with many sessions each on its own pull request, that would mean merging
  `main` into every one after each merge. GitHub's merge queue would do
  that for us, but isn't offered on a repository owned by a person. So two
  pull requests that each pass can still break `main` together; `main`'s
  own run, of the whole suite, catches that, and the fix is a new pull
  request.
- **Preview isn't required.** It needs secrets, which forks don't get, and
  says nothing about whether the games work.
- **The owner can bypass it,** with the "merge without waiting" box, for a
  red CI that isn't the change's fault (a CDN down). Agents never merge.
- **Auto-merge** is on: "Enable auto-merge" on a pull request merges it
  (squashed) once `test` passes.

## Pull requests

Agents open a pull request once their work is pushed, without asking first,
and say in it what changed and how it was tested. Its Preview comment then
gives the link to try it on a phone (see Previews).

## Security

This repo is public. Keep secrets, internal hostnames and work specifics out
of games, tests and commit messages, and never host someone else's HTML here.
