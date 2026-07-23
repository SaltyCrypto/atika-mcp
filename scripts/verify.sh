#!/usr/bin/env bash
# Verify the Atika MCP server surface AND the share-thin policy.
# Usage: scripts/verify.sh [base-url]   (default http://localhost:3459)
set -euo pipefail

BASE="${1:-http://localhost:3459}"
URL="$BASE/mcp"
H1="Content-Type: application/json"
H2="Accept: application/json, text/event-stream"

call() {
  curl -sS -X POST "$URL" -H "$H1" -H "$H2" -d "$1" | sed 's/^data: //' | grep '^{'
}
fail() { echo "FAIL: $1" >&2; exit 1; }

echo "== initialize =="
call '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"verify","version":"0.0.1"}}}' \
  | grep -q '"atika-mcp"' || fail "initialize"

echo "== tools/list has all 5 tools =="
TOOLS=$(call '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}')
for t in get_company_info search_sites get_site get_region_stats list_regions; do
  echo "$TOOLS" | grep -q "\"$t\"" || fail "missing tool $t"
done

echo "== search: Mystras found with atika.app URL =="
R=$(call '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"search_sites","arguments":{"query":"Mystras"}}}')
echo "$R" | grep -q 'atika.app' || fail "no canonical URL in results"

echo "== share-thin: no coords/hours/fees leak in search results =="
for leak in latitude longitude '"lat"' '"lng"' geohash opening_hours entry_fee image_url photo enrichment excavat; do
  echo "$R" | grep -qi "$leak" && fail "THIN POLICY VIOLATION: $leak leaked"
done
true

echo "== honeytokens absent: search for ht- ids returns nothing =="
call '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"get_site","arguments":{"id":"il-ht-0001"}}}' \
  | grep -q '"isError":true' || fail "honeytoken id should not resolve"

echo "== search cap: Italy returns at most 10 of thousands =="
N=$(call '{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"search_sites","arguments":{"country":"Italy"}}}' \
  | python3 -c 'import sys,json; d=json.load(sys.stdin); b=json.loads(d["result"]["content"][0]["text"]); print(b["showing"], b["matched"])')
SHOWING=$(echo "$N" | cut -d' ' -f1); MATCHED=$(echo "$N" | cut -d' ' -f2)
[ "$SHOWING" -le 10 ] || fail "cap broken: showing $SHOWING"
[ "$MATCHED" -gt 10000 ] || fail "Italy should match tens of thousands (got $MATCHED)"

echo "== no-filter search rejected =="
call '{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"search_sites","arguments":{}}}' \
  | grep -q '"isError":true' || fail "empty search should be rejected"

echo "== bad site id -> isError =="
call '{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"get_site","arguments":{"id":"nope"}}}' \
  | grep -q '"isError":true' || fail "bad id"

echo "== region stats: Crete =="
call '{"jsonrpc":"2.0","id":8,"method":"tools/call","params":{"name":"get_region_stats","arguments":{"region":"Crete"}}}' \
  | grep -q 'total_sites' || fail "region stats"

echo "== macro-region search: Peloponnese byzantine > 500 =="
N=$(call '{"jsonrpc":"2.0","id":11,"method":"tools/call","params":{"name":"search_sites","arguments":{"region":"Peloponnese","era":"byzantine"}}}' \
  | python3 -c 'import sys,json; print(json.loads(json.load(sys.stdin)["result"]["content"][0]["text"])["matched"])')
[ "$N" -gt 500 ] || fail "Peloponnese byzantine should match hundreds (got $N)"

echo "== Italian region stats: Toscana > 1000 =="
N=$(call '{"jsonrpc":"2.0","id":12,"method":"tools/call","params":{"name":"get_region_stats","arguments":{"region":"Toscana"}}}' \
  | python3 -c 'import sys,json; print(json.loads(json.load(sys.stdin)["result"]["content"][0]["text"])["total_sites"])')
[ "$N" -gt 1000 ] || fail "Toscana should have thousands (got $N)"

echo "== English Israeli regions: Galilee matches =="
N=$(call '{"jsonrpc":"2.0","id":13,"method":"tools/call","params":{"name":"search_sites","arguments":{"region":"Galilee"}}}' \
  | python3 -c 'import sys,json; print(json.loads(json.load(sys.stdin)["result"]["content"][0]["text"])["matched"])')
[ "$N" -gt 1000 ] || fail "Galilee should match thousands (got $N)"

echo "== era filter: byzantine in Greece =="
call '{"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":"search_sites","arguments":{"country":"Greece","era":"byzantine"}}}' \
  | grep -qi 'byzantine' || fail "era filter"

echo "== list_regions aggregates only =="
call '{"jsonrpc":"2.0","id":10,"method":"tools/call","params":{"name":"list_regions","arguments":{}}}' \
  | grep -q 'top_regions' || fail "list_regions"

echo "== health =="
curl -sS "$BASE/health" | grep -q '"ok":true' || fail "health"

echo
echo "ALL CHECKS PASSED against $URL"
