#!/usr/bin/env python3
"""Measure the spacing between the visual's inner edge and its content, per mode, side and size.

  node tests/build.cjs && python3 tests/padding_measure.py [OUT.json] [--objects JSON]

Two numbers per side, both read from the DOM (getBoundingClientRect, device scale 1):
  canvas  the content block (title div + chart svg) inset from the scroll container's padding box:
          what the Content padding card controls. Bottom is scrollHeight minus the content block's end.
  ink     the union of every painted element (text, shapes; transparent hit rects, defs and the
          corner-bracket chrome excluded) inset from the same box: the built-in gutters inside the canvas.
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

MODES = {
    'dumbbell': {},
    'tapered': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'tapered'}},
    'arrow': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'arrow'}},
    'trail': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'trail'}},
}

MEASURE = """() => {
  const sc = document.querySelector('.now-vs-then-scroll');
  const svg = sc.querySelector('svg.now-vs-then-svg');
  const title = sc.querySelector('.now-vs-then-title');
  const cs = getComputedStyle(sc);
  const bl = parseFloat(cs.borderLeftWidth), bt = parseFloat(cs.borderTopWidth);
  const r = sc.getBoundingClientRect();
  // padding box of the scroll container (inside the border, excluding the scrollbar)
  const box = { left: r.left + bl, top: r.top + bt, right: r.left + bl + sc.clientWidth, bottom: r.top + bt + sc.clientHeight };
  const blocks = [svg];
  if (title && title.style.display !== 'none') blocks.push(title);
  const u = rs => rs.reduce((a, b) => ({ left: Math.min(a.left, b.left), top: Math.min(a.top, b.top), right: Math.max(a.right, b.right), bottom: Math.max(a.bottom, b.bottom) }));
  const blk = u(blocks.map(e => e.getBoundingClientRect()));
  const painted = Array.from(svg.querySelectorAll('text, line, path, circle, ellipse, polygon, polyline, rect'))
    .filter(e => !e.closest('defs') && !e.classList.contains('nvt-border'))
    .filter(e => !(e.tagName === 'rect' && (e.getAttribute('fill') === 'transparent' || e.getAttribute('fill') === 'none')))
    .filter(e => !(e.tagName === 'text' && !e.textContent.trim()))
    .map(e => e.getBoundingClientRect()).filter(b => b.width > 0 || b.height > 0);
  if (title && title.style.display !== 'none') {
    const range = document.createRange(); range.selectNodeContents(title); painted.push(range.getBoundingClientRect());
  }
  const ink = painted.length ? u(painted) : null;
  const scrollBottom = box.top + sc.scrollHeight;
  const f = v => Math.round(v * 100) / 100;
  return {
    canvas: { top: f(blk.top - box.top), right: f(box.right - blk.right), bottom: f(scrollBottom - blk.bottom), left: f(blk.left - box.left) },
    ink: ink && { top: f(ink.top - box.top), right: f(box.right - ink.right), bottom: f(scrollBottom - ink.bottom), left: f(ink.left - box.left) },
    rows: svg.querySelectorAll('g.metric-row').length,
  };
}"""


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    extra = {}
    if '--objects' in sys.argv:
        extra = json.loads(sys.argv[sys.argv.index('--objects') + 1])
        args = [a for a in args if a != sys.argv[sys.argv.index('--objects') + 1]]
    out = Path(args[0]) if args else None
    fixtures = render.load_fixtures()
    bundle = render.OUT_ROOT / 'bundle' / 'visual.js'
    variants = {
        'plain': {},
        'title': {'titleSettings': {'showTitle': True, 'titleText': 'Quarterly comparison'}},
        'axis-titles': {'axisSettings': {'showAxisTitles': True, 'xAxisTitle': 'Value', 'yAxisTitle': 'Metric'}},
    }
    results = []
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        for mode, mobj in MODES.items():
            for vname, vobj in variants.items():
                for vp in ('narrow', 'wide'):
                    w, h = render.VIEWPORTS[vp]
                    objects = render.deep_merge(render.deep_merge(mobj, vobj), extra)
                    config = render.deep_merge({'width': w, 'height': h, 'rows': fixtures['normal'], 'objects': objects}, render.THEMES['light'])
                    context, page, errors = render.make_page(browser, w, h, bundle)
                    try:
                        page.evaluate('c => NVT.mountVisual(c)', config)
                        page.evaluate('NVT.settle()')
                        m = page.evaluate(MEASURE)
                        results.append({'mode': mode, 'variant': vname, 'viewport': vp, **m, 'pageErrors': errors})
                    finally:
                        context.close()
        browser.close()
    for r in results:
        c, i = r['canvas'], r['ink'] or {}
        print(f"{r['mode']:9} {r['variant']:12} {r['viewport']:6} canvas T{c['top']} R{c['right']} B{c['bottom']} L{c['left']}"
              f"  ink T{i.get('top')} R{i.get('right')} B{i.get('bottom')} L{i.get('left')}  rows={r['rows']} errors={len(r['pageErrors'])}")
    if out:
        out.write_text(json.dumps(results, indent=1) + '\n')


if __name__ == '__main__':
    main()
