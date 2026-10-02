#!/bin/sh
# Entry point of the dev container: bring the venv (/opt/venv) in line with
# uv.lock and the mounted sources, then run the requested command. Fast when
# nothing changed; rebuilds ldw-engine after C++ edits.
set -e
if ! uv sync --all-packages --quiet; then
    echo "ldw-dev: 'uv sync' failed; the shell starts anyway" >&2
fi
exec "$@"
