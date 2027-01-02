"""An agent's whole way in, over HTTP, with the official MCP client. Start ./run_local.sh first. The person's Allow is given by the same calls as the connect page makes."""
import asyncio
import json
import os
import shlex
import subprocess
import tempfile
import unittest
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx2
from mcp.client.auth import AuthorizationCodeResult, OAuthClientProvider
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthToken
from test_app import ask, sign_in

BASE = "http://127.0.0.1:8130/kalam/checklist"
ITEM = {"kind": "Verse or narration", "section": "Q", "what": "An agent's test item", "where": "6:103", "link": ""}


class Kept:
    """Where the client keeps its keys."""

    tokens: OAuthToken | None = None
    client: OAuthClientInformationFull | None = None

    async def get_tokens(self) -> OAuthToken | None:
        return self.tokens

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self.tokens = tokens

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        return self.client

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self.client = client_info


async def use(kept: Kept, person: str, calls: list[tuple[str, dict[str, Any]]]) -> list[tuple[bool, Any]]:
    """Connect as this person's agent, and make the calls: whether each was refused, and its answer."""
    back: dict[str, str] = {}

    async def allow(address: str) -> None:
        async with httpx2.AsyncClient() as browser:
            sent = await browser.get(address)
        asked = parse_qs(urlparse(sent.headers["location"]).query)["ask"][0]
        status, answer = await asyncio.to_thread(ask, "/api/agents/answer", person, {"ask": asked, "allow": True})
        assert status == 200, answer
        back.update({k: v[0] for k, v in parse_qs(urlparse(answer["go"]).query).items()})

    async def result() -> AuthorizationCodeResult:
        return AuthorizationCodeResult(code=back["code"], state=back["state"])

    about = OAuthClientMetadata.model_validate({"client_name": "Test", "redirect_uris": ["http://localhost:4000/callback"]})
    auth = OAuthClientProvider(BASE + "/mcp", about, kept, allow, result)
    async with httpx2.AsyncClient(auth=auth, timeout=10) as http, streamable_http_client(BASE + "/mcp", http_client=http) as streams, ClientSession(streams[0], streams[1]) as session:
        await session.initialize()
        answers = []
        for name, arguments in calls:
            if name == "prompts":
                listed = await session.list_prompts()
                answers.append((False, {p.name: (await session.get_prompt(p.name, arguments)).messages[0].content.text for p in listed.prompts}))
                continue
            if name == "read_guide":  # plain text
                got = await session.call_tool(name, arguments)
                answers.append((bool(got.is_error), got.content[0].text))
                continue
            got = await session.call_tool(name, arguments)
            text = got.content[0].text
            answers.append((bool(got.is_error), text if got.is_error else json.loads(text)))
        return answers


