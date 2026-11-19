#!/usr/bin/env python3
"""Real-scrollbar gate (Desktop fix round 1, owner rule): the visual never shows a scrollbar and
nothing is half drawn.

Chrome is launched WITHOUT --hide-scrollbars, so an overflowing auto/scroll box paints a classic
scrollbar the way Power BI Desktop does. For every render:
  * scrollWidth <= clientWidth and scrollHeight <= clientHeight on the visual root
    (.now-vs-then-scroll), the host element and every ancestor up to html;
  * no element inside the host paints a scrollbar gutter;
  * nothing is half drawn: the title, every notice, the chart svg and every svg text with a box
    lie inside the root's client box (1 px tolerance). A visually hidden (clipped) title is
    exempt: it is shed, still in the accessibility tree, and paints nothing.
Grid: sizes x page mode (standards, quirks) x padding 0/16/32 x title on/off x view
(dumbbell, the three Comet styles, the setup screen). The Not-enough-space screen comes from the
narrow sizes; the run fails unless it was actually reached in every chart view.
Controls (run first, must behave or the gate fails):
  (a) planted over-wide and over-tall overflows are each reported and paint a real gutter;
  (b) the same plant under Playwright's default --hide-scrollbars paints a 0 px gutter
      (why the flag matters);
  (c) a planted half-drawn text (moved below the root) is reported.
Usage: NVT_CHROME=... NVT_OUT=... python3 tests/scrollbars.py [--bundle PATH]
Exit 0 only when every control behaves and every render is clean."""
import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
OUT_ROOT = Path(os.environ.get('NVT_OUT', '/tmp/nvt-comet-harness'))
CHROME = os.environ.get('NVT_CHROME', '/usr/bin/google-chrome')

SIZES = [(120, 80), (140, 90), (150, 100), (160, 110), (170, 100), (200, 120), (200, 150), (240, 135),
         (260, 180), (300, 200), (320, 180), (360, 240), (400, 225), (400, 300), (440, 300), (480, 270),
         (560, 315), (640, 360), (720, 400), (800, 450), (960, 540), (1024, 576), (1100, 700), (1280, 720)]
PADS = [0, 16, 32]
VIEWS = ['dumbbell', 'tapered', 'arrow', 'trail', 'setup']
TITLE = 'Codex Now vs Then'
STRINGS = json.loads((HERE.parent / 'stringResources' / 'en-US' / 'resources.resjson').read_text())

# The Desktop sample's seven rows (2026-11-19 dev test), with its formats and negative changes.
ROWS = [
    {'category': 'Revenue', 'now': 247900, 'then': 197600, 'format': 'currency'},
    {'category': 'Active Users', 'now': 1847, 'then': 1520},
    {'category': 'Conversion Rate', 'now': 12.8, 'then': 10.9, 'format': 'percent'},
    {'category': 'Error Rate', 'now': 2.3, 'then': 3.8, 'format': 'percent', 'direction': 'downIsGood'},
    {'category': 'Avg Response Time', 'now': 142, 'then': 186.2, 'direction': 'downIsGood'},
    {'category': 'Churn Rate', 'now': 5.8, 'then': 5.1, 'format': 'percent', 'direction': 'downIsGood'},
    {'category': 'NPS Score', 'now': 42, 'then': 42},
]

