#!/usr/bin/env python3
"""Legacy Dumbbell over the whole scrollbar-gate matrix: head against main and the shipped package.

legacy_modes.py proves the 30 baseline cases are identical. This widens it to every Dumbbell render the
scrollbar gate makes (24 sizes x padding 0/16/32 x title on/off, 7 rows and 40 rows, quirks and standards)
and classifies each padding-0 case (content padding is not on main) by what MAIN does there, measured with the gate's own MEASURE:

  fitted   - main's render has no problem (rows reachable, no chrome-caused scroll range, nothing half
             drawn, no horizontal or ancestor range). The head must be identical to main AND to the
             shipped 1.1.0.30 package there: DOM text and decoded PNG pixels.
  unfitted - main's render has a problem. The head may differ there, but only through the one named
             delta below, and the head's render of the case must itself be clean.

Named legacy delta (Desktop round 2, owner rule 2026-11-19):
  chrome-yields-instead-of-scrolling - when every row fits but the x axis caption, the tick-label row,
  the notices or the title push the content past the box, main shows a scrollbar for the chrome (or half
  draws it). The head yields that chrome (caption, then tick labels, then notices and title to one line,
  then shed) so nothing scrolls and nothing is half drawn. Round 1's title fitting (a title taller than
  40% of the box becomes one line, taller than 50% is shed) belongs to the same delta.

Fix round 3 (review 2, finding 3): the chart/fallback selection must equal main's in every padding-0 case,
fitted or not (chrome yielding never turns main's Not-enough-space screen into a chart), and the reviewer's
legacy matrix (5 tile sizes x 1/7/40/400 depot rows x title x light/dark/high contrast, fresh mounts at the
tile viewport) is compared the same way: fitted on main -> identical DOM and pixels; every case -> same
selection.

Usage: NVT_CHROME=... NVT_OUT=... python3 tests/legacy_fit.py"""
import hashlib
import io
import json
import os
import sys
from collections import Counter
from pathlib import Path

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import legacy_modes  # noqa: E402
import scrollbars as sb  # noqa: E402

OUT = Path(os.environ.get('NVT_OUT', '/tmp/nvt-comet-harness'))
DOM = r"""() => document.getElementById('host').outerHTML"""


def cases():
    for rkey, rows in (('7', sb.ROWS), ('40', sb.ROWS40)):
        for (W, H) in sb.SIZES:
            for pad in sb.PADS:
                for title in (False, True):
                    if rkey == '40' and pad == 16:
                        continue
                    yield f'{W}x{H} rows {rkey} pad {pad} title {title}', sb.config('dumbbell', W, H, pad, title, rows)


def run(browser, bundle, quirks):
    ctx, page, errors = sb.make_page(browser, quirks, bundle)
    out = {}
    mounted = False
    for name, cfg in cases():
        m = sb.render(page, cfg, mounted)
        mounted = True
        png = page.locator('#host').screenshot()
        # Decoded pixels, not PNG bytes: across a long update sequence the encoder produced different bytes
        # for pixel-identical captures (measured: 320x180 after 300x200, head and main, identical RGBA).
        pixels = Image.open(io.BytesIO(png)).convert('RGBA')
        out[name] = {'dom': page.evaluate(DOM), 'png': hashlib.sha256(pixels.tobytes() + repr(pixels.size).encode()).hexdigest(), 'raw': png, 'problems': m['problems'],
                     'title': m['titleState'], 'caption': m['caption'], 'notEnough': m['notEnough']}
    ctx.close()
    return out, errors


BRACKET = 52  # src/shared/cardSignature.ts default bracket size (px)


def bracket_bbox(png_a, png_b):
    """Bounding box (x0, y0, x1, y1) of the pixels that differ between two captures, or None if they match."""
    a = Image.open(io.BytesIO(png_a)).convert('RGB')
    b = Image.open(io.BytesIO(png_b)).convert('RGB')
    if a.size != b.size:
        return (0, 0, 10 ** 6, 10 ** 6)
    return ImageChops.difference(a, b).getbbox()


def fresh(browser, bundle, quirks, cfg):
    """One case on a fresh page: (DOM, pixel hash)."""
    ctx, page, _ = sb.make_page(browser, quirks, bundle)
    sb.render(page, cfg, False)
    pixels = Image.open(io.BytesIO(page.locator('#host').screenshot())).convert('RGBA')
    out = (page.evaluate(DOM), hashlib.sha256(pixels.tobytes() + repr(pixels.size).encode()).hexdigest())
    ctx.close()
    return out


