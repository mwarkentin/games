# Share worker

`games-share` draws link-preview cards for shared Letterfield finds, its
achievements (see "Achievements" below), the survey log's views (see
"Survey log views" below), and a hunt of one of Fogbound's daily fleets (see
"Fogbound hunts" below), and is where links to Wet Paint's paintings go (see
"Wet Paint's paintings" below), at
`https://share.michaelwarkentin.com`. The research and the decisions behind it
are in [docs/link-previews.md](../docs/link-previews.md).

A Letterfield find's link, `/letterfield#f-<word>-<x>-<y>-<d>`, keeps its
word in the `#fragment`, which never reaches a server, so every share used
to unfurl as the game's one fixed preview. With `SHARE_URL` set in
`letterfield.html`, Share hands out this Worker's address instead:

```
GET /f/<slug>        a small page whose og:image is the card. It sends
                     people on to /letterfield#<slug> (meta refresh and
                     location.replace); unfurlers read its tags and stop
GET /f/<slug>.png    the card, 1200×630, about 100 KB
GET /f/d/<slug>…     the same, with a dark card: what a dark page shares
GET /                to the game
```

`<slug>` is the game's own fragment (`hashOf()` in `letterfield.html`).

## What a card says

The word, its theme, its territory's name and where it is all come from the
map: `src/card.js` checks the word is really there with the survey's own
`checkClaim()` and draws `findImage()`'s layout as SVG, which resvg turns
into a PNG. A slug that isn't on today's map (a link from an older map)
still gets a page, with the game's own preview, and goes to the game.

Below that, two lines from the leaderboard Worker's survey, asked directly
through its Durable Objects (see "The share Worker" in
`worker/README.md`):

- **this word:** "CHARTED FIRST · by ZED · 9 Nov 2026", or "NOT YET
  CHARTED", from the word's sector, which knows at once (the survey log can
  be 30 s behind, and apps fetch a preview the moment Share is tapped). Only
  sectors in the shared world are asked, so a card never wakes one nobody has
  played in.
- **the universe:** "0.4% of the universe charted", from the Atlas: one
  decimal under 1%, whole percents rounded down after that, "Every word in
  the universe charted" at the end.

Either line is left off if the survey doesn't answer within 1.5 s, and on
Worker Previews, which have no survey bindings.

## Caching and limits

The page names the card with its state, `/f/<slug>.png?s=cZED.20766.0.4.w2`
(charted by ZED on that UTC day, at 0.4%, in the cards' words as of
`CARD_WORDS` 2), so a new state is a new image URL and an old unfurl keeps
its old card. The page is kept at the edge for a minute. Raise `CARD_WORDS`
in `src/card.js` when what the cards say changes, so the cards kept for good
are drawn again in the new words.

- **Edge cache:** every card, by its URL. Cards asked for with the state
  they show are kept for a year; one asked for with an old or made-up state
  is drawn as it is now and kept for five minutes.
- **R2 (`games-share-cards`):** cards of charted words in the shared world,
  under `m<map>/<theme>/<slug>/<state>.png`, so each is drawn once
  worldwide. Nothing else goes there, so a script can't fill the bucket.
- **Render limit:** new cards are limited to 30 a minute per address (a
  salted hash, with `IP_SALT`, of the address or, for IPv6, its /64, as
  the survey counts it). Over it, the request is sent to the game's
  own preview image. Cards already drawn are never limited.

Drawing a card takes 40–60 ms of CPU, so the Worker needs Workers Paid. The
account has it for the survey.

## Setup

The Cloudflare side is made with OpenTofu in mwarkentin/infra (`share.tf`
and `worker_domains.tf` there), in this order:

1. **R2 buckets** `games-share-cards` and `games-share-cards-previews`, and
   the **`SHARE_DEPLOY` Actions variable**, set to `true` once they exist.
   Until then **Deploy share worker** (`.github/workflows/share.yml`) is
   skipped. The deploy token (`CLOUDFLARE_API_TOKEN`, shared with the
   leaderboard Worker) needs nothing new: a Worker reaches its bucket through
   its binding.
