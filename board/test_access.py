"""Who gets a key, how long it holds, and how it is taken back."""
import asyncio
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from access import APPS, CLIENTS_LIMIT, Access
from mcp.server.auth.provider import AuthorizationParams, AuthorizeError, RegistrationError, TokenError
from mcp.shared.auth import OAuthClientInformationFull

CLAUDE = "https://claude.ai/api/mcp/auth_callback"
GROK = "https://grok.com/connectors-oauth-exchange-code/"
GEMINI = [f"https://oauth-redirect{site}.googleusercontent.com/{way}/user_bound_custom-mcp-52daa21e" for site in ("", "-sandbox", "-test") for way in "ra"]  # it registers all six at once
ALI = "ali@example.com"
RESOURCE = "https://example.org/mcp"


def app(name: str, address: str = CLAUDE) -> OAuthClientInformationFull:
    return OAuthClientInformationFull.model_validate({"client_id": name, "redirect_uris": [address], "scope": "board"})


class Keys(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "agents.db"
        self.people = {ALI: "Ali", "hasan@example.com": "Hasan"}
        self.access = Access(self.file, RESOURCE, "https://example.org/connect", lambda: self.people)
        self.claude = app("claude")
        asyncio.run(self.access.register_client(self.claude))

    def ask(self, resource: str | None = RESOURCE) -> str:
        params = AuthorizationParams.model_validate({"state": "s1", "scopes": ["board"], "code_challenge": "c", "redirect_uri": CLAUDE, "redirect_uri_provided_explicitly": True, "resource": resource})
        return parse_qs(urlparse(asyncio.run(self.access.authorize(self.claude, params))).query)["ask"][0]

    def code(self, email: str = ALI) -> str:
        go = self.access.answer(self.ask(), email, allow=True)
        assert go and go.startswith(CLAUDE)
        self.assertEqual(parse_qs(urlparse(go).query)["state"], ["s1"])
        return parse_qs(urlparse(go).query)["code"][0]

    def connect(self, email: str = ALI) -> tuple[str, str]:
        code = asyncio.run(self.access.load_authorization_code(self.claude, self.code(email)))
        assert code
        keys = asyncio.run(self.access.exchange_authorization_code(self.claude, code))
        assert keys.refresh_token
        return keys.access_token, keys.refresh_token

    def opens(self, key: str) -> bool:
        return asyncio.run(self.access.load_access_token(key)) is not None

    def refresh(self, key: str, client: OAuthClientInformationFull | None = None) -> tuple[str, str] | None:
        old = asyncio.run(self.access.load_refresh_token(client or self.claude, key))
        if old is None:
            return None
        new = asyncio.run(self.access.exchange_refresh_token(self.claude, old, []))
        return new.access_token, new.refresh_token or ""

    def test_a_key_works_for_its_person(self) -> None:
        key, _ = self.connect()
        token = asyncio.run(self.access.load_access_token(key))
        assert token
        self.assertEqual((token.subject, token.resource), (ALI, RESOURCE))
        self.assertEqual((self.access.connected(ALI), self.access.connected("hasan@example.com")), (1, 0))

    def test_taking_someone_off_the_list_stops_their_agent_at_once(self) -> None:
        key, refresh = self.connect()
        del self.people[ALI]
        self.assertFalse(self.opens(key))
        with self.assertRaises(TokenError):
            self.refresh(refresh)

    def test_disconnecting_stops_all_of_ones_own_agents_and_no_others(self) -> None:
        mine, refresh = self.connect()
        other, _ = self.connect("hasan@example.com")
        self.access.disconnect(ALI)
        self.assertEqual((self.opens(mine), self.refresh(refresh), self.opens(other)), (False, None, True))

    def test_keys_run_out(self) -> None:
        key, refresh = self.connect()
        with patch("access.time.time", return_value=__import__("time").time() + 3601):
            self.assertFalse(self.opens(key))
            self.assertIsNotNone(self.refresh(refresh))
        with patch("access.time.time", return_value=__import__("time").time() + 91 * 86400):
            self.assertIsNone(self.refresh(refresh))

    def test_a_refresh_key_used_twice_closes_the_connection(self) -> None:
        _, first = self.connect()
        new = self.refresh(first)
        assert new
        self.assertTrue(self.opens(new[0]))
        self.assertIsNone(self.refresh(first))
        self.assertFalse(self.opens(new[0]))

    def test_gemini_keeps_its_refresh_key_until_it_is_disconnected(self) -> None:
        self.claude = OAuthClientInformationFull.model_validate({"client_id": "gemini", "redirect_uris": GEMINI, "scope": "board"})
        asyncio.run(self.access.register_client(self.claude))
        with self.access._open() as db:
            key = self.access._keep(db, "code", "c1", "gemini", ALI, {"code_challenge": "c", "redirect_uri": GEMINI[0], "redirect_uri_provided_explicitly": True}, 60)
        code = asyncio.run(self.access.load_authorization_code(self.claude, key))
        assert code
        first = asyncio.run(self.access.exchange_authorization_code(self.claude, code)).refresh_token
        assert first
        with patch("access.time.time", return_value=__import__("time").time() + 80 * 86400):
            again = self.refresh(first)
            assert again
            self.assertEqual((again[1], self.opens(again[0])), (first, True))
        with patch("access.time.time", return_value=__import__("time").time() + 160 * 86400):
            self.assertIsNotNone(self.refresh(first))  # each use makes it last longer
        self.assertIsNone(self.refresh(first, app("another")))
        self.access.disconnect(ALI)
        self.assertIsNone(self.refresh(first))

    def test_a_code_works_once_and_only_for_its_app(self) -> None:
        code = self.code()
        self.assertIsNone(asyncio.run(self.access.load_authorization_code(app("another"), code)))
        found = asyncio.run(self.access.load_authorization_code(self.claude, code))
        assert found
        asyncio.run(self.access.exchange_authorization_code(self.claude, found))
        with self.assertRaises(TokenError):
            asyncio.run(self.access.exchange_authorization_code(self.claude, found))

    def test_a_request_is_answered_once_and_can_be_refused(self) -> None:
        ask = self.ask()
        self.assertEqual(self.access.who_asks(ask), {"app": "Claude", "goes_to": "claude.ai"})
        self.assertIn("error=access_denied", self.access.answer(ask, ALI, allow=False) or "")
        self.assertIsNone(self.access.answer(ask, ALI, allow=True))

    def test_only_known_apps_or_ones_own_computer_can_connect(self) -> None:
        for address in ("http://localhost:4000/callback", "http://127.0.0.1:9/cb", "https://chatgpt.com/connector/oauth/aB3_x-9", *APPS, *GEMINI, "https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-52da-research.example.org"):
            asyncio.run(self.access.register_client(app(address, address)))
        for address in ("https://evil.example/cb", "http://claude.ai/api/mcp/auth_callback", "https://claude.ai.evil.example/api/mcp/auth_callback", "https://localhost.evil.example/", "http://localhost@evil.example/",
                        "http://chatgpt.com/connector_platform_oauth_redirect", "https://chatgpt.com/", "https://chatgpt.com/connector/oauth/", "https://chatgpt.com/connector/oauth/a/b", "https://chatgpt.com/connector/oauth/a?next=//evil.example",
                        "https://chatgpt.com/connector/oauth/a%2F..%2Fb", "https://chatgpt.com.evil.example/connector/oauth/a", "https://chatgpt.com@evil.example/connector/oauth/a", "https://evil.example/https://chatgpt.com/connector/oauth/a",
                        "https://grok.com/connectors-oauth-exchange-code", "https://grok.com/connectors-oauth-exchange-code/x", "https://grok.com:8443/connectors-oauth-exchange-code/", "https://www.grok.com/connectors-oauth-exchange-code/",
                        "https://cursor.com/agents/mcp/oauth/callback", "https://www.cursor.com/agents/mcp/oauth/callback/", "https://www.cursor.com/agents/mcp/oauth/callback?next=//evil.example",
                        "https://www.cursor.com.evil.example/agents/mcp/oauth/callback", "cursor://anysphere.cursor-mcp/oauth/callback",
                        "https://oauth-redirect.googleusercontent.com/r/some-project", "https://oauth-redirect.googleusercontent.com/r/user-bound-custom-mcp-1", "https://oauth-redirect.googleusercontent.com/r/some-project/user_bound_custom-mcp-1",
                        GEMINI[0] + "/../some-project", GEMINI[0] + "?x=1", GEMINI[0] + "%2F..", "https://oauth-redirect-other.googleusercontent.com/r/user_bound_custom-mcp-1", "https://oauth-redirect.googleusercontent.com.evil.example/r/user_bound_custom-mcp-1",
                        "https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-"):  # fmt: skip
            with self.subTest(address=address), self.assertLogs("uvicorn.error"), self.assertRaises(RegistrationError):
                asyncio.run(self.access.register_client(app(address, address)))

    def test_one_bad_address_among_good_ones_is_refused_and_logged_on_one_line(self) -> None:
        both = OAuthClientInformationFull.model_validate({"client_id": "both", "redirect_uris": [GROK, "https://evil.example/a%0Ab"]})
        with self.assertLogs("uvicorn.error") as log, self.assertRaises(RegistrationError):
            asyncio.run(self.access.register_client(both))
        self.assertIn("evil.example", log.output[0])
        self.assertNotIn("\n", log.output[0])

    def test_an_app_can_be_used_again_long_after_it_was_disconnected(self) -> None:
        self.connect()
        self.access.disconnect(ALI)
        with patch("access.time.time", return_value=__import__("time").time() + 200 * 86400):
            asyncio.run(self.access.register_client(app("newer")))
            self.connect()

    def test_strangers_cannot_fill_the_list_of_apps(self) -> None:
        self.connect()
        for n in range(CLIENTS_LIMIT + 3):
            asyncio.run(self.access.register_client(app(f"filler {n}")))
        self.assertIsNotNone(asyncio.run(self.access.get_client("claude")))  # connected, so it stays
        self.assertIsNone(asyncio.run(self.access.get_client("filler 0")))
        self.assertIsNotNone(asyncio.run(self.access.get_client(f"filler {CLIENTS_LIMIT + 2}")))

    def test_a_sign_in_for_another_server_is_refused(self) -> None:
        with self.assertRaises(AuthorizeError):
            self.ask("https://example.org/other")
        self.assertTrue(self.ask(None))

    def test_the_file_holds_no_key(self) -> None:
        key, refresh = self.connect()
        kept = self.file.read_bytes()
        self.assertNotIn(key.encode(), kept)
        self.assertNotIn(refresh.encode(), kept)

    def test_a_pass_for_a_file_works_once_and_only_for_its_purpose(self) -> None:
        access, _ = self.connect()
        key = self.access.give_pass(access, {"purpose": "send", "no": "Q3", "file": "Q3.md"})
        assert key
        self.assertIsNone(self.access.use_pass(key, "open"))
        self.assertFalse(self.opens(key))
        found = self.access.use_pass(key, "send")
        self.assertEqual(found and (found[0], found[1]["no"]), (ALI, "Q3"))
        self.assertIsNone(self.access.use_pass(key, "send"))
        self.assertIsNone(self.access.give_pass("not a key", {"purpose": "send"}))

    def test_a_pass_ends_with_its_connection_or_its_person(self) -> None:
        def left(end: Callable[[str], object]) -> object:
            access, _ = self.connect()
            key = self.access.give_pass(access, {"purpose": "send"})
            assert key
            end(access)
            return self.access.use_pass(key, "send")

        def revoke(access: str) -> None:
            token = asyncio.run(self.access.load_access_token(access))
            assert token
            asyncio.run(self.access.revoke_token(token))

        self.assertIsNotNone(left(lambda _: None))
        self.assertIsNone(left(revoke))
        self.assertIsNone(left(lambda _: self.access.disconnect(ALI)))
        self.assertIsNone(left(lambda _: self.people.pop(ALI)))


if __name__ == "__main__":
    unittest.main()
