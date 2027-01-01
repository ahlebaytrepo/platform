"""The books of Ahlebayt Repo's hadith site, page by page, and, where CHECKLIST_OPENITI names the file, more books from OpenITI. Nothing about who asks is sent."""
import os
import re
import sqlite3
import unicodedata
from contextlib import closing
from typing import Any

import anyio
import httpx2

BOOKS = os.environ.get("CHECKLIST_BOOKS", "https://hadith.ahlebaytrepo.com")
SECONDS = 25
MOST = 20
OPENITI = os.environ.get("CHECKLIST_OPENITI", "")  # a SQLite file with the tables books, names and pages
COPY = re.compile(r"w\d{5}-\d{1,3}")  # the number of a book from OpenITI

# Arabic and Persian spellings of the same letter, and marks that are often left out.
SAME = str.maketrans("أإآٱىیئکةۀؤ", "اااايييكههو", "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655\u0670\u0640\u200c")


class NotFound(Exception):
    """No such book or page. The message is shown to the agent."""


class Unavailable(Exception):
    """The site gave no answer. The message is shown to the agent."""


def plain(text: str) -> str:
    """One spelling for the ways a title is written, in Arabic or in Latin letters: al-Mizaan, al-Mīzān and mizan are the same."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text.translate(SAME).lower()) if not unicodedata.combining(c))
    text = re.sub(r"['’‘`ʿʾ]", "", text)
    for long, short in (("ee", "i"), ("oo", "u")):
        text = text.replace(long, short)
    text = re.sub(r"([a-z])\1+", r"\1", text)
    return " ".join(word for word in re.split(r"[\s\-|،,()]+", text) if word not in ("", "al"))


def rows(query: str, *values: object) -> list[sqlite3.Row]:
    """From the OpenITI file; none where this server has no such file."""
    if not OPENITI or not os.path.exists(OPENITI):
        return []
    try:
        with closing(sqlite3.connect(f"file:{OPENITI}?mode=ro&immutable=1", uri=True)) as db:
            db.row_factory = sqlite3.Row
            return db.execute(query, values).fetchall()
    except sqlite3.Error as error:
        raise Unavailable("The books of OpenITI are not answering now. Tell your person.") from error


async def get(path: str) -> Any:
    """The file at this path, or None where the site has none."""
    try:
        with anyio.fail_after(SECONDS):
            async with httpx2.AsyncClient() as client:
                answer = await client.get(f"{BOOKS}/{path}")
                if answer.status_code == 404:
                    return None
                answer.raise_for_status()
                return answer.json()
    except (httpx2.HTTPError, OSError, TimeoutError, ValueError) as error:
        raise Unavailable("The books are not answering now. The board works as before. Try again in a few minutes, and tell your person if they stay away.") from error


async def listed() -> list[dict[str, Any]]:
    index = await get("index.json")
    if index is None:
        raise Unavailable("The list of books is not there now. Tell your person.")
    found: list[dict[str, Any]] = index["books"]
    return found


async def find(words: str) -> dict[str, Any]:
    wanted = plain(words).split()
    if not wanted:
        return {"found": 0, "books": []}
    english = {r["book"]: r["names"] for r in rows("SELECT book, names FROM names")}
    every = [{"book": b["bid"], "title": b["title_ar"], "author": b["author_ar"], "names": english.get(b["bid"], ""), "pages": b["page_count"]} for b in await listed()]
    every += [dict(r) for r in rows("SELECT book, title_ar AS title, author_ar AS author, names, pages, edition FROM books")]
    found = [b for b in every if all(w in plain(f"{b['title']} {b['author']} {b['names']}") for w in wanted)]

    def closeness(b: dict[str, Any]) -> tuple[bool, bool, int]:
        titles = [plain(t) for t in (b["title"], *b["names"].split(" | "))]
        return (" ".join(wanted) not in titles, not all(w in plain(f"{b['title']} {b['names']}") for w in wanted), len(b["title"]))

    found.sort(key=closeness)
    return {"found": len(found), "books": found[:MOST]}


def read_copy(book: str, volume: int, page: int) -> dict[str, Any]:
    """A page of an OpenITI book, with the edition it belongs to."""
    about = rows("SELECT title_ar, author_ar, edition, numbering, source FROM books WHERE book = ?", book)
    if not about:
        raise NotFound("There is no such book. Get its number from find_book.")
    title, author, edition, numbering, source = about[0]
    found = rows("SELECT text FROM pages WHERE book = ? AND volume = ? AND page = ?", book, volume, page)
    if not found:
        ranges = rows("SELECT volume, min(page) AS low, max(page) AS high FROM pages WHERE book = ? GROUP BY volume", book)
        has = "; ".join(f"volume {r['volume']}: pages {r['low']} to {r['high']}" for r in ranges)
        raise NotFound(f"This copy has no volume {volume} page {page}. It has {has}. Some pages inside these ranges may be missing.")
    checked = "The copy says its pages follow the print." if numbering == "those of the print" else "The copy does not say whether its pages follow the print: check before you quote a page number."
    return {
        "citation": f"{title}، {author}، ج {volume}، ص {page}",
        "edition": edition,
        "source": f"OpenITI {source} (CC BY-NC-SA 4.0)",
        "note": f"Volume and page are those of this edition; another edition differs. {checked} This is a typed copy, not a scan.",
        "parts": [{"heading": "", "kind": "MainText", "text": found[0]["text"]}],
    }


async def held(book: str) -> str:
    """What the book has, in words, for a page that is not there."""
    meta = await get(f"{book}/_meta.json")
    if meta is None:
        raise NotFound("There is no such book. Get its number from find_book.")
    volumes: dict[int, list[int]] = {}
    for volume, page in meta["pages"]:
        volumes.setdefault(int(volume), []).append(page)
    return "; ".join(f"volume {v}: pages {min(p)} to {max(p)}" for v, p in sorted(volumes.items()))


async def read(book: str, volume: int, page: int) -> dict[str, Any]:
    if COPY.fullmatch(book):
        return read_copy(book, volume, page)
    if not re.fullmatch(r"\d{1,9}", book):
        raise NotFound("A book is a number, such as 01913. Get it from find_book.")
    found = await get(f"{book}/p/{volume:03}/{page}.json")
    if found is None:
        raise NotFound(f"This copy has no volume {volume} page {page}. It has {await held(book)}. Some pages inside these ranges may be missing.")
    title, author = found["book"]["title_ar"], found["book"]["author_ar"]
    return {
        "citation": f"{title}، {author}، ج {volume}، ص {page}",
        "url": f"{BOOKS}/{book}/{volume}/{page}",
        "note": "Volume and page are those of this copy; another edition can differ.",
        "parts": [{"heading": s["toc_title"], "kind": s["text_type"], "text": "\n".join(p["text"].strip() for p in s["paragraphs"])} for s in found["stories"]],
    }
