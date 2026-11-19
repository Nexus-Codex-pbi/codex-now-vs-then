#!/usr/bin/env bash
# THE CONTROL. Rebuild from the current source, render the 30 legacy cases three ways
# (markStyle absent, "dumbbell", "bogus") and diff each against tests/baselines.
# Prints "CONTROL <variant>: N/30 identical" and exits 1 on any difference. The registered deltas in
# tests/legacy_deltas.py are applied to the head DOM first (never to PNGs) and counted.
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
  python3 - "$HERE/baselines" "$NVT_OUT/control-$v" "$v" <<'PY' || status=1
import json, sys
from pathlib import Path
base, run, variant = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, str(base.parent))
import legacy_deltas  # registered legacy deltas, applied to the head DOM only
applied = 0
manifest = json.loads((base / 'manifest.json').read_text())
png_control = manifest.get('pngsAreControl', False)
names = sorted(p.stem for p in (base / 'dom').glob('*.txt'))
identical, different = 0, []
for n in names:
    a = (base / 'dom' / f'{n}.txt')
    b = (run / 'dom' / f'{n}.txt')
    head, n_sub = legacy_deltas.apply(b.read_text()) if b.exists() else ('', 0)
    applied += 1 if n_sub else 0
    ok = b.exists() and a.read_text() == head
    if ok and png_control:
        pa, pb = base / 'png' / f'{n}.png', run / 'png' / f'{n}.png'
        ok = pb.exists() and pa.read_bytes() == pb.read_bytes()
    if ok: identical += 1
    else: different.append(n)
print(f'CONTROL {variant}: {identical}/{len(names)} identical' + (f' (png compared: {png_control})' )
      + f' registered deltas {sorted(legacy_deltas.DELTAS)} applied in {applied}/{len(names)}')
for n in different: print('  DIFFERS', n)
sys.exit(0 if not different else 1)
PY
done
exit $status
