# How to help

This repository is for the code: the look of the site, the search, how it works on a phone, the board, and its connection to AI agents. Research, corrections to a text, and books go through the board or to the editors, not here.

## A change, step by step

1. For anything larger than a small fix, open an issue first and say what you want to change and why.
2. Make your change in your own copy of the repository, on a branch.
3. Add or change a test that fails without your change. For a change in looks, add a picture from a phone-sized window.
4. Run the checks:

```bash
uv run ruff check . && uv run python -m unittest discover -s pages
```

```bash
board/test.sh rules && board/test.sh web
```

5. Open a pull request. GitHub runs the same checks. A maintainer reads every change before it is merged, and merged changes go to the site with its next release.

## Rules

- **The browser tests** of the board are in `board/browser-tests`. They need Playwright and Chrome, and a running `board/run_local.sh`. GitHub does not run them yet.
- **Phone first.** Most readers use a phone. Look at every page at a width of 375 pixels.
- **No real data.** Use the made-up books and people in `sample/` and `board/local/`. Never add names, email addresses, keys, book texts or scans.
- **Keep addresses.** A page address that was given out must go on working.
- **Keep it simple.** No new package or framework without an issue about it first. The pages use plain HTML, CSS and JavaScript.
- **Plain English** in everything a reader sees.
- Changes to sign-in, or to who may do what on the board (`access.py`, `app.py`), need a test for the person who must be refused.

If you find a security problem, do not open an issue. Use "Report a vulnerability" under the Security tab.

By sending a change you agree that it is published under the licence of this repository.
