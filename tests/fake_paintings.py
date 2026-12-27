"""A fake of the leaderboard Worker's shared paintings (worker/src/paintings.js) for Wet Paint's tests.

It keeps what the page shares, and counts links up as the Worker does: `few`
for a browser, `many` for an account, whose passes come from the `FakeAccounts`
it's given. The Worker itself is tested in worker/test/paintings.test.js.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from email.parser import BytesParser
from email.policy import HTTP
from urllib.parse import urlparse

from playwright.sync_api import Route

from fake_accounts import FakeAccounts

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def form_of(request) -> dict[str, bytes]:
    """The fields of a form a page sent, each as bytes."""
    head = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    parts = BytesParser(policy=HTTP).parsebytes(head + request.post_data_buffer).iter_parts()
    return {part.get_param("name", header="content-disposition"): part.get_payload(decode=True) for part in parts}


def heading_of(paint: bytes) -> dict:
    """What a packed painting's heading says: its size, its title and signature if it has them, and so on. Nothing, if
    it isn't one."""
    try:
        return json.loads(paint[8 : 8 + int.from_bytes(paint[4:8], "little")])
    except ValueError:
        return {}


class FakePaintings:
    def __init__(self, accounts: FakeAccounts | None = None, few: int = 5, many: int = 50):
        self.accounts, self.few, self.many = accounts or FakeAccounts(), few, many
        self.paintings: dict[str, dict] = {}  # id: {"owner", "made", "title", "paint", "picture"}, the oldest first
        self.rude = ""  # a title it turns down, as the Worker does any that isn't kind
        self.calls: list[str] = []  # what each request asked for
        self.status = 0  # answer everything with this instead, if it's set
        self.down = False  # or not at all

    def add(self, paint: bytes, picture: bytes = b"", owner: str = "someone else") -> str:
        name = "".join(secrets.choice(ALPHABET) for _ in range(12))
        made = int(time.time() * 1000)
        title = heading_of(paint).get("title", "")
        self.paintings[name] = {"owner": owner, "made": made, "title": title, "paint": paint, "picture": picture}
        return name

    def of(self, owner: str) -> list[str]:
        """Whoever's it is, by their token or account: their paintings, the newest first."""
        return [name for name, it in reversed(self.paintings.items()) if it["owner"] == owner]

    def handle(self, route: Route) -> None:
        request = route.request
        what = urlparse(request.url).path.removeprefix("/v1/paintings").strip("/")
        self.calls.append(f"{request.method} {what}".strip())
        if self.down:
            return route.abort()
        headers = {"Access-Control-Allow-Origin": "*"}
        if shown := re.fullmatch(r"([A-Z2-9]{12})(\.jpg)?", what):
            it = self.paintings.get(shown[1])
            if self.status or not it:
                return route.fulfill(status=self.status or 404, headers=headers, json={"error": "no such painting"})
            kind = "image/jpeg" if shown[2] else "application/octet-stream"
            return route.fulfill(headers=headers, content_type=kind, body=it["picture" if shown[2] else "paint"])
        assert request.method == "POST", what
        if what:
            body = json.loads(request.post_data)
        else:
            body = form_of(request)
            body.update({k: body[k].decode() for k in ("token", "pass") if k in body})
        status, reply = (self.status, {"error": "no"}) if self.status else self.answer(what, body)
        route.fulfill(status=status, headers=headers, json=reply)

    def answer(self, what: str, body: dict) -> tuple[int, dict]:
        token, given = body.get("token"), body.get("pass")
        assert token or given
        assert token is None or token == "" or re.fullmatch(r"[0-9a-f]{32}", token), token
        owner, most = token, self.few
        if given:
            owner, most = self.accounts.passes.pop(given, None), self.many
            if not owner:
                return 401, {"error": "sign in again"}
            for it in self.paintings.values():
                if it["owner"] == token:
                    it["owner"] = owner
        if what == "":
            if self.rude and heading_of(body["paint"]).get("title") == self.rude:
                return 422, {"error": "pick a different title, please"}
            if len(self.of(owner)) >= most:
                return 409, {"error": f"you can have {most} links up at once"}
            made = self.add(body["paint"], body["picture"], owner)
        elif what == "remove":
            if body["id"] not in self.of(owner):
                return 404, {"error": "no such painting"}
            del self.paintings[body["id"]]
        else:
            assert what == "mine", what
        listed = [{"id": n, **{k: self.paintings[n][k] for k in ("made", "title")}} for n in self.of(owner)]
        mine = {"paintings": listed, "most": most}
        return (200, mine) if what else (201, {"id": made, **mine})
