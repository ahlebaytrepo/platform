# The page builder

`build.py` makes the site from a content folder, and `check.py` checks what was made.

| File in the content folder | What it holds |
|---|---|
| `site.json` | The name, address, menu and front page links; words that must stay off the site |
| `book-page.html` | All chapters, entries and articles in one page. The site is cut from it |
| `status.json` | How far the work on each book has come |
| `downloads.csv` and `files/` | The PDFs offered |
| `contents/` | `books.json`, and the chapter headings of each book |
| `about.html`, `sources.html` | The text of these two pages |
| `images/` | Pictures, if there are any |
| `addresses.json` | Every page address given out so far. The build writes it, and stops if one would vanish |

| Code | What it does |
|---|---|
| `books.py` | Front page, chapters, key books and articles |
| `frame.py` | What is the same on every page |
| `downloads.py`, `settings.py`, `parts.py` | The PDFs, `site.json`, and small helpers |
| `src/` | Styles, scripts and fonts |

The real `book-page.html` is made by a private program from the book list. So the look and the behaviour of an entry can be changed here (`src/`), but not which lines it has.
