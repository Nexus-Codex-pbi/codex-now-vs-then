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
# Desktop round 1, item 2, where round 2 keeps the behaviour: title / notice / setup fitting, shed chrome
# reachable, scale-down below the minimum, padding capped at the box.
mut i2-title-not-fitted $V T27 'fit(this.titleEl, 0.4, 0.5);' 'void 0;'
mut i2-notice-height-ignored $V T27 'notices += flow(n);' 'notices += 0;'
mut i2-no-viewbox-scale $V T27 'this.svg.attr("viewBox", `0 0 ${virtualW} ${contentH}`)' 'this.svg'
mut i2-padding-larger-than-box $V T27 'if (sx === 1 && sy === 1) return p;' 'return p;'
mut i2-setup-message-not-fitted $V T27 'this.fitEmptyMessage(width, height);' 'void this.fitEmptyMessage;'
mut i2-shed-chrome-left-in-place $V T27 'el.style.top = "0";' 'void 0;'
mut i2-shed-title-no-tooltip $V T27 'this.appendShedTitle();' 'void 0;'
# Retired with "+N more" row shedding, which Desktop round 2 reverses (owner, 2026-11-19): i2-rows-not-fitted,
# i2-shed-rows-unnamed, i2-scrollbar-backstop-removed, i2-padding-yields-per-shed-row. Re-aimed:
# i2-padding-does-not-yield-to-rows is d2-padding-does-not-yield-to-scale (rows scrolling is not a fit state).
# Desktop round 2. Rule 1: rows scroll, chrome never causes scrolling.
# Dropped on measurement (2026-11-19, review run at 65c4c97): d2-chrome-never-yields (yieldChrome disabled)
# passed T27. The redraw backstop (a scroll range while the last row fits the room) sheds the same steps in
# the same order, one redraw per step, so yieldChrome only saves redraws; d2-scaled-chrome-scroll-not-yielded
# is the mutant that removes the backstop and is killed.
mut d2-caption-not-shed $V T27 'this.captionShed = level >= 1 || this.forcedShed >= 1;' 'this.captionShed = false;'
mut d2-chrome-yields-while-rows-scroll $V T27 '            setShed(0);
            return false;' '            return false;'
mut d2-not-enough-keeps-fitted-chrome $V T27 'if (!result.drawn && (yielded || fitted)) {' 'if (false) {'
mut d2-cut-caption-left-half-drawn $V T27 'need = this.chromeCutAtRest(sc);' 'need = 0;'
mut d2-scaled-chrome-scroll-not-yielded $V T27 'need = Math.max(need, this.forcedShed + 1);' 'need = Math.max(need, 0);'
mut d2-cut-notice-left-half-drawn $V T27 'need = Math.max(need, 3, this.forcedShed + 1);' 'need = Math.max(need, 0);'
mut d2-padding-does-not-yield-to-scale $V T27 'level: result.level + fitLevel' 'level: result.level'
# Rule 2: every row is drawn and the scale comes from all rows; the certified row scroller stays.
mut d2-root-overflow-hidden $V T27 '.style("overflow-y", "auto")' '.style("overflow-y", "hidden")'
mut d2-rows-and-scale-cut-to-the-room $V T27 'if (scale === 1) {
                    result = draw(rows, drawWidth);' 'if (scale === 1) {
                    result = draw(rows.slice(0, Math.max(1, Math.floor(rows.length * free / contentH))), drawWidth);'
# Rule 3: no horizontal range (the scrollbar takes its width before the width is read); inside the card.
mut d2-width-read-before-height $V T27 '                this.svg.attr("height", contentH * scale);
                const drawWidth = Math.max(0, sc.clientWidth - p.left - p.right);' '                const drawWidth = Math.max(0, sc.clientWidth - p.left - p.right);
                this.svg.attr("height", contentH * scale);'
# Re-anchored (2026-11-19): the constructor's height: 100% is overwritten by update() with the viewport
# height, so the first anchor was an equivalent mutant (it survived at 65c4c97).
mut d2-scroller-outside-card $V T27 'style("height", height + "px");' 'style("height", (height + 12) + "px");'
# Rule 7: Comet many rows in linear time (T28), with the fitted output unchanged (T18/T19/T22/T27).
# Dropped on measurement (2026-11-19, review run at c89e650): d7-one-fit-batch-per-label (one fitTexts call per
# label) and d7-prefetch-ignored (no batched width prefetch) both kept 4000 rows inside the 6000 ms budget and
# changed no output, so neither is a defect the rule-7 contract can see; the quadratic per-node fit is.
mut d7-trail-per-node-fit-restored $C T28 'const { thenText, nowText, change, showPair } = lines[idx];' 'const { thenText, nowText, change, showPair } = lines[idx]; ctx.fitLabel(ctx.svg.append("text").text(row.category).node() as SVGTextElement, 40 + idx % 7);'
# Re-aimed (2026-11-19): d7-batched-fit-off-by-one (accept only below width - 1) survived at 65c4c97 because a
# prefix rarely measures inside that 1 px band; the batched fit returning one character short is the defect.
mut d7-batched-fit-one-char-short $V T18,T19,T22,T27,T29 'out[job.i] = job.chars.slice(0, job.lo)' 'out[job.i] = job.chars.slice(0, Math.max(0, job.lo - 1))'
# Fix round 3 (review 2 of 2026-11-19): detected by the review matrix in scrollbars.py (NVT_ONLY=review).
mutsb() {
  [ -n "${MUT_FILTER:-}" ] && [[ "$1" != *"$MUT_FILTER"* ]] && return
  mutrun "$1" "$2" scrollbars.py review "$3" "$4" "$NVT_OUT/review-mutation-sb.json"
}
# Finding 3: main's chart/fallback choice.
mutsb f3-certified-width-ignored $V 'const certifiedChart = cw === null' 'const certifiedChart = true || cw === null'
mutsb f3-certified-width-without-main-scrollbar $V 'this.svg.attr("width", 0).attr("height", fullHeight());' 'this.svg.attr("width", 0).attr("height", 0);'
# Finding 2: a zero-height drawing keeps the fallback's accessible explanation.
mutsb f3-zero-height-fallback-no-title $V 'this.svg.append("title").text(enlargeText(rows.length)); // the fallback'"'"'s accessible name' 'void enlargeText;'
# Finding 1: the fallback is sized and judged at its settled width, and the scroll range costs padding.
mutsb f3-fallback-not-sized-in-render $V 'if (!result.drawn) this.sizeFallback(sc);' 'if (!result.drawn) void sc;'
mutsb f3-score-ignores-fallback-scroll $V '+ (state.scrolls ? 2 : 0) +' '+'
mutsb f3-no-final-yield $V 'if (!state.rendered && state.scrolls) {' 'if (false) {'
mut_summary review
