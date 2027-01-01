"""The books of Ahlebayt Repo's hadith site, page by page. Its files are public; nothing about who asks is sent."""
import os
import re
from typing import Any

import anyio
import httpx2

BOOKS = os.environ.get("CHECKLIST_BOOKS", "https://hadith.ahlebaytrepo.com")
SECONDS = 25
MOST = 20

# Arabic and Persian spellings of the same letter, and marks that are often left out.
SAME = str.maketrans("أإآٱىیئکةۀؤ", "اااايييكههو", "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655\u0670\u0640\u200c")


class NotFound(Exception):
    """No such book or page. The message is shown to the agent."""


class Unavailable(Exception):
    """The site gave no answer. The message is shown to the agent."""


def plain(text: str) -> str:
    return " ".join(text.translate(SAME).split())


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
    found = [b for b in await listed() if all(w in plain(f"{b['title_ar']} {b['author_ar']}") for w in wanted)]
    found.sort(key=lambda b: (plain(b["title_ar"]) != " ".join(wanted), len(b["title_ar"])))
    return {"found": len(found), "books": [{"book": b["bid"], "title": b["title_ar"], "author": b["author_ar"], "pages": b["page_count"]} for b in found[:MOST]]}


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
