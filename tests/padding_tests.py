#!/usr/bin/env python3
"""Content padding tests P01-P07 (T1-T7 of the content padding brief).

  node tests/build.cjs && python3 tests/padding_tests.py [OUT.json]
  NVT_ONLY=P02,P05 python3 tests/padding_tests.py      # a subset (used by padding_mutations.sh)

Content padding (`contentPadding.top/right/bottom/left`, px) insets the content block (title div + chart svg)
inside the scroll container. The root element (options.element) and the scroll container stay edge to edge;
background, border and corner brackets stay at the visual's edge. Default 0 on every side = today's look.

P01 needs a bundle of the pre-change head: it builds $PADDING_BASE_REF (default 10d453e) in a temporary
worktree under $NVT_OUT/padding-base (removed afterwards) unless that bundle already exists.
Each test prints `PASS Pxx` or `FAIL Pxx <reason>`; the last line is `N passed, M failed`; exit 1 on failure.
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
import overlap_check  # noqa: E402
import legacy_deltas  # noqa: E402
import hashlib  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FIX = render.load_fixtures()
STRINGS = json.loads((REPO / 'stringResources' / 'en-US' / 'resources.resjson').read_text())
MODES = {
    'dumbbell': {},
    'tapered': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'tapered'}},
    'arrow': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'arrow'}},
    'trail': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'trail'}},
}
SIDES = ('top', 'right', 'bottom', 'left')
TALL = [{'category': f'Metric {i}', 'now': 40 + i * 3, 'then': 30 + i * 2} for i in range(20)]
bundle = render.OUT_ROOT / 'bundle' / 'visual.js'
BASE_REF = os.environ.get('PADDING_BASE_REF', '10d453e')


class Failure(Exception):
    pass


def check(cond, message):
    if not cond:
        raise Failure(message)


def pad(**sides):
    return {'contentPadding': dict(sides)}


def mount(browser, rows, mode='dumbbell', theme='light', vp='wide', objects=None, which=None, size=None):
    width, height = size or render.VIEWPORTS[vp]
    config = render.deep_merge({'width': width, 'height': height, 'rows': rows,
                                'objects': render.deep_merge(MODES[mode], objects or {}), 'strings': STRINGS},
                               render.THEMES[theme])
    context, page, errors = render.make_page(browser, width, height, which or bundle)
    page.evaluate('c => NVT.mountVisual(c)', config)
    page.evaluate('NVT.settle()')
    return context, page, errors


GEOM = """() => {
  const root = document.getElementById('host');
  const sc = root.querySelector('.now-vs-then-scroll');
  const svg = sc.querySelector('svg.now-vs-then-svg');
  const title = sc.querySelector('.now-vs-then-title');
  const cs = getComputedStyle(sc);
  const r = sc.getBoundingClientRect();
  const bl = parseFloat(cs.borderLeftWidth), bt = parseFloat(cs.borderTopWidth);
  const box = { left: r.left + bl, top: r.top + bt, right: r.left + bl + sc.clientWidth, bottom: r.top + bt + sc.clientHeight };
  const blocks = [svg.getBoundingClientRect()];
  if (title && title.style.display !== 'none') blocks.push(title.getBoundingClientRect());
  const blk = blocks.reduce((a, b) => ({ left: Math.min(a.left, b.left), top: Math.min(a.top, b.top), right: Math.max(a.right, b.right), bottom: Math.max(a.bottom, b.bottom) }));
  const painted = Array.from(svg.querySelectorAll('text, line, path, circle, ellipse, polygon, polyline, rect'))
    .filter(e => !e.closest('defs') && !e.classList.contains('nvt-border'))
    .filter(e => !(e.tagName === 'rect' && (e.getAttribute('fill') === 'transparent' || e.getAttribute('fill') === 'none')))
    .filter(e => !(e.tagName === 'text' && !e.textContent.trim()))
    .map(e => { const b = e.getBoundingClientRect(); return { tag: e.tagName, cls: e.getAttribute('class') || '', text: e.tagName === 'text' ? e.textContent.slice(0, 24) : '', left: b.left, right: b.right, top: b.top, bottom: b.bottom, w: b.width, h: b.height }; })
    .filter(b => b.w > 0 || b.h > 0);
  const rcs = getComputedStyle(root);
  return {
    box, blk, scrollTop: sc.scrollTop, scrollHeight: sc.scrollHeight, clientHeight: sc.clientHeight,
    pad: { top: parseFloat(cs.paddingTop), right: parseFloat(cs.paddingRight), bottom: parseFloat(cs.paddingBottom), left: parseFloat(cs.paddingLeft) },
    root: { padding: rcs.padding, margin: rcs.margin, w: root.getBoundingClientRect().width, h: root.getBoundingClientRect().height },
    scRect: { left: r.left, top: r.top, w: r.width, h: r.height },
    painted, rows: svg.querySelectorAll('g.metric-row').length,
    notEnough: Array.from(svg.querySelectorAll('title')).some(t => /Not enough space|Enlarge to see/.test(t.textContent)),
    // content state: every text element by class and place, except the axis tick labels, whose count
    // follows the available width at any size (thinned ticks are reflow, not a content state)
    texts: Array.from(svg.querySelectorAll('text')).filter(t => !t.classList.contains('axis-tick-label')).map(t => (t.getAttribute('class') || '') + '|' + (t.closest('.metric-row') ? 'row' : 'top')).sort(),
  };
}"""


def geom(page):
    return page.evaluate(GEOM)


def edges(g):
    """Content block inset from the scroll container's padding box; bottom = scroll end minus block end."""
    b, k = g['box'], g['blk']
    return {'top': k['top'] - b['top'] + g['scrollTop'], 'right': b['right'] - k['right'], 'left': k['left'] - b['left'],
            'bottom': (b['top'] + g['scrollHeight']) - (k['bottom'] + g['scrollTop'])}


