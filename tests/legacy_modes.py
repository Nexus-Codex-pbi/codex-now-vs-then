#!/usr/bin/env python3
"""Legacy dumbbell in BOTH page modes, against main and against the shipped package.

control.sh compares the head with the committed baselines, which were rendered in quirks mode only.
This renders the 30 baseline cases (markStyle absent) in quirks and standards with three bundles:
  head    - $NVT_OUT/bundle/visual.js (node tests/build.cjs)
  main    - main built in a temporary detached worktree (removed afterwards)
  shipped - the JS + CSS inside dist/<shipped>.pbiviz, loaded through powerbi.visuals.plugins
and requires head == main and head == shipped, DOM text and PNG bytes, per case and mode.

A registered delta (--delta NAME) is a named, reasoned DOM rewrite applied to the HEAD side only,
so the comparison proves it is the ONLY difference; PNGs are never rewritten.
Usage: NVT_CHROME=... python3 tests/legacy_modes.py [--delta NAME ...]"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT = Path(os.environ.get('NVT_OUT', '/tmp/nvt-comet-harness'))
SHIPPED = REPO / 'dist' / 'codexNowVsThenB2C6CB414F6F4EE09B03B9AA6D829742.1.1.0.30.pbiviz'

sys.path.insert(0, str(HERE))
from legacy_deltas import DELTAS  # noqa: E402  registered legacy deltas, head DOM only


def build_main():
    wt = OUT / 'legacy-main-wt'
    subprocess.run(['git', 'worktree', 'remove', '--force', str(wt)], cwd=REPO, capture_output=True)
    subprocess.run(['git', 'worktree', 'add', '--detach', str(wt), 'main'], cwd=REPO, check=True, capture_output=True)
    try:
        (wt / 'node_modules').symlink_to(REPO / 'node_modules')
        (wt / 'tests').mkdir(exist_ok=True)
        for f in ('build.cjs', 'source-loader.cjs', 'style-loader.cjs'):
            shutil.copy(HERE / f, wt / 'tests' / f)
        env = dict(os.environ, NVT_OUT=str(OUT / 'legacy-main'))
        subprocess.run(['node', str(wt / 'tests' / 'build.cjs')], cwd=wt, env=env, check=True, capture_output=True)
    finally:
        subprocess.run(['git', 'worktree', 'remove', '--force', str(wt)], cwd=REPO, capture_output=True)
    return OUT / 'legacy-main' / 'bundle' / 'visual.js'


def build_shipped():
    z = zipfile.ZipFile(SHIPPED)
    name = next(n for n in z.namelist() if n.endswith('.pbiviz.json'))
    d = json.loads(z.read(name))
    guid = d['visual']['guid']
    js = ('window.powerbi = window.powerbi || {};\n' + d['content']['js'] + '\n;(function () {'
          f"var s = document.createElement('style'); s.textContent = {json.dumps(d['content']['css'])}; document.head.appendChild(s);"
          f"window.ReviewVisual = {{ Visual: function (o) {{ return window.powerbi.visuals.plugins[{json.dumps(guid)}].create(o); }} }};"
          '})();\n')
    path = OUT / 'legacy-shipped.js'
    path.write_text(js)
    return path, d['visual']['version']


def render(bundle, mode, out):
    env = dict(os.environ, NVT_BUNDLE=str(bundle), NVT_PAGE_MODE=mode)
    shutil.rmtree(out, ignore_errors=True)
    r = subprocess.run([sys.executable, str(HERE / 'render.py'), '--out', str(out), '--matrix', 'baseline'],
                       env=env, capture_output=True, text=True)
    results = json.loads((out / 'results.json').read_text())
    compat = {x.get('compat') for x in results}
    findings = [x for x in results if x.get('exception') or x.get('pageErrors') or x.get('renderingFailed')]
    return compat, findings, r.stdout.strip().splitlines()[-1:]


def compare(head, other, deltas):
    names = sorted(p.stem for p in (other / 'dom').glob('*.txt'))
    same, diff = 0, []
    for n in names:
        a = (head / 'dom' / f'{n}.txt').read_text()
        for d in deltas:
            for pat, rep in DELTAS[d][1]:
                a = re.sub(pat, rep, a)
        ok = a == (other / 'dom' / f'{n}.txt').read_text()
        ok_png = (head / 'png' / f'{n}.png').read_bytes() == (other / 'png' / f'{n}.png').read_bytes()
        if ok and ok_png:
            same += 1
        else:
            diff.append(f"{n} ({'dom' if not ok else ''}{' png' if not ok_png else ''})")
    return same, len(names), diff


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--delta', action='append', default=[])
    args = ap.parse_args()
    for d in args.delta:
        if d not in DELTAS:
            sys.exit(f'unknown delta {d}')
        print(f'REGISTERED DELTA {d}: {DELTAS[d][0]}')
    head = OUT / 'bundle' / 'visual.js'
    if not head.exists():
        sys.exit('missing head bundle: run node tests/build.cjs first')
    main_bundle = build_main()
    shipped, version = build_shipped()
    print(f'LEGACY_MODES shipped package {SHIPPED.name} (version {version})')
    status = 0
    for mode in ('quirks', 'standards'):
        dirs = {}
        for label, bundle in (('head', head), ('main', main_bundle), ('shipped', shipped)):
            out = OUT / f'legacy-{mode}-{label}'
            compat, findings, tail = render(bundle, mode, out)
            dirs[label] = out
            print(f'LEGACY_MODES render {mode} {label}: compatMode {sorted(compat)} findings {len(findings)} {tail}')
            if findings:
                status = 1
        for other in ('main', 'shipped'):
            same, total, diff = compare(dirs['head'], dirs[other], args.delta)
            print(f'LEGACY_MODES {mode} head vs {other}: {same}/{total} identical (DOM + PNG)' + (f' deltas {args.delta}' if args.delta else ''))
            for d in diff:
                print('  DIFFERS', d)
            if diff:
                status = 1
    print(f'RESULT legacy_modes exit={status}')
    sys.exit(status)


if __name__ == '__main__':
    main()
