#!/usr/bin/env bash
# Manage the isolated database of the current git worktree.
#
#   scripts/wt-db.sh env        print the exports for this worktree
#   scripts/wt-db.sh create     create the worktree database (+ pgvector) if missing
#   scripts/wt-db.sh status     show database, applied migrations and schemas
#   scripts/wt-db.sh migrate    apply migrations to the CLI schema in the worktree DB
#   scripts/wt-db.sh test [...] create if needed, then run pytest (extra args passed on)
#   scripts/wt-db.sh verify     create, migration round trip on a scratch schema, full pytest
#   scripts/wt-db.sh drop       drop the worktree database (only genesis_wt_* names)
#
# Only databases named genesis_wt_* are ever created or dropped.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Resolve the worktree from this script's location, not the caller's directory.
cd "$here/.."
# shellcheck source=wt-env.sh
source "$here/wt-env.sh"
cd "$GENESIS_WORKTREE_ROOT"

db="$GENESIS_WORKTREE_DB"
case "$db" in
  genesis_wt_*) ;;
  *) echo "wt-db: refusing to manage database '$db' (expected genesis_wt_*)" >&2; exit 2 ;;
esac

exists() {
  [ "$(psql -d postgres -Atqc "SELECT 1 FROM pg_database WHERE datname = '$db'")" = "1" ]
}

create() {
  if exists; then
    echo "database $db exists"
  else
    createdb "$db"
    echo "created database $db"
  fi
  PGOPTIONS="-c client_min_messages=warning" psql -d "$db" -qc "CREATE EXTENSION IF NOT EXISTS vector SCHEMA public" >/dev/null
}

cmd="${1:-env}"
[ $# -gt 0 ] && shift

case "$cmd" in
  env)
    echo "export GENESIS_WORKTREE_DB=$GENESIS_WORKTREE_DB"
    echo "export GENESIS_DATABASE_URL='$GENESIS_DATABASE_URL'"
    echo "export GENESIS_SCHEMA=$GENESIS_SCHEMA"
    echo "export GENESIS_TEST_SCHEMA=$GENESIS_TEST_SCHEMA"
    echo "export GENESIS_MODEL_CACHE='${GENESIS_MODEL_CACHE:-}'"
    echo "export GENESIS_PYTHON='$GENESIS_PYTHON'"
    ;;
  create)
    create
    ;;
  status)
    if ! exists; then echo "database $db: missing (run: scripts/wt-db.sh create)"; exit 0; fi
    echo "database $db"
    psql -d "$db" -Atc "SELECT 'schema '||nspname FROM pg_namespace WHERE nspname LIKE 'genesis%' ORDER BY 1"
    psql -d "$db" -Atc "SELECT 'migration '||version FROM ${GENESIS_SCHEMA}.schema_migrations ORDER BY 1" 2>/dev/null \
      || echo "schema $GENESIS_SCHEMA: no migrations yet"
    ;;
  migrate)
    create
    "$GENESIS_PYTHON" -m genesis migrate "$@"
    ;;
  test)
    create
    "$GENESIS_PYTHON" -m pytest "$@"
    ;;
  verify)
    create
    echo "== migration round trip (up / down / up) on scratch schema genesis_verify"
    GENESIS_SCHEMA=genesis_verify "$GENESIS_PYTHON" -m genesis migrate
    GENESIS_SCHEMA=genesis_verify "$GENESIS_PYTHON" -m genesis migrate --down
    GENESIS_SCHEMA=genesis_verify "$GENESIS_PYTHON" -m genesis migrate
    PGOPTIONS="-c client_min_messages=warning" psql -d "$db" -qc "DROP SCHEMA genesis_verify CASCADE"
    echo "== full test suite"
    "$GENESIS_PYTHON" -m pytest -q "$@"
    ;;
  drop)
    if exists; then dropdb "$db"; echo "dropped database $db"; else echo "database $db: missing"; fi
    ;;
  *)
    sed -n '2,12p' "$0"; exit 2 ;;
esac
