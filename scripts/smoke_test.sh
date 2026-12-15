#!/usr/bin/env bash
# Telepítés utáni füstteszt: a futó alkalmazás üzleti funkcióit hívja végig HTTP-n.
# Használat: scripts/smoke_test.sh [base_url]
set -euo pipefail

BASE="${1:-http://localhost:8080}"
NAME="smoke-$(date +%s)-$RANDOM"

check() {  # check <leírás> <elvárt státusz> <curl argumentumok...>
  local desc="$1" expected="$2"; shift 2
  local status
  status=$(curl -s -o /tmp/smoke_body -w '%{http_code}' "$@")
  if [ "$status" != "$expected" ]; then
    echo "FAIL  $desc (várt: $expected, kapott: $status)"; cat /tmp/smoke_body; echo; exit 1
  fi
  echo "OK    $desc"
}

check "health végpont"          200 "$BASE/health"
check "verzió végpont"          200 "$BASE/version"
cat /tmp/smoke_body; echo
check "webes felület"           200 "$BASE/"
check "termék létrehozása"      201 -X POST -H 'Content-Type: application/json' \
      -d "{\"name\":\"$NAME\",\"quantity\":10,\"unit_price\":100,\"min_stock\":3}" "$BASE/api/products"
ID=$(grep -o '"id": *[0-9]*' /tmp/smoke_body | grep -o '[0-9]*$')
check "készlet kiadása"         200 -X POST -H 'Content-Type: application/json' \
      -d '{"delta":-8}' "$BASE/api/products/$ID/movements"
if grep -q '"low_stock": *true' /tmp/smoke_body; then echo "OK    alacsony készlet jelzés"
else echo "FAIL  alacsony készlet jelzés"; cat /tmp/smoke_body; exit 1; fi
check "túlkiadás elutasítása"   400 -X POST -H 'Content-Type: application/json' \
      -d '{"delta":-100}' "$BASE/api/products/$ID/movements"
check "statisztika"             200 "$BASE/api/stats"
check "teszt termék törlése"    204 -X DELETE "$BASE/api/products/$ID"

echo "Minden füstteszt sikeres: $BASE"
