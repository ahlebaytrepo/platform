"""Rules of the checklist. Run: ../py -m unittest -v (from this folder)."""
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path

from board import FILE_LIMIT, FILES_LIMIT, PARTS_AT_ONCE, Board, Item, Person, Refused, Source, numbered

ALI = Person("ali@example.com", "Ali")
HASAN = Person("hasan@example.com", "Hasan")
ZAINAB = Person("zainab@example.com", "Zainab")
ITEM = Item("Question", "O", "Did the Prophet see Allah?", "Al-Tawheed, p. 111", "https://example.com/a")
BETTER = Item("Verse or narration", "Q", "Seeing Allah: 6:103", "Al-Tawheed, p. 111", "")
PIECES = [
    {"no": "Q0", "what": "Sort the verses", "where": "Behaar 9/2", "status": "Open"},
    {"no": "Q1", "what": "Allah is one", "where": "21:22", "status": "In progress"},
    {"no": "S1", "what": "Nahj al-Haqq", "where": "", "status": "Needs checking", "link": "/kalam/nahj-al-haqq/"},
    {"no": "S9", "what": "Abaqat", "where": "", "status": "Later"},
]


class BoardRules(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.roadmap = Path(folder.name) / "roadmap.json"
        self.roadmap.write_text(json.dumps({"updated": "30 December 2026", "pieces": PIECES, "finds": [], "topics": []}), encoding="utf-8")
        self.board = Board(self.roadmap, Path(folder.name) / "board.db")

    def piece(self, no: str) -> dict:
        return next(p for p in self.board.pieces() if p["no"] == no)

    def refused(self, *call: object) -> str:
        with self.assertRaises(Refused) as caught:
            self.board.act(*call)
        return str(caught.exception)

    def test_untouched_piece_shows_the_roadmap_status_and_no_holder(self) -> None:
        self.assertEqual((self.piece("Q0")["status"], self.piece("Q0")["holder"]), ("Open", None))

    def test_taking_an_open_piece_puts_it_in_progress_under_that_name(self) -> None:
        self.board.act("Q0", "take", "Starting with page 2", ALI)
        piece = self.piece("Q0")
        self.assertEqual((piece["status"], piece["holder"], piece["comments"]), ("In progress", "Ali", 1))
        self.assertRegex(piece["at"], r"^\d{4}-\d\d-\d\dT")

    def test_a_taken_piece_cannot_be_taken_by_another(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        self.assertIn("Ali", self.refused("Q0", "take", "", HASAN))

    def test_two_people_at_once_only_one_gets_it(self) -> None:
        results: list[str] = []

        def take(person: Person) -> None:
            try:
                self.board.act("Q0", "take", "", person)
                results.append("taken")
            except Refused:
                results.append("refused")

        threads = [threading.Thread(target=take, args=(p,)) for p in (ALI, HASAN) * 4]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(results.count("taken"), 1)

    def test_a_piece_for_later_or_already_under_way_cannot_be_taken(self) -> None:
        self.refused("S9", "take", "", ALI)
        self.refused("Q1", "take", "", ALI)

    def test_only_the_holder_can_finish_or_give_back(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        for action in ("ready", "give_back"):
            self.refused("Q0", action, "text", HASAN)

    def test_anyone_can_comment_at_any_time_and_nothing_else_changes(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        self.board.act("Q0", "comment", "See also 16:51", HASAN)
        self.board.act("S9", "comment", "Scans are poor", ALI)
        self.assertEqual((self.piece("Q0")["status"], self.piece("Q0")["holder"], self.piece("Q0")["comments"]), ("In progress", "Ali", 1))
        self.assertEqual(self.piece("S9")["status"], "Later")
        self.refused("Q0", "comment", "  ", ALI)

    def test_giving_back_opens_the_piece_again(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        self.board.act("Q0", "give_back", "", ALI)
        self.assertEqual((self.piece("Q0")["status"], self.piece("Q0")["holder"]), ("Open", None))

    def test_finished_work_waits_for_another_person_to_check(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        self.board.act("Q0", "ready", "", ALI)
        self.assertEqual((self.piece("Q0")["status"], self.piece("Q0")["holder"], self.piece("Q0")["done_by"]), ("Needs checking", None, "Ali"))
        self.assertIn("another person", self.refused("Q0", "take", "", ALI))
        self.board.act("Q0", "take", "", HASAN)
        self.assertEqual((self.piece("Q0")["status"], self.piece("Q0")["holder"], self.piece("Q0")["done_by"]), ("Needs checking", "Hasan", "Ali"))

    def test_giving_back_a_check_leaves_it_waiting_for_a_check(self) -> None:
        self.board.act("S1", "take", "", HASAN)
        self.board.act("S1", "give_back", "", HASAN)
        self.assertEqual((self.piece("S1")["status"], self.piece("S1")["holder"]), ("Needs checking", None))

    def test_the_checker_marks_it_done(self) -> None:
        self.board.act("S1", "take", "", HASAN)
        self.board.act("S1", "checked", "", HASAN, seen=0, seen_file=0)
        self.assertEqual((self.piece("S1")["status"], self.piece("S1")["holder"]), ("Done", None))
        self.refused("S1", "take", "", ALI)

    def test_work_in_progress_cannot_be_marked_checked(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        self.refused("Q0", "checked", "", ALI)

    def test_anyone_can_free_a_piece_that_is_stuck(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        self.board.act("Q0", "reopen", "", HASAN)
        self.assertEqual((self.piece("Q0")["status"], self.piece("Q0")["holder"]), ("Open", None))

    def test_unknown_piece_action_and_long_note_are_refused(self) -> None:
        self.refused("Z9", "take", "", ALI)
        self.refused("Q0", "delete", "", ALI)
        self.refused("Q0", "take", "x" * 2001, ALI)

    def test_every_step_is_kept_newest_first(self) -> None:
        self.board.act("Q0", "take", "one", ALI)
        self.board.act("Q0", "comment", "two", HASAN)
        self.assertEqual([(h["name"], h["action"], h["note"]) for h in self.board.history("Q0")["steps"]], [("Hasan", "comment", "two"), ("Ali", "take", "one")])

    def test_an_added_item_is_open_under_the_name_of_who_added_it(self) -> None:
        no = self.board.add(ITEM, ALI)
        piece = self.piece(no)
        self.assertEqual((no, piece["status"], piece["by"], piece["what"], piece["section"]), ("N1", "Open", "Ali", ITEM.what, "O"))
        self.board.act(no, "take", "", HASAN)
        self.assertEqual((self.piece(no)["holder"], self.piece(no)["by"]), ("Hasan", "Ali"))
        self.assertEqual(self.board.add(ITEM, HASAN), "N2")

    def test_anyone_can_change_an_item_and_the_first_name_stays(self) -> None:
        no = self.board.add(ITEM, ALI)
        self.board.change(no, BETTER, self.piece(no)["version"], HASAN)
        piece = self.piece(no)
        self.assertEqual((piece["what"], piece["section"], piece["by"], piece["changed_by"]), (BETTER.what, "Q", "Ali", "Hasan"))

    def test_a_roadmap_piece_can_be_changed_and_put_back(self) -> None:
        self.board.change("Q0", BETTER, 0, ALI)
        self.assertEqual(self.piece("Q0")["what"], BETTER.what)
        self.board.restore("Q0", 0, HASAN)
        self.assertEqual((self.piece("Q0")["what"], self.piece("Q0")["where"]), ("Sort the verses", "Behaar 9/2"))
        self.assertEqual([v["action"] for v in self.board.history("Q0")["versions"]], ["restore", "edit", "start"])

    def test_a_change_made_on_an_old_version_is_refused(self) -> None:
        self.board.change("Q0", BETTER, 0, ALI)
        with self.assertRaisesRegex(Refused, "Ali changed this"):
            self.board.change("Q0", ITEM, 0, HASAN)

    def test_a_removed_item_can_be_brought_back_by_anyone(self) -> None:
        no = self.board.add(ITEM, ALI)
        self.board.mark(no, "remove", HASAN)
        self.assertTrue(self.piece(no)["removed"])
        self.refused(no, "take", "", ALI)
        self.board.mark(no, "bring_back", ALI)
        self.assertFalse(self.piece(no)["removed"])

    def test_an_item_someone_else_is_working_on_cannot_be_removed(self) -> None:
        no = self.board.add(ITEM, ALI)
        self.board.act(no, "take", "", HASAN)
        with self.assertRaisesRegex(Refused, "Hasan"):
            self.board.mark(no, "remove", ALI)

    def test_restoring_a_version_of_another_piece_is_refused(self) -> None:
        self.board.add(ITEM, ALI)
        self.board.change("Q0", BETTER, 0, ALI)
        for no, version in (("N1", 0), ("N1", 2), ("Q0", 1), ("Q0", 99)):
            with self.assertRaises(Refused):
                self.board.restore(no, version, ALI)

    def test_a_new_item_is_on_the_open_roadmap_at_once_marked_as_new_until_done(self) -> None:
        no = self.board.add(ITEM, ALI)

        def shown() -> list[dict]:
            return [p for p in self.board.roadmap()["pieces"] if p["no"] == no]

        self.assertEqual(shown(), [{"no": "N1", "what": ITEM.what, "where": ITEM.where, "status": "Open", "section": "O", "link": ITEM.link, "new": True}])
        for action, person in (("take", ALI), ("ready", ALI), ("take", HASAN), ("checked", HASAN)):
            self.board.act(no, action, "", person, self.piece(no)["version"], self.piece(no)["last_file"])
        self.assertNotIn("new", shown()[0])
        self.board.mark(no, "remove", HASAN)
        self.assertEqual(shown(), [])

    def test_an_agent_works_for_its_person_and_the_history_says_so(self) -> None:
        agent = replace(ALI, agent=True)
        no = self.board.add(ITEM, agent)
        self.board.act(no, "take", "", agent)
        self.board.act(no, "comment", "Found 6:103", HASAN)
        self.board.act(no, "ready", "", agent)
        self.assertEqual([(s["name"], s["agent"]) for s in self.board.history(no)["steps"]], [("Ali", True), ("Hasan", False), ("Ali", True)])
        self.assertTrue(self.board.history(no)["versions"][0]["agent"])
        self.refused(no, "take", "", ALI)  # the agent's work is Ali's work

    def test_an_agent_cannot_finish_free_or_remove(self) -> None:
        agent = replace(HASAN, agent=True)
        self.board.act("Q0", "take", "", ALI)
        self.board.act("Q0", "ready", "", ALI)
        self.board.act("Q0", "take", "", agent)
        self.refused("Q0", "checked", "", agent)
        self.refused("Q0", "reopen", "", agent)
        no = self.board.add(ITEM, ALI)
        for action in ("remove", "bring_back"):
            with self.assertRaisesRegex(Refused, "person"):
                self.board.mark(no, action, agent)

    def test_text_changed_after_the_check_is_marked(self) -> None:
        for action, person in (("take", ALI), ("ready", ALI), ("take", HASAN), ("checked", HASAN)):
            self.board.act("Q0", action, "", person, 0, 0)
        self.assertFalse(self.piece("Q0")["changed"])
        self.board.change("Q0", BETTER, 0, ALI)
        self.assertTrue(self.piece("Q0")["changed"])
        self.board.restore("Q0", 0, HASAN)
        self.assertFalse(self.piece("Q0")["changed"])
        self.board.change("Q0", BETTER, self.piece("Q0")["version"], ALI)
        self.assertTrue(next(p for p in self.board.roadmap()["pieces"] if p["no"] == "Q0")["changed"])

    def test_a_check_counts_only_for_the_text_the_person_saw(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        self.board.act("Q0", "ready", "", ALI)
        self.board.act("Q0", "take", "", HASAN)
        self.board.change("Q0", BETTER, 0, ALI)
        with self.assertRaisesRegex(Refused, "Ali changed this"):
            self.board.act("Q0", "checked", "", HASAN, seen=0, seen_file=0)
        with self.assertRaises(Refused):
            self.board.act("Q0", "checked", "", HASAN)
        self.board.act("Q0", "checked", "", HASAN, seen=self.piece("Q0")["version"], seen_file=0)
        self.assertFalse(self.piece("Q0")["changed"])

    def sent_by_ali(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        self.board.act("Q0", "ready", "", ALI)

    def check_by(self, person: Person) -> None:
        self.board.act("Q0", "checked", "", person, seen=self.piece("Q0")["version"], seen_file=self.piece("Q0")["last_file"])

    def test_who_changes_the_text_while_checking_cannot_mark_it_done(self) -> None:
        for change in (lambda: self.board.change("Q0", BETTER, self.piece("Q0")["version"], HASAN), lambda: self.board.restore("Q0", 0, HASAN)):
            self.setUp()
            self.board.change("Q0", ITEM, 0, ALI)
            self.sent_by_ali()
            self.board.act("Q0", "take", "", HASAN)
            change()
            with self.assertRaisesRegex(Refused, "another person has to check it"):
                self.check_by(HASAN)
            self.board.act("Q0", "give_back", "", HASAN)
            self.assertIn("another person", self.refused("Q0", "take", "", HASAN))
            self.board.act("Q0", "take", "", ZAINAB)
            self.check_by(ZAINAB)
            self.assertEqual(self.piece("Q0")["status"], "Done")

    def test_who_adds_or_takes_away_a_file_while_checking_cannot_mark_it_done(self) -> None:
        for withdraw in (False, True):
            self.setUp()
            first = self.board.add_file("Q0", "Q0.md", b"One", ALI)
            self.sent_by_ali()
            self.board.act("Q0", "take", "", HASAN)
            if withdraw:
                self.board.withdraw_file("Q0", first, HASAN)
            else:
                self.board.add_file("Q0", "Q0.md", b"Two", replace(HASAN, agent=True))
            with self.assertRaisesRegex(Refused, "another person has to check it"):
                self.check_by(HASAN)

    def test_a_change_before_taking_the_check_counts_too(self) -> None:
        self.sent_by_ali()
        self.board.change("Q0", BETTER, 0, HASAN)
        self.assertIn("another person", self.refused("Q0", "take", "", HASAN))

    def test_a_change_from_before_it_was_sent_does_not_stop_the_check(self) -> None:
        self.board.change("Q0", BETTER, 0, HASAN)
        self.board.add_file("Q0", "Q0.md", b"One", HASAN)
        self.sent_by_ali()
        self.board.act("Q0", "take", "", HASAN)
        self.check_by(HASAN)
        self.assertEqual(self.piece("Q0")["status"], "Done")

    def test_a_piece_that_was_done_in_the_roadmap_is_marked_when_changed(self) -> None:
        road = json.loads(self.roadmap.read_text(encoding="utf-8"))
        road["pieces"][0]["status"] = "Done"
        self.roadmap.write_text(json.dumps(road), encoding="utf-8")
        self.assertFalse(self.piece("Q0")["changed"])
        self.board.change("Q0", BETTER, 0, ALI)
        self.assertTrue(self.piece("Q0")["changed"])

    def test_finds_and_topics_of_the_roadmap_are_items_too(self) -> None:
        road = json.loads(self.roadmap.read_text(encoding="utf-8"))
        road["finds"] = [{"kind": "Verse", "what": "21:21, on life", "where": "For Q3. Majma 7/70"}, {"kind": "Topic", "what": "What Allah knows", "where": "New topic. Noor 3/418"}]
        road["topics"] = ["Intercession"]
        self.roadmap.write_text(json.dumps(road), encoding="utf-8")
        found = [(p["no"], p["kind"], p["section"], p["status"], p["new"]) for p in self.board.pieces() if p["no"][0] in "FT"]
        self.assertEqual(found, [("F1", "Verse or narration", "Q", "Open", True), ("F2", "Question", "O", "Open", True), ("T1", "Question", "O", "Open", False)])
        self.board.act("F1", "take", "", ALI)
        self.board.change("F1", BETTER, 0, ALI)
        self.board.restore("F1", 0, HASAN)
        self.assertEqual(self.piece("F1")["what"], "21:21, on life")
        public = {p["no"]: p for p in self.board.roadmap()["pieces"]}
        self.assertEqual((public["F1"]["status"], public["F1"]["new"], "new" in public["T1"]), ("In progress", True, False))

    def test_a_database_from_the_first_version_opens_with_its_steps(self) -> None:
        old = self.roadmap.parent / "old.db"
        with sqlite3.connect(old) as db:
            db.execute("create table steps (id integer primary key, piece text not null, action text not null, status text not null, holder text, email text not null, name text not null, note text not null, at text not null)")
            db.execute("insert into steps (piece, action, status, holder, email, name, note, at) values ('Q0','take','In progress','ali@example.com','ali@example.com','Ali','kept','2026-12-30T06:00:00+00:00')")
        db.close()
        piece = Board(self.roadmap, old).pieces()[0]
        self.assertEqual((piece["status"], piece["holder"]), ("In progress", "Ali"))
        self.assertFalse(Board(self.roadmap, old).history("Q0")["steps"][0]["agent"])

    def test_the_public_roadmap_has_live_statuses_but_no_names_or_notes(self) -> None:
        before = self.roadmap.read_bytes()
        self.board.act("Q0", "take", "private note", ALI)
        road = self.board.roadmap()
        self.assertEqual([set(p) - {"section"} for p in road["pieces"]], [set(p) for p in PIECES])
        self.assertEqual(road["pieces"][0]["status"], "In progress")
        self.assertNotIn("Ali", json.dumps(road))
        self.assertNotIn("private note", json.dumps(road))
        self.assertEqual(self.roadmap.read_bytes(), before)

    def test_a_file_stays_with_its_piece_in_all_its_versions(self) -> None:
        first = self.board.add_file("Q0", "Q0.md", "الحمد لله".encode(), ALI)
        second = self.board.add_file("Q0", "Q0.md", b"Better", HASAN)
        self.assertEqual((self.piece("Q0")["files"], self.piece("Q0")["last_file"]), (1, second))
        self.assertEqual([self.board.file("Q0", n) for n in (first, second)], [("Q0.md", "الحمد لله"), ("Q0.md", "Better")])
        self.assertEqual([(f["name"], f["current"]) for f in self.board.history("Q0")["files"]], [(HASAN.name, True), (ALI.name, False)])
        with self.assertRaises(Refused):
            self.board.file("Q1", first)

    def test_only_a_person_takes_a_file_away_and_it_stays_in_the_history(self) -> None:
        file = self.board.add_file("Q0", "Q0.md", b"Text", ALI)
        with self.assertRaises(Refused):
            self.board.withdraw_file("Q0", file, replace(ALI, agent=True))
        self.board.withdraw_file("Q0", file, HASAN)
        self.assertEqual((self.piece("Q0")["files"], self.board.file("Q0", file)[1]), (0, "Text"))
        self.board.add_file("Q0", "Q0.md", b"Again", ALI)
        self.assertEqual(self.piece("Q0")["files"], 1)

    def test_the_lead_can_write_down_who_submitted_a_piece(self) -> None:
        board = Board(self.roadmap, self.roadmap.with_name("board.db"), lambda: {"Lead": True, "Ali": False, "Hasan": False})
        lead = Person("lead@example.com", "Lead", lead=True)

        def by(no: str) -> tuple[str, str, bool]:
            piece = next(p for p in board.pieces() if p["no"] == no)
            return piece["by"], piece["changed_by"], piece["new"]

        self.assertEqual(by("Q0"), ("Lead", None, False))
        no = board.add(ITEM, lead, "Ali")
        self.assertEqual(by(no), ("Ali", "Lead", True))
        self.assertEqual([(v["name"], v["submitter"]) for v in board.history(no)["versions"]], [("Lead", "Ali")])
        board.change(no, BETTER, 1, HASAN)
        self.assertEqual(by(no), ("Ali", "Hasan", True))
        same = next(p for p in board.pieces() if p["no"] == "Q0")
        item = Item(*(same[f] for f in ("kind", "section", "what", "where", "link")))
        board.change("Q0", item, 0, lead, "Lead")  # nothing new, so nothing is kept
        self.assertEqual(len(board.history("Q0")["versions"]), 1)
        board.change("Q0", item, 0, lead, "Hasan")
        self.assertEqual(by("Q0"), ("Hasan", "Lead", False))
        board.change("Q0", item, 3, lead, "Lead")
        self.assertEqual(by("Q0"), ("Lead", "Lead", False))
        for person, name in ((ALI, "Hasan"), (lead, "Stranger")):
            with self.assertRaises(Refused):
                board.add(ITEM, person, name)
        self.assertNotIn("Hasan", json.dumps(board.roadmap()))

    def test_the_attack_is_kept_when_the_sender_does_not_mention_it(self) -> None:
        attack = "Said by a writer, p. 1"
        no = self.board.add(replace(ITEM, section="P", attack=attack), ALI)
        self.board.change(no, replace(ITEM, section="P", where="p. 2"), self.piece(no)["version"], HASAN, keep_attack=True)
        self.assertEqual((self.piece(no)["attack"], self.piece(no)["where"]), (attack, "p. 2"))
        self.assertEqual(self.board.roadmap()["pieces"][-1]["attack"], attack)
        self.board.change(no, replace(ITEM, section="P"), self.piece(no)["version"], HASAN)
        self.assertEqual(self.piece(no)["attack"], "")

    def test_a_board_from_before_the_attack_line_still_opens(self) -> None:
        database = self.roadmap.with_name("old.db")
        old = Board(self.roadmap, database)
        no = old.add(ITEM, ALI)
        with sqlite3.connect(database) as db:
            db.execute("alter table versions drop column attack")
        piece = next(p for p in Board(self.roadmap, database).pieces() if p["no"] == no)
        self.assertEqual((piece["what"], piece["attack"]), (ITEM.what, ""))

    def test_people_add_rename_and_remove_groups(self) -> None:
        def titles() -> dict[str, str]:
            return {g["key"]: g["title"] for g in self.board.groups() if not g["removed"]}

        key = self.board.add_group("Lectures", ALI)
        self.assertEqual((key, titles()[key], len(titles())), ("G1", "Lectures", 7))
        no = self.board.add(replace(ITEM, section=key), HASAN)
        self.board.rename_group(key, "Lectures and talks", HASAN)
        self.assertEqual([(g["title"], g["by"]) for g in self.board.groups()][-1], ("Lectures and talks", "Ali"))
        last = self.board.roadmap()["groups"][-1]
        self.assertEqual((last["key"], last["title"], last["type"], last["state"]), (key, "Lectures and talks", "", None))
        agent = replace(ALI, agent=True)
        for refused in (
            lambda: self.board.add_group("lectures AND talks", ALI),
            lambda: self.board.remove_group("Q", ALI),  # not empty either
            lambda: self.board.remove_group(key, ALI),  # not empty
            lambda: self.board.rename_group("G7", "Another name", ALI),
            lambda: self.board.add(replace(ITEM, section="G7"), ALI),
        ):
            with self.assertRaises(Refused):
                refused()
        self.board.rename_group("S", "More books", ALI)  # a group the board started with
        self.board.remove_group("P", ALI)
        self.assertEqual((titles()["S"], "P" in titles()), ("More books", False))
        self.board.mark(no, "remove", HASAN)
        with self.assertRaises(Refused):
            self.board.remove_group(key, agent)
        self.board.remove_group(key, ALI)
        self.assertNotIn(key, titles())
        with self.assertRaises(Refused):
            self.board.add(replace(ITEM, section=key), ALI)
        self.board.mark(no, "bring_back", HASAN)  # its group shows again with it
        self.assertIn(key, [g["key"] for g in self.board.roadmap()["groups"]])
        self.board.change(no, replace(ITEM, section=key, what="Another text"), self.board.pieces()[-1]["version"], ALI)
        self.assertEqual(self.board.add_group("Lectures and talks", ALI), "G2")

    def test_a_comment_can_be_taken_back_by_its_writer_only(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        self.board.act("Q0", "ready", "A secret", replace(ALI, agent=True))
        self.board.act("Q0", "comment", "Kept", HASAN)
        steps = self.board.history("Q0", ALI)["steps"]
        self.assertEqual([(s["mine"], s["note"]) for s in steps], [(False, "Kept"), (True, "A secret"), (True, "")])
        with self.assertRaises(Refused):
            self.board.take_back("Q0", steps[1]["id"], HASAN)
        with self.assertRaises(Refused):
            self.board.take_back("Q1", steps[1]["id"], ALI)
        with self.assertRaises(Refused):
            self.board.take_back("Q0", steps[2]["id"], ALI)
        self.board.take_back("Q0", steps[1]["id"], ALI)
        self.board.take_back("Q0", steps[1]["id"], ALI)  # twice does no harm
        for viewer in (ALI, HASAN, None):
            self.assertNotIn("A secret", json.dumps(self.board.history("Q0", viewer)))
        self.assertTrue(self.board.history("Q0")["steps"][1]["taken_back"])
        self.assertEqual((self.piece("Q0")["comments"], self.piece("Q0")["status"]), (1, "Needs checking"))

    def test_a_full_piece_can_still_lose_a_file_but_only_once(self) -> None:
        for n in range(FILES_LIMIT):
            last = self.board.add_file("Q0", "Q0.md", f"Version {n}".encode(), ALI)
        with self.assertRaises(Refused):
            self.board.add_file("Q0", "Q0.md", b"One more", ALI)
        self.board.withdraw_file("Q0", last, HASAN)
        self.assertEqual(self.piece("Q0")["files"], 0)
        with self.assertRaises(Refused):
            self.board.withdraw_file("Q0", last, HASAN)

    def test_only_small_text_files_with_plain_names_are_taken(self) -> None:
        for name, data in {"a.html": b"x", "../a.md": b"x", 'a".md': b"x", "$(x).md": b"x", ".md": b"x", "a.md\n": b"x", "b.md": b"", "f.md": b"\xef\xbb\xbf", "g.md": b" \n", "c.md": b"x" * (FILE_LIMIT + 1), "d.csv": b"\xff\xfe", "e.txt": b"a\0b"}.items():
            with self.subTest(name=name), self.assertRaises(Refused):
                self.board.add_file("Q0", name, data, ALI)
        with self.assertRaises(Refused):
            self.board.add_file("Q77", "a.md", b"x", ALI)

    def test_a_check_counts_only_for_the_files_that_were_seen(self) -> None:
        self.board.act("Q0", "take", "", ALI)
        seen = self.board.add_file("Q0", "Q0.md", b"One", ALI)
        self.board.act("Q0", "ready", "", ALI)
        self.board.act("Q0", "take", "", HASAN)
        self.board.add_file("Q0", "Q0.md", b"Two", ALI)
        with self.assertRaises(Refused):
            self.board.act("Q0", "checked", "", HASAN, 0, seen)
        self.board.act("Q0", "checked", "", HASAN, 0, self.piece("Q0")["last_file"])
        self.assertFalse(self.piece("Q0")["changed"])
        self.board.add_file("Q0", "Q0.md", b"Three", ALI)
        self.assertTrue(self.piece("Q0")["changed"])

    def test_an_open_piece_can_be_kept_for_later(self) -> None:
        no = self.board.add(ITEM, ALI)
        self.board.act(no, "later", "", ALI)
        for action in ("take", "later"):
            with self.assertRaises(Refused):
                self.board.act(no, action, "", HASAN)
        self.board.act(no, "reopen", "", HASAN)
        self.board.act(no, "take", "", HASAN)
        with self.assertRaises(Refused):
            self.board.act(no, "later", "", HASAN)

    # Sources

    def source(self, key: str) -> dict:
        return next(g for g in self.board.groups() if g["key"] == key)

    def parts(self, key: str) -> list[dict]:
        return [p for p in self.board.pieces() if p["section"] == key and not p["removed"]]

    def move(self, no: str, *steps: tuple[str, Person]) -> None:
        for action, person in steps:
            piece = self.piece(no)
            self.board.act(no, action, "", person, piece["version"], piece["last_file"])

    def index(self, no: str) -> None:
        self.move(no, ("take", ALI), ("ready", ALI))

    def check(self, no: str) -> None:
        self.move(no, ("take", HASAN), ("checked", HASAN))

    def test_a_source_is_added_with_a_part_for_each_volume(self) -> None:
        book = Source("Sample Musnad", "Book", "A writer", "Fifty volumes.", "/kalam/x/", "/chapters/a/#b-x", "Attacks Shia beliefs")
        key = self.board.add_source(book, ALI, volumes=3)
        found = self.source(key)
        self.assertEqual({k: found[k] for k in ("title", "type", "author", "about", "link", "book_link", "stance", "by")}, {**vars(book), "by": "Ali"})
        self.assertEqual([p["what"] for p in self.parts(key)], [f"Sample Musnad: Volume {n}" for n in (1, 2, 3)] + ["Sample Musnad: compile the whole book"])
        self.assertEqual([p["whole"] for p in self.parts(key)], [False, False, False, True])
        self.assertEqual(found["state"], {"status": "pending", "checked": False, "parts": 3, "indexed": 0, "compiling": ""})

    def test_a_source_must_have_a_known_type_and_mark_and_only_a_book_has_volumes(self) -> None:
        for source, volumes in ((Source("A thing", "Film"), 0), (Source("A thing", "Book", stance="Bad"), 0), (Source("A thing", "Videos"), 2), (Source("A thing", "Book"), PARTS_AT_ONCE + 1)):
            with self.subTest(source=source, volumes=volumes), self.assertRaises(Refused):
                self.board.add_source(source, ALI, volumes)
        self.assertEqual([g for g in self.board.groups() if g["type"]], [])  # nothing half made
        self.board.add_source(Source("A thing", "Book"), ALI)
        with self.assertRaises(Refused):
            self.board.add_source(Source("a THING", "Site"), HASAN)

    def test_a_source_is_changed_and_renaming_keeps_its_fields(self) -> None:
        key = self.board.add_source(Source("A channel", "Channel", about="Talks"), ALI)
        self.board.change_source(key, Source("A blog", "Blog", about="Posts"), HASAN)
        self.board.rename_group(key, "The blog", ALI)
        self.assertEqual((self.source(key)["title"], self.source(key)["type"], self.source(key)["about"], self.source(key)["by"]), ("The blog", "Blog", "Posts", "Ali"))
        with self.assertRaises(Refused):
            self.board.change_source("O", Source("Topics", "Book"), ALI)

    def test_only_a_person_removes_a_source_and_only_when_it_is_empty(self) -> None:
        key = self.board.add_source(Source("A site", "Site"), ALI)
        [no] = self.board.add_parts(key, ["The first page"], ALI)
        for person in (ALI, replace(ALI, agent=True)):
            with self.assertRaises(Refused):
                self.board.remove_group(key, person)
        self.board.mark(no, "remove", ALI)
        with self.assertRaises(Refused):
            self.board.remove_group(key, replace(ALI, agent=True))
        self.board.remove_group(key, ALI)
        self.assertTrue(self.source(key)["removed"])

    def test_parts_are_added_by_name_or_as_a_range_all_or_none(self) -> None:
        key = self.board.add_source(Source("A book", "Book"), ALI)
        self.board.add_parts(key, numbered("Volume", 1, 2), ALI)
        self.board.add_parts(key, ["  The chapter on seeing  ", "", "The chapter on justice"], HASAN)
        self.assertEqual([p["what"] for p in self.parts(key) if not p["whole"]], ["A book: Volume 1", "A book: Volume 2", "A book: The chapter on seeing", "A book: The chapter on justice"])
        before = len(self.board.pieces())
        for names in ([], [" "], ["New", "volume 2"], ["Twice", "twice"], ["x" * 500], [str(n) for n in range(PARTS_AT_ONCE + 1)]):
            with self.subTest(names=names[:2]), self.assertRaises(Refused):
                self.board.add_parts(key, names, ALI)
        for word, first, last in (("", 1, 2), ("Volume", 3, 2), ("Volume", 1, PARTS_AT_ONCE + 1)):
            with self.subTest(range=(word, first, last)), self.assertRaises(Refused):
                numbered(word, first, last)
        self.assertEqual((len(numbered("Volume", 1, PARTS_AT_ONCE)), len(self.board.pieces())), (PARTS_AT_ONCE, before))
        for not_a_source in ("O", "G77"):
            with self.assertRaises(Refused):
                self.board.add_parts(not_a_source, ["One"], ALI)

    def test_the_status_of_a_source_follows_its_parts(self) -> None:
        key = self.board.add_source(Source("A book", "Book"), ALI)
        self.assertEqual(self.source(key)["state"]["status"], "pending")
        [one] = self.board.add_parts(key, ["One"], ALI)
        self.board.act(one, "take", "", ALI)
        self.assertEqual(self.source(key)["state"]["status"], "progress")
        self.board.act(one, "ready", "", ALI)
        self.assertEqual(self.source(key)["state"], {"status": "indexed", "checked": False, "parts": 1, "indexed": 1, "compiling": ""})
        self.check(one)
        self.assertTrue(self.source(key)["state"]["checked"])

    def test_a_source_gets_one_compiling_piece_with_its_second_part(self) -> None:
        key = self.board.add_source(Source("A book", "Book"), ALI)
        self.board.add_parts(key, ["One"], ALI)
        self.assertFalse(any(p["whole"] for p in self.parts(key)))
        self.board.add(replace(ITEM, section=key), HASAN)  # the old way of adding makes it too
        self.board.add_parts(key, ["Three"], ALI)
        [whole] = [p for p in self.parts(key) if p["whole"]]
        self.assertEqual((whole["what"], whole["waits"], self.source(key)["state"]["parts"]), ("A book: compile the whole book", True, 3))
        public = next(p for p in self.board.roadmap()["pieces"] if p["no"] == whole["no"])
        self.assertEqual((public["whole"], public["waits"], public["status"]), (True, True, "Open"))

    def test_a_piece_moved_into_a_source_makes_the_compiling_piece(self) -> None:
        key = self.board.add_source(Source("A book", "Book"), ALI)
        self.board.add_parts(key, ["One"], ALI)
        self.board.change("Q0", replace(ITEM, section=key), 0, ALI)
        self.assertEqual(sum(p["whole"] for p in self.parts(key)), 1)

    def test_a_group_with_parts_that_becomes_a_source_gets_the_compiling_piece(self) -> None:
        key = self.board.add_group("Lectures", ALI)
        for _ in range(2):
            self.board.add(replace(ITEM, section=key), ALI)
        self.board.change_source(key, Source("Lectures", "Videos"), ALI)
        self.assertEqual(sum(p["whole"] for p in self.parts(key)), 1)

    def test_the_whole_is_compiled_only_when_all_parts_are_indexed(self) -> None:
        key = self.board.add_source(Source("A book", "Book"), ALI, volumes=2)
        one, two, whole = (p["no"] for p in self.parts(key))
        for person in (ZAINAB, replace(ZAINAB, agent=True)):
            self.assertIn("waits for the other parts", self.refused(whole, "take", "", person))
        self.board.act(whole, "comment", "I can do this later", ZAINAB)  # read and comment at any time
        self.index(one)
        self.assertIn("waits", self.refused(whole, "take", "", ZAINAB))
        self.assertEqual(self.source(key)["state"]["status"], "progress")
        self.index(two)
        self.assertEqual(self.source(key)["state"], {"status": "progress", "checked": False, "parts": 2, "indexed": 2, "compiling": "open"})
        self.assertFalse(self.piece(whole)["waits"])
        self.board.act(whole, "take", "", replace(ZAINAB, agent=True))
        self.assertEqual(self.source(key)["state"]["compiling"], "taken")
        self.board.act(whole, "ready", "", ZAINAB)
        self.assertEqual((self.source(key)["state"]["status"], self.source(key)["state"]["checked"]), ("indexed", False))
        for no in (one, two, whole):
            self.check(no)
        self.assertTrue(self.source(key)["state"]["checked"])

    def test_a_part_added_later_holds_back_the_compiling_again(self) -> None:
        key = self.board.add_source(Source("A book", "Book"), ALI, volumes=2)
        one, two, whole = (p["no"] for p in self.parts(key))
        self.index(one)
        self.index(two)
        self.board.act(whole, "take", "", ZAINAB)
        self.board.add_parts(key, ["Volume 3"], ALI)
        self.assertIn("waits", self.refused(whole, "ready", "", ZAINAB))
        self.board.act(whole, "give_back", "", ZAINAB)
        self.assertTrue(self.piece(whole)["waits"])

    def test_the_compiling_piece_stays_with_its_source_and_goes_only_when_it_is_not_needed(self) -> None:
        key = self.board.add_source(Source("A book", "Book"), ALI, volumes=2)
        one, two, whole = (p["no"] for p in self.parts(key))
        with self.assertRaisesRegex(Refused, "stays with it"):
            self.board.change(whole, ITEM, self.piece(whole)["version"], ALI)
        with self.assertRaises(Refused):
            self.board.mark(whole, "remove", ALI)
        self.board.change(whole, replace(ITEM, section=key), self.piece(whole)["version"], ALI)
        self.assertTrue(self.piece(whole)["whole"])  # a change of the text keeps the mark
        self.board.mark(two, "remove", ALI)
        self.assertEqual(self.source(key)["state"]["parts"], 1)
        self.board.mark(whole, "remove", ALI)
        self.board.mark(two, "bring_back", ALI)
        self.assertEqual(sum(p["whole"] for p in self.parts(key)), 1)
        with self.assertRaisesRegex(Refused, "already"):
            self.board.mark(whole, "bring_back", ALI)

    def test_the_open_roadmap_has_the_sources_and_nothing_about_people(self) -> None:
        key = self.board.add_source(Source("A book", "Book", "A writer"), ALI, volumes=2)
        self.board.act(self.parts(key)[0]["no"], "take", "private note", HASAN)
        road = self.board.roadmap()
        group = next(g for g in road["groups"] if g["key"] == key)
        self.assertEqual((group["type"], group["author"], group["state"]["status"]), ("Book", "A writer", "progress"))
        for name in ("Ali", "Hasan", "private note"):
            self.assertNotIn(name, json.dumps(road))

    def test_the_guide_is_for_agents_and_not_in_the_open_roadmap(self) -> None:
        self.assertEqual(self.board.guide(), {})
        road = json.loads(self.roadmap.read_text(encoding="utf-8"))
        self.roadmap.write_text(json.dumps(road | {"guide": {"guide.md": "# The guide"}}), encoding="utf-8")
        self.assertEqual(self.board.guide(), {"guide.md": "# The guide"})
        self.assertNotIn("guide", self.board.roadmap())

    def test_a_board_from_before_sources_still_opens(self) -> None:
        database = self.roadmap.with_name("old.db")
        with sqlite3.connect(database) as db:
            db.execute("create table groups (id integer primary key, key text not null, title text not null, removed integer not null, email text not null, name text not null, agent integer not null, at text not null)")
            db.execute("insert into groups (key, title, removed, email, name, agent, at) values ('G1','Old group',0,'ali@example.com','Ali',0,'2026-12-30T06:00:00+00:00')")
        db.close()
        board = Board(self.roadmap, database)
        group = next(g for g in board.groups() if g["key"] == "G1")
        self.assertEqual((group["title"], group["type"], group["state"]), ("Old group", "", None))
        board.change_source("G1", Source("Old group", "Book"), ALI)
        self.assertEqual(Board(self.roadmap, database).groups()[-1]["type"], "Book")

    def test_listing_stays_quick_with_three_thousand_items(self) -> None:
        keys = [self.board.add_source(Source(f"Book {n}", "Book"), ALI) for n in range(25)]
        for key in keys:
            self.board.add_parts(key, numbered("Volume", 1, PARTS_AT_ONCE), ALI)
        started = time.monotonic()
        pieces, _ = self.board.view(ALI)
        self.board.roadmap()
        self.assertGreaterEqual(len(pieces), 3000)
        self.assertLess(time.monotonic() - started, 2)


if __name__ == "__main__":
    unittest.main()
