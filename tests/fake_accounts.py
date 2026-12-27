"""A fake of the accounts Worker (accounts/ in mwarkentin/tools) for game tests.

It answers the requests the games make as that Worker does, apart from
checking passkeys' signatures: a passkey is known by its id. Chromium's
stand-in for a phone's passkeys (`add_passkeys`) makes real ones, secrets
included, so what the page seals is really sealed. The Worker itself is
tested in its own repo.
"""

from __future__ import annotations

import base64
import json
import secrets
from urllib.parse import urlparse

from playwright.sync_api import Page, Route


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class FakeAccounts:
    def __init__(self):
        self.accounts: dict[str, dict] = {}  # id: {"v", "items": {id: {"at", "box", "v"}}}
        self.passkeys: dict[str, dict] = {}  # id: {"account", "wrap"}
        self.sessions: dict[str, str] = {}  # token: account
        self.ceremonies: dict[str, str] = {}
        self.calls: list[tuple] = []  # (path, body) of every request
        self.down: set[str] = set()  # paths that can't be reached
        self.passes: dict[str, str] = {}  # pass: account, for the Workers that take them

    def paths(self) -> list[str]:
        return [path for path, _ in self.calls]

    def session(self, account: str) -> str:
        token = b64(secrets.token_bytes(32))
        self.sessions[token] = account
        return token

    def handle(self, route: Route) -> None:
        request = route.request
        headers = {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "authorization, content-type",
            "Content-Type": "application/json",
        }
        if request.method == "OPTIONS":
            return route.fulfill(status=204, headers=headers)
        path = urlparse(request.url).path.removeprefix("/v1/")
        body = json.loads(request.post_data or "{}")
        self.calls.append((path, body))
        if path in self.down:
            return route.abort()
        status, reply = self.answer(path, body, request.headers.get("authorization", "").removeprefix("Bearer "))
        route.fulfill(status=status, headers=headers, body=json.dumps(reply))

    def answer(self, path: str, body: dict, token: str) -> tuple[int, dict]:
        if path in ("passkeys/start", "sign-in/start"):
            ceremony, account = b64(secrets.token_bytes(16)), b64(secrets.token_bytes(16))
            self.ceremonies[ceremony] = account
            options = {"challenge": b64(secrets.token_bytes(32)), "timeout": 60000}
            if path == "sign-in/start":
                return 200, {
                    "ceremony": ceremony,
                    "options": {**options, "rpId": "localhost", "userVerification": "required"},
                }
            return 200, {
                "ceremony": ceremony,
                "options": {
                    **options,
                    "rp": {"name": "michaelwarkentin.com", "id": "localhost"},
                    "user": {"id": b64(account.encode()), "name": "My account", "displayName": "My account"},
                    "pubKeyCredParams": [{"alg": -7, "type": "public-key"}, {"alg": -257, "type": "public-key"}],
                    "excludeCredentials": [],
                    "authenticatorSelection": {"residentKey": "required", "userVerification": "required"},
                },
            }
        if path in ("passkeys", "sign-in"):
            account = self.ceremonies.pop(body["ceremony"], None)
            if not account:
                return 410, {"error": "that took too long"}
            if path == "passkeys":
                self.accounts[account] = {"v": 0, "items": {}}
                self.passkeys[body["credential"]["id"]] = {"account": account, "wrap": body["wrap"]}
                return 200, {"account": account, "token": self.session(account)}
            passkey = self.passkeys.get(body["credential"]["id"])
            if not passkey:
                return 404, {"error": "no account has that passkey"}
            return 200, {**passkey, "token": self.session(passkey["account"])}
        account = self.sessions.get(token)
        if not account:
            return 401, {"error": "signed out"}
        if path == "sign-out":
            del self.sessions[token]
            return 200, {}
        if path == "passes":
            assert body == {"for": "paintings"}
            self.passes[given := b64(secrets.token_bytes(24))] = account
            return 200, {"pass": given}
        if path == "forget":
            assert body == {"what": "account"}
            del self.accounts[account]
            self.passkeys = {k: p for k, p in self.passkeys.items() if p["account"] != account}
            self.sessions = {t: a for t, a in self.sessions.items() if a != account}
            return 200, {}
        assert path == "sync", path
        kept = self.accounts[account]
        kept["v"] += bool(body["items"])
        for item in body["items"]:
            had = kept["items"].get(item["id"])
            if not had or item["at"] > had["at"]:
                kept["items"][item["id"]] = {"at": item["at"], "box": item["box"], "v": kept["v"]}
        items = [{"id": i, "at": o["at"], "box": o["box"]} for i, o in kept["items"].items() if o["v"] > body["since"]]
        return 200, {"at": kept["v"], "items": items, "passkeys": 1, "recovery": False}


def add_passkeys(page: Page, prf: bool = True) -> None:
    """Gives `page` a phone's passkeys, by Chromium's stand-in for them, which can give their
    secrets unless `prf` is off. They outlast its storage, as synced ones do a phone."""
    cdp = page.context.new_cdp_session(page)
    cdp.send("WebAuthn.enable")
    options = {
        "protocol": "ctap2",
        "ctap2Version": "ctap2_1",
        "transport": "internal",
        "hasResidentKey": True,
        "hasUserVerification": True,
        "hasPrf": prf,
        "isUserVerified": True,
        "automaticPresenceSimulation": True,
    }
    cdp.send("WebAuthn.addVirtualAuthenticator", {"options": options})
