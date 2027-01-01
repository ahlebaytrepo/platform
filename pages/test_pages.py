"""The page builder on the made-up sample: what it makes, and what it refuses."""
import datetime
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from books import Books
from build import build
from check import Check
from downloads import load_downloads
from frame import Pages
from parts import short_text, slug
from settings import load

SAMPLE = Path(__file__).resolve().parent.parent / "sample"
DAY = datetime.date(2027, 1, 1)


class SampleSite(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.content, self.out = Path(folder.name) / "content", Path(folder.name) / "site"
        shutil.copytree(SAMPLE, self.content)

    def change(self, name: str, old: str, new: str) -> None:
        file = self.content / name
        text = file.read_text(encoding="utf-8")
        self.assertIn(old, text)
        file.write_text(text.replace(old, new), encoding="utf-8")

    def page(self, address: str) -> str:
        return (self.out / address / "index.html").read_text(encoding="utf-8")

    def problems(self) -> list[str]:
        return Check(self.out, load(self.content), (self.content / "book-page.html").read_text(encoding="utf-8")).problems()


class WhatItMakes(SampleSite):
    def setUp(self) -> None:
        super().setUp()
        build(self.content, self.out, DAY)

    def test_the_sample_passes_every_check(self) -> None:
        self.assertEqual(self.problems(), [])

    def test_the_name_menu_and_address_come_from_the_settings(self) -> None:
        page = self.page("about")
        for text in ("About this site | Sample Library", 'href="https://sample.example/about/"', '<a href="/about/" aria-current=page>About</a>'):
            self.assertIn(text, page)

    def test_the_key_books_page_gets_the_style_and_script_of_this_repository(self) -> None:
        page = self.page("key-books")
        self.assertNotIn("goes here", page)
        for text in (".entries article{", "addEventListener('input',run)"):
            self.assertIn(text, page)

    def test_a_title_opens_the_book_and_the_link_below_it_the_article(self) -> None:
        page = self.page("chapters/first")
        self.assertIn('<a href="https://library.example/1">Sample Book of Lamps</a>', page)
        self.assertIn('<a href="/articles/lamps/">Read the full overview</a>', page)

    def test_an_article_gets_the_script_that_opens_its_pictures_larger(self) -> None:
        self.assertIn('<script src="/article.js', self.page("articles/lamps"))
        self.assertTrue((self.out / "article.js").exists())

    def test_the_progress_marks_stay_off_the_site(self) -> None:
        self.assertNotIn('class="marks"', self.page("key-books") + self.page("chapters/first"))

    def test_the_search_holds_sections_cards_and_listed_books(self) -> None:
        names = {b["t"] for b in json.loads((self.out / "search.json").read_text(encoding="utf-8"))}
        self.assertLessEqual({"First chapter", "Bakri", "Sample Book of Lamps", "Sample Lost Book"}, names)

    def test_the_contents_page_has_no_gap_left(self) -> None:
        page = self.page("contents")
        self.assertNotIn("{{", page)
        self.assertIn("const SITE='https://library.example'", page)

    def test_the_status_page_counts_the_books_and_gives_the_day(self) -> None:
        page = self.page("status")
        self.assertIn("holds 3 of the 5 books listed", page)
        self.assertIn("1 January 2027", page)


class WhatTheCheckFinds(SampleSite):
    def found(self, file: str, old: str, new: str) -> str:
        build(self.content, self.out, DAY)
        page = self.out / file
        text = page.read_text(encoding="utf-8")
        self.assertIn(old, text)
        page.write_text(text.replace(old, new, 1), encoding="utf-8")
        return "\n".join(self.problems())

    def test_a_broken_link(self) -> None:
        self.assertIn("broken link /nowhere/", self.found("about/index.html", "<h2>", '<a href="/nowhere/">x</a><h2>'))

    def test_a_private_word(self) -> None:
        self.assertIn("private or outside word 'localhost'", self.found("about/index.html", "made-up", "localhost"))

    def test_a_text_that_was_lost(self) -> None:
        self.assertIn("cut short in its chapter: Sample Book of Rivers", self.found("chapters/first/index.html", "Made-up chapters on water.", ""))

    def test_an_id_given_twice(self) -> None:
        self.assertIn("repeated ids ['a']", self.found("about/index.html", "<h2>", '<i id="a"></i><i id="a"></i><h2>'))

    def test_a_file_that_is_no_pdf(self) -> None:
        build(self.content, self.out, DAY)
        (self.content / "files/sample-book-of-rivers.pdf").write_bytes(b"<html>")
        self.assertIn("not a PDF: /files/sample-book-of-rivers.pdf", self.problems())


class WhatItRefuses(SampleSite):
    def refused(self) -> str:
        with self.assertRaises(SystemExit) as caught:
            build(self.content, self.out, DAY)
        return str(caught.exception)

    def test_an_address_given_out_before_may_not_vanish(self) -> None:
        self.change("addresses.json", '"/about/"', '"/about/", "/old-page/"')
        self.assertIn("/old-page/", self.refused())
        build(self.content, self.out, DAY, drop=True)

    def test_a_download_whose_file_changed(self) -> None:
        with (self.content / "files/sample-book-of-rivers.pdf").open("ab") as file:
            file.write(b"x")
        self.assertIn("the file has changed", self.refused())

    def test_a_download_with_no_entry(self) -> None:
        self.change("downloads.csv", "Sample Book of Rivers", "Sample Book of Seas")
        self.assertIn("downloads with no entry", self.refused())

    def test_a_link_to_a_place_that_is_not_there(self) -> None:
        self.change("book-page.html", '"#first-shia"', '"#third"')
        self.assertIn("no page for the link #third", self.refused())

    def test_a_setting_that_is_missing_or_unknown(self) -> None:
        self.change("site.json", '"host"', '"hots"')
        self.assertIn("missing ['host'], unknown ['hots']", self.refused())

    def test_a_folder_that_is_not_a_site_is_left_alone(self) -> None:
        self.out.mkdir()
        (self.out / "letter.txt").write_text("keep", encoding="utf-8")
        self.assertIn("left alone", self.refused())
        self.assertTrue((self.out / "letter.txt").exists())


class SmallParts(unittest.TestCase):
    def test_slug(self) -> None:
        self.assertEqual(slug("Al-Kaafi (vol. 2)"), "al-kaafi-vol-2")

    def test_a_short_text_ends_at_a_sentence_or_a_word(self) -> None:
        first = "This first sentence is long enough to stand on its own here."
        self.assertEqual(short_text(first + " And this one is cut off somewhere.", 70), first)
        self.assertEqual(short_text("one two three four", 9), "one two …")

    def test_only_the_older_address_of_the_contents_is_changed(self) -> None:
        pages = Pages(load(SAMPLE))
        books = Books((SAMPLE / "book-page.html").read_text(encoding="utf-8"), pages, load_downloads(SAMPLE))
        self.assertEqual(books.at_contents("https://library.example/1"), "https://library.example/1")


if __name__ == "__main__":
    unittest.main()
