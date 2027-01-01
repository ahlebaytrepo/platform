"""What a site says about itself: its name, address and menu. Read from site.json in the content folder."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FIELDS = {"name", "host", "library", "menu", "front_links"}
OPTIONAL = {"contents_address", "private_words", "allowed_names"}


@dataclass(frozen=True)
class Settings:
    name: str
    host: str  # such as https://example.org, with no slash at the end
    library: str  # where the page numbers of the contents lists lead
    menu: tuple[tuple[str, str], ...]  # address, name
    front_links: tuple[tuple[str, str, str], ...]  # address, name, one line about it
    contents_address: str = ""  # an older address of the contents lists, if the text still links to it
    private_words: str = ""  # a pattern: the check stops if it is found on a page
    allowed_names: tuple[str, ...] = ()  # names that may stand although private_words finds them


def load(content: Path) -> Settings:
    file = content / "site.json"
    if not file.exists():
        raise SystemExit(f"no site.json in {content}")
    found: dict[str, Any] = json.loads(file.read_text(encoding="utf-8"))
    missing, unknown = FIELDS - found.keys(), found.keys() - FIELDS - OPTIONAL
    if missing or unknown:
        raise SystemExit(f"site.json: missing {sorted(missing)}, unknown {sorted(unknown)}")
    for address in (found["host"], found["library"]):
        if not re.fullmatch(r"https?://[^/\s]+", address):
            raise SystemExit(f"site.json: not a plain web address: {address}")
    return Settings(
        name=found["name"],
        host=found["host"],
        library=found["library"],
        menu=tuple((to, name) for to, name in found["menu"]),
        front_links=tuple((to, name, line) for to, name, line in found["front_links"]),
        contents_address=found.get("contents_address", ""),
        private_words=found.get("private_words", ""),
        allowed_names=tuple(found.get("allowed_names", ())),
    )
