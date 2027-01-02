"""The books of Ahlebayt Repo's hadith site, page by page, and, where CHECKLIST_OPENITI names the file, more books from OpenITI. Nothing about who asks is sent."""
import json
import os
import re
import sqlite3
import subprocess
import threading
import unicodedata
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any

import anyio
import httpx2

BOOKS = os.environ.get("CHECKLIST_BOOKS", "https://hadith.ahlebaytrepo.com")
SECONDS = 25
MOST = 20
OPENITI = os.environ.get("CHECKLIST_OPENITI", "")  # a SQLite file with the tables books, names and pages
NUMBER = re.compile(r"\d{1,9}|w\d{5}-\d{1,3}")
# One file a book, one line a paragraph: "volume:page:text", the text folded by SAME. Made by book_texts.py.
TEXTS = os.environ.get("CHECKLIST_TEXTS", "")
GREP_SECONDS = 20
GREP_MOST = 5000  # matching lines counted; past this the pattern is too wide
AROUND = 100  # letters shown on each side of a match
greps = anyio.CapacityLimiter(2)  # searches at a time; the others wait without holding a thread
GREP_WAITING = 4  # more than this and the next is told to come back

# Arabic and Persian spellings of the same letter, and marks that are often left out.
SAME = str.maketrans("أإآٱىیئکةۀؤ", "اااايييكههو", "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655\u0670\u0640\u200b\u200c\u200d\u200e\u200f\ufeff" + "".join(map(chr, range(0x06D6, 0x06EE))))


# Some copies type the "and" before a word with a space after it (و لا), others without (ولا): a search finds both.
AND = re.compile(r"(?<![ء-ي\[^\\])و ?(?=[ء-ي])")


def for_rg(pattern: str) -> str:
    return AND.sub("و ?", pattern.translate(SAME))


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
    """A page of a book from the board's own file (OpenITI, or a dictionary of Noor), with its edition."""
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
    noor = source == "Noor"
    note = f"Volume and page are those of this edition; another edition differs. {checked} This is a typed copy, not a scan."
    if noor:
        note = "Volume and page are those of Noor's copy; the edition is not recorded, so say so when you cite. This is a typed copy, not a scan."
    return {
        "citation": f"{title}، {author}، ج {volume}، ص {page}",
        "edition": edition,
        "source": "Noor" if noor else f"OpenITI {source} (CC BY-NC-SA 4.0)",
        "note": note,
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
    if rows("SELECT 1 FROM books WHERE book = ?", book):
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


class BadPattern(Exception):
    """The pattern cannot be searched. The message is shown to the agent."""


def matches(pattern: str, files: list[Path]) -> tuple[list[tuple[str, int, int, str]], bool]:
    """(book, volume, page, the words around) for each matching line, and whether there were more than we count."""
    # One thread, so that results stream to us and rg does not hold a whole file of them in memory.
    command = ["rg", "--json", "--threads", "1", "--ignore-case", "--no-config", "--regexp", for_rg(pattern), "--", *map(str, files)]
    found: list[tuple[str, int, int, str]] = []
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as run:  # noqa: S603 (no shell; the pattern follows --regexp and the paths are checked)
        late = threading.Event()
        def stop() -> None:
            late.set()
            run.kill()

        timer = threading.Timer(GREP_SECONDS, stop)
        timer.start()
        try:
            if run.stdout is None or run.stderr is None:
                raise Unavailable("ripgrep did not start. Tell your person.")
            for raw in run.stdout:
                message = json.loads(raw)
                if message["type"] != "match":
                    continue
                data = message["data"]
                line = data["lines"]["text"].encode()
                volume, page, _ = line.split(b":", 2)
                start, end = data["submatches"][0]["start"], data["submatches"][0]["end"]
                head = len(volume) + len(page) + 2
                before = line[head:start].decode(errors="ignore")[-AROUND:]
                after = line[end:].decode(errors="ignore")[:AROUND]
                found.append((Path(data["path"]["text"]).stem, int(volume), int(page), f"{before}{line[start:end].decode(errors='ignore')[:3 * AROUND]}{after}".strip()))
                if len(found) >= GREP_MOST:
                    run.kill()
                    return found, True
            errors = run.stderr.read().decode(errors="replace")
        finally:
            timer.cancel()
    if late.is_set():
        raise BadPattern("This search took too long. Use a narrower pattern, or name the books.")
    if run.returncode == 2 and not found:
        raise BadPattern(f"ripgrep did not accept the pattern: {errors[:300]}")
    if run.returncode not in (0, 1, 2):  # it stopped part way, as it can on a wide pattern: what it found is not all there is
        raise BadPattern("This search stopped before the end. Use a narrower pattern, with shorter gaps, or name the books.")
    return found, False


async def titles() -> dict[str, str]:
    known = {r["book"]: r["title_ar"] for r in rows("SELECT book, title_ar FROM books")}
    return known | {b["bid"]: b["title_ar"] for b in await listed()}


async def grep(pattern: str, numbers: list[str], limit: int, start: int) -> dict[str, Any]:
    folder = Path(TEXTS)
    if not TEXTS or not folder.is_dir():
        raise Unavailable("Searching inside the books is not set up on this server. Tell your person.")
    if any(not NUMBER.fullmatch(n) for n in numbers):
        raise NotFound("A book is a number from find_book.")
    files = [folder / f"{n}.txt" for n in numbers] or [folder]
    if missing := [f.stem for f in files if not f.exists()]:
        raise NotFound(f"There is no text of {', '.join(missing)}. Get the number from find_book.")
    if len(pattern.translate(SAME)) < 2:
        raise BadPattern("Give at least two letters; vowel marks do not count.")
    if greps.statistics().tasks_waiting >= GREP_WAITING:
        raise Unavailable("Many searches are running now. Try again in a minute.")
    found, more = await anyio.to_thread.run_sync(matches, pattern, files, limiter=greps)
    found.sort(key=lambda m: m[:3])
    names = await titles()
    each = Counter(m[0] for m in found)
    return {
        "matching_lines": f"more than {GREP_MOST}; narrow the pattern or name the books" if more else len(found),
        "books": [{"book": b, "title": names.get(b, ""), "lines": n} for b, n in each.most_common(30)],
        "books_with_matches": len(each),
        "matches": [{"book": b, "title": names.get(b, ""), "volume": v, "page": p, "text": t} for b, v, p, t in found[start:start + limit]],
        "note": "Vowel marks are removed and letters typed two ways are made one, so do not quote from here: read the page with read_page.",
    }
