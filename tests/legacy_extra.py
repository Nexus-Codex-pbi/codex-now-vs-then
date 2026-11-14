#!/usr/bin/env python3
"""NEW legacy (Dumbbell) cases, separate from the original 30 in tests/baselines/{dom,png}.

These fixtures were added after the range guard (1180.2.4) turned out to blank charts that unchanged
main renders finitely. Their baselines (tests/baselines/legacy-extra) are captured from UNCHANGED main
(12d4e28) with --capture, then compared against the working tree by the control variants.

  # capture, against a bundle built from main (see tests/README.md)
  NVT_OUT=/tmp/nvt-main-out python3 tests/legacy_extra.py --capture
  # compare the working tree: absent / dumbbell / bogus markStyle must all equal main
  python3 tests/legacy_extra.py
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

HERE = Path(__file__).resolve().parent
BASE = HERE / 'baselines' / 'legacy-extra'
PERCAT = {'axisSettings': {'axisMode': 'perCategory'}}
TARGET_OFF = {'axisSettings': {'showTargetRange': False}}
TARGET_ON = {'axisSettings': {'showTargetRange': True}}

CASES = {
    # R1 reported: independent axes, one normal row plus an equal reading at 1e308
    'r1-indep-large-equal': ([{'category': 'Normal', 'now': 20, 'then': 10}, {'category': 'Large equal', 'now': 1e308, 'then': 1e308}], PERCAT),
    # R1 reported: one row, target high 1e308, Show Target Range off
    'r1-target-off': ([{'category': 'Normal', 'now': 20, 'then': 10, 'low': 0, 'high': 1e308}], TARGET_OFF),
    'r1-target-off-indep': ([{'category': 'Normal', 'now': 20, 'then': 10, 'low': 0, 'high': 1e308}], {**PERCAT, **TARGET_OFF}),
    # the same data with the band shown: bounds enter the domain on main whether or not it is drawn
    'r1-target-on': ([{'category': 'Normal', 'now': 20, 'then': 10, 'low': 0, 'high': 1e308}], TARGET_ON),
    # shared axis: a huge equal reading is a finite (if flattened) domain on main
    'r1-shared-large-equal': ([{'category': 'Normal', 'now': 20, 'then': 10}, {'category': 'Large equal', 'now': 1e308, 'then': 1e308}], {}),
}
VIEWPORTS = ('wide', 'narrow')
VARIANTS = {
    'absent': {},
    'dumbbell': {'comparisonSettings': {'markStyle': 'dumbbell'}},
    'bogus': {'comparisonSettings': {'markStyle': 'bogus'}},
}


def render_all(bundle, out, variant):
    results = {}
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        for name, (rows, objects) in CASES.items():
            for vp in VIEWPORTS:
                overlay = render.deep_merge(objects, VARIANTS[variant])
                case = f'{name}__light__{vp}'
                r = render.render_case(browser, bundle, case, rows, 'light', vp, overlay, out)
                results[case] = r
        browser.close()
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--capture', action='store_true')
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    bundle = render.OUT_ROOT / 'bundle' / 'visual.js'
    if not bundle.exists():
        sys.exit(f'missing bundle {bundle}')
    if args.capture:
        BASE.mkdir(parents=True, exist_ok=True)
        results = render_all(bundle, BASE, 'absent')
        info = {n: {'domContainsInfinity': 'Infinity' in (BASE / 'dom' / f'{n}.txt').read_text(),
                    'domContainsNaN': 'NaN' in (BASE / 'dom' / f'{n}.txt').read_text(),
                    'rows': (BASE / 'dom' / f'{n}.txt').read_text().count('metric-row'),
                    'renderingFailed': r.get('renderingFailed'), 'pageErrors': r.get('pageErrors'), 'exception': r.get('exception')}
                for n, r in results.items()}
        (BASE / 'manifest.json').write_text(json.dumps({
            'kind': 'legacy-extra-captured-from-main', 'sourceCommit': os.environ.get('NVT_SOURCE_COMMIT', ''),
            'cases': info}, indent=1) + '\n')
        print(json.dumps(info, indent=1))
        return
    out_root = Path(args.out) if args.out else render.OUT_ROOT / 'legacy-extra'
    manifest = json.loads((BASE / 'manifest.json').read_text())
    status = 0
    for variant in VARIANTS:
        out = out_root / variant
        render_all(bundle, out, variant)
        diff = []
        for case in manifest['cases']:
            a, b = BASE / 'dom' / f'{case}.txt', out / 'dom' / f'{case}.txt'
            same = b.exists() and a.read_bytes() == b.read_bytes()
            pa, pb = BASE / 'png' / f'{case}.png', out / 'png' / f'{case}.png'
            same = same and pb.exists() and pa.read_bytes() == pb.read_bytes()
            if not same:
                diff.append(case)
        print(f'LEGACY-EXTRA {variant}: {len(manifest["cases"]) - len(diff)}/{len(manifest["cases"])} identical to main')
        for case in diff:
            print('  DIFFERS', case)
        status = status or (1 if diff else 0)
    sys.exit(status)


if __name__ == '__main__':
    main()