2. **Deploy:** run **Deploy share worker** from the Actions tab, or push a
   change under `share/` (or `worker/src/`, whose code it imports). Deploy
   the leaderboard Worker first if its `/claim`, `/nova` and `/totals` paths are new:
   until then, cards just leave their charting lines off. The Worker then
   answers at `https://games-share.mwarkentin.workers.dev`.
3. **The custom domain** `share.michaelwarkentin.com`, made in infra once the
   Worker exists (a custom domain needs its Worker), as
   `api.games.michaelwarkentin.com` is for the leaderboard Worker. Keep
   `routes` out of `wrangler.toml`, or wrangler takes the domain over.
4. **Try it:** open `https://share.michaelwarkentin.com/f/<slug>` for a word
   you've found, and share it in Slack, iMessage, WhatsApp, Discord, Bluesky
   and Mastodon. Each app keeps the first card it fetches for a URL.
5. **Switch it on:** set `SHARE_URL` in `letterfield.html` to
   `https://share.michaelwarkentin.com`, and add a line to
   `changelog/letterfield.md` for that day.

## Achievements

A badge on the game's Achievements page has a Share button too. With
`SHARE_URL` set, it hands out this Worker's page for the badge:

```
GET /a/<id>          a page whose og:image is the badge's card; it sends
                     people on to /letterfield#a-<id>, the game's
                     Achievements page at that badge
GET /a/<id>.png      the card, 1200×630, about 75 KB
GET /a/d/<id>…       the same, dark
```

`<id>` is the achievement's id in the catalog (`CORE.CATALOG` in
`worker/src/achievements.js`). The card (`src/badge.js`) is the badge as
the game draws it, from the badge art in `js/letterfield/achievements.js`
that the game draws from too, with its name, its group and what it asks for. It
says nothing about who shared it, so nothing needs asking or checking: an
id not in the catalog gets the game's own preview, and its `.png` a 404.

The page names the card by a hash of its SVG, `/a/<id>.png?s=<hash>`, so it
changes only when the drawing, the words or the address on it do; asked for
with that hash, it's kept for good at the edge and in R2
(`a/<light|dark>/<id>/<hash>.png`, two an achievement). New cards share the
render limit.

## Survey log views

A surveyor's, theme's, guild's or territory's page of `letterfield-log.html`,
and its Supernovas tab, have a Share button too. With `SHARE_URL` set in that page, Share hands out this
Worker's `/v/` address for the view instead of the page's own, and attaches
no picture of its own, since the link's card is one (`src/view.js`):

```
GET /v/surveyor/<initials>/<period>/<when>/<from>-<to>   a surveyor's day, week…
GET /v/theme/<th>/<period>/<when>/<from>-<to>            a theme's
GET /v/guild/<lid>/<period>/<when>/<from>-<to>           a guild's, by its log id (never its code or tag)
GET /v/surveyor/<initials>/all, /v/theme/<th>/all        all time (and /v/guild/<lid>/all)
GET /v/territory/<rx>,<ry>                               a territory (all time), a supernova once it's gone off
GET /v/novas/<period>/<when>/<from>-<to>, /v/novas/all   the Supernovas tab: a period's supernovas, or all time's
GET /v/d/…, ….png                                        dark; the card itself
?name=<a>-<b>-<c>                                        on a guild's: its name, for a guild with no words yet
```

- **Pinned:** `<period>` is `hour`, `day`, `week`, `month` or `year`;
  `<when>` is its first day in the sharer's time zone (`YYYY-MM-DD`, with
  `Thh` for an hour), which names it on the card and in the link back; and
  `<from>-<to>` are the UTC hours it covers, the very hours the page
  counts: those that start in the period (in a zone half an hour off UTC,
  not the first one it asks the log for), or for an hour, the ones it asks
  for. So a week shared on Monday is still that week on Friday, and a card
  counts what the page did. An address whose hours can't be that
  period in any time zone, or a week that doesn't start on a Monday, is not
  found.
