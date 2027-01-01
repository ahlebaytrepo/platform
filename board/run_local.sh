#!/usr/bin/env bash
# The board on this computer only: Firebase's own sign-in emulator with made-up accounts, and the page at http://127.0.0.1:8130/kalam/checklist/. Ctrl-C stops both.
# Needs uv, Java and the Firebase command line tool. Argument: another built site to show around the board.
cd "$(dirname "$0")" || exit 1
source ./settings_local.sh
make_site "$1" || exit 1
exec firebase emulators:exec --only auth --project demo-kalam "./py.sh _accounts.py && ./py.sh -m uvicorn app:app --host 127.0.0.1 --port 8130"
