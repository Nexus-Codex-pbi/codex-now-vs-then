#!/usr/bin/env bash
# Do the Comet tests have teeth? Apply one-line mutations to src/cometStyles.ts, run the battery,
# require at least one FAIL, then restore the file. Refuses to run on a dirty src/.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"; cd "$REPO"
export NVT_OUT="${NVT_OUT:-/tmp/nvt-comet-harness}"
. "$HERE/mutlib.sh"
mut_refuse_dirty
mut() {
  mutrun "$1" src/cometStyles.ts comet_tests.py "" "$2" "$3" "$NVT_OUT/mutation-run.json"
}
mut tail-from-left-edge 'd", `M${thenX} ${cy}L${nowX} ${cy - half}' 'd", `M${chartLeft} ${cy}L${nowX} ${cy - half}'
# e52e660: the aria label reads ctx.variance(row, true) (tooltip/aria text); the anchor follows it.
mut aria-label-differs '; Change ${ctx.variance(row, true).varText}`)' '; Change: ${ctx.variance(row, true).varText}`)'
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
# e52e660 moved the tooltip's Percentage Change text out of cometStyles.ts into the ctx.changePct closure in
# src/visual.ts (formatChangePct through the shared formatter); the mutant follows it there (T25 'tips').
mutrun minus-tooltip-skipped src/visual.ts comet_tests.py "" \
  'changePct: (row) => cometMinus(this.formatChangePct(row as MetricRow)),' \
  'changePct: (row) => (this.formatChangePct(row as MetricRow)),' "$NVT_OUT/mutation-run.json"
# Round 5 item 2 (T33): a card too small for one row says "Enlarge to see N rows"; dropping the message must be caught.
mutrun small-card-empty-body src/visual.ts comet_tests.py T33 \
  'if (this.svg.select("text").empty()) this.drawEnlargeMessage(sc, rows.length, theme);' \
  'if (this.svg.select("text").empty() && rows.length < 0) this.drawEnlargeMessage(sc, rows.length, theme);' "$NVT_OUT/mutation-run.json"
# Round 6 (T33): the scroll viewport is snapped to whole rows; dropping the clip must be caught.
mutrun small-card-row-half-drawn src/visual.ts comet_tests.py T33 \
  'if (cut) node.style.clipPath = `inset(0px 0px ${Math.max(0, svgBox.height - at)}px 0px)`;' \
  'if (cut && at < 0) node.style.clipPath = `inset(0px 0px ${Math.max(0, svgBox.height - at)}px 0px)`;' "$NVT_OUT/mutation-run.json"
mut_summary comet
