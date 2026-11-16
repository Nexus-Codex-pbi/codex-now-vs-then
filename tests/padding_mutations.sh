#!/usr/bin/env bash
# Do the content padding tests have teeth? Each mutation breaks one part of the padding in src/visual.ts,
# runs only the test that should notice (NVT_ONLY), requires a FAIL, restores the file.
# Refuses to run on a dirty src/.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"; cd "$REPO"
export NVT_OUT="${NVT_OUT:-/tmp/nvt-comet-harness}"
[ -z "$(git status --porcelain -- src)" ] || { echo "REFUSE: src is not clean"; exit 2; }
fail=0
mut() {
  local name="$1" file="$2" only="$3" anchor="$4" repl="$5"
  [ -n "${MUT_FILTER:-}" ] && [[ "$name" != *"$MUT_FILTER"* ]] && return
  python3 - "$file" "$anchor" "$repl" <<'PY' || { echo "MUTATION $name: anchor did not match exactly once"; fail=1; return; }
import sys
p, a, r = sys.argv[1:4]
s = open(p).read()
assert s.count(a) == 1, s.count(a)
open(p, 'w').write(s.replace(a, r))
PY
  node "$HERE/build.cjs" > /dev/null 2>&1
  out=$(NVT_ONLY="$only" python3 "$HERE/padding_tests.py" "$NVT_OUT/padding-mutation-run.json" 2>&1)
  git checkout -- "$file"
  echo "== MUTATION $name (expects $only to fail)"
  echo "$out" | grep -E '^FAIL|^PASS|passed,' | cut -c1-260
  echo "$out" | grep -q "^FAIL $only" || { echo "MUTATION $name: THE TESTS DID NOT NOTICE"; fail=1; }
}
V=src/visual.ts
# T2: left and right swapped in the applied inset
mut t2-left-right-swapped $V P02 'sc.style.padding = `${p.top}px ${p.right}px ${p.bottom}px ${p.left}px`;' 'sc.style.padding = `${p.top}px ${p.left}px ${p.bottom}px ${p.right}px`;'
# T3: the chart is drawn at the full width, ignoring the horizontal inset
mut t3-width-ignores-padding $V P03 'const innerWidth = (): number => Math.max(0, sc.clientWidth - p.left - p.right);' 'const innerWidth = (): number => Math.max(0, sc.clientWidth);'
# T4: the inset is put on the root element instead of inside it (cert 1180.2.5 dead zone)
mut t4-padding-on-root $V P04 'sc.style.padding = `${p.top}px ${p.right}px ${p.bottom}px ${p.left}px`;' 'this.target.style.padding = `${p.top}px ${p.right}px ${p.bottom}px ${p.left}px`;'
# T5: starvation rule switched off (the requested padding is always used)
mut t5-no-yield $V P05 'if (padScore(state) > 0 && !paddingIsZero(requested)) {' 'if (false) {'
# T6: no upper clamp
mut t6-no-upper-clamp $V P06 'return Math.min(CONTENT_PADDING_MAX, Math.max(0, Math.round(n)));' 'return Math.max(0, Math.round(n));'
node "$HERE/build.cjs" > /dev/null 2>&1
[ -z "$(git status --porcelain -- src)" ] && echo "src clean after mutations" || { echo "SRC DIRTY"; fail=1; }
exit $fail
