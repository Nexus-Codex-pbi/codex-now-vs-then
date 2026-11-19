#!/usr/bin/env bash
# Do the content padding tests have teeth? Each mutation breaks one part of the padding in src/visual.ts,
# runs only the test that should notice (NVT_ONLY), requires a FAIL, restores the file.
# Refuses to run on a dirty src/.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"; cd "$REPO"
export NVT_OUT="${NVT_OUT:-/tmp/nvt-comet-harness}"
. "$HERE/mutlib.sh"
mut_refuse_dirty
mut() {
  [ -n "${MUT_FILTER:-}" ] && [[ "$1" != *"$MUT_FILTER"* ]] && return
  mutrun "$1" "$2" padding_tests.py "$3" "$4" "$5" "$NVT_OUT/padding-mutation-run.json"
}
V=src/visual.ts
# T2: left and right swapped in the applied inset
mut t2-left-right-swapped $V P02 'sc.style.padding = `${p.top}px ${p.right}px ${p.bottom}px ${p.left}px`;' 'sc.style.padding = `${p.top}px ${p.left}px ${p.bottom}px ${p.right}px`;'
# T3: the chart is drawn at the full width, ignoring the horizontal inset
mut t3-width-ignores-padding $V P03 'const drawWidth = Math.max(0, sc.clientWidth - p.left - p.right);' 'const drawWidth = Math.max(0, sc.clientWidth);'
# T4: the inset is put on the root element instead of inside it (cert 1180.2.5 dead zone)
mut t4-padding-on-root $V P04 'sc.style.padding = `${p.top}px ${p.right}px ${p.bottom}px ${p.left}px`;' 'this.target.style.padding = `${p.top}px ${p.right}px ${p.bottom}px ${p.left}px`;'
# T5: starvation rule switched off (the requested padding is always used)
mut t5-no-yield $V P05 'if (padScore(state) > 0 && !paddingIsZero(requested)) {' 'if (false) {'
# T6: no upper clamp
mut t6-no-upper-clamp $V P06 'return Math.min(CONTENT_PADDING_MAX, Math.max(0, Math.round(n)));' 'return Math.max(0, Math.round(n));'
mut_summary padding
