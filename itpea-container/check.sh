#!/bin/sh
# Check the main URLs of a running itpea-container: prints each status and exits 1 if any is unexpected.
# The databases listed in the container's /data/_manifest.json must be served, the others must not.
# With --stack (compose.yml): the dashboard, the SimDB API and the MCP server must answer, writes must be refused.
#   sh itpea-container/check.sh [--stack] [base URL, default http://127.0.0.1:8080]
STACK=0
[ "$1" = "--stack" ] && { STACK=1; shift; }
URL=${1:-http://127.0.0.1:8080}
ALL="tau_e_hmode p_lh_metal p_lh tau_e_lmode"
failed=0

expect() {  # expect <status> <method> <path> [curl options...]
    want=$1 method=$2 path=$3; shift 3
    got=$(curl -s -o /dev/null -w '%{http_code}' -X "$method" "$@" "$URL$path")
    if [ "$got" = "$want" ]; then mark=ok; else mark="FAIL (expected $want)"; failed=1; fi
    printf '%s %-6s %-28s %s\n' "$got" "$method" "$path" "$mark"
}

for path in / /explore/ /pipeline/ /tables/ /notebooks/ /mcp/ \
            /data/_manifest.json /data/explorer.json /data/dictionary.json; do
    expect 200 GET "$path"
done

manifest=$(curl -s "$URL/data/_manifest.json")
for ds in $ALL; do
    if printf '%s' "$manifest" | grep -q "\"$ds\":"; then
        expect 200 GET "/data/$ds.parquet"
    else
        expect 404 GET "/data/$ds.parquet"
    fi
done
restricted=$(printf '%s' "$manifest" | sed -n 's/.*"restricted":\[\([^]]*\)\].*/\1/p' | tr -d '"')
[ -n "$restricted" ] && echo "note: contains databases without an open licence ($restricted): do not publish"

if [ "$STACK" = 1 ]; then
    expect 200 GET /dashboard/
    expect 200 GET /scenarios/api/
    expect 403 POST /scenarios/api/v1.2/simulations -H 'Content-Type: application/json' --data '{}'   # read-only
    expect 403 DELETE /scenarios/api/v1.2/simulation/x
    expect 200 POST /mcp -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
        --data '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"check","version":"0"}}}'
else
    # not in this container: the server tools
    for path in /dashboard/ /scenarios/api/ /mcp; do
        expect 404 GET "$path"
    done
fi
expect 403 POST /data/x      # read-only

[ "$failed" = 0 ] && echo "all checks passed" || echo "some checks FAILED"
exit "$failed"
