#!/usr/bin/env bash
# Configure the `itpa` SimDB remote the notebooks read from (SIMDB_REMOTE = "itpa").
# Safe to re-run: does nothing if the remote already exists. Uses ITER_USERNAME (a Codespaces secret)
# for the F5 login; the password is asked when a notebook first connects, then kept as an F5 cookie.
set -euo pipefail

URL="https://itpea-db.iter.org/scenarios/api"

if simdb remote config list 2>/dev/null | grep -q '^itpa:'; then
    echo "simdb remote 'itpa' already configured"
    exit 0
fi

if [ -z "${ITER_USERNAME:-}" ]; then
    echo "ITER_USERNAME is not set, so the 'itpa' SimDB remote was not configured. Either add the"
    echo "ITER_USERNAME Codespaces secret and run: bash .devcontainer/setup-simdb-remote.sh"
    echo "or run: simdb remote config new itpa $URL --firewall F5 --username <your ITER login> --default"
    exit 0
fi

simdb remote config new itpa "$URL" --firewall F5 --username "$ITER_USERNAME" --default
echo "simdb remote 'itpa' configured for $ITER_USERNAME"
