#!/usr/bin/env bash
# Do the review-finding tests (R1 T15, R2 T16, R3 T17, R5 T18/T19) have teeth? Each mutation reverts or
# breaks one fix in src/, runs only the tests that should notice (NVT_ONLY), requires a FAIL, restores src.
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
  out=$(NVT_ONLY="$only" python3 "$HERE/comet_tests.py" "$NVT_OUT/review-mutation-run.json" 2>&1)
  git checkout -- "$file"
  echo "== MUTATION $name"
  echo "$out" | grep -E '^FAIL|passed,' | cut -c1-260
  echo "$out" | grep -q '^FAIL' || { echo "MUTATION $name: THE TESTS DID NOT NOTICE"; fail=1; }
}
V=src/visual.ts; C=src/cometStyles.ts
# R1
mut r1-shared-headroom-3x-restored $V T15 'return Number.isFinite(span) && this.domainUsable(min, max, span * 0.08 || 1);' 'return Number.isFinite(span) && this.domainUsable(min, max, span * 3 || 1);'
mut r1-independent-rows-not-omitted $V T15 'if (this.rowDomainUsable(row)) return true;' 'if (true) return true;'
mut r1-shared-overflow-not-detected $V T15 'return Number.isFinite(span) && this.domainUsable(min, max, span * 0.08 || 1);' 'return true;'
mut r1-global-guard-on-independent-axes $V T15 'axisMode !== "perCategory" && !this.sharedDomainUsable(rows)' '(() => { let lo = Infinity; let hi = -Infinity; for (const r of rows) { lo = Math.min(lo, r.nowValue, r.thenValue); hi = Math.max(hi, r.nowValue, r.thenValue); } return !this.domainUsable(lo, hi, (hi - lo) * 3); })()'
# R2
mut r2-show-labels-ignored $V T16 'showLabels: lbl.showLabels.value,' 'showLabels: true,'
mut r2-trail-then-font-hardcoded $C T16 'span(thenText, ctx.then, ctx.then.color, "nvt-then-value", pairSize)' 'span(thenText, ctx.then, ctx.mutedInk, "nvt-then-value", pairSize)'
mut r2-tapered-badge-sizes-layout $C T16 'style === "arrow" && ctx.showBadge ? ctx.badge.size + 8 : 0' 'ctx.showBadge ? ctx.badge.size + 8 : 0'
mut r2-arrow-shaft-ignores-connector-width $C T16 'clamp(2 * connectorScale(ctx), 1, 6)' '2'
mut r2-trail-band-ignores-connector-width $C T16 'clamp((ctx.trackHeight + 2) * connectorScale(ctx), 2, 14)' 'ctx.trackHeight + 2'
mut r2-tapered-tail-ignores-connector-width $C T16 'r * 0.85 * connectorScale(ctx)' 'r * 0.85'
# R3
mut r3-cap-check-removed $V T17 '|| (this.categoricalCategories?.values?.length ?? 0) >= CATEGORY_CAP' '|| false'
mut r3-segment-marker-ignored $V T17 'cometIncomplete = !!dataView?.metadata?.segment' 'cometIncomplete = false'
mut r3-constant-drifts-from-capabilities $C T17 'export const CATEGORY_CAP = 30000;' 'export const CATEGORY_CAP = 29999;'
mut r3-notice-in-dumbbell-too $V T17 'if (cometIncomplete) this.appendDataNotice();' 'if (cometIncomplete || !!dataView?.metadata?.segment) this.appendDataNotice();'
# R5
mut r5-change-text-not-fitted $C T18,T19 'if (change && avail - rightW - nameGap < nameMin) {' 'if (false) {'
node "$HERE/build.cjs" > /dev/null 2>&1
[ -z "$(git status --porcelain -- src)" ] && echo "src clean after mutations" || { echo "SRC DIRTY"; fail=1; }
exit $fail
