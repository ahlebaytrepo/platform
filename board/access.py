"""How an AI agent gets in: the brother's app asks, the brother signs in on the board and presses Allow, and the app gets a key that works only while the brother is on the list. Keys are kept only as fingerprints (SHA-256)."""
import hashlib
import json
import logging
import re
import secrets
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    IdentityAssertionParams,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

SCOPE = "board"
OFFLINE = "offline_access"  # Gemini is reported to ask for this too. It gives nothing more: every app gets a refresh key
ASK_SECONDS = 10 * 60  # to sign in and press Allow
CODE_SECONDS = 5 * 60
PASS_SECONDS = 10 * 60  # for an agent to send or open one file
ACCESS_SECONDS = 60 * 60
REFRESH_SECONDS = 90 * 24 * 60 * 60  # an agent not used for this long has to be connected again
CLIENTS_LIMIT = 500
WAIT_SECONDS = 5
LOG = logging.getLogger("uvicorn.error")
# The list of AI apps that may connect, by the address where a key is sent. The whole address must match: never go by the name that an app gives itself.
# To let in another app, take its address from the company's own documentation, and add it here and to the tests.
APPS = {
    "https://claude.ai/api/mcp/auth_callback": "Claude",
    "https://claude.com/api/mcp/auth_callback": "Claude",
    "https://chatgpt.com/connector_platform_oauth_redirect": "ChatGPT",
    "https://grok.com/connectors-oauth-exchange-code/": "Grok",
    # Grok Bot and the web agents of Cursor share it: https://docs.grok.com/build/agents-window/mcp
    "https://www.cursor.com/agents/mcp/oauth/callback": "Grok Bot or Cursor",
}
CHATGPT_BY_CONNECTOR = re.compile(r"https://chatgpt\.com/connector/oauth/[A-Za-z0-9_-]{1,100}")  # its other address: each connector has its own
# Other Google developers share this site, each under an id of their own. Gemini uses this beginning for a person's own connectors; the id of a Google project cannot have a "_" in it
GEMINI = re.compile(r"https://oauth-redirect(-sandbox|-test)?\.googleusercontent\.com/[ar]/user_bound_custom-mcp-[A-Za-z0-9._-]{1,200}")
OWN_COMPUTER = ("localhost", "127.0.0.1", "::1")

TABLES = (
    "create table if not exists clients (id text primary key, info text not null, at integer not null)",
    # kind: ask, code, access, refresh, or pass (for one file). connection: one press of Allow, with all the keys that came from it
    """create table if not exists keys (
    fingerprint text primary key, kind text not null, connection text not null, client text not null,
    email text, details text not null, ends integer not null, used integer not null default 0)""",
)


def fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def app_at(address: str) -> str | None:
    """Which app an address belongs to, or None when a key may not be sent there."""
    if address in APPS:
        return APPS[address]
    if CHATGPT_BY_CONNECTOR.fullmatch(address):
        return "ChatGPT"
    if GEMINI.fullmatch(address):
        return "Gemini"
    parts = urlparse(address)
    if parts.scheme == "http" and parts.hostname in OWN_COMPUTER:
        return "a program on this computer, such as Claude Code"
    return None