def ink(g):
    p = g['painted']
    return {'left': min(e['left'] for e in p), 'right': max(e['right'] for e in p)}


def near(a, b, tol=0.01):
    return abs(a - b) <= tol


# d130f59: an equal row's change prints unsigned; these fixtures carry an equal row (P01 re-expects them, round 3 item 3)
EQUAL_ROW_FIXTURES = ('normal', 'sort', 'downgood', 'negequal', 'longlabels')


# ── P01 (T1): absent == pre-change head, DOM and PNG, every fixture / mode / size / theme ──
def base_bundle():
    out = render.OUT_ROOT / 'padding-base'
    target = out / 'bundle' / 'visual.js'
    ident = out / 'bundle' / 'identity.json'
    want = subprocess.run(['git', 'rev-parse', BASE_REF], cwd=REPO, capture_output=True, text=True).stdout.strip()
    if target.exists() and ident.exists() and json.loads(ident.read_text()).get('head') == want:
        return target
    wt = render.OUT_ROOT / 'wt-padding-base'
    subprocess.run(['git', 'worktree', 'remove', '--force', str(wt)], cwd=REPO, capture_output=True)
    shutil.rmtree(wt, ignore_errors=True)
    subprocess.run(['git', 'worktree', 'add', '--detach', str(wt), BASE_REF], cwd=REPO, check=True, capture_output=True)
    try:
        (wt / 'node_modules').symlink_to(REPO / 'node_modules')
        subprocess.run(['node', str(wt / 'tests' / 'build.cjs')], cwd=wt, env=dict(os.environ, NVT_OUT=str(out)), check=True, capture_output=True)
    finally:
        (wt / 'node_modules').unlink(missing_ok=True)
        subprocess.run(['git', 'worktree', 'remove', '--force', str(wt)], cwd=REPO, capture_output=True)
    return target


