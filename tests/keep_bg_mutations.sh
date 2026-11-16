#!/usr/bin/env bash
# Do the K (Keep report colours) and B (Show Background) cases have teeth? Each mutation edits one anchor in src/,
# rebuilds, runs only the cases it names, requires at least one FAIL, then restores the file.
# Refuses to run on a dirty src/. Usage: bash tests/keep_bg_mutations.sh [MUTATION_PREFIX ...]
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"; cd "$REPO"
export NVT_OUT="${NVT_OUT:-/tmp/nvt-comet-harness}"
[ -z "$(git status --porcelain -- src)" ] || { echo "REFUSE: src is not clean"; exit 2; }
ONLY=" $* "
fail=0
V=src/visual.ts
S=src/settings.ts
mut() {
  local name="$1" cases="$2" file="$3" anchor="$4" repl="$5"
  [ "$ONLY" = "  " ] || [[ "$ONLY" == *" ${name%%-*} "* ]] || return 0
  python3 - "$file" "$anchor" "$repl" <<'PY' || { echo "MUTATION $name: anchor did not match exactly once"; fail=1; return; }
import sys
p, a, r = sys.argv[1:4]
s = open(p).read()
assert s.count(a) == 1, s.count(a)
open(p, 'w').write(s.replace(a, r))
PY
  node "$HERE/build.cjs" > /dev/null 2>&1
  out=$(NVT_ONLY="$cases" python3 "$HERE/keep_bg_tests.py" "$NVT_OUT/keep-bg-mutation.json" 2>&1)
  git checkout -- "$file"
  echo "== MUTATION $name ($cases)"
  echo "$out" | grep -E '^FAIL|passed,' | cut -c1-220
  echo "$out" | grep -q '^FAIL' || { echo "MUTATION $name: THE TESTS DID NOT NOTICE"; fail=1; }
}
# A: Keep report colours
mut MA1-keep-ignored K01,K02 $V 'if (!isDefault && codex.mode !== "auto" && this.formattingSettings.codexTheme.keepsReportColours()) return userHex;' 'void 0;'
mut MA2-keep-in-auto-only K01 $S 'return this.currentMode() !== "auto" && this.keepReportColours.value === true;' 'return this.currentMode() === "auto" && this.keepReportColours.value === true;'
mut MA3-keep-takes-defaults K03 $V 'if (!isDefault && codex.mode !== "auto" && this.formattingSettings.codexTheme.keepsReportColours()) return userHex;' 'if (codex.mode !== "auto" && this.formattingSettings.codexTheme.keepsReportColours()) return userHex;'
mut MA4-direction-keep-ignored-dumbbell K01 $V 'const automaticDirection = (inkOverride && !keepColours) || (row.direction === "positive"
                ? comp.positiveColor.value.value === "#007064" && !isFxResolved(resolvedPositiveColor,' 'const automaticDirection = inkOverride || (row.direction === "positive"
                ? comp.positiveColor.value.value === "#007064" && !isFxResolved(resolvedPositiveColor,'
mut MA5-direction-keep-ignored-comet K01 $V 'const automaticDirection = (inkOverride && !keepColours) || (row.direction === "positive"
                ? comp.positiveColor.value.value === "#007064" && !isFxResolved(resolvedPositive,' 'const automaticDirection = inkOverride || (row.direction === "positive"
                ? comp.positiveColor.value.value === "#007064" && !isFxResolved(resolvedPositive,'
# B: Show Background
mut MB1-show-ignored B01,B02 $V 'const fillOff = !this.isHighContrast && this.formattingSettings.background.show.value === false;' 'const fillOff = false;'
mut MB2-show-off-in-hc B03,B04 $V 'const fillOff = !this.isHighContrast && this.formattingSettings.background.show.value === false;' 'const fillOff = this.formattingSettings.background.show.value === false;'
mut MB3-auto-ink-from-saved-colour B02 $V '            autoTheme = fgHex
' '            autoTheme = autoTheme !== undefined ? autoTheme : fgHex
'
mut MB4-forced-off-keeps-mode-ink B01,B05 $V '                css: "transparent", surfaceHex: autoSurface, theme: autoTheme, fillOff,' '                css: "transparent", surfaceHex: codex.surfaceHex, theme: codex.theme, fillOff,'
mut MB5-forced-off-still-paints B01,B05 $V '                css: "transparent", surfaceHex: autoSurface, theme: autoTheme, fillOff,' '                css: codex.mode === "auto" ? "transparent" : toRgba(codex.bgHex, codex.transparencyPct), surfaceHex: autoSurface, theme: autoTheme, fillOff,'
mut MB6-off-drops-border B03 $V '            applyBorder(sc, this.formattingSettings.visualBorder, {' '            if (this.formattingSettings.background.show.value !== false) applyBorder(sc, this.formattingSettings.visualBorder, {'
# C: fill off, fix round (every mode resolves page ink and chrome as Automatic; the forced mode keeps its accents)
# MC1 (fill off keeps codex.surfaceHex instead of the page) SURVIVED and is equivalent: with the fill off the codex
# copy is mode "auto", and nothing reads codex.surfaceHex in auto (forcedInk returns before it; inkOn passes its own
# surface). Dropped; receipt in tests/receipts/keep-bg-fix-mutations.txt.
mut MC2-no-page-chrome-lift B05 $V '        if (!this.fillOff) return css;' '        return css;'
mut MC3-marks-take-page-theme B01 $V '                accentTheme: codex.mode === "auto" ? autoTheme : codex.theme,' '                accentTheme: autoTheme,'
mut MC4-direction-text-keeps-mode-colour-comet B01 $V '            const textDir = !pageDirections ? dir
' '            const textDir = true ? dir
'
mut MC4b-direction-text-keeps-mode-colour-dumbbell B01 $V '            const textDir = !pageDirections ? dirColor
' '            const textDir = true ? dirColor
'
mut MC5-neutral-mark-from-page B01 $V '                : row.direction === "negative" ? negativeColor : (this.forcedOff ? neutralMark : neutralColor);
            const textDir = !pageDirections ? dirColor' '                : row.direction === "negative" ? negativeColor : neutralColor;
            const textDir = !pageDirections ? dirColor'
mut MC6-brackets-take-page-theme B01 $V '                glowMix: hc.active ? 0 : codex.neon ? codex.glow : (this.accentTheme === "dark" ? 55 : 0),' '                glowMix: hc.active ? 0 : codex.neon ? codex.glow : (theme === "dark" ? 55 : 0),'
mut MC7-off-under-hc B04 $V '        const fillOff = !this.isHighContrast && this.formattingSettings.background.show.value === false;' '        const fillOff = this.formattingSettings.background.show.value === false;'
# K: Track Color under Keep report colours
mut MK1-track-keep-ignored-comet K04 $V '                : (userHex === sentinelHex ? modeDefaultHex : userHex);
        const chrome = (userHex: string, modeTokenHex: string, sentinelHex: string): string =>
            codex && codex.mode !== "auto"
                ? (keepColours && userHex !== sentinelHex ? userHex : forcedChrome(' '                : (userHex === sentinelHex ? modeDefaultHex : userHex);
        const chrome = (userHex: string, modeTokenHex: string, sentinelHex: string): string =>
            codex && codex.mode !== "auto"
                ? (false ? userHex : forcedChrome('
mut MK2-track-keep-ignored-dumbbell K04 $V '        // token. Passing Auto through forcedChrome would paint the sentinel.
        const chrome = (userHex: string, modeTokenHex: string, sentinelHex: string): string =>
            codex && codex.mode !== "auto"
                ? (keepColours && userHex' '        // token. Passing Auto through forcedChrome would paint the sentinel.
        const chrome = (userHex: string, modeTokenHex: string, sentinelHex: string): string =>
            codex && codex.mode !== "auto"
                ? (false && userHex'
mut MK3-track-keep-takes-sentinel K04,K03 $V '                ? (keepColours && userHex !== sentinelHex ? userHex : forcedChrome(userHex, modeTokenHex, codex, userHex === sentinelHex))
                : (userHex === sentinelHex ? modeTokenHex : userHex);

        // Direction law:' '                ? (keepColours ? userHex : forcedChrome(userHex, modeTokenHex, codex, userHex === sentinelHex))
                : (userHex === sentinelHex ? modeTokenHex : userHex);

        // Direction law:'
node "$HERE/build.cjs" > /dev/null 2>&1
[ -z "$(git status --porcelain -- src)" ] && echo "src clean after mutations" || { echo "SRC DIRTY"; fail=1; }
exit $fail
