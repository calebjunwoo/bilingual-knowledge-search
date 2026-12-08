# shellcheck shell=bash
# Per-worktree environment for GENESIS. Source it from anywhere inside a checkout:
#
#   source scripts/wt-env.sh
#
# Every git worktree gets its own PostgreSQL database, derived from the worktree
# path, so parallel agents never share test or eval schemas:
#
#   genesis_wt_<worktree-dir-name>_<6-char path hash>
#
# The shared default database (genesis_engine) is never selected here.
# Nothing in this file reads secrets; it only sets connection and cache paths.

_gen_root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "wt-env: not inside a git checkout" >&2
  return 1 2>/dev/null || exit 1
}
# The main checkout is the parent of the shared .git directory.
_gen_common="$(cd "$_gen_root" && cd "$(git rev-parse --git-common-dir)" && pwd)"
_gen_main="$(dirname "$_gen_common")"

_gen_name="$(basename "$_gen_root" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9\n' '_' | cut -c1-30)"
_gen_hash="$(printf '%s' "$_gen_root" | shasum | cut -c1-6)"

export GENESIS_WORKTREE_ROOT="$_gen_root"
export GENESIS_WORKTREE_DB="genesis_wt_${_gen_name}_${_gen_hash}"
export GENESIS_DATABASE_URL="dbname=${GENESIS_WORKTREE_DB}"
export GENESIS_SCHEMA="${GENESIS_SCHEMA_OVERRIDE:-genesis}"
export GENESIS_TEST_SCHEMA="genesis_test"

# Reuse the main checkout's downloaded model (read-only) when this worktree has none.
if [ -d "$_gen_root/.models" ]; then
  export GENESIS_MODEL_CACHE="$_gen_root/.models"
elif [ -d "$_gen_main/.models" ]; then
  export GENESIS_MODEL_CACHE="$_gen_main/.models"
fi

# Reuse the main checkout's virtualenv when this worktree has none. The package is
# not installed into the venv; pytest and `python -m genesis` import it from the
# current checkout (pyproject: pythonpath = ["."]), so a shared venv is safe.
if [ -x "$_gen_root/.venv/bin/python" ]; then
  export GENESIS_PYTHON="$_gen_root/.venv/bin/python"
elif [ -x "$_gen_main/.venv/bin/python" ]; then
  export GENESIS_PYTHON="$_gen_main/.venv/bin/python"
else
  export GENESIS_PYTHON="${GENESIS_PYTHON:-python3}"
fi

# PostgreSQL client tools: PATH first, Homebrew postgresql@18 as a fallback.
if ! command -v psql >/dev/null 2>&1 && [ -d /opt/homebrew/opt/postgresql@18/bin ]; then
  export PATH="/opt/homebrew/opt/postgresql@18/bin:$PATH"
fi

unset _gen_root _gen_common _gen_main _gen_name _gen_hash