- **The numbers** come from the leaderboard Worker's own log answers
  (`/v1/survey/log/…`), asked through a service binding (`LOG`) under
  `LOG_URL`'s host, so the cards and the page share its queries and its
  cache. If it doesn't answer within 3 s, or there's no binding (Worker
  Previews), the page carries the game's own preview and the card sends
  people to it.
- **What it shows** is the page's own share picture, `shareImage()` in
  `letterfield-log.html`: whose view, the period by its dates, three
  numbers, and the latest words with their themes' dots.
- **Supernovas** are counted from `/v1/survey/log/novas/<from>/<to>`: how
  many, the latest and the quickest, and the latest supernovas' last words
  in their themes' colours, with the page's own line as the description.
  The page sends people on to `/letterfield-log?supernovas` for that period.
- **A guild's page** sends people to the guild's page in the log with its
  name as `?name=<a>-<b>-<c>` (its three word numbers), the log's or, when
  the log has none or doesn't answer, its own address's, so the page names
  it before the log answers. The log page's Share adds the same `?name=` to a
  guild's `/v/` address, and the card uses it, checked against the word
  lists, while the log has no word (so no name) from the guild.
- **A supernova** has a card of its own (`src/nova.js`): a territory whose
  every hidden word is charted, drawn as the game's supernova just after
  the burst, in the territory theme's hue. A white-hot core with a cross of
  light, the shockwave with its two fainter echoes, sparks and streaks, the
  territory's own letters flung out along the front, and stars; then its
  name, how many words it had, when it went, first word to last, who
  charted most, and the last word and who charted it. It's night on both
  cards (the dark one's sky is only deeper), and seeded by the territory, so
  each territory's card is always the same picture. Its glows are flat
  steps rather than wide gradients or blurs, which keeps the PNG under
  WhatsApp's 300 KB (about 270 KB) and the render near 120 ms;
  `test/render.test.js` checks both.
- **A supernova moments old:** the game's Share hands out its card seconds
  after it goes off, but the log only has it once its sector next copies to
  it, up to 30 s later. So when the log's territory has words but no
  supernova, the card asks the territory's sector (`GET /nova/<rx>/<ry>`, an
  internal path like `/claim`, with the same time limit and only inside the
  shared world) and uses its answer.
- **Caching:** the card's URL carries a token of its count and latest word,
  `?s=5.<time>.w2` (with `CARD_WORDS`), so it changes with every new word, and a card asked for
  with the state it shows is kept for good at the edge. Views aren't kept in
  R2. New cards share the render limit with finds'.

## Fogbound hunts

Fogbound's daily fleet is the same for everyone, so a finished hunt can't be
shared as a picture of its chart: that would show the next player where the
ships are. What it shares is its shot list: what each shot found, in the
order they were fired (open water, a hit, or the hit that sank a ship), and
nothing of where. With `SHARE_URL` set in `fogbound.html`, Share on a sunk
daily fleet hands out a line of what it took and this Worker's page for the
hunt, whose card is the only place the list goes (without `SHARE_URL` the
game sends the list itself, as rows of pictures, since its own link has no
card):

```
GET /fogbound/<day>/<code>       a page whose og:image is the hunt's card;
                                 it sends people on to /fogbound
GET /fogbound/<day>/<code>.png   the card, 1200×630, about 60 KB
GET /fogbound/d/<day>/<code>…    the same, dark
```

`<day>` is the fleet's UTC day, `YYYY-MM-DD`, and `<code>` the shot list as
`fogShotListCode()` in `js/fogbound/core.js` writes it: two shots to a
character, 9 to 50 characters. The address is the whole hunt. The card
(`src/hunt.js`) is drawn from it alone: how many shots, how many found open
water, the shot each ship went down on, and the list in rows of ten. The
Worker never learns a shot's square, and asks nothing of the leaderboard.

- **Nobody's word is checked, only whether it could be true.** A card is a
  claim, as a pasted score is; what the leaderboard shows is checked there,
  shot by shot. But `fogCodeShotList()` only takes a list a hunt could have
  made, on any fleet: every ship sunk once, none before enough hits for it,
  the last shot sinking the last ship, a hundred shots at most. And the day
  must have had a daily fleet: a real date, from the first (`FIRST_DAY`) to
  today's. Anything else gets Fogbound's own preview and the game, and its
  `.png` a 404.