def p01(browser):
    base = base_bundle()
    variants = {'absent': {}, 'empty-object': {'contentPadding': {}}, 'explicit-zero': pad(top=0, right=0, bottom=0, left=0)}
    out = render.OUT_ROOT / 'p01'
    head_ref, moved = {}, set()
    compared, differ, rewritten, minus_dom = 0, [], 0, 0
    own_ref, own_compared = {}, 0
    for mode, mobj in MODES.items():
        for name, fx, theme, vp in render.case_matrix(render.BASELINE_FIXTURES, 'comet'):
            case = f'{mode}__{name}'
            equal_row = fx in EQUAL_ROW_FIXTURES
            ref = render.render_case(browser, base, case, FIX[fx], theme, vp, mobj, out / 'base')
            check(not ref.get('exception'), f'{case}: base render exception {ref.get("exception")}')
            for vname, vobj in variants.items():
                cur = render.render_case(browser, bundle, case, FIX[fx], theme, vp, render.deep_merge(mobj, vobj), out / vname)
                compared += 1
                # registered legacy deltas (tests/legacy_deltas.py) are rewritten on the HEAD DOM only; PNGs never
                dom, n = legacy_deltas.apply((out / vname / 'dom' / f'{case}.txt').read_text())
                rewritten += 1 if n else 0
                dom_sha, dom_ref, png_ref = hashlib.sha256(dom.encode()).hexdigest(), ref['domSha256'], ref['pngSha256']
                if equal_row:
                    # Coordinator ruling 2026-11-23 (round 3, item 3): d130f59 prints an equal row's change unsigned
                    # ("0.0%"), the base printed "+0.0%". For the five fixtures carrying an equal row the reference is
                    # the head's own absent render (DOM + PNG); every other fixture keeps the base expectation.
                    own_compared += 1
                    dom_ref, png_ref = own_ref.setdefault(case, (dom_sha, cur['pngSha256']))
                elif mode != 'dumbbell' and '\u2212' in dom:
                    # Desktop round 1 item 1 (comet only): negatives use U+2212; the base predates it. The DOM is
                    # compared with U+2212 read back as '-'; the PNG (glyphs differ) against the head's own absent
                    # render. Where U+2212's extra width moved text / column / gridline geometry, the read-back DOM
                    # still differs and that case is compared to the head's absent render alone (counted below).
                    minus_dom += 1
                    head_dom, head_png = head_ref.setdefault(case, (dom_sha, cur['pngSha256']))
                    png_ref = head_png
                    if hashlib.sha256(dom.replace('\u2212', '-').encode()).hexdigest() == ref['domSha256']:
                        dom_sha = ref['domSha256']
                    else:
                        dom_ref = head_dom
                        moved.add(case)
                if cur.get('exception') or cur.get('pageErrors') or cur.get('renderingFailed') \
                        or dom_sha != dom_ref or cur['pngSha256'] != png_ref:
                    differ.append(f'{vname}:{case}')
    print(f'  P01 compared {compared} renders against {BASE_REF} (DOM sha256 + PNG sha256): {compared - len(differ)} identical; '
          f'registered deltas {list(legacy_deltas.DELTAS)} applied in {rewritten}/{compared}; '
          f'comet renders carrying U+2212: {minus_dom}, of which geometry moved by the wider glyph (compared to head absent only): '
          f'{len(moved)} cases {sorted(moved)[:6]}; equal-row fixtures {list(EQUAL_ROW_FIXTURES)} compared with the head\'s own '
          f'absent render: {own_compared} renders ({len(own_ref)} cases)')
    check(not differ, f'{len(differ)} differ, first: {differ[:5]}')


