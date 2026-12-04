#!/usr/bin/env bash
# `pip check`, minus the lines a --no-deps lume-pva install is known to produce. lume-pva
# declares pcaspy and pvua as hard requirements, but only its Runner needs them, and side images
# install lume-pva --no-deps to keep them out. Delete the allowlist once lume-pva makes them
# optional upstream (TASKS.md G6). Side Dockerfiles run this in place of a bare `pip check`.
set -uo pipefail

ALLOWED='^lume-pva [^ ]+ requires (pcaspy|pvua), which is not installed\.$'

output="$(python -m pip check 2>&1)"
remaining="$(printf '%s\n' "$output" | grep -v -E "$ALLOWED" | grep -v '^No broken requirements found\.$' || true)"
if [ -n "$remaining" ]; then
    printf '%s\n' "$remaining"
    exit 1
fi
echo "pip check: no broken requirements apart from lume-pva's pcaspy and pvua"
