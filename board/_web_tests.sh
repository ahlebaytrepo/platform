#!/usr/bin/env bash
# Called by test.sh inside the sign-in emulator: start the board, wait for it, test it, stop it.
./py.sh _accounts.py || exit 1
./py.sh -m uvicorn app:app --host 127.0.0.1 --port 8130 --log-level warning &
server=$!
trap 'kill "$server"' EXIT
for _ in $(seq 60); do
  curl --silent --fail --max-time 2 --output /dev/null http://127.0.0.1:8130/kalam/checklist/roadmap.json && break
  sleep 0.5
done
./py.sh -m unittest test_app test_agent
