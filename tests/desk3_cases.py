#!/usr/bin/env python3
"""Desktop findings round 3 (owner's Desktop report on build a8eacee), the owner's 7-row sample.

The Desktop condition the older cases lacked: T33's owner leg uses a six-row reconstruction whose values print
narrow ("$1.28M"); the report Desktop tested is the 7-row sample (SB_ROWS-shaped, values read off the Desktop
shots: "$221.45K" / "$247.89K", "1623.0", "10.2%" ...), and no case ever put that sample on the Dumbbell.

  D1  every style x 300x200, 280x200, 260x180 (light and dark, real scrollbars): rows draw (at least one whole),
      all 7 rows in the DOM, no "Enlarge to see" text, nothing the scrollbars gate measures as a problem.
  D2  (coordinator call) at 300x200 every style keeps its title on one line ('full' or 'line', never shed) and the
      rows scroll. D2b: the title is shed only when the title and one row cannot both fit: one row of the sample,
      300x80 (Dumbbell 300x100, its row is taller; Tapered 300x60, shorter) sheds the title and draws the row whole; 300x110 keeps the
      title whole with the row.
  D3  the Dumbbell that drew before this round is unchanged: at 760x400 every row prints its Then and Now values.

  NVT_OUT=<scratch> python3 tests/desk3_cases.py [--bundle PATH] [--shots DIR] [--show SUBSTR]   (mutants: tests/desk3_mutations.sh)
Prints "DESK3: P/N pass, F fail" and exits 1 on any failure.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
import scrollbars  # noqa: E402

STRINGS = json.loads((render.HERE.parent / 'stringResources' / 'en-US' / 'resources.resjson').read_text())
# The owner's 7-row sample as Desktop drew it (a8eacee report shots): Then -> Now and the printed change.
DESK7 = [
    {'category': 'Revenue', 'now': 247890, 'then': 221450, 'format': 'currency'},             # +11.9%
    {'category': 'Active Users', 'now': 1847, 'then': 1623},                                   # +13.8%
    {'category': 'Conversion Rate', 'now': 12.8, 'then': 10.2, 'format': 'percent'},           # +25.5%
    {'category': 'Error Rate', 'now': 2.3, 'then': 3.8, 'format': 'percent', 'direction': 'downIsGood'},  # -39.5%
    {'category': 'Avg Response Time', 'now': 142, 'then': 186, 'direction': 'downIsGood'},     # -23.7%
    {'category': 'Churn Rate', 'now': 5.8, 'then': 4.9, 'format': 'percent', 'direction': 'downIsGood'},  # +18.4%
    {'category': 'NPS Score', 'now': 42, 'then': 42},                                          # 0.0%
]
STYLES = ('dumbbell', 'tapered', 'arrow', 'trail')
INFO_JS = """() => {
  const root = document.querySelector('#host .now-vs-then-scroll');
  const svg = root.querySelector('svg.now-vs-then-svg');
  const title = root.querySelector('.now-vs-then-title');
  const rb = root.getBoundingClientRect();
  const top = rb.top + root.clientTop, bot = top + root.clientHeight;
  const rows = Array.from(root.querySelectorAll('.metric-row'));
  const whole = rows.filter(g => { const b = g.getBoundingClientRect(); return b.height > 0 && b.top >= top - 0.5 && b.bottom <= bot + 0.5; }).length;
  const texts = Array.from(root.querySelectorAll('text, div, span')).filter(e => !e.children.length).map(e => (e.textContent || '').trim()).filter(Boolean);
  const tb = title ? title.getBoundingClientRect() : null;
  const lh = title ? parseFloat(getComputedStyle(title).lineHeight) || parseFloat(getComputedStyle(title).fontSize) * 1.4 : 0;
  return {dom: rows.length, whole, enlarge: texts.filter(t => t.startsWith('Enlarge to see')),
          titleState: !title || getComputedStyle(title).display === 'none' ? 'off' : (title.dataset.nvtShed === 'true' ? 'shed' : (title.dataset.nvtFit || 'full')),
          titleLines: tb && lh ? Math.round(tb.height / lh) : 0,
          scrolls: root.scrollHeight > root.clientHeight,
          values: Array.from(svg.querySelectorAll('.metric-row')).map(g => g.querySelectorAll('text').length)};
}"""


def config(style, w, h, theme='light', rows=None):
    cfg = scrollbars.sample_config(style, w, h, DESK7 if rows is None else rows)
    cfg['pageBackground'] = render.THEMES[theme]['pageBackground']
    return cfg


def mount(browser, bundle, cfg):
    ctx = browser.new_context(viewport={'width': cfg['width'], 'height': cfg['height']}, device_scale_factor=1, reduced_motion='reduce', locale='en-US')
    page = ctx.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_content('<!doctype html><html><head></head><body style="margin:0"></body></html>')
    page.add_script_tag(path=str(bundle))
    page.add_script_tag(path=str(render.HERE / 'host.js'))
    page.evaluate('c => NVT.mountVisual(c)', cfg)
    page.evaluate('NVT.settle()')
    return ctx, page, errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bundle', default=str(render.OUT_ROOT / 'bundle' / 'visual.js'))
    ap.add_argument('--shots', default=None)
    ap.add_argument('--show', default=os.environ.get('NVT_ONLY', ''))
    ap.add_argument('result', nargs='?', help='ignored (mutlib passes a result path)')
    a = ap.parse_args()
    bundle = Path(a.bundle)
    results = []

    def record(name, ok, why):
        results.append(ok)
        print(f'{"PASS" if ok else "FAIL"} {name}: {why}')

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'],
                                    ignore_default_args=['--hide-scrollbars'])
        cases = []
        for style in STYLES:
            for (w, h) in ((300, 200), (280, 200), (260, 180)):
                for theme in ('light', 'dark'):
                    cases.append(('D1', f'D1__{style}__{w}x{h}__{theme}', style, w, h, theme))
            cases.append(('D2', f'D2__{style}__300x200__title-kept', style, 300, 200, 'light'))
            hb = {'dumbbell': 100, 'tapered': 60}.get(style, 80)  # one row fits, the title plus the row does not
            cases.append(('D2b', f'D2b__{style}__300x{hb}__one-row__title-shed', style, 300, hb, 'light'))
            cases.append(('D2c', f'D2c__{style}__300x110__one-row__title-kept', style, 300, 110, 'light'))
        cases.append(('D3', 'D3__dumbbell__760x400__values', 'dumbbell', 760, 400, 'light'))
        for kind, name, style, w, h, theme in cases:
            if a.show and a.show not in name:
                continue
            ctx, page, errors = mount(browser, bundle, config(style, w, h, theme, DESK7[:1] if kind in ('D2b', 'D2c') else None))
            try:
                r = page.evaluate(INFO_JS)
                m = page.evaluate(scrollbars.MEASURE)
                if errors:
                    record(name, False, f'page errors {errors[:1]}')
                    continue
                if kind == 'D1':
                    bad = []
                    # a narrowed Dumbbell's names run on their own line to the card's right margin: none of the sample's is cut
                    if style == 'dumbbell':
                        names = page.evaluate("() => Array.from(document.querySelectorAll('.metric-row')).map(g => g.querySelector('text').textContent)")
                        cut = [n for n in names if n.endswith('\u2026') or n.endswith('...')]
                        if cut:
                            bad.append(f'names cut {cut}')
                    if not r['whole'] or r['dom'] != len(DESK7) or r['enlarge']:
                        bad.append(f'rows whole {r["whole"]} dom {r["dom"]} enlarge {r["enlarge"]}')
                    if m['problems']:
                        bad.append(f'problems {m["problems"][:2]}')
                    record(name, not bad, '; '.join(bad) or f'{r["whole"]} whole of {r["dom"]}, scrolls {r["scrolls"]}, title {r["titleState"]}')
                elif kind == 'D2':
                    ok = r['titleState'] in ('full', 'line') and r['titleLines'] == 1 and r['whole'] >= 1 and r['dom'] == len(DESK7) and not m['problems']
                    record(name, ok, f'title {r["titleState"]} ({r["titleLines"]} line), {r["whole"]} whole of {r["dom"]}, scrolls {r["scrolls"]}, problems {m["problems"][:1]}')
                elif kind in ('D2b', 'D2c'):
                    ok = r['titleState'] == ('shed' if kind == 'D2b' else 'full') and r['whole'] == 1 and not r['enlarge']
                    record(name, ok, f'title {r["titleState"]}, {r["whole"]} whole of {r["dom"]}, enlarge {r["enlarge"]}')
                else:
                    # Then caption, Now caption, Then value, Now value, category, badge: every row carries both values
                    vals = page.evaluate("() => Array.from(document.querySelectorAll('.metric-row')).map(g => [g.querySelectorAll('text').length, Array.from(g.querySelectorAll('text')).map(t => t.textContent)])")
                    # category, Then and Now captions, Then and Now values, badge
                    ok = len(vals) == len(DESK7) and all(v[0] == 6 for v in vals) and '$221.45K' in vals[0][1] and '$247.89K' in vals[0][1]
                    record(name, ok, f'texts per row {[v[0] for v in vals]}; row 1 {vals[0][1] if vals else None}')
                if a.shots and kind in ('D1', 'D3') and theme in ('light', 'dark') and (w, h) in ((300, 200), (760, 400)):
                    Path(a.shots).mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(Path(a.shots) / f'nvt_{style}_{w}x{h}_{theme}.png'))
            finally:
                ctx.close()
        if a.shots:
            for style in STYLES:
                for (w, h) in ((760, 400), (400, 250), (160, 100)):
                    for theme in ('light', 'dark'):
                        ctx, page, _ = mount(browser, bundle, config(style, w, h, theme))
                        page.screenshot(path=str(Path(a.shots) / f'nvt_{style}_{w}x{h}_{theme}.png'))
                        ctx.close()
        browser.close()
    passed = sum(results)
    print(f'DESK3: {passed}/{len(results)} pass, {len(results) - passed} fail')
    sys.exit(0 if passed == len(results) else 1)


if __name__ == '__main__':
    main()
