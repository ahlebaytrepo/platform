"""Check a built site: links, text carried over whole, and words that must stay off it.

    uv run pages/check.py --content sample --site site
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

from bs4 import BeautifulSoup, Tag
from parts import words
from settings import Settings, load

BOARD = "/kalam/checklist/"  # the board is a service of its own, so its pages are not in the built site
LISTS = ("/library/", "/people/")  # a mark there is read by the list's own script, and shows one author or person


class Check:
    def __init__(self, site: Path, settings: Settings, book_page: str) -> None:
        self.site = site
        self.settings = settings
        self.book_page = BeautifulSoup(book_page, "html.parser")
        self.pages = {self.address(p): BeautifulSoup(p.read_text(encoding="utf-8"), "html.parser") for p in site.rglob("index.html")}
        self.ids = {address: {str(t["id"]) for t in soup.select("[id]")} for address, soup in self.pages.items()}
        self.ids["/contents/"] |= {"b" + b["id"] for b in self.read("contents/books.json")}

    def address(self, file: Path) -> str:
        return ("/" + str(file.parent.relative_to(self.site)).strip(".") + "/").replace("//", "/")

    def read(self, name: str) -> list[dict[str, str]]:
        found: list[dict[str, str]] = json.loads((self.site / name).read_text(encoding="utf-8"))
        return found

    @functools.cached_property
    def library(self) -> tuple[set[str], set[str]]:
        data = json.loads((self.site / "library/books.json").read_text(encoding="utf-8"))
        return set(data["ids"]), {i for work in data["works"] for i in work[13]}

    @functools.cached_property
    def people(self) -> set[str]:
        return {row[10] for row in json.loads((self.site / "people/people.json").read_text(encoding="utf-8"))} - {""}

    def listed(self, path: str, mark: str) -> bool:
        """Whether the Library or the People list can open this mark."""
        if path == "/people/":
            return mark in self.people
        ids, works = self.library
        return mark in ids or all(i in works for i in mark.split(","))

    def link(self, address: str, link: str) -> str:
        """What is wrong with a link, or nothing."""
        if re.match(r"https?:|mailto:", link):
            return ""
        path, _, mark = link.partition("#")
        path = path.partition("?")[0] or address
        if path.startswith(BOARD) or (path in LISTS and path in self.pages and mark and self.listed(path, mark)):
            return ""
        if path in self.pages:
            return f"{address}: no place {link}" if mark and unquote(mark) not in self.ids[path] else ""
        return "" if (self.site / path.lstrip("/")).is_file() else f"{address}: broken link {link}"

    def links(self) -> Iterator[str]:
        for address, soup in self.pages.items():
            for tag in soup.select("[href], [src]"):
                yield self.link(address, str(tag.get("href") or tag.get("src")))
        for item in self.read("search.json"):
            yield self.link("search", item["u"])

    def frames(self) -> Iterator[str]:
        """The same menu on every page, one main heading, no id twice, and no private word."""
        menu = menu_of(self.pages["/"])
        for address, soup in self.pages.items():
            if menu_of(soup) != menu or len(menu) < 2:
                yield f"{address}: a different menu"
            if address != "/contents/" and len(soup.select("h1")) != 1:  # the contents page writes its heading by script
                yield f"{address}: {len(soup.select('h1'))} main headings"
            twice = [i for i, n in Counter(str(t["id"]) for t in soup.select("[id]")).items() if n > 1]
            if twice:
                yield f"{address}: repeated ids {twice}"
            yield self.private(address, str(soup))

    def private(self, address: str, page: str) -> str:
        for name in self.settings.allowed_names:
            page = page.replace(name, "")
        found = re.search(self.settings.private_words, page) if self.settings.private_words else None
        return f"{address}: private or outside word {found[0]!r}" if found else ""

    def downloads(self) -> Iterator[str]:
        """The same PDFs on the page of downloads, the Key books and the chapters, and each of them a PDF."""
        given = files_of(self.pages["/downloads/"])
        for part in ("/key-books/", "/chapters/"):
            seen = set().union(*(files_of(soup) for address, soup in self.pages.items() if address.startswith(part)))
            if seen != given:
                yield f"{part}: downloads differ {sorted(seen ^ given)[:3]}"
        for link in given:
            with (self.site / link.lstrip("/")).open("rb") as file:
                if file.read(5) != b"%PDF-":
                    yield f"not a PDF: {link}"

    def texts(self) -> Iterator[str]:
        """Every paragraph of the book page is on the site, and every entry is whole in its chapter and in the Key books."""
        flat = {address: words(soup) for address, soup in self.pages.items()}
        everything = "\n".join(flat.values())
        chapters = [text for address, text in flat.items() if address.startswith("/chapters/")]
        for card in self.book_page.select(".entries > article, .names tbody tr, .view, .sites article, .chapter > .prose"):
            for part in card.select("p:not(.marks), td, li"):
                if words(part) not in everything:
                    yield f"text lost: {words(part)[:90]}"
        for card in self.book_page.select(".entries > article"):
            title = words(card.h4) if card.h4 else ""
            parts = [words(part) for part in card.select("p:not(.marks)")]
            if not all(any(text in chapter for chapter in chapters) for text in parts):
                yield f"cut short in its chapter: {title}"
            if not all(text in flat["/key-books/"] for text in parts):
                yield f"cut short in key books: {title}"

    def problems(self) -> list[str]:
        return [found for part in (self.links, self.frames, self.downloads, self.texts) for found in part() if found]


def menu_of(soup: BeautifulSoup) -> list[tuple[str, str]]:
    return [(str(a["href"]), a.get_text()) for a in soup.select(".bar a")]


def files_of(soup: Tag) -> set[str]:
    return {str(a["href"]) for a in soup.select(".get a")}


def main() -> None:
    ask = argparse.ArgumentParser(description="Check a built site.")
    ask.add_argument("--content", type=Path, required=True)
    ask.add_argument("--site", type=Path, required=True)
    given = ask.parse_args()
    check = Check(given.site, load(given.content), (given.content / "book-page.html").read_text(encoding="utf-8"))
    bad = check.problems()
    print(len(check.pages), "pages checked")
    print("\n".join(bad[:40]) if bad else "all checks passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
