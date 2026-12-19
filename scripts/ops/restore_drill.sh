#!/usr/bin/env bash
# Restore a Unified School PostgreSQL custom-format backup into a throwaway
# postgres:17 container, print restore-drill evidence, and always remove the
# container. Never uses or prints a production connection string.
#
# Usage:
#   scripts/ops/restore_drill.sh <dump-path> [age-identity] [port]
#
# For an age-encrypted .age dump, pass the age identity (private key) file as
# the second argument. The optional port publishes the throwaway database on
# 127.0.0.1 only, for example to run migration tests against it.
set -euo pipefail

if [ "$#" -lt 1 ]; then
  echo "usage: $0 <dump-path> [age-identity] [port]" >&2
  exit 2
fi

DUMP_PATH="$1"
AGE_IDENTITY="${2:-}"
PORT="${3:-0}"
CONTAINER=""
TMP_DIR=""

cleanup() {
  if [ -n "$CONTAINER" ]; then
    docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  fi
  if [ -n "$TMP_DIR" ] && [ -d "$TMP_DIR" ]; then
    rm -rf "$TMP_DIR"
  fi
}
trap cleanup EXIT

fail() {
  echo "restore_drill_error: $*" >&2
  exit 1
}

command -v docker >/dev/null 2>&1 || fail "docker is required"
[ -f "$DUMP_PATH" ] || fail "dump file not found: $DUMP_PATH"
[ -s "$DUMP_PATH" ] || fail "dump file is empty: $DUMP_PATH"

PLAIN_DUMP="$DUMP_PATH"
case "$DUMP_PATH" in
  *.age)
    [ -n "$AGE_IDENTITY" ] || fail "age identity file is required for an encrypted dump"
    [ -f "$AGE_IDENTITY" ] || fail "age identity file not found: $AGE_IDENTITY"
    command -v age >/dev/null 2>&1 || fail "age is required to decrypt an encrypted dump"
    TMP_DIR="$(mktemp -d)"
    PLAIN_DUMP="$TMP_DIR/restore.dump"
    age --decrypt --identity "$AGE_IDENTITY" --output "$PLAIN_DUMP" "$DUMP_PATH" \
      || fail "age decryption failed"
    [ -s "$PLAIN_DUMP" ] || fail "decrypted dump is empty"
    ;;
esac

CONTAINER="sms-restore-$(printf '%s' "$RANDOM$$" | sha256sum | cut -c1-12)"
PASSWORD="$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
DOCKER_RUN=(docker run --rm -d --name "$CONTAINER"
  --env "POSTGRES_PASSWORD=$PASSWORD"
  --env POSTGRES_DB=restore
  --env POSTGRES_USER=postgres)
if [ "$PORT" != "0" ]; then
  DOCKER_RUN+=(--publish "127.0.0.1:${PORT}:5432")
fi
DOCKER_RUN+=(postgres:17)
"${DOCKER_RUN[@]}" >/dev/null || fail "could not start throwaway postgres:17 container"

# The image starts a temporary init server before the real one; require
# consecutive successful probes so the restore never hits the shutdown gap
# between the two.
READY=0
STREAK=0
for _ in $(seq 1 90); do
  if docker exec "$CONTAINER" pg_isready -U postgres -d restore >/dev/null 2>&1; then
    STREAK=$((STREAK + 1))
  else
    STREAK=0
  fi
  if [ "$STREAK" -ge 3 ]; then
    READY=1
    break
  fi
  sleep 1
done
if [ "$READY" != "1" ]; then
  docker logs "$CONTAINER" 2>&1 | tail -n 30 >&2 || true
  fail "throwaway postgres container did not become ready"
fi

docker cp "$PLAIN_DUMP" "$CONTAINER:/tmp/restore.dump" >/dev/null \
  || fail "could not copy dump into throwaway container"
# Run the restore through the container's shell so Git Bash/MSYS does not
# translate the container-side /tmp path into a Windows host path.
docker exec "$CONTAINER" sh -c \
  'pg_restore -U postgres -d restore --clean --if-exists --no-owner --no-privileges --exit-on-error /tmp/restore.dump' \
  || fail "pg_restore failed"

ALEMBIC="$(docker exec "$CONTAINER" psql -U postgres -d restore -tAc \
  "SELECT version_num FROM alembic_version LIMIT 1" 2>/dev/null || true)"
ALEMBIC="$(printf '%s' "$ALEMBIC" | tr -d '[:space:]')"
[ -n "$ALEMBIC" ] || ALEMBIC="<missing>"
USERS="$(docker exec "$CONTAINER" psql -U postgres -d restore -tAc \
  "SELECT count(*) FROM users" | tr -d '[:space:]')"
TABLES="$(docker exec "$CONTAINER" psql -U postgres -d restore -tAc \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'" | tr -d '[:space:]')"

echo "restore_drill=ok"
echo "alembic_version=$ALEMBIC"
echo "users=$USERS"
echo "public_tables=$TABLES"