def review_run(browser, bundle, quirks):
    """Fix round 3: the reviewer's legacy matrix, fresh mounts at the tile viewport (5 sizes x 1/7/40/400 depot
    rows x title on/off x light/dark/high contrast), every new setting absent."""
    out = {}
    for size in sb.REVIEW_SIZES:
        ctx, page, errors = sb.review_page(browser, quirks, bundle, size)
        for n in sb.REVIEW_ROWS:
            for look in sb.LOOKS:
                for title in (False, True):
                    cfg = sb.review_config(n, size, 'dumbbell', look, 0, title)
                    page.evaluate("() => { NVT.instances.host?.visual.destroy?.(); document.body.replaceChildren(); }")
                    m = sb.review_render(page, cfg, True)
                    pixels = Image.open(io.BytesIO(page.screenshot())).convert('RGB')
                    out[f'{size[0]}x{size[1]} rows {n} {look} title {title}'] = {
                        'dom': page.evaluate(DOM), 'px': hashlib.sha256(pixels.tobytes()).hexdigest(),
                        'problems': m['problems'], 'sel': sb.selection_of(m)}
        if errors:
            out[f'{size} page errors'] = {'dom': '', 'px': '', 'problems': errors[:2], 'sel': 'error'}
        ctx.close()
    return out


def review_compare(browser, head, mainb, quirks):
    """Fitted on main -> head identical in DOM and pixels; every case -> the same chart/fallback selection."""
    mode = 'quirks' if quirks else 'standards'
    h, m = review_run(browser, head, quirks), review_run(browser, mainb, quirks)
    fitted = [k for k in m if not m[k]['problems']]
    same = [k for k in fitted if h[k]['dom'] == m[k]['dom'] and h[k]['px'] == m[k]['px']]
    disagree = [k for k in m if h[k]['sel'] != m[k]['sel']]
    print(f'LEGACY_FIT {mode} review matrix: {len(m)} cases; fitted on main {len(fitted)}; head == main {len(same)}/{len(fitted)} (DOM + pixels); '
          f'fallback disagreements with main {len(disagree)}', flush=True)
    for k in [k for k in fitted if k not in same][:10]:
        print(f'LEGACY_FIT FAIL {mode} review {k}: fitted on main but the head differs (DOM {h[k]["dom"] == m[k]["dom"]}, pixels {h[k]["px"] == m[k]["px"]})')
    for k in disagree[:10]:
        print(f'LEGACY_FIT FAIL {mode} review {k}: head selects {h[k]["sel"]}, main {m[k]["sel"]}')
    return (len(fitted) - len(same)) + len(disagree)


