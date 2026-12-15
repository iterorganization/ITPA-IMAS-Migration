#!/bin/sh
# Check the main URLs of a running itpea-container: prints each status and exits 1 if any is unexpected.
# The databases listed in the container's /data/_manifest.json must be served, the others must not.
#   sh itpea-container/check.sh [base URL, default http://127.0.0.1:8080]
URL=${1:-http://127.0.0.1:8080}
ALL="tau_e_hmode p_lh_metal p_lh tau_e_lmode"
failed=0

expect() {  # expect <status> <method> <path>
    got=$(curl -s -o /dev/null -w '%{http_code}' -X "$2" "$URL$3")
    if [ "$got" = "$1" ]; then mark=ok; else mark="FAIL (expected $1)"; failed=1; fi
    printf '%s %-5s %-28s %s\n' "$got" "$2" "$3" "$mark"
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

# not in this container: the server tools
for path in /dashboard/ /scenarios/api/ /mcp; do
    expect 404 GET "$path"
done
expect 403 POST /data/x      # read-only

[ "$failed" = 0 ] && echo "all checks passed" || echo "some checks FAILED"
exit "$failed"
