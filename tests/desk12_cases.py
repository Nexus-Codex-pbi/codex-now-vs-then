#!/usr/bin/env python3
"""Desk round 12: forced Light/Dark text inks (owner rule, Neil 2026-11-23; hue ruling 2026-11-24).

  D12-1  forced Dark, navy #101018 on the title, Category, Value, Then, Badge Text override and Endpoint Label
         colours, every mark (Dumbbell, Tapered, Arrow, Trail): every text reads >= 4.5:1 on what it sits on, and
         the title too (at 05b2edd keepsReportColours() painted every one of them navy on Dark).
  D12-2  forced Light, #f5f5f5 on the same: the same.
  D12-3  forced Dark, Positive #2e7d32 / Negative #c62828 / Neutral #e8a33d: the marks keep the colour as set;
         every change / badge / caption text drawn in a direction hue keeps that hue (within 4 degrees), is no
         darker than the set colour and reads >= 4.5:1; Neutral #e8a33d already reads and stays; a Comet negative
         change still prints U+2212.
  D12-4  Automatic: the navy title and category colour are painted as set (unchanged).

  NVT_OUT=<scratch> python3 tests/desk12_cases.py [--bundle PATH] [--only D12-1,...]
Prints "DESK12: P/N pass, F fail" and exits 1 on any failure.
"""
import argparse
import colorsys
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
import keep_bg_tests as KB  # noqa: E402

TEXT_KEYS = ('categoryColor', 'valueColor', 'thenColor', 'badgeColor', 'endpointLabelColor')
TITLE_JS = """() => { const t = document.querySelector('#host .now-vs-then-title');
  return t && t.style.display !== 'none' && t.textContent.trim() ? getComputedStyle(t).color : null; }"""
MARK_JS = """() => Array.from(document.querySelectorAll('#host svg *')).filter(e => !e.closest('defs') && e.tagName !== 'text' && e.tagName !== 'tspan')
  .flatMap(e => { const cs = getComputedStyle(e); return [cs.fill, cs.stroke]; }).concat(
  Array.from(document.querySelectorAll('#host defs stop')).map(s => getComputedStyle(s).stopColor))"""


def text_objects(colour, mode):
    return {'labelSettings': {k: KB.solid(colour) for k in TEXT_KEYS},
            'titleSettings': {'showTitle': True, 'titleText': 'Revenue by region', 'titleColor': KB.solid(colour)},
            'codexTheme': {'mode': mode} if mode else {}}


def surface_hex(g):
    (r, gr, bl), alpha = KB.rgba(g['bg'])
    return '#%02x%02x%02x' % (round(r), round(gr), round(bl)), alpha


def forced_reads(rig, colour, mode):
    bad, n = [], 0
    for mark in KB.MARKS:
        rig.mount(render.deep_merge(KB.MARKS[mark], text_objects(colour, mode)), 'light' if mode == 'dark' else 'dark')
        g = rig.page.evaluate(KB.GATHER)
        surf, alpha = surface_hex(g)
        texts = KB.contrast_report(g, surf)[0]
        title = rig.page.evaluate(TITLE_JS)
        tr = KB.ratio(KB.rgba(title)[0], KB.hex_rgb(surf)) if title else 0
        low = sorted(t for t in texts if t[0] < 4.5)
        n += len(texts) + 1
        print(f'  {mode} {colour} {mark}: surface {surf}, {len(texts)} texts, lowest {min(texts)[0]:.2f}:1, title {title} {tr:.2f}:1', flush=True)
        if alpha < 1 or not texts or low or tr < 4.5:
            bad.append((mark, [(round(r, 2), t, c) for r, t, c in low[:3]], title, round(tr, 2)))
    KB.check(not bad, f'{len(bad)} renders with unreadable text: {bad[:4]}')
    return n


def hls(css):
    c = [v / 255 for v in KB.rgba(css)[0]]
    h, l, s = colorsys.rgb_to_hls(*c)
    return h * 360, l, s


