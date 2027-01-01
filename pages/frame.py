"""The frame around every page: its head, the menu at the top and the line at the foot."""
from __future__ import annotations

import hashlib
import html
import re
from pathlib import Path

from parts import short_text
from settings import Settings

SOURCE = Path(__file__).resolve().parent / "src"
FONTS = "/fonts/fonts.css"


def latest(name: str) -> str:
    """The file's address with a mark that changes when the file does, since browsers keep the old copy for hours."""
    return f"/{name}?v={hashlib.sha256((SOURCE / name).read_bytes()).hexdigest()[:10]}"


def head(title: str, crumb: str = "", under: str = "") -> str:
    return f'<header class="head">{f"<p class=crumb>{crumb}</p>" if crumb else ""}<h1>{title}</h1>{under}</header>'


def strip(title: str, form: str, asks: str) -> str:
    """The search, in a strip that stays at the top of the screen. It belongs to the form lower down, where the results begin."""
    link = f'<a href="#">{title}</a>' if title else ""
    return f'<div class="strip">{link}<input id="q" name="q" type="search" form="{form}" autocomplete="off" aria-label="{asks}" placeholder="{asks}"></div>'


def style_lines(start: str) -> str:
    """The rules of style.css that begin with these letters, for the pages that carry their own styles."""
    return "\n".join(re.findall(rf"^\.{start}.*$", (SOURCE / "style.css").read_text(encoding="utf-8"), flags=re.M))


def bar_style() -> str:
    return style_lines("bar").replace("var(--on)", "#fff")


class Pages:
    """Every page of the site by its address, each in the same frame."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.made: dict[str, str] = {}

    def bar(self, address: str) -> str:
        """The menu at the top of every page, with the page we are on marked."""
        menu = "".join(f'<a href="{to}"{" aria-current=page" if to == address else ""}>{name}</a>' for to, name in self.settings.menu)
        return f'<div class="bar"><div><a class="home" href="/">{self.settings.name}</a><nav aria-label="Site">{menu}</nav></div></div>'

    def write(self, address: str, title: str, about: str, body: str, script: str = "") -> None:
        """Keep one page, under its address; two pages may not share one."""
        if address in self.made:
            raise SystemExit(f"two pages at {address}")
        full = title if address == "/" else f"{title} | {self.settings.name}"
        self.made[address] = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(full, quote=False)}</title>
<meta name="description" content="{html.escape(short_text(about, 200))}">
<link rel="canonical" href="{self.settings.host}{address}">
<link rel="icon" href="/icon.svg">
<link rel="stylesheet" href="{FONTS}">
<link rel="stylesheet" href="{latest("style.css")}">
</head>
<body>
{self.bar(address)}
{body}
<footer class="foot"><a href="/about/">How this list was made, and what the ratings mean</a></footer>
{f'<script src="{latest(script)}"></script>' if script else ""}
</body>
</html>
"""
