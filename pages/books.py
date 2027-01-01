"""The pages made from the book page: the front page, the chapters, the Key books and the articles."""
from __future__ import annotations

import html

from bs4 import BeautifulSoup, Tag
from downloads import Downloads, add_downloads
from frame import FONTS, SOURCE, Pages, bar_style, head, strip, style_lines
from parts import (
    card_id,
    chapter_name,
    contents_of,
    headings_of,
    inner,
    link_title,
    need,
    row_id,
    slug,
    tidy,
    title_cell,
    title_of,
    words,
)

READ = ("Read the full overview", "Read the book", "See the copies", "See the copy", "Read part of the book")


class Books:
    """The book page, and where each of its parts goes."""

    def __init__(self, page: str, pages: Pages, downloads: Downloads) -> None:
        self.page = page
        self.pages = pages
        self.settings = pages.settings
        self.downloads = downloads
        self.soup = BeautifulSoup(page, "html.parser")
        self.chapters = [c for c in self.soup.select("section.chapter") if c["id"] not in ("sites", "articles")]
        self.cards: dict[str, tuple[Tag, Tag]] = {}  # name: card and its chapter
        self.places = {"#sites": "/where-to-find/", "#articles": "/articles/", "#top": "/"}
        self.titles: dict[str, str] = {}
        self.search: list[dict[str, str | int]] = []
        for chapter in self.chapters:
            self.places[f"#{chapter['id']}"] = f"/chapters/{chapter['id']}/"
            for group in chapter.select(".group[id]"):
                self.places[f"#{group['id']}"] = f"/chapters/{chapter['id']}/#{group['id']}"
            for row in chapter.select(".names tbody tr[id]"):
                self.places[f"#{row['id']}"] = f"/chapters/{chapter['id']}/#{row['id']}"
            for card in chapter.select(".entries > article"):
                self.place_card(card, chapter)
        for view in self.soup.select("article.view"):  # an article on the Quran is named by its title
            name = slug(words(need(view, "h3")).split(":")[0]) if view["id"] == "quran" else str(view["id"]).removeprefix("overview-")
            self.places[f"#{view['id']}"] = f"/articles/{name}/"

    def place_card(self, card: Tag, chapter: Tag) -> None:
        name = card_id(card)
        if name in self.cards and words(need(self.cards[name][0], ".by")) != words(need(card, ".by")):
            raise SystemExit(f"two books called {name}")
        self.cards.setdefault(name, (card, chapter))
        if card.get("id"):
            self.places[f"#{card['id']}"] = f"/chapters/{chapter['id']}/#{name}"

    def at_contents(self, to: str) -> str:
        """A link to the older address of the contents lists, as a link to their page here. Other links stay as they are."""
        old = self.settings.contents_address
        return "/contents/" + to.removeprefix(old) if old and to.startswith(old) else to

    def make(self) -> None:
        """All the pages that come from the book page, in the order they depend on each other."""
        for extra in self.soup.select(".marks, #menu"):  # the progress marks are not for readers; the site has its own menu
            extra.decompose()
        self.relink(self.soup)
        self.titles = self.targets()
        self.list_sections()
        self.list_books()
        self.chapter_pages()
        self.key_books()
        self.front()
        self.sites()
        self.articles()

    def targets(self) -> dict[str, str]:
        """Where the title of each book leads: our full overview if there is one, or else the book itself."""
        found = {}
        for name, (card, _) in self.cards.items():
            links = {words(a): str(a["href"]) for a in card.select("p > b > a[href]")}
            to = next((links[label] for label in READ if label in links), "")
            if to:
                found[name] = to
        return found

    def relink(self, tag: Tag) -> Tag:
        """Point links inside the book page to the pages of the site."""
        for a in tag.select("a[href]"):
            to = str(a["href"])
            if to.startswith("#"):
                if to not in self.places:
                    raise SystemExit(f"no page for the link {to}")
                a["href"] = self.places[to]
            else:
                a["href"] = self.at_contents(to)
        return tag

    def full(self, card: Tag) -> str:
        """The whole entry, as on the book page, with its title as a link."""
        copy = BeautifulSoup(str(card), "html.parser")
        article, h4 = need(copy, "article"), need(copy, "h4")
        for name in ("id", "data-kind", "data-state"):
            article.attrs.pop(name, None)
        if h4.select_one(".star"):
            article["data-key"] = ""
        article["id"] = card_id(article)
        link_title(copy, article, self.titles)
        return str(article)

    def list_books(self) -> None:
        """Every book in the search, opening at its entry in its chapter."""
        for name, (card, chapter) in self.cards.items():
            arabic = card.select_one("h4 bdi")
            self.search.append({"t": title_of(card), "a": words(arabic) if arabic else "", "by": words(need(card, ".by")), "c": contents_of(card), "u": f"/chapters/{chapter['id']}/#{name}", "k": int(card.select_one("h4 .star") is not None), "s": headings_of(card)})

    def list_sections(self) -> None:
        """Every section and sub-section in the search."""
        for chapter in self.chapters:
            name, address = chapter_name(chapter), f"/chapters/{chapter['id']}/"
            self.search.append({"t": name, "a": "", "by": f"Section, {len(chapter.select('[data-school]'))} entries", "c": "", "u": address, "k": 0, "part": 1})
            for group in chapter.select(".group[id]"):
                title = " ".join(str(need(group, "h3").find(string=True)).split())
                self.search.append({"t": title, "a": "", "by": f"Sub-section in {name}", "c": name, "u": f"{address}#{group['id']}", "k": 0, "part": 1})

    def chapter_pages(self) -> None:
        given: set[str] = set()
        for chapter in self.chapters:
            name, address = chapter_name(chapter), f"/chapters/{chapter['id']}/"
            intro = need(chapter, "header p")
            copy = BeautifulSoup(str(chapter), "html.parser")
            need(copy, "header").decompose()
            placed: set[str] = set()
            for card in copy.select(".entries > article"):
                entry = BeautifulSoup(self.full(card), "html.parser")
                article = need(entry, "article")
                if article["id"] in placed:  # a book may stand in two sections of one chapter
                    del article["id"]
                else:
                    placed.add(str(article["id"]))
                card.replace_with(entry)
            for row in copy.select(".names tbody tr"):
                star, cells = row.select_one(".star"), row.find_all("td")
                if star:
                    row["data-key"] = ""
                self.search.append({"t": title_cell(cells[0]), "a": words(cells[0].bdi) if cells[0].bdi else "", "by": words(cells[1]), "c": words(cells[2]), "u": f"{address}#{row_id(row, cells)}", "k": int(star is not None), "s": headings_of(row)})
            given |= add_downloads(copy, self.downloads)
            count = len(copy.select("[data-school]"))
            form = ('<form id="filter"><label for="school">School<select id="school" name="school"><option value="">All</option><option value="shia">Shia</option><option value="bakri">Bakri</option></select></label>'
                    '<label for="key" style="grid-auto-flow:column;align-items:center;min-height:44px"><input id="key" name="key" type="checkbox" style="width:22px;min-height:22px">Key books only</label><output for="q school key"></output></form>')
            top = head(name, '<a href="/">All chapters</a>', f"<p>{inner(intro)}</p><p>{count} entries</p>")
            self.pages.write(address, name, words(intro), strip(name, "filter", "Search this chapter") + top + f'<main class="wrap">{form}<div class="chapter" style="padding-inline:0">{inner(need(copy, "section"))}</div></main>', "filter.js")
        if given != set(self.downloads):
            raise SystemExit(f"downloads with no entry: {set(self.downloads) - given}")

    def key_books(self) -> None:
        """The book page whole, with its counts, filters, search, sections and menu; only what has its own page moves out."""
        soup = BeautifulSoup(self.page, "html.parser")
        for part in soup.select('.marks, section#sites, section#articles, #menu a[href="#sites"], #menu a[href="#articles"], meta[name="claude:search"]'):
            part.decompose()
        about_marks = [li for li in soup.select(".intro li") if words(li).startswith("Copy, Preface, Contents, Index:")]
        if len(about_marks) != 1:
            raise SystemExit("the line on the progress marks has changed")
        about_marks[0].decompose()
        here = {f"#{t['id']}" for t in soup.select("[id]")}
        for a in soup.select("a[href]"):
            to = str(a["href"])
            a["href"] = self.places[to] if to.startswith("#") and to not in here else self.at_contents(to)
        for card in soup.select(".entries > article"):
            link_title(soup, card, self.titles)
        add_downloads(soup, self.downloads)
        fonts = need(soup, 'link[rel="stylesheet"]')
        fonts["href"] = FONTS
        fonts.insert_before(BeautifulSoup(f'<link rel="icon" href="/icon.svg"><link rel="canonical" href="{self.settings.host}/key-books/">', "html.parser"))
        style = need(soup, "style")
        script = need(soup, "script:not([type])")
        script.string = (SOURCE / "key-books.js").read_text(encoding="utf-8")
        style.string = f"{(SOURCE / 'key-books.css').read_text(encoding='utf-8')}\n{bar_style()}\n{style_lines('get')}\nh4 a{{text-decoration:none}}h4 a:hover{{text-decoration:underline}}\n"
        need(soup, ".strip").insert_before(BeautifulSoup(self.pages.bar("/key-books/"), "html.parser"))
        self.pages.made["/key-books/"] = str(soup)

    def articles(self) -> None:
        lines = []
        for view in self.soup.select("article.view"):
            h3 = need(view, "h3")
            title, address = words(h3), self.places[f"#{view['id']}"]
            h3.extract()
            first = view.find("p")
            about = words(first) if isinstance(first, Tag) else title
            tidy(self.soup, view)
            lines.append(f'<li><a href="{address}">{html.escape(title, quote=False)}</a></li>')
            self.pages.write(address, title, about, head(html.escape(title, quote=False), '<a href="/articles/">Research articles</a>') + f'<main class="page article">{inner(view)}</main>', "article.js")
        intro = need(self.soup, "#articles header p")
        self.pages.write("/articles/", "Research articles", words(intro), head("Research articles", "", f"<p>{inner(intro)}</p>") + f'<main class="page"><ul>{"".join(lines)}</ul></main>')

    def front(self) -> None:
        cover = need(self.soup, ".cover")
        stack = need(cover, ".stack")
        for a in stack.select("a"):
            if a["href"] in ("/where-to-find/", "/articles/"):
                a.decompose()
        lead = need(cover, "p")
        more = "".join(f'<a href="{to}"><b>{name}</b>{line}</a>' for to, name, line in self.settings.front_links)
        body = strip("", "find", "Search title, section, sub-section, author or contents") + f"""<header class="cover"><h1>{self.settings.name}: Key Books</h1><p>{inner(lead)}</p><a class="open" href="/key-books/">Open the Key Books</a></header>
<main><div class="wrap"><form id="find"><output id="n" for="q"></output></form><div id="results"></div></div>
<nav class="cover stack" aria-label="Chapters">{inner(stack)}</nav>
<div class="wrap more">{more}</div></main>"""
        self.pages.write("/", f"{self.settings.name}: Key Books", words(lead), body, "search.js")

    def sites(self) -> None:
        chapter = need(self.soup, "#sites")
        intro = need(chapter, "header p")
        self.pages.write("/where-to-find/", "Where to find these books", words(intro), head("Where to find these books", "", f"<p>{inner(intro)}</p>") + f'<main class="page sites">{inner(need(chapter, ".sites"))}</main>')
