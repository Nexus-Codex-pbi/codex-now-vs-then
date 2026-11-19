#!/usr/bin/env bash
# Do the review-finding tests (R1 T15, R2 T16, R3 T17, R5 T18/T19) have teeth? Each mutation reverts or
# breaks one fix in src/, runs only the tests that should notice (NVT_ONLY), requires a FAIL, restores src.
# Refuses to run on a dirty src/.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"; cd "$REPO"
export NVT_OUT="${NVT_OUT:-/tmp/nvt-comet-harness}"
. "$HERE/mutlib.sh"
mut_refuse_dirty
mut() {
  [ -n "${MUT_FILTER:-}" ] && [[ "$1" != *"$MUT_FILTER"* ]] && return
  mutrun "$1" "$2" comet_tests.py "$3" "$4" "$5" "$NVT_OUT/review-mutation-run.json"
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
# Desktop round 1, item 0 (fix/many-rows merged): the 30000 reduction and the batched measurement.
mut i0-data-reduction-back-to-1000 capabilities.json T17 '"count": 30000' '"count": 1000'
mut i0-dumbbell-per-node-fit-restored $V T26 'const fittedCategory = categoryFit.get(String(row.category));
            if (fittedCategory !== null) {' 'const fittedCategory = categoryFit.get(String(row.category));
            this.fitCategoryLabel(categoryLabel.node(), categoryWidth - 8);
            if (false) {'
# Desktop round 1, item 2: no scrollbar, nothing half drawn, shed content reachable.
mut i2-rows-not-fitted $V T27 'if (overflows || (result.drawn' 'if (false && (result.drawn'
mut i2-title-not-fitted $V T27 'fit(this.titleEl, 0.4, 0.5);' 'void 0;'
mut i2-notice-height-ignored $V T27 'notices += flow(n);' 'notices += 0;'
mut i2-no-viewbox-scale $V T27 'this.svg.attr("viewBox", `0 0 ${virtualW} ${virtualH}`)' 'this.svg'
mut i2-shed-rows-unnamed $V T27 'this.appendFitNotice(rows.slice(k), h + 12, drawWidth);' 'void 0;'
mut i2-scrollbar-backstop-removed $V T27 '.style("overflow-y", "hidden")' '.style("overflow-y", "auto")'
mut i2-padding-does-not-yield-to-rows $V T27 'level: result.level + fitLevel' 'level: result.level'
mut i2-padding-yields-per-shed-row $V T27 'fitLevel = FIT_SHED;' 'fitLevel = FIT_SHED + Math.min(rows.length - k, 999) * 100;'
mut i2-padding-larger-than-box $V T27 'if (sx === 1 && sy === 1) return p;' 'return p;'
mut i2-setup-message-not-fitted $V T27 'this.fitEmptyMessage(width, height);' 'void this.fitEmptyMessage;'
mut i2-shed-chrome-left-in-place $V T27 'el.style.top = "0";' 'void 0;'
mut i2-shed-title-no-tooltip $V T27 'this.appendShedTitle();' 'void 0;'
mut_summary review
