#!/usr/bin/env python3
"""Render the Now vs Then bundle in headless Chrome and save normalised DOM + PNG per case.

  python3 tests/render.py --out DIR [--overlay JSON] [--matrix baseline|comet] [--cases SUBSTR,...]
                          [--fullheight] [--fixtures a,b]

Needs the bundle from `node tests/build.cjs` ($NVT_OUT/bundle/visual.js).
reduced_motion is emulated so animation and stagger durations are 0 (src/visual.ts reduced-motion clamp).
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
OUT_ROOT = Path(os.environ.get('NVT_OUT', '/tmp/nvt-comet-harness'))
CHROME = os.environ.get('NVT_CHROME', '/usr/bin/google-chrome')

BASELINE_FIXTURES = ['normal', 'sort', 'downgood', 'bands', 'negequal', 'longlabels']
VIEWPORTS = {'narrow': (360, 520), 'wide': (1024, 560)}
THEMES = {
    'light': {'pageBackground': '#ffffff'},
    'dark': {'pageBackground': '#07071a'},
    'hc': {'pageBackground': '#000000', 'highContrast': True},
}


def deep_merge(a, b):
    out = dict(a)
    for key, value in (b or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def case_matrix(fixtures, matrix):
    cases = []
    for fx in fixtures:
        for theme in ('light', 'dark'):
            for vp in ('narrow', 'wide'):
                cases.append((f'{fx}__{theme}__{vp}', fx, theme, vp))
        cases.append((f'{fx}__hc__wide', fx, 'hc', 'wide'))
        if matrix == 'comet':
            cases.append((f'{fx}__hc__narrow', fx, 'hc', 'narrow'))
    return cases


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_fixtures():
    return json.loads((HERE / 'fixtures.json').read_text())


# NVT_PAGE_MODE=standards renders under <!doctype html> (CSS1Compat); the default stays quirks,
# the mode every committed baseline was rendered in. Every suite's page uses this prefix.
DOCTYPE = '<!doctype html>' if os.environ.get('NVT_PAGE_MODE') == 'standards' else ''


def make_page(browser, width, height, bundle):
    context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1, reduced_motion='reduce')
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_content(DOCTYPE + '<html><head></head><body style="margin:0"></body></html>')
    page.add_script_tag(path=str(bundle))
    page.add_script_tag(path=str(HERE / 'host.js'))
    page.add_script_tag(path=str(HERE / 'normalize.js'))
    return context, page, errors


def render_case(browser, bundle, name, rows, theme, vp, overlay, out_dir, fullheight=False, png=True, dom_out=True):
    width, height = VIEWPORTS[vp]
    config = deep_merge({'width': width, 'height': height, 'rows': rows, 'objects': overlay or {}}, THEMES[theme])
    context, page, errors = make_page(browser, width, height, bundle)
    result = {'case': name, 'pageErrors': errors}
    try:
        result['compat'] = page.evaluate('document.compatMode')
        page.evaluate('c => NVT.mountVisual(c)', config)
        page.evaluate('NVT.settle()')
        if fullheight:
            need = page.evaluate('NVT.contentHeight()')
            if need > height:
                page.set_viewport_size({'width': width, 'height': need})
                page.evaluate('h => NVT.updateVisual("host", {height: h})', need)
                page.evaluate('NVT.settle()')
        dom = page.evaluate('nvtSerialize()')
        receipts = page.evaluate('({failed: NVT.instances.host.receipts.failed, started: NVT.instances.host.receipts.started, finished: NVT.instances.host.receipts.finished})')
        result.update({'renderingFailed': len(receipts['failed']), 'failedDetail': receipts['failed'], 'started': receipts['started'], 'finished': receipts['finished']})
        if dom_out:
            (out_dir / 'dom').mkdir(parents=True, exist_ok=True)
            (out_dir / 'dom' / f'{name}.txt').write_text(dom)
        result['domSha256'] = sha(dom.encode())
        if png:
            (out_dir / 'png').mkdir(parents=True, exist_ok=True)
            shot = page.screenshot(path=str(out_dir / 'png' / f'{name}.png'))
            result['pngSha256'] = sha(shot)
    except Exception as error:  # a render exception is a finding, never swallowed silently
        result['exception'] = str(error)
    finally:
        result['pageErrors'] = errors
        context.close()
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--overlay', default='{}')
    ap.add_argument('--matrix', default='baseline', choices=['baseline', 'comet'])
    ap.add_argument('--cases', default='')
    ap.add_argument('--fixtures', default='')
    ap.add_argument('--fullheight', action='store_true')
    ap.add_argument('--no-png', action='store_true')
    ap.add_argument('--no-dom', action='store_true')
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    overlay = json.loads(args.overlay)
    fixtures = load_fixtures()
    names = args.fixtures.split(',') if args.fixtures else BASELINE_FIXTURES
    filters = [c for c in args.cases.split(',') if c]
    cases = [c for c in case_matrix(names, args.matrix) if not filters or any(f in c[0] for f in filters)]
    bundle = Path(os.environ['NVT_BUNDLE']) if os.environ.get('NVT_BUNDLE') else OUT_ROOT / 'bundle' / 'visual.js'
    if not bundle.exists():
        sys.exit(f'missing bundle {bundle}: run node tests/build.cjs first')
    results = []
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=CHROME, headless=True, args=['--no-sandbox'])
        for name, fx, theme, vp in cases:
            r = render_case(browser, bundle, name, fixtures[fx], theme, vp, overlay, out_dir, args.fullheight, not args.no_png, not args.no_dom)
            results.append(r)
        browser.close()
    (out_dir / 'results.json').write_text(json.dumps(results, indent=1))
    bad = [r for r in results if r.get('exception') or r.get('pageErrors') or r.get('renderingFailed')]
    print(json.dumps({'cases': len(results), 'withFindings': len(bad), 'out': str(out_dir)}))
    for r in bad:
        print('FINDING', json.dumps({k: r.get(k) for k in ('case', 'exception', 'pageErrors', 'renderingFailed', 'failedDetail')}))


if __name__ == '__main__':
    main()
