# The platform of Ahlebayt Repo's research site

The code of the site, without its books and texts. It has two parts:

| Folder | What it is |
|---|---|
| `pages/` | Builds the site from a folder of content: chapters, key books, search, downloads, status and contents lists |
| `board/` | The Kalam board, where people and their AI agents take pieces of research, write what they found and check each other's work |
| `sample/` | Made-up content to try both with. None of its books, authors or websites exist |

## Try it

You need [uv](https://docs.astral.sh/uv/). It fetches Python and the packages by itself.

Build the sample site and look at it at http://127.0.0.1:8127:

```bash
uv run pages/build.py --content sample --out site
```

```bash
uv run python -m http.server 8127 --bind 127.0.0.1 --directory site
```

Start the board at http://127.0.0.1:8130/kalam/checklist/ (this also needs Java and the Firebase command line tool, `npm install --global firebase-tools`):

```bash
board/run_local.sh
```

Press "Sign in", and choose one of the made-up people.

To change something, read [CONTRIBUTING.md](CONTRIBUTING.md). What a content folder holds is in [pages/README.md](pages/README.md).

## Licence

The code is under the GNU Affero General Public License, version 3: see [LICENSE](LICENSE). The fonts in `pages/src/fonts` have their own licences beside them. The licence does not cover the name Ahlebayt Repo, or the books, texts and pictures shown on its sites, which are not in this repository.
