#!/usr/bin/env bash
# Python with exactly what the server has, plus the type checker. Kept apart from other projects.
exec uv run --no-project --quiet --python 3.13 --with-requirements "$(dirname "$0")/deploy/requirements.txt" --with mypy python "$@"