# ── P02 (T2): each side, each mode: N px moves that edge by exactly N, the other three do not move ──
def p02(browser):
    lines = 0
    for mode in MODES:
        for title in (False, True):
            extra = {'titleSettings': {'showTitle': True, 'titleText': 'Quarterly comparison'}} if title else {}
            for side in SIDES:
                rows = TALL  # content taller than the viewport, so the bottom edge is the scroll end on every side test
                got = {}
                for n in (0, 8, 32):
                    ctx, page, errors = mount(browser, rows, mode, objects=render.deep_merge(extra, pad(**{side: n})))
                    try:
                        if side == 'bottom':
                            page.evaluate("document.querySelector('.now-vs-then-scroll').scrollTop = 1e6")
                        g = geom(page)
                        check(not errors, f'{mode} {side}={n}: page errors {errors}')
                        check(g['rows'] > 0 and not g['notEnough'], f'{mode} {side}={n}: content not drawn')
                        # Desktop round 2: the rows scroll (every row in the DOM, a real scroll range), as certified.
                        check(g['rows'] == len(rows) and g['scrollHeight'] > g['clientHeight'],
                              f'{mode} {side}={n}: {g["rows"]} of {len(rows)} rows, scroll range {g["scrollHeight"]} vs {g["clientHeight"]}')
                        got[n] = (edges(g), ink(g), g)
                    finally:
                        ctx.close()
                e0, i0, _ = got[0]
                for n in (8, 32):
                    e, i, g = got[n]
                    check(near(e[side] - e0[side], n), f'{mode} title={title} {side}={n}: edge moved {e[side] - e0[side]:.3f}, expected {n}')
                    for other in SIDES:
                        if other != side:
                            check(near(e[other], e0[other]), f'{mode} title={title} {side}={n}: {other} edge moved {e[other] - e0[other]:.3f}')
                    if side == 'left':
                        check(near(i['left'] - i0['left'], n, 0.5), f'{mode} {side}={n}: ink left moved {i["left"] - i0["left"]:.2f}')
                    if side == 'right':
                        check(near(i0['right'] - i['right'], n, 0.5), f'{mode} {side}={n}: ink right moved {i0["right"] - i["right"]:.2f}')
                    if side == 'bottom':
                        check(near(g['scrollHeight'] - got[0][2]['scrollHeight'], n), f'{mode} bottom={n}: scroll extent grew {g["scrollHeight"] - got[0][2]["scrollHeight"]}')
                    lines += 1
    print(f'  P02 {lines} side/size/mode/title combinations exact')


# ── P03 (T3): no content crosses the padded box, no text clipped, no text overlap ──
def p03(browser):
    count, worst = 0, []
    for mode in MODES:
        for fx in render.BASELINE_FIXTURES:
            for vp in ('narrow', 'wide'):
                for n in (0, 8, 32):
                    ctx, page, errors = mount(browser, FIX[fx], mode, vp=vp, objects=pad(top=n, right=n, bottom=n, left=n))
                    try:
                        g = geom(page)
                        p = g['pad']
                        b = g['box']
                        lo_x, hi_x = b['left'] + p['left'] - 0.5, b['right'] - p['right'] + 0.5
                        lo_y = b['top'] + p['top'] - g['scrollTop'] - 0.5
                        hi_y = b['top'] + g['scrollHeight'] - p['bottom'] - g['scrollTop'] + 0.5
                        bad = [e for e in g['painted'] if e['left'] < lo_x or e['right'] > hi_x or e['top'] < lo_y or e['bottom'] > hi_y]
                        check(not errors, f'{mode} {fx} {vp} {n}: page errors {errors}')
                        check(not bad, f'{mode} {fx} {vp} pad={n} (applied {p}): {len(bad)} painted boxes cross the padded box, e.g. {bad[:2]}')
                        sv = page.evaluate("(() => { const r = document.querySelector('svg.now-vs-then-svg').getBoundingClientRect(); return {l: r.left, r: r.right, t: r.top, b: r.bottom}; })()")
                        clipped = [e for e in g['painted'] if e['tag'] == 'text' and (e['left'] < sv['l'] - 0.5 or e['right'] > sv['r'] + 0.5 or e['top'] < sv['t'] - 0.5 or e['bottom'] > sv['b'] + 0.5)]
                        check(not clipped, f'{mode} {fx} {vp} pad={n}: text clipped by the svg: {clipped[:2]}')
                        if mode != 'dumbbell':
                            r = page.evaluate(overlap_check.JS)
                            check(not r['problems'], f'{mode} {fx} {vp} pad={n}: {r["problems"][:3]}')
                        count += 1
                        worst.append(p['left'])
                    finally:
                        ctx.close()
    print(f'  P03 {count} renders clean (4 modes x 6 fixtures x narrow/wide x padding 0/8/32)')


