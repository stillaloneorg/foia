#!/bin/sh
# Install the pre-push gate. Run again after any change to tools/gate.py, check.py or schema.py.
# The hook runs a copy kept in the Git directory, so it works on every branch, data included.
# Usage: sh tools/install-hooks.sh [tools-dir]   (tools-dir defaults to this checkout's tools/;
# tools/daily.sh passes the tools it took from origin/main). It refuses while core.hooksPath is set.
set -eu
top=$(git rev-parse --show-toplevel)
# A hooks path elsewhere would leave the gate out of every push.
if git config --get core.hooksPath > /dev/null; then
  echo "core.hooksPath is set: the pre-push gate would not run; unset it first" >&2
  exit 1
fi
src=${1:-$top/tools}
gitdir=$(git rev-parse --git-common-dir)
dest="$gitdir/hooks/foia-gate"
mkdir -p "$dest"
cp "$src/gate.py" "$src/check.py" "$src/schema.py" "$dest/"
cat > "$gitdir/hooks/pre-push" <<'HOOK'
#!/bin/sh
exec python3 "$(git rev-parse --git-common-dir)/hooks/foia-gate/gate.py" "$@"
HOOK
chmod +x "$gitdir/hooks/pre-push"
echo "pre-push gate installed"
