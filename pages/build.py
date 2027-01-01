"""Build the site, many small pages, from a content folder.

    uv run pages/build.py --content sample --out site

The text comes from the content folder and this code adds only the frame, the lists and the search.
What the folder holds is told in pages/README.md.
"""
from __future__ import annotations

import argparse
import datetime
import html
import json
import shutil
from pathlib import Path

from books import Books
from downloads import Downloads, download, load_downloads
from frame import SOURCE, Pages, bar_style, head
from settings import load

ICON = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="6" fill="#7c1f33"/><path d="M8 8h7a3 3 0 0 1 3 3v14a3 3 0 0 0-3-3H8zM25 8h-4a3 3 0 0 0-3 3v14a3 3 0 0 1 3-3h4z" fill="#fff"/></svg>'


def downloads_page(pages: Pages, downloads: Downloads) -> None:
    lines = "".join(f"<section><h2>{html.escape(title, quote=False)}</h2>{download(files)}</section>" for title, files in sorted(downloads.items(), key=lambda x: x[0].removeprefix("Al-")))
    about = "Old prints, and editions whose publishers allow sharing. Each is a copy kept in this collection."
    pages.write("/downloads/", "Books to download", about, head("Books to download", "", f"<p>{about}</p><p>{len(downloads)} books</p>") + f'<main class="page downloads">{lines}</main>')


def status_page(pages: Pages, books: Books, content: Path, today: datetime.date) -> None:
    """How far the work has come, with the books still to do. The counts come with the content; the drawing is in status.js."""
    found = json.loads((content / "status.json").read_text(encoding="utf-8"))
    held = [r for r in found["rows"] if r[5][0] == "1"]
    read = sum(r[5][3] == "1" for r in held)
    found["links"] = [next(str(x["u"]) for x in books.search if x["t"] == r[0] and str(x["by"]).startswith(r[1])) for r in found["rows"]]  # a few books share a title
    lead = f'This collection holds {len(held)} of the {len(found["rows"])} books listed. The preface has been read in {read} of those {len(held)}.'
    picks = '<div class="picks"><div id="which" role="group" aria-label="Which books"></div><div id="school" role="group" aria-label="School"></div></div>'
    body = f"""<header class="cover"><h1>How far the work has come</h1><p id="lead">{lead}</p></header>
<main class="wrap status">{picks}
<h2>Steps for each book</h2><p>Choose a step to see it by chapter, with the books still to do.</p><div id="steps"></div>
<section id="one" aria-live="polite"><h2 id="name"></h2><p id="means"></p><div class="two"><div><h3>By chapter</h3><div id="chapters"></div></div>
<div><h3 id="count"></h3><label for="find">Search these books</label><input id="find" type="search" placeholder="Title or author"><ul id="left"></ul></div></div></section>
<p class="facts">Counted from the book list on {today.day} {today:%B %Y}. A key book is one rated High or Very high. Copies of the Holy Quran and its translations are not counted here.</p></main>
<script type="application/json" id="data">{json.dumps(found, ensure_ascii=False).replace("<", chr(92) + "u003c")}</script>"""
    pages.write("/status/", "How far the work has come", lead, body, "status.js")


def text_pages(pages: Pages, content: Path) -> None:
    about = (content / "about.html").read_text(encoding="utf-8")
    pages.write("/about/", "About this site", "How this list of books was made, what the ratings mean, and what was written with the help of AI.", head("About this site") + f'<main class="page">{about}</main>')
    sources = (content / "sources.html").read_text(encoding="utf-8")
    pages.write("/sources/", "Where the books and texts came from", "The libraries this collection was put together from, what was taken from each, and what each one says about using its material.", head("Where the books and texts came from") + f'<main class="page sources">{sources}</main>')
    pages.write("/404/", "Page not found", "This page does not exist.", head("Page not found") + '<main class="page"><p>This page does not exist, or its address has changed. <a href="/">Go to the front page</a> and search for the book.</p></main>')


def keep_addresses(pages: Pages, file: Path, drop: bool) -> None:
    """addresses.json has every address given out so far: none may vanish unnoticed."""
    known = set(json.loads(file.read_text(encoding="utf-8"))) if file.exists() else set()
    lost = sorted(known - set(pages.made))
    if lost and not drop:
        raise SystemExit(f"these addresses would vanish: {lost}")
    file.write_text(json.dumps(sorted(pages.made), indent=1) + "\n", encoding="utf-8")


def contents_page(pages: Pages, content: Path, out: Path) -> None:
    """The contents lists: one page with its own style, and a data file for each book."""
    shutil.copytree(content / "contents", out / "contents")
    page = (SOURCE / "contents.html").read_text(encoding="utf-8")
    for mark, text in (("BAR_STYLE", bar_style()), ("BAR", pages.bar("/contents/")), ("NAME", pages.settings.name), ("LIBRARY", pages.settings.library)):
        page = page.replace("{{" + mark + "}}", text)
    (out / "contents" / "index.html").write_text(page, encoding="utf-8")


def save(pages: Pages, books: Books, content: Path, out: Path) -> None:
    """Write the whole site into a new folder."""
    if out.exists():
        if not (out / "search.json").exists():
            raise SystemExit(f"{out} is not a site made by this script, so it is left alone")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for address, page in pages.made.items():
        folder = out / address.strip("/")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text(page, encoding="utf-8")
    (out / "files").symlink_to((content / "files").resolve())  # only for looking at the site here; a server keeps the files apart
    shutil.copytree(SOURCE / "fonts", out / "fonts")
    if (content / "images").exists():
        shutil.copytree(content / "images", out / "images")
    for name in ("style.css", "search.js", "filter.js", "status.js", "article.js"):
        shutil.copy(SOURCE / name, out / name)
    (out / "icon.svg").write_text(ICON, encoding="utf-8")
    (out / "search.json").write_text(json.dumps(books.search, ensure_ascii=False), encoding="utf-8")
    contents_page(pages, content, out)


def build(content: Path, out: Path, today: datetime.date, drop: bool = False) -> str:
    """Make the site, and say in a line what was made."""
    pages, downloads = Pages(load(content)), load_downloads(content)
    books = Books((content / "book-page.html").read_text(encoding="utf-8"), pages, downloads)
    books.make()
    downloads_page(pages, downloads)
    status_page(pages, books, content, today)
    text_pages(pages, content)
    keep_addresses(pages, content / "addresses.json", drop)
    save(pages, books, content, out)
    return f"{len(pages.made)} pages, {len(books.cards)} books with a card, {sum('part' not in b for b in books.search)} in the search"


def main() -> None:
    ask = argparse.ArgumentParser(description="Build the site from a content folder.")
    ask.add_argument("--content", type=Path, required=True)
    ask.add_argument("--out", type=Path, required=True)
    ask.add_argument("--drop", action="store_true", help="allow addresses given out before to vanish")
    given = ask.parse_args()
    print(build(given.content, given.out, datetime.date.today(), given.drop))


if __name__ == "__main__":
    main()
