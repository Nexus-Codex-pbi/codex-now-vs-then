"""Compare one control render directory against tests/baselines. Usage: control_compare.py BASE RUN VARIANT

Per legacy case:
  identical                DOM (after the general deltas) and PNG byte-equal to the baseline
  browser                  DOM equal only after Chrome 157's color-mix normalisation (baselines are Chrome 152, which
                           wrote "color-mix(in srgb, X 55%, transparent)"; 157 writes the complement "transparent 45%").
                           A DOM-only browser difference, counted as identical and reported (as pbiKpiSparklineCard
                           ce0634b does); the PNG must still be byte-equal.
  registered               a case named by a CASE_DELTAS entry: its DOM must differ from the baseline as rendered and
                           equal it after that entry's rewrite (PNGs are never rewritten, so the PNG is not compared)
  registered but identical a registered case that already equals the baseline without the rewrite: FAIL
  differs                  anything else: FAIL
Exit 1 on any FAIL. The first line keeps "CONTROL <variant>: N/M identical" (N = identical + browser + registered),
which mutation_check.sh reads."""
import json
import re
import sys
from pathlib import Path

base, run, variant = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import legacy_deltas  # noqa: E402

COLOR_MIX = re.compile(r'color-mix\(in srgb, (.+?) ([\d.]+)%, ([^()]+?(?:\([^()]*\))?) ([\d.]+)%\)')


def mix_norm(text):
    return COLOR_MIX.sub(lambda m: f'color-mix(in srgb, {m.group(1)} {m.group(2)}%, {m.group(3)})'
                         if abs(float(m.group(2)) + float(m.group(4)) - 100) < 1e-9 else m.group(0), text)


manifest = json.loads((base / 'manifest.json').read_text())
png_control = manifest.get('pngsAreControl', False)
names = sorted(p.stem for p in (base / 'dom').glob('*.txt'))
applied = 0
identical, browser, registered, reg_identical, different = [], [], [], [], []
for n in names:
    b = run / 'dom' / f'{n}.txt'
    if not b.exists():
        different.append(n)
        continue
    want = (base / 'dom' / f'{n}.txt').read_text()
    head, k = legacy_deltas.apply(b.read_text())
    applied += 1 if k else 0
    pa, pb = base / 'png' / f'{n}.png', run / 'png' / f'{n}.png'
    png_same = (not png_control) or (pb.exists() and pa.read_bytes() == pb.read_bytes())
    raw_same = want == head
    mix_same = mix_norm(want) == mix_norm(head)
    if legacy_deltas.registered(n):
        if mix_same and png_same:
            reg_identical.append(n)
            continue
        rewritten, subs = legacy_deltas.apply_case(head, n)
        (registered if subs and mix_norm(rewritten) == mix_norm(want) else different).append(n)
        continue
    if raw_same and png_same:
        identical.append(n)
    elif mix_same and png_same:
        browser.append(n)
    else:
        different.append(n)

ok = len(identical) + len(browser) + len(registered)
n_reg = sum(1 for n in names if legacy_deltas.registered(n))
print(f'CONTROL {variant}: {ok}/{len(names)} identical (png compared: {png_control}) registered deltas '
      f'{sorted(legacy_deltas.DELTAS)} applied in {applied}/{len(names)}; DOM equal only after Chrome 157 color-mix '
      f'normalisation: {len(browser)}; case deltas {sorted(legacy_deltas.CASE_DELTAS)}: differ as registered '
      f'{len(registered)}/{n_reg}, registered but identical {len(reg_identical)}')
for n in browser:
    print('  BROWSER', n)
for n in reg_identical:
    print('  REGISTERED BUT IDENTICAL', n)
for n in different:
    print('  DIFFERS', n)
sys.exit(0 if not different and not reg_identical else 1)