MEASURE = r"""() => {
  const host = document.getElementById('host');
  const root = host && host.querySelector('.now-vs-then-scroll');
  const out = [];
  const chain = [];
  for (let e = root; e; e = e.parentElement) chain.push(e);
  for (const e of chain) {
    const name = e === root ? '.now-vs-then-scroll' : (e.id ? '#' + e.id : e.tagName.toLowerCase());
    if (e.scrollWidth > e.clientWidth) out.push(`${name} scrollWidth ${e.scrollWidth} > clientWidth ${e.clientWidth}`);
    if (e.scrollHeight > e.clientHeight) out.push(`${name} scrollHeight ${e.scrollHeight} > clientHeight ${e.clientHeight}`);
  }
  let maxGutter = 0;
  for (const e of [host, ...host.querySelectorAll('*')]) {
    if (!(e instanceof HTMLElement)) continue;
    const s = getComputedStyle(e);
    const bx = parseFloat(s.borderLeftWidth) + parseFloat(s.borderRightWidth);
    const by = parseFloat(s.borderTopWidth) + parseFloat(s.borderBottomWidth);
    const g = Math.max(e.offsetWidth - e.clientWidth - bx, e.offsetHeight - e.clientHeight - by);
    if (g > 0.5 && /(auto|scroll)/.test(s.overflow + s.overflowX + s.overflowY)) {
      maxGutter = Math.max(maxGutter, g);
      out.push(`${e.className || e.tagName} paints a ${g}px scrollbar gutter`);
    }
  }
  // Half drawn: anything painted must sit inside the root's client box.
  const r = root.getBoundingClientRect();
  const box = { l: r.left + root.clientLeft, t: r.top + root.clientTop };
  box.r = box.l + root.clientWidth; box.b = box.t + root.clientHeight;
  const tol = 1;
  const inside = (el, name) => {
    const b = el.getBoundingClientRect();
    if (b.width === 0 && b.height === 0) return;
    if (b.left < box.l - tol || b.top < box.t - tol || b.right > box.r + tol || b.bottom > box.b + tol)
      out.push(`${name} half drawn: [${b.left.toFixed(1)},${b.top.toFixed(1)},${b.right.toFixed(1)},${b.bottom.toFixed(1)}] outside [${box.l},${box.t},${box.r},${box.b}]`);
  };
  const title = root.querySelector('.now-vs-then-title');
  const titleShown = !!title && getComputedStyle(title).display !== 'none' && title.dataset.nvtShed !== 'true';
  if (titleShown) inside(title, 'title');
  for (const n of root.querySelectorAll('.nvt-range-notice, .nvt-data-notice, .nvt-fit-notice')) inside(n, n.className);
  const svg = root.querySelector('svg.now-vs-then-svg');
  if (svg) {
    inside(svg, 'svg');
    for (const t of svg.querySelectorAll('text')) {
      if (getComputedStyle(t).visibility === 'hidden') continue;
      inside(t, 'text "' + (t.textContent || '').slice(0, 24) + '"');
    }
  }
  const notEnough = !!svg && Array.from(svg.querySelectorAll('title')).some(t => /Not enough space/.test(t.textContent));
  return {problems: out, compat: document.compatMode, maxGutter, notEnough,
          titleState: !title || getComputedStyle(title).display === 'none' ? 'off' : (title.dataset.nvtShed === 'true' ? 'shed' : (title.dataset.nvtFit || 'full')),
          scale: svg ? (svg.getAttribute('viewBox') ? 'scaled' : 'native') : 'none'};
}"""

PLANT_WIDE = r"""() => { const root = document.querySelector('#host .now-vs-then-scroll'); root.style.overflow = 'auto';
  const d = document.createElement('div'); d.style.width = '3000px'; d.style.height = '1px'; root.appendChild(d); }"""
PLANT_TALL = r"""() => { const root = document.querySelector('#host .now-vs-then-scroll'); root.style.overflow = 'auto';
  const d = document.createElement('div'); d.style.width = '1px'; d.style.height = '3000px'; root.appendChild(d); }"""
PLANT_HALF = r"""() => { const t = document.querySelector('#host svg.now-vs-then-svg text');
  t.setAttribute('y', String(Number(document.querySelector('#host .now-vs-then-scroll').clientHeight) + 400)); }"""


def launch(pw, hide):
    kw = {} if hide else {'ignore_default_args': ['--hide-scrollbars']}
    return pw.chromium.launch(executable_path=CHROME, headless=True, args=['--no-sandbox'], **kw)


def make_page(browser, quirks, bundle):
    ctx = browser.new_context(viewport={'width': 1400, 'height': 900}, device_scale_factor=1, reduced_motion='reduce', locale='en-US')
    page = ctx.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_content(('' if quirks else '<!doctype html>') + '<html><head></head><body style="margin:0"></body></html>')
    want = 'BackCompat' if quirks else 'CSS1Compat'
    got = page.evaluate('document.compatMode')
    if got != want:
        raise RuntimeError(f'page mode {got}, wanted {want}')
    page.add_script_tag(path=str(bundle))
    page.add_script_tag(path=str(HERE / 'host.js'))
    return ctx, page, errors


def config(view, W, H, pad, title):
    objects = {'titleSettings': {'showTitle': title, 'titleText': TITLE if title else ''}}
    if pad:
        objects['contentPadding'] = {'top': pad, 'right': pad, 'bottom': pad, 'left': pad}
    if view in ('tapered', 'arrow', 'trail'):
        objects['comparisonSettings'] = {'markStyle': 'comet', 'cometStyle': view}
    rows = [] if view == 'setup' else ROWS
    return {'width': W, 'height': H, 'rows': rows, 'objects': objects, 'pageBackground': '#ffffff', 'strings': STRINGS}


def render(page, cfg, mounted):
    if not mounted:
        page.evaluate('c => NVT.mountVisual(c)', cfg)
    else:
        page.evaluate('c => NVT.updateVisual("host", c)', cfg)
    page.evaluate('NVT.settle()')
    failed = page.evaluate('NVT.instances.host.receipts.failed.length')
    m = page.evaluate(MEASURE)
    if failed:
        m['problems'].append(f'renderingFailed x{failed}')
    return m


