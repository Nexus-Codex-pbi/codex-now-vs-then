#!/usr/bin/env bash
# Do the Comet tests have teeth? Apply one-line mutations to src/cometStyles.ts, run the battery,
# require at least one FAIL, then restore the file. Refuses to run on a dirty src/.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"; cd "$REPO"
export NVT_OUT="${NVT_OUT:-/tmp/nvt-comet-harness}"
[ -z "$(git status --porcelain -- src)" ] || { echo "REFUSE: src is not clean"; exit 2; }
fail=0
mut() {
  local name="$1" anchor="$2" repl="$3"
  python3 - "$anchor" "$repl" <<'PY' || { echo "MUTATION $name: anchor did not match exactly once"; fail=1; return; }
import sys
a, r = sys.argv[1:3]
p = 'src/cometStyles.ts'
s = open(p).read()
assert s.count(a) == 1, s.count(a)
open(p, 'w').write(s.replace(a, r))
PY
  node "$HERE/build.cjs" > /dev/null 2>&1
  out=$(python3 "$HERE/comet_tests.py" "$NVT_OUT/mutation-run.json" 2>&1)
  git checkout -- src/cometStyles.ts
  echo "== MUTATION $name"
  echo "$out" | grep -E '^FAIL|passed,' | cut -c1-200
  echo "$out" | grep -q '^FAIL' || { echo "MUTATION $name: THE TESTS DID NOT NOTICE"; fail=1; }
}
mut tail-from-left-edge 'd", `M${thenX} ${cy}L${nowX} ${cy - half}' 'd", `M${chartLeft} ${cy}L${nowX} ${cy - half}'
mut aria-label-differs '; Change ${ctx.variance(row).varText}`)' '; Change: ${ctx.variance(row).varText}`)'
mut equal-row-draws-arrow 'if (row.change === 0) {
            drawEqual(g, ctx, idx, nowX, cy, r, col.dir);
        } else {
            const dx = nowX - thenX;' 'if (false) {
            drawEqual(g, ctx, idx, nowX, cy, r, col.dir);
        } else {
            const dx = nowX - thenX;'
mut trail-full-height-gridlines ': { rowH, count: rows.length, top: trackCy - bandHalf - 3, bottom: trackCy + bandHalf + 3 });' ': undefined);'
mut arrow-head-shrinks-to-the-move '`M${nowX} ${cy}L${nowX - s * ARROW_HEAD} ${cy - 4.5}L${nowX - s * ARROW_HEAD} ${cy + 4.5}Z`' '`M${nowX} ${cy}L${nowX - s * Math.min(8, Math.abs(dx))} ${cy - 4.5}L${nowX - s * Math.min(8, Math.abs(dx))} ${cy + 4.5}Z`'
mut arrow-tip-off-now 'd", `M${nowX} ${cy}L${nowX - s * ARROW_HEAD}' 'd", `M${nowX - 2 * s} ${cy}L${nowX - s * ARROW_HEAD}'
mut arrow-head-points-backward '`M${nowX} ${cy}L${nowX - s * ARROW_HEAD} ${cy - 4.5}L${nowX - s * ARROW_HEAD} ${cy + 4.5}Z`' '`M${nowX} ${cy}L${nowX + s * ARROW_HEAD} ${cy - 4.5}L${nowX + s * ARROW_HEAD} ${cy + 4.5}Z`'
# Desktop 1 item 1: Comet negatives use U+2212 (T25). Restoring the hyphen must be caught.
mut minus-restored-to-hyphen 'export const MINUS = "\u2212";' 'export const MINUS = "-";'
mut minus-tooltip-skipped 'cometMinus((rowRef.change >= 0 ? "+" : "")' '((rowRef.change >= 0 ? "+" : "")'
node "$HERE/build.cjs" > /dev/null 2>&1
[ -z "$(git status --porcelain -- src)" ] && echo "src clean after mutations" || { echo "SRC DIRTY"; fail=1; }
exit $fail
