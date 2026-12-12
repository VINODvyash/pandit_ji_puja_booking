#!/usr/bin/env bash
# One-command local test: starts Postgres, MongoDB, Elasticsearch, API, worker and website.
set -e
command -v docker >/dev/null || { echo "Install Docker Desktop first: https://www.docker.com/products/docker-desktop"; exit 1; }
docker compose up --build -d
echo "Waiting for the API..."
for i in $(seq 1 60); do curl -fs http://localhost:8000/ready >/dev/null 2>&1 && break; sleep 3; done
echo
echo "Website : http://localhost:5173"
echo "API docs: http://localhost:8000/api/docs/"
echo "Admin   : http://localhost:8000/admin/   (9000000001 / ChangeMe#2026)"
echo "Stop    : docker compose down"