def controls(pw, bundle):
    ok_all = True
    for hide in (False, True):
        b = launch(pw, hide)
        for name, plant in (('over-wide', PLANT_WIDE), ('over-tall', PLANT_TALL)):
            ctx, page, _ = make_page(b, False, bundle)
            clean = render(page, config('dumbbell', 640, 360, 0, False), False)
            page.evaluate(plant)
            planted = page.evaluate(MEASURE)
            ok = (not clean['problems']) and bool(planted['problems']) and ((planted['maxGutter'] > 0) != hide)
            ok_all = ok_all and ok
            print(f"CONTROL {'PASS' if ok else 'FAIL'} {name} hide-scrollbars={hide}: unplanted {len(clean['problems'])} problems; "
                  f"planted {len(planted['problems'])} problems, painted gutter {planted['maxGutter']}px: {planted['problems'][:2]}", flush=True)
            ctx.close()
        if not hide:
            ctx, page, _ = make_page(b, False, bundle)
            clean = render(page, config('tapered', 640, 360, 0, False), False)
            page.evaluate(PLANT_HALF)
            planted = page.evaluate(MEASURE)
            ok = (not clean['problems']) and any('half drawn' in p for p in planted['problems'])
            ok_all = ok_all and ok
            print(f"CONTROL {'PASS' if ok else 'FAIL'} half-drawn: unplanted {len(clean['problems'])} problems; planted {planted['problems'][:1]}", flush=True)
            ctx.close()
        b.close()
    return ok_all


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bundle', default=str(OUT_ROOT / 'bundle' / 'visual.js'))
    ap.add_argument('--json', default='')
    args = ap.parse_args()
    bundle = Path(args.bundle)
    if not bundle.exists():
        sys.exit(f'missing bundle {bundle}: run node tests/build.cjs first')
    total = bad = 0
    fails, records = [], []
    reached, scaled = Counter(), Counter()
    with sync_playwright() as pw:
        controls_ok = controls(pw, bundle)
        b = launch(pw, False)
        for quirks in (False, True):
            for view in VIEWS:
                # One page realm per view and mode; sizes and options re-run update() on it.
                ctx, page, errors = make_page(b, quirks, bundle)
                mode = page.evaluate('document.compatMode')
                mounted = False
                for (W, H) in SIZES:
                    for pad in PADS:
                        for title in (False, True):
                            m = render(page, config(view, W, H, pad, title), mounted)
                            mounted = True
                            total += 1
                            if m['notEnough']:
                                reached[view] += 1
                            if m['scale'] == 'scaled':
                                scaled[view] += 1
                            records.append({'mode': mode, 'view': view, 'size': f'{W}x{H}', 'pad': pad, 'title': title,
                                            'problems': m['problems'], 'titleState': m['titleState'], 'scale': m['scale'], 'notEnough': m['notEnough']})
                            if m['problems']:
                                bad += 1
                                fails.append(f"{mode} {view} {W}x{H} pad {pad} title {title}: {m['problems'][:3]}")
                print(f'MODE {mode} VIEW {view}: page errors {len(errors)} {errors[:1]}', flush=True)
                if errors:
                    bad += 1
                    fails.append(f'{mode} {view}: page errors {errors[:2]}')
                ctx.close()
        b.close()
    if args.json:
        Path(args.json).write_text(json.dumps(records, indent=0))
    by = Counter(' '.join(f.split()[:2]) for f in fails)
    for k, v in sorted(by.items()):
        print('FAILGROUP', k, v)
    for f in fails[:15]:
        print('FAIL', f)
    print('FAILING SIZES', sorted({f.split()[2] for f in fails if 'x' in f.split()[2]}, key=lambda s: tuple(map(int, s.split('x')))))
    # Below its minimum a chart draws at the minimum and scales down; Not enough space is what is left when
    # even that cannot draw (the setup screen never shows it). Coverage: the gate must see the Not-enough
    # screen (dumbbell and at least one comet style) and every chart view must reach one of the two
    # below-minimum outcomes, so neither path goes unmeasured.
    charts = ('dumbbell', 'tapered', 'arrow', 'trail')
    coverage_ok = reached['dumbbell'] > 0 and any(reached[v] > 0 for v in charts[1:]) \
        and all(reached[v] + scaled[v] > 0 for v in charts)
    print('NOT-ENOUGH-SPACE renders per view', dict(reached), 'SCALED renders per view', dict(scaled),
          'coverage', 'PASS' if coverage_ok else 'FAIL')
    print('TITLE STATES', dict(Counter(r['titleState'] for r in records)), 'SCALE', dict(Counter(r['scale'] for r in records)))
    print(f'SCROLLBARS {total - bad}/{total} renders produce no scroll range, no scrollbar and nothing half drawn, {bad} failing; '
          f'controls {"PASS" if controls_ok else "FAIL"}')
    code = 0 if controls_ok and coverage_ok and bad == 0 and total > 0 else 1
    print(f'RESULT scrollbars exit={code}', flush=True)
    sys.exit(code)


if __name__ == '__main__':
    main()