# ── P04 (T4): right-click in each padding strip and at the root reaches showContextMenu; a click there is empty space ──
STRIP = """([x, y]) => {
  const inst = NVT.instances.host;
  const before = inst.receipts.contextMenus.length, sel = inst.receipts.selectCalls.length;
  const el = document.elementFromPoint(x, y);
  const inRow = !!(el && el.closest('.metric-row'));
  el.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: x, clientY: y }));
  el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, clientX: x, clientY: y }));
  const last = inst.receipts.contextMenus[inst.receipts.contextMenus.length - 1];
  return { el: el.tagName + '.' + (el.getAttribute('class') || ''), inRow, calls: inst.receipts.contextMenus.length - before,
           key: last ? last.key : 'none', selects: inst.receipts.selectCalls.length - sel };
}"""


def p04(browser):
    n = 32
    for mode in MODES:
        for rows, scroll in ((FIX['normal'], False), (TALL, True)):
            ctx, page, errors = mount(browser, rows, mode, objects=pad(top=n, right=n, bottom=n, left=n))
            try:
                w, h = render.VIEWPORTS['wide']
                if scroll:
                    page.evaluate("document.querySelector('.now-vs-then-scroll').scrollTop = 1e6")
                g = geom(page)
                check(g['root']['padding'] in ('0px', '') and g['root']['margin'] in ('0px', ''), f'{mode}: root padding/margin {g["root"]}')
                check(near(g['scRect']['w'], g['root']['w']) and near(g['scRect']['h'], g['root']['h']) and near(g['scRect']['left'], 0) and near(g['scRect']['top'], 0),
                      f'{mode}: scroll container not edge to edge {g["scRect"]} vs root {g["root"]}')
                mid_y = h / 2 if not scroll else h - n / 2
                points = {'left': (n / 2, h / 2), 'right': (w - n / 2 - 1, h / 2), 'top': (w / 2, n / 2), 'bottom': (w / 2, h - n / 2)}
                if scroll:  # at the scroll end the bottom strip is the padding below the last row
                    points = {'bottom': (w / 2, mid_y), 'left': (n / 2, h / 2), 'right': (w - n / 2 - 1, h / 2)}
                for name, pt in points.items():
                    r = page.evaluate(STRIP, list(pt))
                    check(not r['inRow'], f'{mode} {name} strip at {pt} lands in a row ({r["el"]})')
                    check(r['calls'] == 1 and r['key'] is None, f'{mode} {name} strip at {pt}: showContextMenu calls {r["calls"]} key {r["key"]} on {r["el"]}')
                    check(r['selects'] == 0, f'{mode} {name} strip click selected something: {r}')
                root = page.evaluate("""() => { const inst = NVT.instances.host; const b = inst.receipts.contextMenus.length;
                    inst.root.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 1, clientY: 1 }));
                    return inst.receipts.contextMenus.length - b; }""")
                check(root == 1, f'{mode}: contextmenu on the root reached the handler {root} times')
                check(not errors, f'{mode}: page errors {errors}')
            finally:
                ctx.close()
    # control: a click on empty space at padding 0 selects nothing today either
    ctx, page, _ = mount(browser, FIX['normal'], 'dumbbell')
    try:
        r = page.evaluate(STRIP, [512, 550])
        check(not r['inRow'] and r['selects'] == 0 and r['calls'] == 1, f'empty-space control at padding 0: {r}')
    finally:
        ctx.close()


