"""The PDFs a site offers: downloads.csv in the content folder, and the files themselves in files/."""
from __future__ import annotations

import csv
import html
from pathlib import Path

from bs4 import BeautifulSoup
from parts import title_cell, title_of

Downloads = dict[str, list[dict[str, str]]]  # title of the book: its volumes


def load_downloads(content: Path) -> Downloads:
    """The PDFs by title of the book; stops if a file is not the one that was listed."""
    found: Downloads = {}
    with (content / "downloads.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if (content / "files" / row["file"]).stat().st_size != int(row["bytes"]):
                raise SystemExit(f"the file has changed: {row['file']}")
            found.setdefault(row["title"], []).append(row)
    return found


def megabytes(files: list[dict[str, str]]) -> str:
    return f"{max(1, round(sum(int(f['bytes']) for f in files) / 1e6)):,} MB"


def download(files: list[dict[str, str]]) -> str:
    """The download line of one book: a link, or a list of volumes that opens."""
    about = html.escape(f"{files[0]['edition']}. {files[0]['note']}".strip(), quote=False)
    if len(files) == 1:
        return f'<div class="get"><b><a href="/files/{files[0]["file"]}" download>Download the PDF</a></b> ({megabytes(files)}, {int(files[0]["pages"]):,} pages)<small>{about}</small></div>'
    volumes = "".join(f'<li><a href="/files/{f["file"]}" download>Volume {f["volume"]}</a> ({megabytes([f])})</li>' for f in files)
    return f'<details class="get"><summary>Download the PDFs: {len(files)} volumes, {megabytes(files)}</summary><small>{about}</small><ul>{volumes}</ul></details>'


def add_downloads(soup: BeautifulSoup, downloads: Downloads) -> set[str]:
    """Put the download line on every entry that has one; gives back the titles found."""
    found = set()
    for entry in soup.select(".entries > article, .names tbody tr"):
        cell = entry.select_one("td")
        title = title_cell(cell) if cell else title_of(entry)
        if title not in downloads:
            continue
        line = BeautifulSoup(download(downloads[title]), "html.parser")
        found.add(title)
        if cell:
            entry.find_all("td")[-1].append(line)
        else:
            last = entry.find_all("p", recursive=False)[-1]
            if "facts" in str(last.get("class")):  # above "Checked in"
                last.insert_before(line)
            else:
                last.insert_after(line)
    return found
