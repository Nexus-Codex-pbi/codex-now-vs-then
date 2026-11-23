#!/usr/bin/env bash
# Can the baseline fail? Apply two one-line mutations to legacy source, run the control,
# require a NON-zero difference count, then restore the file and require a clean tree.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
cd "$REPO"
[ -z "$(git status --porcelain -- src)" ] || { echo "REFUSE: src is not clean"; exit 2; }
F=src/visual.ts
fail=0
run_mutation() {
  local name="$1" anchor="$2" replacement="$3"
  local n; n=$(grep -cF -- "$anchor" "$F")
  if [ "$n" != "1" ]; then echo "$name: anchor matched $n times (need exactly 1)"; fail=1; return; fi
  python3 - "$F" "$anchor" "$replacement" <<'PY'
import sys
p, a, r = sys.argv[1:4]
s = open(p).read()
assert s.count(a) == 1
open(p, 'w').write(s.replace(a, r))
PY
  out=$(bash "$HERE/control.sh" absent); rc=$?
  git checkout -- "$F"
  echo "$out" | head -3
  same=$(echo "$out" | sed -n 's/^CONTROL absent: \([0-9]*\)\/\([0-9]*\) identical.*/\1/p')
  total=$(echo "$out" | sed -n 's/^CONTROL absent: \([0-9]*\)\/\([0-9]*\) identical.*/\2/p')
  changed=$(( total - same ))
  echo "MUTATION $name: $changed/$total files changed (control exit $rc)"
  if [ "$changed" -eq 0 ]; then echo "MUTATION $name: BASELINE CANNOT SEE THIS CHANGE"; fail=1; fi
  [ -z "$(git status --porcelain -- src)" ] || { echo "MUTATION $name: tree not clean after revert"; fail=1; }
}
run_mutation M1-geometry 'const margin = { left: 16, right: 16, top: 12, bottom: 8 };' 'const margin = { left: 16.5, right: 16, top: 12, bottom: 8 };'
# e52e660 made the aria label read formatVariance(row, true) (tooltip/aria text); the anchor follows it.
run_mutation M2-text '; Change ${this.formatVariance(row, true).varText}`)' '; Change: ${this.formatVariance(row, true).varText}`)'
# leave the bundle matching the (restored) source
node "$HERE/build.cjs" >/dev/null 2>&1
[ -z "$(git status --porcelain -- src)" ] && echo "tree clean after mutations" || { echo "TREE DIRTY"; fail=1; }
exit $fail
