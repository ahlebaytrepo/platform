#!/usr/bin/env bash
# The tests of the board. "./test.sh rules" runs those that need no server; "./test.sh web" starts the board on this computer, tests it and stops it.
cd "$(dirname "$0")" || exit 1
source ./settings_local.sh
case "$1" in
  rules) exec ./py.sh -m unittest test_board test_access test_library test_books test_public ;;
  web)
    folder=$(mktemp -d) || exit 1
    trap 'rm -rf "$folder"' EXIT
    export CHECKLIST_DATABASE="$folder/board.db" CHECKLIST_AGENTS="$folder/agents.db"  # the board you may be trying out keeps its own
    make_site || exit 1
    firebase emulators:exec --only auth --project demo-kalam "./_web_tests.sh" ;;
  *) echo "usage: ./test.sh rules | web"; exit 2 ;;
esac
