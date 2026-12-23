#!/usr/bin/env bash
# Starts the real production stack with test values and checks it answers over HTTPS. Used by CI.
# It refuses to run if .env.prod exists, and deletes its own test data at the end.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -e .env.prod ] && { echo ".env.prod exists: not running on a real server"; exit 1; }

compose() { docker compose -p panditji-smoke -f docker-compose.prod.yml --env-file .env.prod "$@"; }
cleanup() {
  status=$?
  [ "$status" -ne 0 ] && compose logs --tail 80 || true
  compose down -v || true
  rm -f .env.prod smoke-root.crt
  exit "$status"
}

printf '%s\n' localhost 9123456780 "Smoke Pandit" 9123456781 9123456782 ci@example.com "CI street" \
  rzp_test_smoke smokesecret | python3 deploy/make_env.py > /dev/null
trap cleanup EXIT
compose up -d --build

# For "localhost" Caddy issues a certificate from its own authority; trust exactly that one.
for _ in $(seq 1 60); do
  compose cp caddy:/data/caddy/pki/authorities/local/root.crt smoke-root.crt 2>/dev/null && break
  sleep 3
done
get() { curl -fsS --cacert smoke-root.crt "https://localhost$1"; }
for _ in $(seq 1 60); do get /ready >/dev/null 2>&1 && break; sleep 3; done

get /ready
get /api/v1/pujas | grep -q satyanarayan-katha
get /api/v1/pandits | grep -q "Smoke Pandit"
get / | grep -q '<div id="root">'
get /refunds.html | grep -qi cancellation
get /static/admin/css/base.css >/dev/null
[ "$(curl -s -o /dev/null -w '%{http_code}' http://localhost/)" = 308 ]
password=$(grep '^ADMIN_PASSWORD=' .env.prod | cut -d= -f2-)
curl -fsS --cacert smoke-root.crt https://localhost/api/v1/auth/login -H 'Content-Type: application/json' \
  -d "{\"phone\":\"9123456780\",\"password\":\"$password\"}" | grep -q '"role":"admin"'
sleep 10
compose ps --status running --services | grep -qx worker
echo "production stack OK"
