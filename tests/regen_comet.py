#!/usr/bin/env python3
"""Regenerate the comet expectations and review screenshots from the working tree.

  python3 tests/regen_comet.py        # needs `node tests/build.cjs` first
Writes tests/baselines/comet/{dom,png} (6 fixtures x 3 styles x 3 themes, wide), its manifest, and
tests/screenshots (normal, longlabels, negequal, shortmove, r5-change-text x 3 styles, plus arrow custom-labels x 3 themes x 2
viewports). The 30 legacy baselines are never touched.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
TMP = Path('/tmp/nvt-comet-harness/regen3')
R5 = {'comparisonSettings': {'varianceFormat': 'both', 'displayUnits': 'none', 'decimalPlaces': 6}, 'labelSettings': {'badgeFontSize': 20}}

CUSTOM = {'labelSettings': {'thenLabel': 'DEC 25', 'nowLabel': 'MAR 26', 'endpointLabelBold': True}}


def run(style, fixtures, cases, out, extra=None):
    overlay = {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': style}}
    for key, value in (extra or {}).items():
        overlay.setdefault(key, {}).update(value)
    cmd = ['python3', str(HERE / 'render.py'), '--out', str(out), '--matrix', 'comet', '--fixtures', fixtures,
           '--overlay', json.dumps(overlay), '--fullheight'] + (['--cases', cases] if cases else [])
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO)
    print(style, fixtures[:24], result.stdout.strip()[:110], result.stderr.strip()[:150])


def main():
    shutil.rmtree(TMP, ignore_errors=True)
    base = 'normal,sort,downgood,bands,negequal,longlabels'
    for style in ('tapered', 'arrow', 'trail'):
        run(style, base, 'wide', TMP / 'base' / style)
        run(style, 'normal,longlabels,negequal,shortmove', '', TMP / 'shots' / style)
        run(style, 'r5-change-text', '', TMP / 'r5' / style, R5)
        if style == 'arrow':  # Fix F: custom Then/Now headings must not collide
            run(style, 'custom-labels', '', TMP / 'custom' / style, CUSTOM)
    comet = HERE / 'baselines' / 'comet'
    shots = HERE / 'screenshots'
    for d in (comet / 'dom', comet / 'png'):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
    shutil.rmtree(shots, ignore_errors=True)
    shots.mkdir(parents=True)
    for style in ('tapered', 'arrow', 'trail'):
        for f in (TMP / 'base' / style / 'dom').glob('*.txt'):
            shutil.copy(f, comet / 'dom' / f'{style}__{f.name}')
        for f in (TMP / 'base' / style / 'png').glob('*.png'):
            shutil.copy(f, comet / 'png' / f'{style}__{f.name}')
        for kind in ('shots', 'r5', 'custom'):
            for f in (TMP / kind / style / 'png').glob('*.png'):
                shutil.copy(f, shots / f'{style}__{f.name}')
    subprocess.run(['python3', str(HERE / 'make_manifest.py'), str(comet), 'false', 'comet-first-time-expectations'], cwd=REPO)


if __name__ == '__main__':
    main()
