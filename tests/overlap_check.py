#!/usr/bin/env python3
"""Layout sanity over the comet matrix: no overlapping text boxes inside a row, nothing clipped at the
svg edges. Usage: python3 tests/overlap_check.py [OUT.json]  (needs node tests/build.cjs first)."""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

JS = """() => {
  const svg = document.querySelector('svg.now-vs-then-svg');
  const sb = svg.getBoundingClientRect();
  const problems = [];
  const boxes = Array.from(svg.querySelectorAll('.nvt-comet')).filter(e => !e.closest('defs'));
  // clipping: any comet node wider/further than the svg
  boxes.forEach(e => {
    if (e.classList.contains('y-axis-title')) return;
    const r = e.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) return;
    if (e.tagName === 'rect' && e.getAttribute('fill') === 'transparent') return;
    if (r.left < sb.left - 0.5 || r.right > sb.right + 0.5) problems.push('clipped-x ' + e.getAttribute('class') + ' ' + r.left.toFixed(1) + '..' + r.right.toFixed(1));
  });
  // text overlap, per row and for the shared header / axis text
  const groups = Array.from(svg.querySelectorAll('g.metric-row')).map(g => Array.from(g.querySelectorAll('text')));
  groups.push(Array.from(svg.querySelectorAll(':scope > text')));
  groups.forEach(texts => {
    const rs = texts.map(t => [t, t.getBoundingClientRect()]).filter(([t, r]) => r.width > 0 && t.textContent.trim());
    for (let i = 0; i < rs.length; i++) for (let j = i + 1; j < rs.length; j++) {
      const a = rs[i][1], b = rs[j][1];
      const w = Math.min(a.right, b.right) - Math.max(a.left, b.left), h = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (w > 1 && h > 1) problems.push('overlap "' + rs[i][0].textContent.slice(0, 20) + '" x "' + rs[j][0].textContent.slice(0, 20) + '"');
    }
  });
  return { problems, rows: svg.querySelectorAll('g.metric-row').length, comet: boxes.length };
}"""


def main():
    fixtures = render.load_fixtures()
    bundle = render.OUT_ROOT / 'bundle' / 'visual.js'
    results = []
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        for style in ('tapered', 'arrow', 'trail'):
            overlay = {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': style}}
            for name, fx, theme, vp in render.case_matrix(render.BASELINE_FIXTURES, 'comet'):
                width, height = render.VIEWPORTS[vp]
                config = render.deep_merge({'width': width, 'height': height, 'rows': fixtures[fx], 'objects': overlay}, render.THEMES[theme])
                context, page, errors = render.make_page(browser, width, height, bundle)
                try:
                    page.evaluate('c => NVT.mountVisual(c)', config)
                    page.evaluate('NVT.settle()')
                    r = page.evaluate(JS)
                    results.append({'case': f'{style}__{name}', 'rows': r['rows'], 'cometNodes': r['comet'], 'problems': r['problems'], 'pageErrors': errors})
                finally:
                    context.close()
        browser.close()
    bad = [r for r in results if r['problems'] or r['pageErrors'] or r['rows'] == 0]
    print(f'{len(results)} cases, {len(bad)} with problems')
    for r in bad[:20]:
        print('PROBLEM', r['case'], r['problems'][:3], r['pageErrors'])
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / 'receipts' / 'overlap-check.json'
    out.write_text(json.dumps({'cases': len(results), 'withProblems': len(bad), 'results': results}, indent=1) + '\n')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