def d12_3(rig):
    set_ = {'#2e7d32': 'rgb(46, 125, 50)', '#c62828': 'rgb(198, 40, 40)', '#e8a33d': 'rgb(232, 163, 61)'}
    hue0 = {k: hls(v) for k, v in set_.items()}
    bad, seen, minus = [], {k: 0 for k in set_}, 0
    for mark in KB.MARKS:
        obj = render.deep_merge(KB.MARKS[mark], {'codexTheme': {'mode': 'dark'}, 'comparisonSettings': {
            'positiveColor': KB.solid('#2e7d32'), 'negativeColor': KB.solid('#c62828'), 'neutralColor': KB.solid('#e8a33d')}})
        rig.mount(obj, 'light')
        g = rig.page.evaluate(KB.GATHER)
        surf, _ = surface_hex(g)
        marks = set(rig.page.evaluate(MARK_JS))
        missing = [k for k in ('#2e7d32', '#c62828') if set_[k] not in marks]
        if missing:
            bad.append((mark, 'mark colour not drawn as set', missing))
        texts = KB.contrast_report(g, surf)[0]
        for r, t, c in texts:
            h, l, s = hls(c)
            if s < 0.25:
                continue
            k = min(set_, key=lambda k: min(abs(hue0[k][0] - h), 360 - abs(hue0[k][0] - h)))
            dh = min(abs(hue0[k][0] - h), 360 - abs(hue0[k][0] - h))
            if dh > 4:
                continue
            seen[k] += 1
            if r < 4.5 or l + 1e-6 < hue0[k][1] or (k == '#e8a33d' and c != set_[k]):
                bad.append((mark, t, c, k, round(r, 2)))
        if mark != 'dumbbell':
            minus += sum(1 for _, t, _c in texts if '−' in (t or ''))
        print(f'  D12-3 {mark}: surface {surf}, direction-hued texts so far {seen}, sample {[(t, c, round(r, 2)) for r, t, c in texts if hls(c)[2] >= .25][:3]}', flush=True)
    print(f'  D12-3 Comet texts printing U+2212: {minus}', flush=True)
    KB.check(seen['#2e7d32'] and seen['#c62828'] and minus, f'vacuous: hued texts {seen}, U+2212 {minus}')
    KB.check(not bad, f'{len(bad)}: {bad[:5]}')


def d12_4(rig):
    rig.mount(render.deep_merge(KB.MARKS['dumbbell'], text_objects('#101018', None)), 'light')
    title = rig.page.evaluate(TITLE_JS)
    cats = rig.page.evaluate("() => Array.from(document.querySelectorAll('#host g.metric-row text')).map(t => getComputedStyle(t).fill)")
    print(f'  D12-4 Automatic: title {title}, category/value inks {sorted(set(cats))}', flush=True)
    KB.check(title == 'rgb(16, 16, 24)' and 'rgb(16, 16, 24)' in cats, f'title {title}, inks {sorted(set(cats))}')


CASES = [('D12-1', lambda rig: forced_reads(rig, '#101018', 'dark')), ('D12-2', lambda rig: forced_reads(rig, '#f5f5f5', 'light')),
         ('D12-3', d12_3), ('D12-4', d12_4)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bundle', default=str(KB.BUNDLE))
    ap.add_argument('--only', default='')
    args = ap.parse_args()
    only = {x for x in args.only.split(',') if x}
    passed = failed = 0
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        rig = KB.Rig(browser, Path(args.bundle))
        try:
            for cid, fn in CASES:
                if only and cid not in only:
                    continue
                try:
                    fn(rig)
                    print(f'PASS {cid}', flush=True)
                    passed += 1
                except Exception as error:  # noqa: BLE001
                    tag = '' if isinstance(error, KB.Failure) else f'HARNESS-ERROR {type(error).__name__}: '
                    print(f'FAIL {cid} {tag}{str(error)[:700]}', flush=True)
                    failed += 1
        finally:
            rig.close()
            browser.close()
    print(f'DESK12: {passed}/{passed + failed} pass, {failed} fail')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