class Access(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    def __init__(self, database: Path, resource: str, ask_page: str, names: Callable[[], dict[str, str]]) -> None:
        self._database = database
        self._resource = resource
        self._ask_page = ask_page
        self._names = names  # the list of people now: email to name
        with self._open() as db:
            for table in TABLES:
                db.execute(table)

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._database, timeout=WAIT_SECONDS, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("begin immediate")
            yield db
            db.execute("commit")
        finally:
            db.close()

    @staticmethod
    def _keep(db: sqlite3.Connection, kind: str, connection: str, client: str, email: str | None, details: dict[str, Any], seconds: int) -> str:
        key = secrets.token_urlsafe(32)
        db.execute("insert into keys (fingerprint, kind, connection, client, email, details, ends) values (?,?,?,?,?,?,?)", (fingerprint(key), kind, connection, client, email, json.dumps(details), int(time.time()) + seconds))
        return key

    @staticmethod
    def _find(db: sqlite3.Connection, kind: str, key: str) -> sqlite3.Row | None:
        row: sqlite3.Row | None = db.execute("select * from keys where fingerprint = ? and kind = ? and ends > ?", (fingerprint(key), kind, int(time.time()))).fetchone()
        return row

    # The app introduces itself

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        with self._open() as db:
            row = db.execute("select info from clients where id = ?", (client_id,)).fetchone()
        return OAuthClientInformationFull.model_validate_json(row["info"]) if row else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        refused = [str(uri) for uri in client_info.redirect_uris or [] if app_at(str(uri)) is None]
        if refused or not client_info.redirect_uris:
            LOG.warning("Refused an app that returns to %s", ascii(refused)[:300])
            raise RegistrationError("invalid_redirect_uri", "Only Claude, ChatGPT, Gemini, Grok, or a program on your own computer, can connect.")
        client_info.scope = f"{SCOPE} {OFFLINE}"  # what it may ask for; every key is for the board only
        with self._open() as db:
            db.execute("delete from keys where ends < ?", (int(time.time()),))
            # when there are too many apps, the oldest that nobody is connected through go. Not sooner: ChatGPT registers once and uses that again
            idle = "id not in (select client from keys where kind != 'ask')"
            db.execute(f"delete from clients where id in (select id from clients where {idle} order by rowid desc limit -1 offset ?)", (CLIENTS_LIMIT - 1,))
            db.execute("insert into clients values (?,?,?)", (client_info.client_id, client_info.model_dump_json(), int(time.time())))

    # The person allows it

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if params.resource and params.resource.rstrip("/") != self._resource:
            raise AuthorizeError("invalid_target", "This sign-in is only for the Kalam board.")
        with self._open() as db:
            ask = self._keep(db, "ask", secrets.token_hex(16), str(client.client_id), None, params.model_dump(mode="json"), ASK_SECONDS)
        return construct_redirect_uri(self._ask_page, ask=ask)

    def who_asks(self, ask: str) -> dict[str, str] | None:
        """What the person is shown before pressing Allow."""
        with self._open() as db:
            row = self._find(db, "ask", ask)
        if row is None:
            return None
        address = json.loads(row["details"])["redirect_uri"]
        return {"app": app_at(address) or "an unknown app", "goes_to": str(urlparse(address).hostname)}

    def answer(self, ask: str, email: str, allow: bool) -> str | None:
        """Where to send the person's browser after Allow or Refuse. Works once."""
        with self._open() as db:
            row = self._find(db, "ask", ask)
            if row is None:
                return None
            db.execute("delete from keys where fingerprint = ?", (row["fingerprint"],))
            asked = json.loads(row["details"])
            if not allow:
                return construct_redirect_uri(asked["redirect_uri"], error="access_denied", state=asked["state"])
            code = self._keep(db, "code", row["connection"], row["client"], email, asked, CODE_SECONDS)
        return construct_redirect_uri(asked["redirect_uri"], code=code, state=asked["state"])

    # The app gets its keys

    async def load_authorization_code(self, client: OAuthClientInformationFull, authorization_code: str) -> AuthorizationCode | None:
        with self._open() as db:
            row = self._find(db, "code", authorization_code)
            if row is None or row["client"] != client.client_id:
                return None
            if row["used"]:  # someone has a copy: close the whole connection
                db.execute("delete from keys where connection = ?", (row["connection"],))
                return None
        asked = json.loads(row["details"])
        return AuthorizationCode(
            code=authorization_code, scopes=[SCOPE], expires_at=row["ends"], client_id=row["client"], subject=row["email"], resource=self._resource,
            code_challenge=asked["code_challenge"], redirect_uri=asked["redirect_uri"], redirect_uri_provided_explicitly=asked["redirect_uri_provided_explicitly"],
        )  # fmt: skip

    def _exchange(self, kind: str, key: str, same_refresh: bool = False) -> OAuthToken:
        """Give new keys for a code or an old refresh key, once. With same_refresh, the refresh key stays as it is and only lasts longer."""
        keys = None
        with self._open() as db:
            row = self._find(db, kind, key)
            if row and not row["used"] and row["email"] in self._names():
                about: tuple[str, str, str, dict[str, Any]] = (row["connection"], row["client"], row["email"], {})
                if same_refresh:
                    db.execute("update keys set ends = ? where fingerprint = ?", (int(time.time()) + REFRESH_SECONDS, row["fingerprint"]))
                    refresh = key
                else:
                    db.execute("update keys set used = 1 where fingerprint = ?", (row["fingerprint"],))
                    refresh = self._keep(db, "refresh", *about, REFRESH_SECONDS)
                keys = self._keep(db, "access", *about, ACCESS_SECONDS), refresh
        if keys is None:  # not raised above: the library's errors cannot pass through a "with" of this kind
            raise TokenError("invalid_grant", "Connect the board again.")
        access, refresh = keys
        return OAuthToken(access_token=access, token_type="Bearer", expires_in=ACCESS_SECONDS, scope=SCOPE, refresh_token=refresh)

    async def exchange_authorization_code(self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode) -> OAuthToken:
        return self._exchange("code", authorization_code.code)

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        with self._open() as db:
            row = self._find(db, "refresh", refresh_token)
            if row is None or row["client"] != client.client_id:
                return None
            if row["used"]:
                db.execute("delete from keys where connection = ?", (row["connection"],))
                return None
        return RefreshToken(token=refresh_token, client_id=row["client"], scopes=[SCOPE], expires_at=row["ends"], resource=self._resource, subject=row["email"])

    async def exchange_refresh_token(self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]) -> OAuthToken:
        # Google asks that Gemini's refresh key stays the same: developers.google.com/connected-apps/mcp/oauth
        gemini = any(app_at(str(uri)) == "Gemini" for uri in client.redirect_uris or [])
        return self._exchange("refresh", refresh_token.token, same_refresh=gemini)

    async def exchange_identity_assertion(self, client: OAuthClientInformationFull, params: IdentityAssertionParams) -> OAuthToken:
        raise TokenError("unsupported_grant_type", "Not offered here.")

    # At every step

    async def load_access_token(self, token: str) -> AccessToken | None:
        """The key must be good, and its owner must be on the list at this moment."""
        with self._open() as db:
            row = self._find(db, "access", token)
        if row is None or row["email"] not in self._names():
            return None
        return AccessToken(token=token, client_id=row["client"], scopes=[SCOPE], expires_at=row["ends"], resource=self._resource, subject=row["email"])

    # One file, sent or opened by a command outside the connector, so that the agent need not write it out again

    def give_pass(self, token: str, details: dict[str, Any]) -> str | None:
        """A pass for the agent that has this key. It belongs to the same connection, so it ends with it."""
        with self._open() as db:
            row = self._find(db, "access", token)
            return self._keep(db, "pass", row["connection"], row["client"], row["email"], details, PASS_SECONDS) if row else None

    def use_pass(self, key: str, purpose: str) -> tuple[str, dict[str, Any]] | None:
        """Whose pass it is and what for. It works once, and only while its owner is on the list."""
        with self._open() as db:
            row = self._find(db, "pass", key)
            details: dict[str, Any] = json.loads(row["details"]) if row else {}
            if row is None or details["purpose"] != purpose or row["email"] not in self._names():
                return None
            db.execute("delete from keys where fingerprint = ?", (row["fingerprint"],))
        return row["email"], details

    # Taking it back

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        with self._open() as db:
            db.execute("delete from keys where connection in (select connection from keys where fingerprint = ?)", (fingerprint(token.token),))

    def connected(self, email: str) -> int:
        with self._open() as db:
            count = db.execute("select count(distinct connection) from keys where email = ? and kind = 'refresh' and used = 0 and ends > ?", (email, int(time.time()))).fetchone()[0]
        return int(count)

    def disconnect(self, email: str) -> None:
        with self._open() as db:
            db.execute("delete from keys where email = ?", (email,))
