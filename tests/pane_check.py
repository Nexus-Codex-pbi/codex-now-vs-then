#!/usr/bin/env python3
"""PANE: the format pane (getFormattingModel) of the working tree against unchanged main.

  python3 tests/pane_check.py [--main-ref main]

Builds main in a temporary detached worktree (bundle under $NVT_OUT/pane-main, worktree removed afterwards)
and the working tree (bundle under $NVT_OUT/pane-cur), then serialises the whole formatting model of each
(cards, groups, slices, display names, descriptors, values, options) for every pane state below, with the
real en-US strings. The two models must be identical after removing ONLY the known additions in EXCLUDE.

EXCLUDE is the whole exclusion mechanism, and it is explicit: an entry names a card uid, or a card uid plus
one slice (by its descriptor objectName.propertyName). Anything else that differs is printed and fails.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT = Path(os.environ.get('NVT_OUT', '/tmp/nvt-comet-harness'))
STRINGS = json.loads((REPO / 'stringResources' / 'en-US' / 'resources.resjson').read_text())

# Known additions on this branch, nothing else:
#   Comet mode (feat/comet-styles): the Mode and Style slices on the comparisonSettings card.
#   Content padding: the whole contentPadding card.
#   Keep report colours: one slice on the codexTheme card (shown only when a mode is forced).
#   Show Background: the Background card's top-level toggle (an object slot on the card, not a group slice).
EXCLUDE_SLICES = {
    'comparisonSettings.markStyle': 'Comet mode: Mode dropdown',
    'comparisonSettings.cometStyle': 'Comet mode: Style dropdown',
    'codexTheme.keepReportColours': 'Codex Theme: Keep report colours (shown only when a mode is forced)',
    'background.show': 'Background: Show Background (the card\'s top-level toggle)',
}
EXCLUDE_CARDS = {
    'contentPadding': 'Content padding card',
}
# Teeth: PANE_DROP_EXCLUSION=contentPadding (or a slice key) removes one entry, so its difference must show.
for _key in filter(None, os.environ.get('PANE_DROP_EXCLUSION', '').split(',')):
    EXCLUDE_CARDS.pop(_key, None)
    EXCLUDE_SLICES.pop(_key, None)

STATES = {
    'absent': {},
    'comet': {'comparisonSettings': {'markStyle': 'comet'}},
    'title-on': {'titleSettings': {'showTitle': True, 'titleText': 'T'}},
    'codex-dark': {'codexTheme': {'mode': 'dark'}},
    'codex-light-neon': {'codexTheme': {'mode': 'light', 'neon': True}},
    'background-off': {'background': {'show': False}},
}

SERIALISE = """() => {
  const model = NVT.instances.host.visual.getFormattingModel();
  const seen = new WeakSet();
  return JSON.parse(JSON.stringify(model, (k, v) => {
    if (typeof v === 'function') return undefined;
    if (v && typeof v === 'object') { if (seen.has(v)) return '[cycle]'; seen.add(v); }
    return v;
  }));
}"""


def build_main(ref):
    wt = OUT / 'wt-pane-main'
    subprocess.run(['git', 'worktree', 'remove', '--force', str(wt)], cwd=REPO, capture_output=True)
    shutil.rmtree(wt, ignore_errors=True)
    subprocess.run(['git', 'worktree', 'add', '--detach', str(wt), ref], cwd=REPO, check=True, capture_output=True)
    try:
        sha = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=wt, capture_output=True, text=True).stdout.strip()
        shutil.rmtree(wt / 'tests', ignore_errors=True)
        shutil.copytree(HERE, wt / 'tests', ignore=shutil.ignore_patterns('baselines', 'screenshots', 'receipts', '__pycache__'))
        (wt / 'node_modules').symlink_to(REPO / 'node_modules')
        env = dict(os.environ, NVT_OUT=str(OUT / 'pane-main'))
        subprocess.run(['node', str(wt / 'tests' / 'build.cjs')], cwd=wt, env=env, check=True, capture_output=True)
        strings = json.loads((wt / 'stringResources' / 'en-US' / 'resources.resjson').read_text())
    finally:
        (wt / 'node_modules').unlink(missing_ok=True)
        subprocess.run(['git', 'worktree', 'remove', '--force', str(wt)], cwd=REPO, capture_output=True)
    return OUT / 'pane-main' / 'bundle' / 'visual.js', sha, strings


def build_cur():
    env = dict(os.environ, NVT_OUT=str(OUT / 'pane-cur'))
    subprocess.run(['node', str(HERE / 'build.cjs')], cwd=REPO, env=env, check=True, capture_output=True)
    return OUT / 'pane-cur' / 'bundle' / 'visual.js'


def capture(browser, bundle, objects, strings):
    w, h = render.VIEWPORTS['wide']
    context, page, errors = render.make_page(browser, w, h, bundle)
    try:
        page.evaluate('c => NVT.mountVisual(c)', {'width': w, 'height': h, 'rows': render.load_fixtures()['normal'],
                                                   'objects': objects, 'strings': strings, 'pageBackground': '#ffffff'})
        page.evaluate('NVT.settle()')
        return page.evaluate(SERIALISE), errors
    finally:
        context.close()


def slice_key(s):
    d = s.get('control', {}).get('properties', {}).get('descriptor') or {}
    if d.get('objectName'):
        return f"{d['objectName']}.{d.get('propertyName')}"
    return 'uid:' + str(s.get('uid'))


def strip(model, excluded):
    """Remove excluded cards / slices, recording what was removed."""
    cards = []
    for card in model.get('cards', []):
        if card.get('uid', '').removesuffix('-card') in EXCLUDE_CARDS:
            excluded.append(('card', card.get('uid'), card.get('displayName'), [slice_key(s) for g in card.get('groups', []) for s in g.get('slices', [])]))
            continue
        card = json.loads(json.dumps(card))
        # a card's top-level toggle is an object slot on the card, not a slice in a group
        tlt = card.get('topLevelToggle')
        if isinstance(tlt, dict) and slice_key(tlt) in EXCLUDE_SLICES:
            excluded.append(('top-level-toggle', card.get('uid'), slice_key(tlt)))
            del card['topLevelToggle']
        for g in card.get('groups', []):
            kept = []
            for s in g.get('slices', []):
                if slice_key(s) in EXCLUDE_SLICES:
                    excluded.append(('slice', card.get('uid'), slice_key(s)))
                else:
                    kept.append(s)
            g['slices'] = kept
        # the card's Reset-to-default list names every property it owns: an excluded slice leaves it too
        rd = card.get('revertToDefaultDescriptors')
        if isinstance(rd, list):
            keep = [d for d in rd if f"{d.get('objectName')}.{d.get('propertyName')}" not in EXCLUDE_SLICES]
            for d in rd:
                if d not in keep:
                    excluded.append(('reset-descriptor', card.get('uid'), f"{d.get('objectName')}.{d.get('propertyName')}"))
            card['revertToDefaultDescriptors'] = keep
        cards.append(card)
    return {**model, 'cards': cards}


def diff(a, b, path=''):
    out = []
    if type(a) is not type(b):
        return [f'{path}: {json.dumps(a)[:80]} -> {json.dumps(b)[:80]}']
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                out.append(f'{path}.{k}: added')
            elif k not in b:
                out.append(f'{path}.{k}: removed')
            else:
                out += diff(a[k], b[k], f'{path}.{k}')
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append(f'{path}: length {len(a)} -> {len(b)}')
        for i, (x, y) in enumerate(zip(a, b)):
            out += diff(x, y, f'{path}[{i}]')
    elif a != b:
        out.append(f'{path}: {json.dumps(a)[:80]} -> {json.dumps(b)[:80]}')
    return out


def main():
    ref = sys.argv[sys.argv.index('--main-ref') + 1] if '--main-ref' in sys.argv else 'main'
    main_bundle, main_sha, main_strings = build_main(ref)
    cur_bundle = build_cur()
    status = 0
    record = {}
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        for state, objects in STATES.items():
            m, e1 = capture(browser, main_bundle, objects, main_strings)
            c, e2 = capture(browser, cur_bundle, objects, STRINGS)
            ex_main, ex_cur = [], []
            sm, sc = strip(m, ex_main), strip(c, ex_cur)
            d = diff(sm, sc)
            ok = not d and not e1 and not e2 and not ex_main
            status = status or (0 if ok else 1)
            print(f"PANE {state}: main {main_sha} cards={len(m.get('cards', []))}, working tree cards={len(c.get('cards', []))}; "
                  f"differences after exclusions: {len(d)}; {'identical' if ok else 'DIFFERS'}")
            for item in ex_cur:
                print('  EXCLUDED (working tree only)', json.dumps(item))
            for item in ex_main:
                print('  EXCLUDED ON MAIN (unexpected)', json.dumps(item))
            for line in d[:40]:
                print('  DIFF', line)
            if e1 or e2:
                print('  PAGE ERRORS', e1, e2)
            record[state] = {'main': m, 'cur': c, 'diff': d, 'excluded': ex_cur}
        browser.close()
    (OUT / 'pane-check.json').write_text(json.dumps(record, indent=1))
    sys.exit(status)


if __name__ == '__main__':
    main()
