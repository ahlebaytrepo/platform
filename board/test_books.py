"""Finding a book and reading its page, without a server."""
import asyncio
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from typing import Any
from unittest.mock import patch

import books

PAGE = {"book": {"title_ar": "مجمع البيان", "author_ar": "طبرسی"}, "stories": [{"toc_title": "المعنى", "text_type": "MainText", "paragraphs": [{"text": " نص "}]}]}
FILES: dict[str, Any] = {
    "index.json": {"books": [{"bid": "2", "title_ar": "جوامع مجمع البيان", "author_ar": "طبرسی", "page_count": 1}, {"bid": "01913", "title_ar": "مجمع البيان", "author_ar": "طبرسی، فضل", "page_count": 9}]},
    "01913/_meta.json": {"pages": [["007", 1], ["007", 400]]},
    "01913/p/007/71.json": PAGE,
}


async def get(path: str) -> Any:
    return FILES.get(path)


@patch.object(books, "get", get)
class Books(unittest.TestCase):
    def test_the_title_is_found_in_either_spelling_and_comes_first(self) -> None:
        self.assertEqual([b["book"] for b in asyncio.run(books.find("مَجمع البيان طبرسي"))["books"]], ["01913", "2"])

    def test_a_page_with_its_citation(self) -> None:
        page = asyncio.run(books.read("01913", 7, 71))
        self.assertEqual((page["url"], page["parts"][0]["text"]), (f"{books.BOOKS}/01913/7/71", "نص"))

    def test_a_missing_page_says_what_there_is(self) -> None:
        with self.assertRaisesRegex(books.NotFound, "volume 7: pages 1 to 400"):
            asyncio.run(books.read("01913", 7, 9999))

    def test_only_a_number_is_a_book(self) -> None:
        with self.assertRaises(books.NotFound):
            asyncio.run(books.read("../x", 1, 1))

    @unittest.skipUnless(shutil.which("rg"), "needs ripgrep")
    def test_grep_ignores_vowel_marks_and_says_where(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "01913.txt").write_text("7:71:و في هذا دلالة على فساد التقليد\n7:72:شيء آخر\n", encoding="utf-8")
            with patch.object(books, "TEXTS", folder):
                found = asyncio.run(books.grep("فَسَاد.{0,3}التقليد", [], 10, 0))
                self.assertEqual((found["matching_lines"], found["matches"][0]["page"], found["books"][0]["title"]), (1, 71, "مجمع البيان"))
                self.assertEqual(asyncio.run(books.grep("فساد", ["01913"], 10, 0))["matching_lines"], 1)
                with self.assertRaises(books.BadPattern):
                    asyncio.run(books.grep("(", [], 10, 0))
                with self.assertRaises(books.NotFound):
                    asyncio.run(books.grep("فساد", ["../etc"], 10, 0))

    def test_a_search_that_stops_part_way_is_not_taken_as_nothing_found(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder, "rg")
            fake.write_text("#!/bin/sh\nexit 101\n", encoding="utf-8")
            fake.chmod(0o755)
            with patch.dict("os.environ", {"PATH": folder}), self.assertRaisesRegex(books.BadPattern, "before the end"):
                books.matches("ab", [Path(folder)])

    @unittest.skipUnless(shutil.which("rg"), "needs ripgrep")
    def test_grep_finds_and_with_or_without_a_space(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "01913.txt").write_text("1:1:لا جبر ولا تفويض\n1:2:لا جبر و لا تفويض\n1:3:وجد\n", encoding="utf-8")
            for pattern in ("لا جبر ولا تفويض", "لا جبر و لا تفويض", "جبر.{0,3}ولا", "(ولا|xx) تفويض"):
                self.assertEqual(len(books.matches(pattern, [Path(folder)])[0]), 2, pattern)
            self.assertEqual(len(books.matches("[^و]جد|^1:3:وجد", [Path(folder)])[0]), 1)

    def test_openiti_books_are_found_by_english_name_and_name_their_edition(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "pages.db")
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE books (book, title_ar, author_ar, names, edition, numbering, source, pages)")
                db.execute("CREATE TABLE names (book, names)")
                db.execute("CREATE TABLE pages (book, volume, page, text)")
                db.execute("INSERT INTO books VALUES ('w00001-1', 'تفسير الميزان', 'الطباطبائي', 'Al-Mizaan | Tafsir Mizan', 'publisher: X', 'not recorded', 'src', 1)")
                db.execute("INSERT INTO names VALUES ('01913', 'Majma al-Bayaan')")
                db.execute("INSERT INTO pages VALUES ('w00001-1', 7, 71, 'نص')")
            with patch.object(books, "OPENITI", str(path)):
                for words, book in (("al-Mizan", "w00001-1"), ("Mīzān", "w00001-1"), ("majma al bayan", "01913")):
                    self.assertEqual(asyncio.run(books.find(words))["books"][0]["book"], book, words)
                page = asyncio.run(books.read("w00001-1", 7, 71))
                self.assertEqual((page["edition"], page["parts"][0]["text"]), ("publisher: X", "نص"))
                with self.assertRaisesRegex(books.NotFound, "volume 7: pages 71 to 71"):
                    asyncio.run(books.read("w00001-1", 7, 1))
