"""Small helpers for reading the entries of the book page, with no settings and no files."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup, Tag

LONG_CELL = {3: 150}  # letters, by number of columns: a longer cell is too narrow on a phone, so the table stacks
LONG_CELL_WIDE = 60  # the same for four columns or more


def slug(text: str) -> str:
    return re.sub("[^a-z0-9]+", "-", text.lower()).strip("-")


def inner(tag: Tag) -> str:
    return tag.decode_contents()


def words(tag: Tag) -> str:
    return " ".join(tag.get_text(" ").split()).replace(" , ", ", ").replace(" · record", "").replace(" · In the Library", "")  # a linked name must not push its comma away; its source link is not part of it


def need(tag: Tag, selector: str) -> Tag:
    found = tag.select_one(selector)
    if found is None:
        raise SystemExit(f"no {selector} in {words(tag)[:80]}")
    return found


def tidy(soup: BeautifulSoup, main: Tag) -> None:
    """Real section headings, a list of sections on a long page, and tables that stack on a phone."""
    for old, new in (("h4", "h2"), ("h5", "h3")):
        for heading in main.find_all(old):
            heading.name = new
    sections = main.find_all("h2")
    if len(sections) > 6:
        box = BeautifulSoup('<nav class="onpage" aria-label="On this page"><b>On this page</b><ul></ul></nav>', "html.parser")
        for number, heading in enumerate(sections, 1):
            heading["id"] = f"part-{number}"
            item, link = soup.new_tag("li"), soup.new_tag("a", href=f"#part-{number}")
            link.string = heading.get_text()
            item.append(link)
            need(box, "ul").append(item)
        sections[0].insert_before(box)
    for table in main.find_all("table"):
        labels = [cell.get_text(" ", strip=True) for cell in table.select("thead th")]
        longest = max(len(cell.get_text()) for cell in table.find_all("td"))
        if len(labels) < 3 or longest <= LONG_CELL.get(len(labels), LONG_CELL_WIDE):
            continue
        table["class"] = "stacked"
        for row in table.select("tbody tr"):
            cells = row.find_all("td")
            name = 0
            if cells[0].get_text(strip=True).isdigit():
                cells[0]["class"] = "number"
                name = 1
            cells[name]["class"] = "name"
            for label, cell in list(zip(labels, cells, strict=False))[name + 1:]:
                cell["data-label"] = label
                value = soup.new_tag("div")  # keeps words and links together beside the label
                value.extend(list(cell.contents))
                cell.append(value)


def title_of(card: Tag) -> str:
    return " ".join(str(need(card, "h4").find(string=True)).split())


def short_text(text: str, limit: int = 170) -> str:
    """The first sentences, up to the limit; a long first sentence is cut at a word."""
    if len(text) <= limit:
        return text
    ends = [m.end() for m in re.finditer(r"(?:[a-z]{3}|\))\.(?= [A-Z])", text[:limit])]  # not "Jafar b." or "vol."
    return text[: ends[-1]] if ends and ends[-1] > 50 else text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + " …"


def card_id(card: Tag) -> str:
    return "b-" + slug(title_of(card))


def contents_of(card: Tag) -> str:
    """The contents, and the other names if the card has them, for the search on the front page."""
    found = {p.b.get_text(): words(p) for p in card.find_all("p") if p.b}
    return " ".join(found[label].removeprefix(label).strip() for label in ("Contents.", "Other names.") if label in found)


def link_title(soup: BeautifulSoup, card: Tag, titles: dict[str, str]) -> None:
    """Make the title of an entry open the book, or our page on it."""
    title = title_of(card)
    if card_id(card) not in titles:
        return
    link = soup.new_tag("a", href=titles[card_id(card)])
    link.string = title
    need(card, "h4").find(string=True).replace_with(link, " ")  # type: ignore[union-attr]


def headings_of(entry: Tag) -> str:
    """The section and sub-section that an entry stands under, for the search."""
    group = entry.find_parent(class_="group")
    return str(group["data-in"]) if isinstance(group, Tag) else ""


def chapter_name(chapter: Tag) -> str:
    return re.sub(r"^\d+a?\. ", "", words(need(chapter, "header h2")))


def title_cell(cell: Tag) -> str:
    return " ".join(str(cell.find(string=True)).split())


def row_id(row: Tag, cells: list[Tag]) -> str:
    """Give each row of a table its own address, so the search can open the page at it."""
    if not row.get("id"):
        row["id"] = "b-" + slug(f"{title_cell(cells[0])} {words(cells[1])}")[:80].strip("-")
    return str(row["id"])
