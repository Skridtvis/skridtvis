#!/bin/bash
# Puts the server, and of the skill's kit what the server reads, into one new folder: all that the container is built from.
#   bash context.sh /path/to/a/new/folder
set -euo pipefail
to=${1:?name a new folder}; here=$(cd "$(dirname "$0")" && pwd)
[ ! -e "$to" ] || [ -z "$(ls -A "$to")" ] || { echo "$to is not empty"; exit 1; }
kit=${KIT_DIR:-}
[ -z "$kit" ] && [ -f "$here/kit/robot.py" ] && kit=$here/kit      # a server with its kit beside it, as kit_path.py looks for it too
up=$here; while [ -z "$kit" ] && [ "$up" != / ]; do [ -f "$up/skills/build-with-bricks/kit/robot.py" ] && kit=$up/skills/build-with-bricks/kit; up=$(dirname "$up"); done
[ -f "$kit/robot.py" ] || { echo "the kit of the skill was not found: get the whole repository, or name the folder in KIT_DIR"; exit 1; }
mkdir -p "$to/kit"
for f in Dockerfile .dockerignore NOTICE PACKAGES.md README.md requirements.txt kit_path.py check hands pictures server; do cp -R "$here/$f" "$to/"; done
for f in checks known_joints render; do cp -R "$kit/$f" "$to/kit/"; done
cp "$kit"/*.py "$to/kit/"
for f in LICENSE LICENSE-DATA; do [ -f "$here/$f" ] && cp "$here/$f" "$to/" || { [ -f "$kit/../../../$f" ] && cp "$kit/../../../$f" "$to/"; } || true; done
find "$to" -name __pycache__ -prune -exec rm -rf {} +
echo "$to is ready: docker build -t building $to"