def main():
    head = OUT / 'bundle' / 'visual.js'
    mainb = OUT / 'legacy-main' / 'bundle' / 'visual.js'
    if not mainb.exists():
        mainb = legacy_modes.build_main()
    shipped, version = legacy_modes.build_shipped()
    bad = 0
    with sync_playwright() as pw:
        b = sb.launch(pw, False)
        for quirks in (True, False):
            mode = 'quirks' if quirks else 'standards'
            h, eh = run(b, head, quirks)
            m, em = run(b, mainb, quirks)
            s, es = run(b, shipped, quirks)
            if eh or em or es:
                bad += 1
                print(f'LEGACY_FIT {mode} page errors head {eh[:1]} main {em[:1]} shipped {es[:1]}')
            # Content padding does not exist on main or in the shipped package: only padding-0 cases compare.
            # The padded cases stay in the update sequence, so state they leave behind is caught at padding 0.
            cmp = [n for n in h if ' pad 0 ' in n]
            fitted = [n for n in cmp if not m[n]['problems']]
            unfitted = [n for n in cmp if m[n]['problems']]
            same = lambda a, n: a[n]['dom'] == h[n]['dom'] and a[n]['png'] == h[n]['png']  # noqa: E731
            f_main = sum(same(m, n) for n in fitted)
            f_ship = sum(same(s, n) for n in fitted)
            print(f'LEGACY_FIT {mode} padding-0 cases {len(cmp)} of {len(h)} rendered; fitted on main: {len(fitted)}; head == main {f_main}/{len(fitted)}; '
                  f'head == shipped {version} {f_ship}/{len(fitted)} (DOM + PNG)')
            cfgs = dict(cases())
            history = []
            for n in fitted:
                if not (same(m, n) and same(s, n)) and m[n]['dom'] == h[n]['dom'] and s[n]['dom'] == h[n]['dom']:
                    # Same DOM, different pixels. Measured (2026-11-19, 360x240 and 320x180 after the long sequence): the
                    # pixels that differ sit inside the top-left corner bracket's drop-shadow glow (a few px at x 0-4,
                    # y 7-9), and they differ between main's OWN sequence render and main's fresh render too, and between
                    # the head's sequence and fresh renders. That is Chromium raster history under a filtered overlay on a
                    # composited scroller, not output. Accept it only when (1) the sequence DOM is identical, (2) fresh
                    # mounts of head, main and shipped are identical in DOM and pixels, and (3) every differing pixel
                    # lies inside the 52 px corner-bracket box.
                    fh, fm, fs = (fresh(b, x, quirks, cfgs[n]) for x in (head, mainb, shipped))
                    box = bracket_bbox(h[n]['raw'], m[n]['raw'])
                    if fm == fs == fh and box is not None and box[2] <= BRACKET and box[3] <= BRACKET:
                        history.append(n)
                        continue
                if not (same(m, n) and same(s, n)):
                    bad += 1
                    if os.environ.get('NVT_FIT_DUMP'):
                        dump = Path(os.environ['NVT_FIT_DUMP'])
                        dump.mkdir(parents=True, exist_ok=True)
                        for tag, res in (('head', h), ('main', m), ('shipped', s)):
                            (dump / f"{mode}-{n.replace(' ', '_')}-{tag}.png").write_bytes(res[n]['raw'])
                    print(f'LEGACY_FIT FAIL {mode} {n}: fitted on main but the head differs (main {same(m, n)}, shipped {same(s, n)}; '
                          f'DOM == main {m[n]["dom"] == h[n]["dom"]}, pixels == main {m[n]["png"] == h[n]["png"]})')
            print(f'LEGACY_FIT {mode}   of which the pixels differ only inside the corner-bracket glow, sequence DOM identical and fresh mounts identical (DOM + pixels): '
                  f'{len(history)}; head identical in sequence: {f_main}')
            diff = [n for n in unfitted if not same(m, n)]
            dirty = [n for n in unfitted if h[n]['problems']]
            why = Counter(m[n]['problems'][0].split(':')[0].split(' (')[0] for n in diff)
            how = Counter(f"title {h[n]['title']}, caption {h[n]['caption']}" for n in diff)
            print(f'LEGACY_FIT {mode} unfitted on main: {len(unfitted)}; head differs in {len(diff)} '
                  f'(delta chrome-yields-instead-of-scrolling); head still has a problem in {len(dirty)}')
            print(f'LEGACY_FIT {mode}   main problem in the differing cases: {dict(why)}')
            print(f'LEGACY_FIT {mode}   head chrome in the differing cases: {dict(how)}')
            for n in dirty:
                bad += 1
                print(f'LEGACY_FIT FAIL {mode} {n}: head problems {h[n]["problems"][:2]}')
            unexplained = [n for n in diff if not (h[n]['caption'] != m[n]['caption'] or h[n]['title'] != m[n]['title']
                                                   or 'axis-tick-label' in m[n]['dom'] and 'axis-tick-label' not in h[n]['dom'])]
            for n in unexplained:
                bad += 1
                print(f'LEGACY_FIT FAIL {mode} {n}: differs from main with no chrome yielded')
            print(f'LEGACY_FIT {mode} differing cases with no chrome yielded: {len(unexplained)}')
            # Fix round 3 (review 2, finding 3): chrome yielding never turns main's fallback into a chart, or back.
            disagree = [n for n in cmp if h[n]['notEnough'] != m[n]['notEnough']]
            for n in disagree:
                bad += 1
                print(f'LEGACY_FIT FAIL {mode} {n}: fallback head {h[n]["notEnough"]}, main {m[n]["notEnough"]}')
            print(f'LEGACY_FIT {mode} fallback disagreements with main over the gate matrix: {len(disagree)} of {len(cmp)}')
            bad += review_compare(b, head, mainb, quirks)
        b.close()
    print(f'RESULT legacy_fit exit={1 if bad else 0}')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
