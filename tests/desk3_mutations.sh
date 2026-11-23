#!/usr/bin/env bash
# Desktop findings round 3: do tests/desk3_cases.py's cases have teeth? One mutant per fix (mutlib.sh rules).
# Refuses to run on a dirty src/.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"; cd "$REPO"
export NVT_OUT="${NVT_OUT:-/tmp/nvt-comet-harness}"
. "$HERE/mutlib.sh"
mut_refuse_dirty
R="$NVT_OUT/desk3-mutation-run.json"
# Fix 1: the Dumbbell narrows its name column and drops its value labels before it gives up (D1 Dumbbell).
# (Two earlier anchors survived: dropping '|| !certifiedChart' (at 300x200 the plot is too narrow by width alone) and
# giving up where the values drop (300x200 keeps its values once narrowed). This one restores a8eacee's give-up.)
mutrun dumbbell-no-narrowing src/visual.ts desk3_cases.py D1__dumbbell__300x200 \
  'if (chartWidth < minChart || !certifiedChart) {' \
  'if (chartWidth < minChart || !certifiedChart) { this.svg.append("title").text(enlargeText(rows.length)); return false; } if (false) {' "$R"
# Fix 1: Tapered and Arrow take the last, narrow step (a fifth for the names, a 72 px plot) before the Enlarge message.
mutrun arrow-no-narrow-step src/cometStyles.ts desk3_cases.py D1__arrow__260x180 \
  'now: !ctx.showBadge, min: MIN_CHART_NARROW }' 'now: !ctx.showBadge, min: MIN_CHART }' "$R"
# Fix 2: the title is shed only when the title and one row cannot both fit (D2 Arrow).
mutrun title-shed-with-room src/visual.ts desk3_cases.py D2__arrow__300x200 \
  '+ oneRow() <= inner + 0.5) return true;' '+ oneRow() <= -1) return true;' "$R"
mut_summary desk3