# ── P05 (T5): starvation: padding yields (all sides, 1/8 steps toward 0) before the content state changes ──
def p05(browser):
    cases = [
        ('arrow', FIX['normal'], (360, 520)), ('tapered', FIX['longlabels'], (360, 520)),
        ('trail', FIX['longlabels'], (300, 400)), ('dumbbell', FIX['normal'], (300, 400)),
    ]
    yielded = 0
    for mode, rows, size in cases:
        ctx0, page0, _ = mount(browser, rows, mode, size=size)
        ctx1, page1, e1 = mount(browser, rows, mode, size=size, objects=pad(top=64, right=64, bottom=64, left=64))
        try:
            g0, g1 = geom(page0), geom(page1)
            check(not e1, f'{mode}: page errors {e1}')
            check(g1['notEnough'] == g0['notEnough'], f'{mode} {size}: padding 64 changed the fallback state {g0["notEnough"]} -> {g1["notEnough"]}')
            check(g1['texts'] == g0['texts'], f'{mode} {size}: padding 64 changed the content state (text set differs: {len(g0["texts"])} vs {len(g1["texts"])})')
            applied = g1['pad']
            steps = {64 * k // 8 for k in range(9)}
            check(all(applied[s] in steps for s in SIDES) and len({applied[s] for s in SIDES}) == 1, f'{mode}: applied padding {applied} is not one 1/8 step of 64')
            if applied['left'] < 64:
                yielded += 1
        finally:
            ctx0.close(); ctx1.close()
    check(yielded >= 3, f'only {yielded} of 4 starvation cases yielded: the cases do not exercise the rule')
    # Wide (default size): the owner's Desktop round rule "never a scrollbar, nothing half drawn" (700621e,
    # 2026-11-19: "Padding never exceeds the box and yields only when it would move the content to a worse
    # fit state (all rows -> shed -> scaled)") wins over the full request. Each wide case applies 64 in full,
    # or one 1/8 step of 64 that keeps the zero-padding content state (same text set, no rows shed).
    full_wide = []
    for mode in MODES:
        ctx0, page0, _ = mount(browser, FIX['normal'], mode)
        ctx, page, _ = mount(browser, FIX['normal'], mode, objects=pad(top=64, right=64, bottom=64, left=64))
        try:
            g0, g1 = geom(page0), geom(page)
            p = g1['pad']
            steps = {64 * k // 8 for k in range(9)}
            check(all(p[s] in steps for s in SIDES) and len({p[s] for s in SIDES}) == 1, f'{mode} wide: applied padding {p} is not one 1/8 step of 64')
            if p['left'] == 64:
                full_wide.append(mode)
            else:
                check(g1['texts'] == g0['texts'] and g1['notEnough'] == g0['notEnough'],
                      f'{mode} wide: padding yielded to {p["left"]} but the content state still moved ({len(g0["texts"])} vs {len(g1["texts"])} texts)')
        finally:
            ctx0.close(); ctx.close()
    check(len(full_wide) >= 1, f'no wide case applied 64 in full: the room-to-spare path is not exercised')
    print(f'  P05 {yielded} of 4 starved cases yielded and kept the zero-padding content state; wide cases applied 64 in full: {full_wide}')


# ── P06 (T6): odd values clamp safely ──
def p06(browser):
    cases = [
        ({'top': -5, 'right': 100, 'bottom': 12.6, 'left': '20'}, {'top': 0, 'right': 64, 'bottom': 13, 'left': 20}),
        ({'top': 'abc', 'right': None, 'bottom': True, 'left': 64.4}, {'top': 0, 'right': 0, 'bottom': 0, 'left': 64}),
    ]
    for raw, want in cases:
        ctx, page, errors = mount(browser, FIX['normal'], 'dumbbell', objects={'contentPadding': raw})
        try:
            p = geom(page)['pad']
            check(p == want, f'{raw}: applied {p}, expected {want}')
            check(not errors and page.evaluate('NVT.instances.host.receipts.failed.length') == 0, f'{raw}: errors {errors}')
            shown = {d['property']: d['value'] for d in page.evaluate('NVT.formattingDescriptors().found') if d['object'] == 'contentPadding'}
            check(shown == want, f'{raw}: pane shows {shown}, expected {want}')
        finally:
            ctx.close()
    ctx, page, errors = mount(browser, FIX['normal'], 'arrow')
    try:
        page.evaluate("""() => NVT.updateVisual('host', {objects: {comparisonSettings: {markStyle: 'comet', cometStyle: 'arrow'},
            contentPadding: {top: Infinity, right: -Infinity, bottom: NaN, left: 1e308}}})""")
        page.evaluate('NVT.settle()')
        p = geom(page)['pad']
        check(p == {'top': 0, 'right': 0, 'bottom': 0, 'left': 64}, f'non-finite: applied {p}')
        check(not errors and page.evaluate('NVT.instances.host.receipts.failed.length') == 0, f'non-finite: errors {errors}')
    finally:
        ctx.close()


# ── P07 (T7): composition with the existing spacing properties (rowSpacing, perCategoryPadding) ──
ROW_TOPS = "() => Array.from(document.querySelectorAll('g.metric-row')).map(g => g.getBoundingClientRect().top)"
SPREAD = """() => Array.from(document.querySelectorAll('g.metric-row')).map(g => {
  const xs = Array.from(g.querySelectorAll('circle')).map(c => { const b = c.getBoundingClientRect(); return b.left + b.width / 2; });
  return xs.length ? Math.max(...xs) - Math.min(...xs) : 0; })"""


def p07(browser):
    for mode in MODES:
        pitches = {}
        for name, objects in (('no-pad', {}), ('pad', pad(top=24, left=24, right=24, bottom=24))):
            for rs in (8, 30):
                ctx, page, _ = mount(browser, FIX['normal'], mode, objects=render.deep_merge(objects, {'styleSettings': {'rowSpacing': rs}}))
                try:
                    tops = page.evaluate(ROW_TOPS)
                    pitches[(name, rs)] = [round(b - a, 3) for a, b in zip(tops, tops[1:])]
                finally:
                    ctx.close()
        check(pitches[('pad', 8)] == pitches[('no-pad', 8)] and pitches[('pad', 30)] == pitches[('no-pad', 30)],
              f'{mode}: row pitch changed with content padding {pitches}')
        check(pitches[('no-pad', 30)] != pitches[('no-pad', 8)], f'{mode}: rowSpacing has no effect {pitches}')
    for mode in ('dumbbell', 'tapered'):
        ratio = {}
        for name, objects in (('no-pad', {}), ('pad', pad(left=40, right=40))):
            sp = {}
            for pcp in (10, 60):
                ctx, page, _ = mount(browser, FIX['normal'], mode, objects=render.deep_merge(objects, {'axisSettings': {'axisMode': 'perCategory', 'perCategoryPadding': pcp}}))
                try:
                    sp[pcp] = page.evaluate(SPREAD)
                finally:
                    ctx.close()
            ratio[name] = [round(b / a, 3) if a else None for a, b in zip(sp[10], sp[60])]
        check(ratio['pad'] == ratio['no-pad'], f'{mode}: perCategoryPadding effect changed with content padding {ratio}')
        check(any(r is not None and r < 0.99 for r in ratio['no-pad']), f'{mode}: perCategoryPadding has no effect {ratio}')


TESTS = [('P01', 'T1 absent == pre-change head (DOM + PNG)', p01), ('P02', 'T2 each side moves its edge by exactly N', p02),
         ('P03', 'T3 nothing crosses the padded box', p03), ('P04', 'T4 right-click in every padding strip', p04),
         ('P05', 'T5 starvation: padding yields first', p05), ('P06', 'T6 odd values clamp', p06),
         ('P07', 'T7 composes with rowSpacing / perCategoryPadding', p07)]


def main():
    if not bundle.exists():
        sys.exit(f'missing bundle {bundle}: run node tests/build.cjs first')
    passed = failed = 0
    results = []
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        only = set(filter(None, os.environ.get('NVT_ONLY', '').split(',')))
        for tid, name, fn in TESTS:
            if only and tid not in only:
                continue
            try:
                fn(browser)
                print(f'PASS {tid} {name}')
                results.append({'test': tid, 'name': name, 'result': 'PASS'})
                passed += 1
            except Exception as error:
                tag = '' if isinstance(error, Failure) else f'HARNESS-ERROR {type(error).__name__}: '
                print(f'FAIL {tid} {name}: {tag}{error}')
                results.append({'test': tid, 'name': name, 'result': 'FAIL', 'reason': str(error)})
                failed += 1
        browser.close()
    print(f'{passed} passed, {failed} failed')
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else render.OUT_ROOT / 'padding-results.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({'passed': passed, 'failed': failed, 'tests': results}, indent=1) + '\n')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