class Agent(unittest.TestCase):
    def test_an_agent_works_for_its_person_until_it_is_disconnected(self) -> None:
        ali, hasan = sign_in("ali@example.com", "Test Ali"), sign_in("hasan@example.com", "Test Hasan")
        kept = Kept()
        [(refused, added)] = asyncio.run(use(kept, ali, [("add_item", ITEM)]))
        self.assertFalse(refused, added)
        no, version = added["item"]["no"], added["item"]["version"]
        self.assertEqual((added["item"]["by"], added["versions"][0]["agent"]), ("Test Ali", True))
        ask(f"/api/pieces/{no}", hasan, {"action": "comment", "note": "Look at Al-Tawheed too"})
        answers = asyncio.run(use(kept, "", [
            ("read_item", {"no": no}),
            ("take_item", {"no": no}),
            ("change_item", ITEM | {"no": no, "version": version, "where": "6:103; Al-Tawheed, p. 111"}),
            ("change_item", ITEM | {"no": no, "version": version}),
            ("comment", {"no": no, "note": "Found on p. 111"}),
            ("send_for_checking", {"no": no}),
            ("take_item", {"no": no}),
            ("read_board", {"search": "agent's test", "status": "needs checking"}),
            ("add_item", ITEM | {"link": "javascript:alert(1)"}),
            ("restore_version", {"no": no, "version": version}),
        ]))  # fmt: skip
        self.assertEqual([refused for refused, _ in answers], [False, False, False, True, False, False, True, False, True, False], answers)
        self.assertEqual(answers[0][1]["comments"][0]["note"], "Look at Al-Tawheed too")
        self.assertIn("changed this while you were writing", answers[3][1])
        self.assertIn("another person has to check it", answers[6][1])
        self.assertIn(no, [i["no"] for i in answers[7][1]["items"]])
        self.assertEqual(ask("/api/pieces", ali)[1]["agents"], 1)
        self.assertEqual(ask("/api/agents/disconnect", ali, {})[1]["agents"], 0)
        with self.assertRaises(BaseException):  # a new sign-in is asked for, and nobody is there to allow it
            asyncio.run(use(kept, "", [("read_board", {})]))
        ask(f"/api/pieces/{no}/remove", hasan, {})

    def test_an_agent_takes_back_only_its_own_persons_comment(self) -> None:
        ali, hasan = sign_in("ali@example.com", "Test Ali"), sign_in("hasan@example.com", "Test Hasan")
        kept = Kept()
        [(_, added)] = asyncio.run(use(kept, ali, [("add_item", ITEM)]))
        no = added["item"]["no"]
        ask(f"/api/pieces/{no}", hasan, {"action": "comment", "note": "From Hasan"})
        [(_, item)] = asyncio.run(use(kept, "", [("comment", {"no": no, "note": "A test"})]))
        theirs, mine = [c["id"] for c in item["comments"]]
        answers = asyncio.run(use(kept, "", [("take_back_comment", {"no": no, "comment_id": theirs}), ("take_back_comment", {"no": no, "comment_id": mine})]))
        self.assertEqual([refused for refused, _ in answers], [True, False], answers)
        self.assertEqual([(c["note"], c["taken_back"]) for c in answers[1][1]["comments"]], [("From Hasan", False), ("", True)])
        self.assertEqual(ask(f"/api/pieces/{no}/comments/{theirs}/take-back", ali, {})[0], 409)
        self.assertEqual(ask(f"/api/pieces/{no}/comments/{theirs}/take-back", "", {})[0], 401)
        ask("/api/agents/disconnect", ali, {})
        ask(f"/api/pieces/{no}/remove", hasan, {})

    def test_an_agent_gets_the_guide_with_its_work_by_prompt_and_by_tool(self) -> None:
        ali = sign_in("ali@example.com", "Test Ali")
        kept = Kept()
        [(_, added)] = asyncio.run(use(kept, ali, [("add_item", ITEM)]))
        no = added["item"]["no"]
        [(_, before), (_, taken), (_, mine), (_, guide), (_, form), (wrong, _), (_, prompts)] = asyncio.run(use(kept, "", [
            ("read_item", {"no": no}), ("take_item", {"no": no}), ("read_item", {"no": no}),
            ("read_guide", {}), ("read_guide", {"page": "entry-standard.md"}), ("read_guide", {"page": "../app.py"}), ("prompts", {"no": no}),
        ]))
        self.assertNotIn("guide", before)
        self.assertEqual((taken["guide"], mine["guide"]), (guide, guide))
        self.assertIn("The five sections.", guide)
        self.assertIn("- Lamps", guide)
        self.assertNotIn("Old lamps", guide)
        self.assertEqual((form, wrong), ("# A made-up form of an entry\n", True))
        self.assertEqual(set(prompts), {"index_a_part", "compile_the_whole", "check_a_part"})
        for text in prompts.values():
            self.assertIn(guide, text)
            self.assertIn(f"The piece on the Kalam board: {no}\n", text)
            self.assertNotIn(ITEM["what"], text)  # written by others, so it is not put in the person's mouth
        ask(f"/api/pieces/{no}", ali, {"action": "give_back"})
        ask(f"/api/pieces/{no}/remove", ali, {})
        ask("/api/agents/disconnect", ali, {})

    def test_only_the_leads_agent_adds_in_another_members_name(self) -> None:
        lead, ali = sign_in("lead@example.com", "Test Lead"), sign_in("ali@example.com", "Test Ali")
        named = ITEM | {"submitted_by": "Test Ali"}
        kept = Kept()
        [(refused, added), (stranger, why)] = asyncio.run(use(kept, lead, [("add_item", named), ("add_item", ITEM | {"submitted_by": "Nobody"})]))
        self.assertEqual((refused, added["item"]["by"], added["versions"][0]["name"], stranger), (False, "Test Ali", "Test Lead", True))
        self.assertIn("Test Hasan", why)
        [(refused, why)] = asyncio.run(use(Kept(), ali, [("add_item", ITEM | {"submitted_by": "Test Lead"})]))
        self.assertTrue(refused)
        self.assertNotIn("Test Hasan", why)
        with urllib.request.urlopen(BASE + "/roadmap.json", timeout=10) as answer:
            self.assertNotIn("Test Ali", answer.read().decode())
        self.assertIn("Test Hasan", ask("/api/pieces", lead)[1]["members"])
        self.assertNotIn("members", ask("/api/pieces", ali)[1])
        for person in (lead, ali):
            ask("/api/agents/disconnect", person, {})
        ask(f"/api/pieces/{added['item']['no']}/remove", lead, {})

    def test_an_agent_adds_a_group_and_an_item_in_it(self) -> None:
        ali = sign_in("ali@example.com", "Test Ali")
        kept = Kept()
        name = f"Test group {len(ask('/api/pieces', ali)[1]['groups'])}"
        [(refused, group), (again, _), (short, _)] = asyncio.run(use(kept, ali, [("add_group", {"name": name}), ("add_group", {"name": name}), ("add_group", {"name": "a"})]))
        self.assertEqual((refused, again, short), (False, True, True))
        [(_, added), (_, renamed), (_, board)] = asyncio.run(use(kept, "", [("add_item", ITEM | {"section": group["key"]}), ("rename_group", {"key": group["key"], "name": name + " b"}), ("read_board", {})]))
        self.assertEqual((added["item"]["section"], renamed["title"], board["groups"][-1]), (group["key"], name + " b", {"key": group["key"], "title": name + " b", "by": "Test Ali"}))
        self.assertEqual(ask(f"/api/groups/{group['key']}/remove", ali, {})[0], 409)
        ask(f"/api/pieces/{added['item']['no']}/remove", ali, {})
        self.assertEqual(ask(f"/api/groups/{group['key']}/remove", ali, {})[0], 200)
        self.assertEqual(ask("/api/groups", "", {"title": "Nobody"})[0], 401)
        self.assertEqual(ask("/api/groups", ali, {"title": "two\nlines"})[0], 422)
        ask("/api/agents/disconnect", ali, {})

    def test_an_agent_adds_a_source_with_parts_and_filters_by_it(self) -> None:
        ali = sign_in("ali@example.com", "Test Ali")
        kept = Kept()
        name = f"Test source {len(ask('/api/pieces', ali)[1]['groups'])}"
        [(refused, source), (again, _), (bad, _)] = asyncio.run(use(kept, ali, [("add_source", {"type": "Videos", "name": name}), ("add_source", {"type": "Videos", "name": name}), ("add_source", {"type": "Videos", "name": name + " x", "volumes": 2})]))
        self.assertEqual((refused, again, bad, source["type"], source["status"], source["parts"]), (False, True, True, "Videos", "pending", 0), source)
        key = source["key"]
        [(refused, made), (twice, _)] = asyncio.run(use(kept, "", [("add_parts", {"source": key, "word": "Episode", "first": 1, "last": 2}), ("add_parts", {"source": key, "names": ["Episode 1"]})]))
        self.assertEqual((refused, twice, made["source"]["parts"], len(made["added"])), (False, True, 2, 2), made)
        [(_, changed), (_, board), (wait, why), (_, _)] = asyncio.run(use(kept, "", [("change_source", {"key": key, "about": "Talks"}), ("read_board", {"source": name}), ("take_item", {"no": "N1"}), ("read_board", {"source": key})]))
        self.assertEqual((changed["about"], changed["type"], changed["title"]), ("Talks", "Videos", name))
        whole = next(i for i in board["items"] if i["whole"])
        self.assertEqual(([g["key"] for g in board["groups"]], board["count"], whole["waits"]), ([key], 3, True))
        first = next(i for i in board["items"] if not i["whole"])
        [(refused, why), (_, _), (_, after)] = asyncio.run(use(kept, "", [("take_item", {"no": whole["no"]}), ("take_item", {"no": first["no"]}), ("read_board", {"source": key})]))
        self.assertTrue(refused)
        self.assertIn("waits for the other parts", why)
        self.assertEqual(after["groups"][0]["people"], [{"name": "Test Ali", "parts": [first["no"]]}])
        ask(f"/api/pieces/{first['no']}", ali, {"action": "give_back"})
        for item in sorted(board["items"], key=lambda i: i["whole"]):
            ask(f"/api/pieces/{item['no']}/remove", ali, {})
        self.assertEqual(ask(f"/api/groups/{key}/remove", ali, {})[0], 200)
        ask("/api/agents/disconnect", ali, {})

    @unittest.skipIf(os.environ.get("CHECKLIST_NO_LIBRARY"), "asks the real library, which a run without it must not need")
    def test_the_library_is_passed_on(self) -> None:
        ali = sign_in("ali@example.com", "Test Ali")
        kept = Kept()
        [(refused, found), (_, verse), (wrong, why)] = asyncio.run(use(kept, ali, [("search_library", {"query": "من كنت مولاه", "collection": "bakri", "limit": 2}), ("read_passage", {"id": "21:22"}), ("read_passage", {"id": "nothing:here"})]))
        self.assertEqual((refused, len(found["results"]), wrong), (False, 2, True), why)
        self.assertIn("لَفَسَدَتَا", json.dumps(verse, ensure_ascii=False))
        self.assertNotIn("not answering", why)
        [(_, passage)] = asyncio.run(use(kept, "", [("read_passage", {"id": found["results"][0]["id"]})]))
        self.assertTrue(passage["url"].startswith("https://"))
        ask("/api/agents/disconnect", ali, {})

    @unittest.skipIf(os.environ.get("CHECKLIST_NO_LIBRARY"), "asks the real hadith library, which a run without it must not need")
    def test_a_book_is_found_and_its_page_read(self) -> None:
        ali = sign_in("ali@example.com", "Test Ali")
        kept = Kept()
        [(refused, found), (_, page), (wrong, why)] = asyncio.run(use(kept, ali, [("find_book", {"title": "مجمع البيان"}), ("read_page", {"book": "01913", "volume": 7, "page": 71}), ("read_page", {"book": "01913", "volume": 7, "page": 99999})]))
        self.assertEqual((refused, found["books"][0]["book"], wrong), (False, "01913", True), why)
        self.assertIn("فساد التقليد", json.dumps(page, ensure_ascii=False))
        self.assertIn("volume 7: pages", why)
        ask("/api/agents/disconnect", ali, {})

    def test_an_agent_sends_a_file_as_it_is_and_the_checkers_agent_opens_it(self) -> None:
        ali, hasan = sign_in("ali@example.com", "Test Ali"), sign_in("hasan@example.com", "Test Hasan")
        kept = Kept()
        [(_, added)] = asyncio.run(use(kept, ali, [("add_item", ITEM)]))
        no, text = added["item"]["no"], "لا تدركه الأبصار | 6:103\n" * 9000
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "find.md").write_text(text, encoding="utf-8")
            [(refused, send), (bad, _)] = asyncio.run(use(kept, "", [("send_file", {"no": no, "name": "find.md"}), ("send_file", {"no": no, "name": "a.html"})]))
            self.assertEqual((refused, bad), (False, True))
            command = shlex.split(send["run_within_10_minutes"])
            answer = json.loads(subprocess.run(command, cwd=folder, capture_output=True, check=True, timeout=20).stdout)
            self.assertEqual((answer["kept_with"], answer["bytes"]), (no, len(text.encode())))
            self.assertNotEqual(subprocess.run(command, cwd=folder, capture_output=True, timeout=20).returncode, 0)  # works once
            [(_, item), (_, get)] = asyncio.run(use(Kept(), hasan, [("read_item", {"no": no}), ("open_file", {"no": no, "file_id": answer["version"]})]))
            self.assertEqual([(f["file"], f["name"], f["agent"]) for f in item["files"]], [("find.md", "Test Ali", True)])
            subprocess.run(shlex.split(get["run_within_10_minutes"]), cwd=folder, capture_output=True, check=True, timeout=20)
            self.assertEqual(Path(folder, f"{no}-{answer['version']}-find.md").read_text(encoding="utf-8"), text)
        for person in (ali, hasan):
            ask("/api/agents/disconnect", person, {})
        ask(f"/api/pieces/{no}/remove", hasan, {})

    def test_only_an_invited_person_can_allow_an_agent(self) -> None:
        stranger = sign_in("stranger@example.com", "Test Stranger")
        self.assertEqual(ask("/api/agents/answer", stranger, {"ask": "x", "allow": True})[0], 403)
        self.assertEqual(ask("/api/agents/answer", "", {"ask": "x", "allow": True})[0], 401)
        self.assertEqual(ask("/api/agents/answer", sign_in("ali@example.com", "Test Ali"), {"ask": "x", "allow": True})[0], 404)
        self.assertEqual(ask("/api/agents/disconnect", stranger, {})[0], 403)


if __name__ == "__main__":
    unittest.main()
