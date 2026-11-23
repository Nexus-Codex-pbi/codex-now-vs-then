#!/usr/bin/env bash
# THE CONTROL. Rebuild from the current source, render the 30 legacy cases three ways
# (markStyle absent, "dumbbell", "bogus") and diff each against tests/baselines.
# Prints "CONTROL <variant>: N/30 identical" and exits 1 on any difference (tests/control_compare.py): registered
# deltas in tests/legacy_deltas.py are applied to the head DOM first (never to PNGs) and counted; a case delta
# (zero-change-unsigned) must make its named cases differ, and Chrome 157's color-mix serialisation is browser class.
# Usage: bash tests/control.sh [variant ...]   (default: absent dumbbell bogus defaults)
# defaults = Keep report colours false and Show Background true written explicitly.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export NVT_OUT="${NVT_OUT:-/tmp/nvt-comet-harness}"
VARIANTS=("$@"); [ ${#VARIANTS[@]} -eq 0 ] && VARIANTS=(absent dumbbell bogus defaults)
node "$HERE/build.cjs" > "$NVT_OUT.build.log" 2>&1 || { cat "$NVT_OUT.build.log"; echo "CONTROL: build failed"; exit 2; }
status=0
for v in "${VARIANTS[@]}"; do
  case "$v" in
    absent)   overlay='{}' ;;
    dumbbell) overlay='{"comparisonSettings":{"markStyle":"dumbbell"}}' ;;
    bogus)    overlay='{"comparisonSettings":{"markStyle":"bogus"}}' ;;
    defaults) overlay='{"codexTheme":{"keepReportColours":false},"background":{"show":true}}' ;;
    *) echo "unknown variant $v"; exit 2 ;;
  esac
  python3 "$HERE/render.py" --out "$NVT_OUT/control-$v" --overlay "$overlay" --matrix baseline > "$NVT_OUT/control-$v.log" 2>&1
  python3 -B "$HERE/control_compare.py" "$HERE/baselines" "$NVT_OUT/control-$v" "$v" || status=1
done
exit $status