- **Nothing is kept in R2.** There's a card for every way a hunt can go, far
  too many to store, and a script could fill the bucket with them. The page
  names the card by a hash of its SVG, `….png?s=<hash>`, so asked for with
  that hash it's kept for good at the edge, and with any other, briefly.
  New cards share the render limit, and over it Fogbound's own preview
  stands in.
- **Its colours are `fogbound.html`'s** (`SEAS` in `src/hunt.js`;
  `test/hunt.test.js` checks they still match), and its face is the game's,
  Barlow Condensed.

## Wet Paint's paintings

`GET /p/<id>` is what a painting shared from Wet Paint links to, with `SHARE_URL`
set in `wet-paint.html`. It's a page like the others', which sends people on to
`/wet-paint?painting=<id>`, but nothing's drawn here: its `og:image` is the
picture the game made of the painting as it was shared, at
`API_URL/v1/paintings/<id>.jpg` on the leaderboard Worker. This Worker asks for
what the painting's called (`<id>.json` beside it), and goes without if there's no
title or no answer. It doesn't mind whether a painting is still shared: if it isn't,
its picture is a 404, so apps show the link without one, and the game says it's gone. Anything that isn't a
painting's code gets Wet Paint's own preview, and the game.

## Previews

A pull request whose branch changes `share/`, `worker/src/`, `js/letterfield/`,
`js/fogbound/` or `js/wet-paint/` (or
`preview.yml`) from `main`'s gets a Worker Preview of this Worker at
`https://pr-<number>-games-share.mwarkentin.workers.dev`, made by the
**Preview** workflow (`.github/workflows/preview.yml`) with `npm ci` and
`wrangler preview`, and deleted when the pull request closes. The pull
request's site preview points Letterfield's, Fogbound's and Wet Paint's `SHARE_URL` at
it, so Share there hands out its links, and the workflow's comment links to
an example card of each.

- **`SITE_URL`** is the site preview, passed with `--var` for that Preview
  only, so its pages send people back to the preview, not production. So is
  **`API_URL`**, the leaderboard's Preview, which has the paintings shared there.
  This Worker asks it for their titles, which needs `global_fetch_strictly_public`
  in `wrangler.toml`, both being on one `workers.dev` subdomain.
- **`IP_SALT`** is the Previews' salt (`PREVIEW_IP_SALT`, as the
  leaderboard's Previews use), passed with `--secrets-file`.
- **Bindings** are `[previews]` in `wrangler.toml`: the
  `games-share-cards-previews` bucket (objects expire after 30 days) and a
  rate limit apart from production's. There's no survey, so a Preview's
  cards leave their charting lines off, and since only charted words are
  kept in R2, it draws every card afresh, cached at the edge. There's no
  log either, so a view's page on a Preview carries the game's own preview
  image, though it still sends people to the view on the site preview. The
  survey log's `SHARE_URL` is pointed at it like the game's.

Other previews blank `SHARE_URL`, so their shares link straight to the
preview's own game.

## Fonts

`fonts/` holds the cards' fonts, subset to the characters cards draw:
Big Shoulders Display, Martian Mono and Schibsted Grotesk for Letterfield's,
and Barlow Condensed for Fogbound's, all under the SIL
Open Font License 1.1 (their `*-OFL.txt` files; none has a Reserved Font
Name). `scripts/fonts.py` downloads and subsets them and writes
`src/metrics.json`, their advance widths, which stand in for canvas
`measureText`. Run it after changing a font or the characters:

```sh
uv run share/scripts/fonts.py
```

## Local development

```sh
cd share
npm ci
npx wrangler@4.151.0 dev     # then open http://localhost:8787/f/f-muddy-42-89-7
```

`wrangler dev` has no survey bindings to reach, so cards leave their
charting lines off. The tests run in Node, from the repo root:

```sh
node --disable-warning=ExperimentalWarning --test "share/test/*.test.js"
```

`test/render.test.js` draws real PNGs with the same wasm and fonts, and
checks their size and how long each takes.
