#!/usr/bin/env python3
"""Contact sheets for Keep report colours and Show Background (review evidence, not a test).

  node tests/build.cjs && python3 tests/keep_bg_sheets.py

Writes tests/screenshots/keep-colours-sheet.png and tests/screenshots/show-background-sheet.png. Each sheet is a
grid: rows (Automatic) / Light / Dark / Neon / High contrast, columns per mark (Dumbbell, Arrow comet):
  keep colours: before = toggle off (today's guard), after = toggle on, on the light page #e8f0e0 and on the dark
                page #101020; every text colour set (names and hex) and Track Color #f0f0f0.
  background:   before = Show Background on, after = off on the light page #e8f0e0 (palette foreground #14141f)
                and on the dark page #101020 (palette foreground #ffffff); a saved Background Colour #123456,
                border and brackets on, so a missing fill is visible.
"""
import base64
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
import keep_bg_tests as K  # noqa: E402

HERE = Path(__file__).resolve().parent
SHOTS = HERE / 'screenshots'
W, H = 520, 330
PAGES = {'light page': ('#e8f0e0', '#14141f'), 'dark page': ('#101020', '#ffffff')}
LOOKS = [('Automatic', 'light', {}), ('Light', 'light', {'mode': 'light'}), ('Dark', 'light', {'mode': 'dark'}),
         ('Neon', 'light', {'mode': 'dark', 'neon': True}), ('High contrast', 'hc', {'mode': 'dark'})]
MARKS = [('Dumbbell', 'dumbbell'), ('Arrow', 'arrow')]
COLOURS = {'labelSettings': {'categoryColor': K.solid('Green'), 'valueColor': K.solid('#D13438'), 'thenColor': K.solid('Orange'),
                             'badgeColor': K.solid('#FFA500')},
           'styleSettings': {'trackColor': K.solid('#f0f0f0')},
           'comparisonSettings': {'negativeColor': K.solid('Red'), 'neutralColor': K.solid('#008000')},
           'titleSettings': {'showTitle': True, 'titleText': 'Keep report colours', 'titleColor': K.solid('Red')}}
BG = {'background': {'backgroundColor': K.solid('#123456'), 'transparency': 0}, 'visualBorder': {'show': True},
      'titleSettings': {'showTitle': True, 'titleText': 'Show Background'}}


def shot(browser, objects, theme, page=None):
    cfg = render.deep_merge({'width': W, 'height': H, 'rows': K.FIX['normal'], 'objects': objects, 'strings': K.STRINGS},
                            render.THEMES[theme])
    if page and theme != 'hc':
        cfg['pageBackground'], cfg['paletteForeground'] = PAGES[page]
    context, page, errors = render.make_page(browser, W, H, K.BUNDLE)
    try:
        page.evaluate('c => NVT.mountVisual(c)', cfg)
        page.evaluate('NVT.settle()')
        return base64.b64encode(page.screenshot()).decode()
    finally:
        context.close()


def sheet(browser, title, cols, cells, out):
    head = ''.join(f'<th>{c}</th>' for c in cols)
    rows = ''.join('<tr><th class="r">' + name + '</th>' + ''.join(f'<td><img src="data:image/png;base64,{b}"></td>' for b in imgs) + '</tr>'
                   for name, imgs in cells)
    html = (f'<html><body style="margin:0;font:13px Segoe UI,sans-serif;background:#fafafa"><h3 style="margin:8px">{title}</h3>'
            f'<table style="border-collapse:collapse"><tr><th></th>{head}</tr>{rows}</table>'
            '<style>td{padding:4px;border:1px solid #ccc}th{padding:4px}.r{writing-mode:vertical-rl;transform:rotate(180deg)}'
            'img{display:block}</style></body></html>')
    context = browser.new_context(viewport={'width': 60 + len(cols) * (W + 10), 'height': 60}, device_scale_factor=1)
    page = context.new_page()
    page.set_content(html)
    page.screenshot(path=str(out), full_page=True)
    context.close()
    print('wrote', out)


def main():
    SHOTS.mkdir(exist_ok=True)
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        steps = [('before, light page', False, 'light page'), ('after, light page', True, 'light page'),
                 ('after, dark page', True, 'dark page')]
        cols = [f'{m} - {w}' for m, _ in MARKS for w, _f, _p in steps]
        keep, bg = [], []
        for name, theme, codex in LOOKS:
            imgs_k, imgs_b = [], []
            for _label, mark in MARKS:
                for _w, flag, page in steps:
                    if codex:  # Keep report colours only exists under a forced mode
                        o = render.deep_merge(render.deep_merge(K.MARKS[mark], COLOURS), {'codexTheme': dict(codex, keepReportColours=flag)})
                        imgs_k.append(shot(browser, o, theme, page))
                    o = render.deep_merge(render.deep_merge(K.MARKS[mark], BG), {'background': {'show': not flag}, **({'codexTheme': codex} if codex else {})})
                    imgs_b.append(shot(browser, o, theme, page))
            if codex:
                keep.append((name, imgs_k))
            bg.append((name, imgs_b))
        sheet(browser, 'Keep report colours: before = off, after = on (category Green, Now #D13438, Then Orange, badge #FFA500, title Red, negative Red, neutral #008000, track #f0f0f0)',
              cols, keep, SHOTS / 'keep-colours-sheet.png')
        sheet(browser, 'Show Background: before = on, after = off (saved Background Colour #123456, border on; light page #e8f0e0, dark page #101020)',
              cols, bg, SHOTS / 'show-background-sheet.png')
        browser.close()
    print(json.dumps({'sheets': 2}))


if __name__ == '__main__':
    main()
