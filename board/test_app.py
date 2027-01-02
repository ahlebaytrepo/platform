"""Who may do what, over the web, against the local run. Start ./run_local.sh first; the tests that write leave one removed item behind."""
import base64
import json
import os
import unittest
import urllib.error
import urllib.request
from typing import Any

os.environ.setdefault("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:9099")
from _accounts import sign_in  # noqa: E402  the address must be set first

BASE = "http://127.0.0.1:8130/kalam/checklist"
TEXT = {"kind": "Question", "section": "O", "what": "A test question", "where": "Al-Tawheed, p. 111", "link": "https://example.com/a"}
CLAIMS = {"sub": "nobody", "user_id": "nobody", "email": "lead@example.com", "aud": "demo-kalam", "firebase": {"identities": {}, "sign_in_provider": "google.com"}}
FORGED = ".".join(base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip("=") for part in ({"alg": "none", "typ": "JWT"}, CLAIMS)) + "."  # names the lead, but no such account


def ask(path: str, token: str = "", body: dict | None = None, method: str | None = None) -> tuple[int, dict | list]:
    request = urllib.request.Request(BASE + path, method=method, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"} | ({"Authorization": f"Bearer {token}"} if token else {}))
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


class WhoMayEnter(unittest.TestCase):
    def test_no_sign_in_or_a_false_token_is_401(self) -> None:
        for token in ("", "abc", FORGED):
            self.assertEqual(ask("/api/pieces", token)[0], 401)
        self.assertEqual(ask("/api/pieces/Q0", "", {"action": "take"})[0], 401)
        self.assertEqual(ask("/api/pieces/Q0/history")[0], 401)

    def test_a_person_not_on_the_list_is_403(self) -> None:
        token = sign_in("stranger@example.com", "Test Stranger")
        self.assertEqual(ask("/api/pieces", token)[0], 403)
        self.assertEqual(ask("/api/pieces/Q0", token, {"action": "take"})[0], 403)

    def test_an_invited_person_gets_the_pieces_without_any_email(self) -> None:
        status, answer = ask("/api/pieces", sign_in("ali@example.com", "Another Name"))
        self.assertEqual((status, answer["you"]), (200, "Test Ali"))
        self.assertNotIn("@", json.dumps(answer))

    def test_a_step_against_the_rules_is_409_with_a_reason(self) -> None:
        status, answer = ask("/api/pieces/Z9", sign_in("ali@example.com", "Test Ali"), {"action": "take"})
        self.assertEqual((status, answer["detail"]), (409, "There is no such piece."))

    def test_writing_needs_an_invited_person_everywhere(self) -> None:
        stranger = sign_in("stranger@example.com", "Test Stranger")
        for token, status in (("", 401), (stranger, 403)):
            for path, method in (("/api/items", "POST"), ("/api/pieces/Q0", "PUT"), ("/api/pieces/Q0/remove", "POST"), ("/api/pieces/Q0/restore/0", "POST")):
                with self.subTest(path=path, status=status):
                    self.assertEqual(ask(path, token, TEXT | {"version": 0}, method)[0], status)

    def test_a_text_that_is_too_short_or_a_bad_link_is_refused(self) -> None:
        token = sign_in("ali@example.com", "Test Ali")
        for wrong in ({"what": "   a   "}, {"link": "javascript:alert(1)"}, {"link": "//example.com"}, {"link": "/\\example.com"}, {"link": "https:\\\\example.com"}, {"section": "X"}, {"kind": "Other"}):
            with self.subTest(wrong=wrong):
                self.assertEqual(ask("/api/items", token, TEXT | wrong)[0], 422)

    def test_an_item_added_by_one_is_changed_restored_and_removed_by_another(self) -> None:
        ali, hasan = sign_in("ali@example.com", "Test Ali"), sign_in("hasan@example.com", "Test Hasan")
        no = ask("/api/items", ali, TEXT)[1]["added"]

        def item(answer: dict) -> dict:
            return next(p for p in answer["pieces"] if p["no"] == no)

        first = item(ask("/api/pieces", ali)[1])
        changed = item(ask(f"/api/pieces/{no}", hasan, TEXT | {"what": "Changed by Hasan", "version": first["version"]}, "PUT")[1])
        self.assertEqual((changed["what"], changed["by"], changed["changed_by"]), ("Changed by Hasan", "Test Ali", "Test Hasan"))
        self.assertEqual(ask(f"/api/pieces/{no}", ali, TEXT | {"version": first["version"]}, "PUT")[0], 409)
        self.assertEqual(item(ask(f"/api/pieces/{no}/restore/{first['version']}", ali, {})[1])["what"], TEXT["what"])
        self.assertIn(no, [p["no"] for p in ask("/roadmap.json")[1]["pieces"]])
        self.assertTrue(item(ask(f"/api/pieces/{no}/remove", hasan, {})[1])["removed"])
        self.assertNotIn(no, [p["no"] for p in ask("/roadmap.json")[1]["pieces"]])

    def test_how_to_take_part_is_only_for_people_on_the_list(self) -> None:
        self.assertEqual([ask("/api/take-part", token)[0] for token in ("", sign_in("stranger@example.com", "Test Stranger"))], [401, 403])
        status, found = ask("/api/take-part", sign_in("ali@example.com", "Test Ali"))
        self.assertEqual(status, 200)
        self.assertRegex(found["skill"], r"^/kalam/kalam-research-[0-9.]+zip")

    def test_the_link_for_an_agent_is_plain_text_with_the_real_addresses(self) -> None:
        with urllib.request.urlopen(BASE + "/agent", timeout=10) as answer:
            kind, text = answer.headers["Content-Type"], answer.read().decode()
        self.assertEqual(kind, "text/plain; charset=utf-8")
        self.assertIn(BASE + "/mcp\n", text)
        self.assertRegex(text, r"Download:  http\S+/kalam/kalam-research-[0-9.]+zip")
        self.assertNotRegex(text, r"\{\w+\}|@")

    def test_files_are_only_for_people_on_the_list_and_open_as_plain_text(self) -> None:
        ali = sign_in("ali@example.com", "Test Ali")

        def go(path: str, token: str, data: bytes | None = None) -> tuple[int, Any, bytes]:
            request = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/octet-stream"} | ({"Authorization": f"Bearer {token}"} if token else {}))
            try:
                with urllib.request.urlopen(request, timeout=10) as answer:
                    return answer.status, answer.headers, answer.read()
            except urllib.error.HTTPError as error:
                return error.code, error.headers, error.read()

        no = ask("/api/items", ali, TEXT)[1]["added"]
        page = b"<script>alert(1)</script>"
        for token, status in {"": 401, sign_in("stranger@example.com", "Test Stranger"): 403, ali: 200}.items():
            self.assertEqual(go(f"/api/pieces/{no}/files?name=a.md", token, page)[0], status)
        self.assertEqual(go(f"/api/pieces/{no}/files?name=a.md", ali, b"x" * 1_000_001)[0], 413)
        self.assertEqual(go(f"/api/pieces/{no}/files?name=a.html", ali, page)[0], 409)
        file = ask(f"/api/pieces/{no}/history", ali)[1]["files"][0]["id"]
        self.assertEqual([go(f"/api/pieces/{no}/files/{file}", "")[0], go("/file", "x")[0], go("/file", "x", page)[0]], [401, 401, 401])
        status, headers, body = go(f"/api/pieces/{no}/files/{file}", ali)
        self.assertEqual((status, body, headers["Content-Type"], headers["X-Content-Type-Options"]), (200, page, "text/plain; charset=utf-8", "nosniff"))
        self.assertIn("attachment", headers["Content-Disposition"])
        ask(f"/api/pieces/{no}/remove", ali, {})

    def test_the_open_roadmap_matches_the_file_the_skill_reads(self) -> None:
        status, answer = ask("/roadmap.json")
        self.assertEqual((status, set(answer)), (200, {"groups", "updated", "pieces", "finds", "topics", "skill"}))

    def test_a_source_is_added_given_parts_and_compiled_only_at_the_end(self) -> None:
        ali = sign_in("ali@example.com", "Test Ali")
        name = f"A test book {len(ask('/api/pieces', ali)[1]['groups'])}"
        status, answer = ask("/api/sources", ali, {"title": name, "type": "Book", "volumes": 2})
        self.assertEqual(status, 200, answer)
        key = answer["added"]

        def parts(answer: dict) -> list[dict]:
            return [p for p in answer["pieces"] if p["section"] == key and not p["removed"]]

        def source(answer: dict) -> dict:
            return next(g for g in answer["groups"] if g["key"] == key)

        one, two, whole = parts(answer)
        self.assertEqual((source(answer)["state"]["parts"], whole["whole"], whole["waits"]), (2, True, True))
        status, refused = ask(f"/api/pieces/{whole['no']}", ali, {"action": "take"})
        self.assertEqual((status, "waits" in refused["detail"]), (409, True))
        answer = ask(f"/api/sources/{key}/parts", ali, {"names": ["A chapter"]})[1]
        self.assertEqual(parts(answer)[-1]["what"], f"{name}: A chapter")
        answer = ask(f"/api/sources/{key}/parts", ali, {"word": "Volume", "first": 3, "last": 4})[1]
        self.assertEqual(source(answer)["state"]["parts"], 5)
        answer = ask(f"/api/sources/{key}", ali, {"title": name, "type": "Book", "about": "Changed"}, "PUT")[1]
        self.assertEqual(source(answer)["about"], "Changed")
        public = next(g for g in ask("/roadmap.json")[1]["groups"] if g["key"] == key)
        self.assertEqual((public["type"], public["state"]["parts"]), ("Book", 5))
        for path, body, method in (
            ("/api/sources", {"title": name, "type": "Film"}, None), ("/api/sources", {"title": "Bad link", "type": "Book", "link": "javascript:alert(1)"}, None),
            ("/api/sources", {"title": "Too many", "type": "Book", "volumes": 121}, None), (f"/api/sources/{key}", {"title": name, "type": "Book", "book_link": "//x"}, "PUT"),
            (f"/api/sources/{key}/parts", {"names": ["x"] * 121}, None), (f"/api/sources/{key}/parts", {"names": ["two\nlines"]}, None),
        ):
            with self.subTest(path=path, body=str(body)[:60]):
                self.assertEqual(ask(path, ali, body, method)[0], 422)
        for body in ({"word": "Volume", "first": 1, "last": 500}, {"names": ["Volume 1"]}, {}):
            with self.subTest(body=body):
                self.assertEqual(ask(f"/api/sources/{key}/parts", ali, body)[0], 409)
        stranger = sign_in("stranger@example.com", "Test Stranger")
        for token, status in (("", 401), (stranger, 403)):
            for path, method in (("/api/sources", "POST"), (f"/api/sources/{key}", "PUT"), (f"/api/sources/{key}/parts", "POST")):
                self.assertEqual(ask(path, token, {"title": "Nobody", "type": "Book"}, method)[0], status)
        for p in parts(ask("/api/pieces", ali)[1]):
            if not p["whole"]:
                ask(f"/api/pieces/{p['no']}/remove", ali, {})
        ask(f"/api/pieces/{whole['no']}/remove", ali, {})
        self.assertEqual(ask(f"/api/groups/{key}/remove", ali, {})[0], 200)


if __name__ == "__main__":
    unittest.main()
