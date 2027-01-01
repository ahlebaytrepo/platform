# The settings of a run on this computer, with made-up people. Read by run_local.sh and test.sh; not for a server.
export FIREBASE_PROJECT=demo-kalam FIREBASE_API_KEY=local FIREBASE_AUTH_DOMAIN=localhost FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099
export CHECKLIST_PEOPLE=local/people.json CHECKLIST_DATABASE=local/board.db
export CHECKLIST_AGENTS=local/agents.db CHECKLIST_ADDRESS=http://127.0.0.1:8130
export CHECKLIST_ROADMAP=../sample/roadmap.json CHECKLIST_SITE=local/site

# The sample site, with the two files that the board's pages use beside it. Argument: another built site to show around the board.
make_site() {
  if [ -n "$1" ]; then
    rsync -a --delete --exclude /files "$1/" local/site/
    return
  fi
  (cd .. && uv run --locked --quiet pages/build.py --content sample --out board/local/site) || return 1
  mkdir -p local/site/kalam && cp kalam.css local/site/kalam/
}
