"""Real touches, for what a phone makes of them itself.

An iPhone takes a press on a canvas straight after a tap for somebody picking
out words, picks the nearest ones and offers to search the web for them,
however the page is styled. No iPhone runs here, so the tests check what stops
it: the page takes those touches for itself (`touches`). Then that what goes by
touches still does.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page

PHONE = pytest.mark.browser_context_args(has_touch=True, is_mobile=True, viewport={"width": 375, "height": 740})


class Finger:
    """A finger on the page. The browser makes its own mind up about it, unlike an event that a test sends."""

    def __init__(self, page: Page):
        self.cdp = page.context.new_cdp_session(page)

    def send(self, kind: str, *at: float) -> None:
        points = [{"x": at[0], "y": at[1]}] if at else []
        self.cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

    def tap(self, x: float, y: float) -> None:
        self.send("touchStart", x, y)
        self.send("touchEnd")

    def drag(self, a: list[float], b: list[float]) -> None:
        self.send("touchStart", *a)
        for n in range(1, 6):
            self.send("touchMove", *[p + (q - p) * n / 5 for p, q in zip(a, b, strict=True)])
        self.send("touchEnd")


def watch_touches(page: Page, *what: str) -> None:
    """Notes every touch on the elements with these ids from here on, for `touches`. Before the page is opened."""
    page.add_init_script(f"""
      window.touches = [];
      for (const type of ['touchstart', 'click'])
        addEventListener(type, e => {{
          const id = e.target.closest('{", ".join(f"#{id_}" for id_ in what)}')?.id;
          if (id) touches.push([type, id, e.defaultPrevented]);
        }});
    """)


def touches(page: Page) -> list[list]:
    """What's been touched or clicked since this was last asked, and whether the page took it for itself."""
    return page.evaluate("touches.splice(0)")


def middle(page: Page, what: str) -> tuple[float, float]:
    box = page.locator(what).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def pick_out(page: Page, what: str) -> None:
    """Picks out the words in this, however a phone came to: its own way goes by nothing the page says."""
    page.evaluate("what => getSelection().selectAllChildren(document.querySelector(what))", what)


def ringed(page: Page, what: str) -> bool:
    return page.evaluate("what => document.querySelector(what).matches(':focus-visible')", what)
