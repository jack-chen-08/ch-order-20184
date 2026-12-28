#!/usr/bin/env bash
# 起 Postgres 16 并等就绪（宿主机 55435）；已在跑则直接返回。
set -euo pipefail
if docker ps --format '{{.Names}}' | grep -q '^pg20184$'; then
  echo "pg20184 already running"
else
  docker run -d --rm --name pg20184 \
    -e POSTGRES_USER=bench -e POSTGRES_PASSWORD=benchpw -e POSTGRES_DB=gbcomm \
    -p 55435:5432 postgres:16
fi
for i in $(seq 1 30); do
  if docker exec pg20184 pg_isready -U bench -d gbcomm >/dev/null 2>&1; then
    echo "pg20184 ready on 127.0.0.1:55435"
    exit 0
  fi
  sleep 1
done
echo "pg20184 not ready after 30s" >&2
exit 1
