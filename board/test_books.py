"""Finding a book and reading its page, without a server."""
import asyncio
import unittest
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
