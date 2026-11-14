#!/usr/bin/env python3
"""Comet behaviour tests T04-T12 on the Task 1 harness (T01-T03 are the three control variants in control.sh).

  node tests/build.cjs && python3 tests/comet_tests.py

Each test prints `PASS Txx` or `FAIL Txx <reason>`; the last line is `N passed, M failed`; exit 1 on any failure.
"All modes" means dumbbell, tapered, arrow and trail. Reduced motion is emulated unless a test says otherwise.
"""
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FIX = render.load_fixtures()
CAPS = json.loads((REPO / 'capabilities.json').read_text())
STRINGS = json.loads((REPO / 'stringResources' / 'en-US' / 'resources.resjson').read_text())
MODES = {
    'dumbbell': {},
    'tapered': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'tapered'}},
    'arrow': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'arrow'}},
    'trail': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'trail'}},
}
COMET = ['tapered', 'arrow', 'trail']
bundle = render.OUT_ROOT / 'bundle' / 'visual.js'


class Failure(Exception):
    pass


def check(cond, message):
    if not cond:
        raise Failure(message)


def mount(browser, rows, mode='dumbbell', theme='light', vp='wide', extra=None, reduced='reduce', objects=None):
    width, height = render.VIEWPORTS[vp]
    config = render.deep_merge({'width': width, 'height': height, 'rows': rows,
                                'objects': render.deep_merge(MODES[mode], objects or {}), 'strings': STRINGS},
                               render.THEMES[theme])
    config = render.deep_merge(config, extra or {})
    context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=1, reduced_motion=reduced)
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.set_content('<html><head></head><body style="margin:0"></body></html>')
    page.add_script_tag(path=str(bundle))
    page.add_script_tag(path=str(render.HERE / 'host.js'))
    page.add_script_tag(path=str(render.HERE / 'normalize.js'))
    page.evaluate('c => NVT.mountVisual(c)', config)
    page.evaluate('NVT.settle()')
    return context, page, errors


def dom_text(page):
    return page.evaluate('nvtSerialize()')


def failed_count(page, host='host'):
    return page.evaluate(f'NVT.instances["{host}"].receipts.failed.length')


# ── T04 ──────────────────────────────────────────────────────────────────────────
def t04(browser):
    for mode in MODES:
        ctx, page, errors = mount(browser, FIX['battery'], mode)
        try:
            cats = page.evaluate("Array.from(document.querySelectorAll('.metric-row')).map(g => g.__data__.category)")
            check(cats == ['r6', 'r7', 'r8', 'r9'], f'{mode}: rows {cats}')
            dom = dom_text(page)
            check('NaN' not in dom and 'Infinity' not in dom, f'{mode}: NaN/Infinity in DOM')
            check(failed_count(page) == 0 and not errors, f'{mode}: renderingFailed {failed_count(page)} errors {errors}')
        finally:
            ctx.close()


# ── T05 ──────────────────────────────────────────────────────────────────────────
def t05(browser):
    receipts = json.loads((HERE / 'baselines' / 'defect-receipts.json').read_text())
    flips = []
    for mode in MODES:
        # overflow-row: normal rows drawn, the overflow row excluded, notice with count 1
        ctx, page, errors = mount(browser, FIX['overflow-row'], mode)
        try:
            cats = page.evaluate("Array.from(document.querySelectorAll('.metric-row')).map(g => g.__data__.category)")
            check(cats == ['North', 'South', 'West'], f'{mode} overflow-row rows {cats}')
            notice = page.evaluate("(document.querySelector('.nvt-range-notice') || {}).textContent")
            check(notice == STRINGS['Visual_UnsupportedRange_Row'].replace('{0}', '1'), f'{mode} overflow-row notice {notice!r}')
            check('1 category ' in notice and 'categories' not in notice, f'{mode} singular wording {notice!r}')
            dom = dom_text(page)
            check('Infinity' not in dom and not re.search(r'="[^"]*NaN', dom) and 'NaN' not in dom, f'{mode} overflow-row Infinity/NaN')
            check(failed_count(page) == 0 and not errors, f'{mode} overflow-row failed/errors')
        finally:
            ctx.close()
        # the key itself (mock returns the key when no strings are supplied)
        ctx, page, _ = mount(browser, FIX['overflow-row'], mode, extra={'strings': None})
        try:
            key = page.evaluate("(document.querySelector('.nvt-range-notice') || {}).textContent")
            check(key == 'Visual_UnsupportedRange_Row', f'{mode} notice key {key!r}')
        finally:
            ctx.close()
        # two overflow rows: the plural wording
        ctx, page, _ = mount(browser, FIX['overflow-two'], mode)
        try:
            notice = page.evaluate("(document.querySelector('.nvt-range-notice') || {}).textContent")
            check(notice == STRINGS['Visual_UnsupportedRange_Rows'].replace('{0}', '2'), f'{mode} overflow-two notice {notice!r}')
        finally:
            ctx.close()
        # overflow-pct: em-dash change, never Infinity%
        ctx, page, _ = mount(browser, FIX['overflow-pct'], mode)
        try:
            dom = dom_text(page)
            check('Infinity' not in dom and 'NaN' not in dom, f'{mode} overflow-pct Infinity/NaN')
            label = page.evaluate("Array.from(document.querySelectorAll('.metric-row')).map(g => g.getAttribute('aria-label')).find(l => l.startsWith('Tiny base'))")
            check(label is not None and label.endswith('Change —'), f'{mode} overflow-pct aria {label!r}')
            tip = page.evaluate("""() => { const g = Array.from(document.querySelectorAll('.metric-row')).find(g => g.__data__.category === 'Tiny base');
                g.dispatchEvent(new MouseEvent('mousemove', {bubbles: true, clientX: 5, clientY: 5}));
                const t = NVT.instances.host.receipts.tooltipShows; return t[t.length - 1].items.find(i => i[0] === 'Change')[1]; }""")
            check(tip == '—', f'{mode} overflow-pct tooltip {tip!r}')
        finally:
            ctx.close()
        # overflow-span: the all-values notice and no rows
        ctx, page, _ = mount(browser, FIX['overflow-span'], mode)
        try:
            dom = dom_text(page)
            check('Infinity' not in dom and 'NaN' not in dom, f'{mode} overflow-span Infinity/NaN')
            check(STRINGS['Visual_UnsupportedRange_All'] in dom, f'{mode} overflow-span notice missing')
            check(page.evaluate("document.querySelectorAll('.metric-row').length") == 0, f'{mode} overflow-span drew rows')
        finally:
            ctx.close()
    for fx in ('overflow-row', 'overflow-pct', 'overflow-span'):
        before = receipts[fx]
        flips.append(f"{fx}: before Infinity={before['domContainsInfinity']} NaN={before['attributeContainsNaN']} -> after Infinity=False NaN=False")
    print('   ' + '\n   '.join(flips))


# ── T06 ──────────────────────────────────────────────────────────────────────────
GEOM_JS = """() => Array.from(document.querySelectorAll('.metric-row')).map(g => {
  const d = g.__data__;
  const q = s => Array.from(g.querySelectorAll(s));
  const num = (el, a) => parseFloat(el.getAttribute(a));
  const head = q('circle.nvt-head')[0];
  const thenEl = q('.nvt-then').filter(e => e.tagName === 'circle' || e.tagName === 'line')[0];
  const thenCx = thenEl ? (thenEl.tagName === 'circle' ? num(thenEl, 'cx') : num(thenEl, 'x1')) : null;
  const tail = q('.nvt-tail')[0], shaft = q('.nvt-shaft')[0], arrowhead = q('.nvt-arrowhead')[0], trail = q('.nvt-trail')[0];
  let tailThenEnd = null;
  if (tail) tailThenEnd = parseFloat(tail.getAttribute('d').match(/^M([-\\d.]+)/)[1]);
  if (shaft) tailThenEnd = num(shaft, 'x1');
  if (trail) {
    const id = trail.getAttribute('fill').match(/url\\(#(.*)\\)/)[1];
    tailThenEnd = num(document.getElementById(id), 'x1');
  }
  return { category: d.category, now: d.nowValue, then: d.thenValue, change: d.change,
    headCx: head ? num(head, 'cx') : (arrowhead ? parseFloat(arrowhead.getAttribute('d').match(/^M([-\\d.]+)/)[1]) : null), thenCx,
    hasTail: !!(tail || shaft || arrowhead || trail), tailThenEnd,
    text: g.textContent, shaftLen: shaft ? Math.abs(num(shaft, 'x2') - num(shaft, 'x1')) : 0 };
})"""


def t06(browser):
    for mode in COMET:
        for fx in ('negequal', 'normal'):
            ctx, page, _ = mount(browser, FIX[fx], mode)
            try:
                rows = page.evaluate(GEOM_JS)
                check(len(rows) == len(FIX[fx]), f'{mode}/{fx}: {len(rows)} rows')
                for r in rows:
                    if r['change'] == 0:
                        check(not r['hasTail'], f"{mode}/{fx}/{r['category']}: equal row draws a tail/shaft/arrowhead/trail")
                        check('▲' not in r['text'] and '▼' not in r['text'], f"{mode}/{fx}/{r['category']}: equal row carries an arrow glyph")
                        check(r['headCx'] is not None and r['thenCx'] is not None, f"{mode}/{fx}/{r['category']}: equal row lost a reading")
                    else:
                        check(r['hasTail'], f"{mode}/{fx}/{r['category']}: no tail drawn")
                        if r['tailThenEnd'] is not None:
                            check(abs(r['tailThenEnd'] - r['thenCx']) < 0.01, f"{mode}/{fx}/{r['category']}: tail starts at {r['tailThenEnd']} not Then ring {r['thenCx']}")
                        if r['change'] < 0:
                            check(r['thenCx'] > r['headCx'], f"{mode}/{fx}/{r['category']}: falling but Then not right of head")
                        else:
                            check(r['thenCx'] < r['headCx'], f"{mode}/{fx}/{r['category']}: rising but Then not left of head")
                # head cx = Now position, Then cx = Then position: ONE linear map over rows,
                # so negative readings sit left of positive ones and order follows value.
                xs = [(r['now'], r['headCx']) for r in rows] + [(r['then'], r['thenCx']) for r in rows if r['change'] != 0]
                (v0, x0), (v1, x1) = min(xs), max(xs)
                slope = (x1 - x0) / (v1 - v0)
                for v, x in xs:
                    check(abs(x0 + (v - v0) * slope - x) < 0.02, f'{mode}/{fx}: value {v} at x {x} off the shared scale')
                check(slope > 0, f'{mode}/{fx}: scale runs backwards')
            finally:
                ctx.close()


# ── T07 / T12 shared ─────────────────────────────────────────────────────────────
IDENTITY_JS = """() => {
  const rec = NVT.instances.host.receipts;
  const rows = Array.from(document.querySelectorAll('.metric-row'));
  const out = { cats: rows.map(g => g.__data__.category), aria: rows.map(g => g.getAttribute('aria-label')),
    rawIndex: rows.map(g => g.__data__.categoryIndex) };
  rec.tooltipShows.length = 0; rec.selectCalls.length = 0;
  rows.forEach(g => g.dispatchEvent(new MouseEvent('mousemove', { bubbles: true, clientX: 8, clientY: 8 })));
  out.tooltips = rec.tooltipShows.map(t => JSON.stringify(t));
  rows.forEach(g => g.dispatchEvent(new MouseEvent('click', { bubbles: true })));
  rows[1].dispatchEvent(new MouseEvent('click', { bubbles: true, ctrlKey: true }));
  out.selects = rec.selectCalls.map(s => JSON.stringify(s));
  out.keys = rec.selectCalls.slice(0, rows.length).map(s => s.key);
  return out;
}"""


def collect_identity(browser, fx, mode, extra=None):
    ctx, page, _ = mount(browser, FIX[fx], mode, extra=extra)
    try:
        return page.evaluate(IDENTITY_JS)
    finally:
        ctx.close()


def assert_distinct_keys(info, label):
    check(len(info['keys']) == len(info['cats']), f'{label}: {len(info["keys"])} keys for {len(info["cats"])} rows')
    check(len(set(info['keys'])) == len(info['keys']), f'{label}: identity keys are not distinct: {info["keys"]}')
    check(info['keys'] == [f'cat:{i}' for i in info['rawIndex']], f'{label}: keys {info["keys"]} do not match raw category indexes {info["rawIndex"]}')


def t07(browser):
    for fx in ('sort', 'downgood'):
        ref = collect_identity(browser, fx, 'dumbbell')
        assert_distinct_keys(ref, f'dumbbell/{fx}')
        if fx == 'sort':
            check(ref['rawIndex'] != sorted(ref['rawIndex']), 'sort fixture does not reorder rows (test would be vacuous)')
        for mode in COMET:
            got = collect_identity(browser, fx, mode)
            assert_distinct_keys(got, f'{mode}/{fx}')
            for field in ('cats', 'aria', 'tooltips', 'selects', 'rawIndex'):
                check(got[field] == ref[field], f'{mode}/{fx}: {field} differ from dumbbell\n  dumbbell {ref[field]}\n  {mode} {got[field]}')


# ── T08 ──────────────────────────────────────────────────────────────────────────
def t08(browser):
    for mode in MODES:
        ctx, page, _ = mount(browser, FIX['normal'], mode)
        try:
            changed = [dict(r, now=r['now'] + 100) for r in FIX['normal']]
            steps = [('same data', {}), ('changed data', {'rows': changed}), ('resize', {'width': 700, 'height': 400})]
            for name, change in steps:
                before = page.evaluate("(() => { const r = NVT.instances.host.receipts; return [r.started, r.finished, r.failed.length]; })()")
                page.evaluate('c => NVT.updateVisual("host", c)', change)
                after = page.evaluate("(() => { const r = NVT.instances.host.receipts; return [r.started, r.finished, r.failed.length]; })()")
                check([after[0] - before[0], after[1] - before[1], after[2] - before[2]] == [1, 1, 0], f'{mode}/{name}: started/finished/failed delta {[a - b for a, b in zip(after, before)]}')
        finally:
            ctx.close()


# ── T09 ──────────────────────────────────────────────────────────────────────────
def t09(browser):
    width, height = render.VIEWPORTS['wide']
    config = {'width': width, 'height': 300, 'rows': FIX['normal'], 'objects': MODES['trail'], 'pageBackground': '#ffffff'}
    context = browser.new_context(viewport={'width': width, 'height': 700}, device_scale_factor=1, reduced_motion='reduce')
    page = context.new_page()
    page.set_content('<html><body style="margin:0"></body></html>')
    page.add_script_tag(path=str(bundle))
    page.add_script_tag(path=str(render.HERE / 'host.js'))
    page.evaluate('c => { NVT.mountVisual(c, "host"); NVT.mountVisual(c, "host2"); }', config)
    page.evaluate('NVT.settle("host")')
    page.evaluate('NVT.settle("host2")')
    ids = page.evaluate("Array.from(document.querySelectorAll('[id]')).map(e => e.id).filter(i => i.startsWith('nvt-'))")
    sets = {h: page.evaluate(f"Array.from(document.querySelectorAll('#{h} [id]')).map(e => e.id)") for h in ('host', 'host2')}
    context.close()
    check(len(ids) > 0 and len(ids) == len(set(ids)), f'duplicate ids in the document: {len(ids)} ids, {len(set(ids))} unique')
    check(all(i.startswith('nvt-c1-') for i in sets['host']) and all(i.startswith('nvt-c2-') for i in sets['host2']),
          f'prefixes: host {sets["host"][:2]} host2 {sets["host2"][:2]}')
    check(not set(sets['host']) & set(sets['host2']), 'instances share ids')
    check(any('-trail-' in i for i in sets['host']), 'no trail gradient ids present')
    # high contrast: no gradient fill, every mark in the system foreground/background
    for mode in COMET:
        ctx, page, _ = mount(browser, FIX['bands'], mode, theme='hc')
        try:
            bad = page.evaluate("""() => {
              const ok = new Set(['#ffffff', '#000000', 'none', 'transparent', null]);
              const out = [];
              document.querySelectorAll('.nvt-comet').forEach(e => {
                for (const a of ['fill', 'stroke']) { const v = e.getAttribute(a); if (!ok.has(v)) out.push(e.tagName + ' ' + a + '=' + v + ' ' + e.getAttribute('class')); }
                if ((e.getAttribute('style') || '').includes('url(#')) out.push('style url ' + e.getAttribute('class'));
                const f = e.style && e.style.filter; if (f && f !== 'none') out.push('filter ' + f);
                if (e.tagName === 'radialGradient' || e.tagName === 'linearGradient') out.push('gradient ' + e.id);
              });
              return out; }""")
            check(not bad, f'{mode} HC: {bad[:4]}')
            count = page.evaluate("document.querySelectorAll('.nvt-comet').length")
            check(count > 20, f'{mode} HC: only {count} comet nodes (test vacuous)')
        finally:
            ctx.close()


# ── T10 ──────────────────────────────────────────────────────────────────────────
def descriptors(page):
    d = page.evaluate('NVT.formattingDescriptors()')
    check(d['error'] is None, f'getFormattingModel threw: {d["error"]}')
    comp = {x['property']: x['value'] for x in d['found'] if x['object'] == 'comparisonSettings'}
    return comp, d['found']


def t10(browser):
    def run(objects, update=None):
        ctx, page, _ = mount(browser, FIX['normal'], 'dumbbell', objects=objects, extra={'objects': objects})
        try:
            first = descriptors(page)
            second = None
            if update is not None:
                page.evaluate('o => NVT.updateVisual("host", {objects: o})', update)
                second = descriptors(page)
            persist = page.evaluate('NVT.instances.host.receipts.persistCalls')
            return first, second, persist
        finally:
            ctx.close()

    def value_of(v):
        return v.get('value') if isinstance(v, dict) else v

    (comp, _), _, _ = run({})
    check('markStyle' in comp and value_of(comp['markStyle']) == 'dumbbell', f'absent: markStyle {comp.get("markStyle")}')
    check('cometStyle' not in comp, 'absent: cometStyle is listed in Dumbbell mode')
    (comp, _), _, _ = run({'comparisonSettings': {'markStyle': 'comet'}})
    check('cometStyle' in comp and value_of(comp['cometStyle']) == 'tapered', f'comet: cometStyle {comp.get("cometStyle")}')
    (comp, _), (comp2, _), persist = run({'comparisonSettings': {'markStyle': 'dumbbell', 'cometStyle': 'arrow'}},
                                         {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'arrow'}})
    check('cometStyle' not in comp, 'hidden: cometStyle listed in Dumbbell mode')
    check('cometStyle' in comp2 and value_of(comp2['cometStyle']) == 'arrow', f'round trip lost the hidden Style: {comp2.get("cometStyle")}')
    check(persist == 0, f'persistProperties called {persist} times')
    (comp, _), _, _ = run({'comparisonSettings': {'markStyle': 'bogus'}})
    check(value_of(comp['markStyle']) == 'dumbbell', f'bogus mode reports {comp.get("markStyle")}')
    (comp, _), _, _ = run({'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'bogus'}})
    check(value_of(comp['cometStyle']) == 'tapered', f'bogus style reports {comp.get("cometStyle")}')
    # every reported comparisonSettings property exists in capabilities.json
    (comp, found), _, _ = run({'comparisonSettings': {'markStyle': 'comet'}})
    declared = CAPS['objects']['comparisonSettings']['properties']
    missing = [k for k in comp if k not in declared]
    check(not missing, f'properties not in capabilities.json: {missing}')
    # and the page still renders a legacy dumbbell for bogus
    ctx, page, _ = mount(browser, FIX['normal'], 'dumbbell', objects={'comparisonSettings': {'markStyle': 'bogus'}})
    try:
        check(page.evaluate("document.querySelectorAll('.nvt-comet').length") == 0, 'bogus mode drew comet nodes')
    finally:
        ctx.close()


# ── T11 ──────────────────────────────────────────────────────────────────────────
def t11(browser):
    ctx, page, _ = mount(browser, FIX['normal'], 'trail')
    try:
        check(page.evaluate("document.querySelectorAll('.nvt-comet').length") > 0, 'trail drew no comet nodes (test vacuous)')
        page.evaluate('NVT.updateVisual("host", {objects: {comparisonSettings: {markStyle: "dumbbell"}}})')
        left = page.evaluate("document.querySelectorAll('.nvt-comet').length")
        ids = page.evaluate("Array.from(document.querySelectorAll('[id]')).map(e => e.id).filter(i => i.startsWith('nvt-c'))")
        check(left == 0 and not ids, f'dumbbell after trail: {left} comet nodes, ids {ids}')
        page.evaluate('NVT.updateVisual("host", {objects: {comparisonSettings: {markStyle: "comet", cometStyle: "arrow"}}})')
        check(page.evaluate("document.querySelectorAll('.nvt-comet').length") > 0, 'arrow after dumbbell drew nothing')
    finally:
        ctx.close()
    # motion enabled: the entrance finishes, nothing is left animating, rows end fully visible
    ctx, page, _ = mount(browser, FIX['normal'], 'tapered', reduced='no-preference')
    try:
        page.wait_for_timeout(2000)
        running = page.evaluate('document.getAnimations().length')
        opacities = page.evaluate("Array.from(document.querySelectorAll('.metric-row')).map(g => getComputedStyle(g).opacity)")
        check(running == 0, f'{running} animations still running after 2 s')
        check(opacities and all(o == '1' for o in opacities), f'rows not fully visible after the entrance: {opacities}')
    finally:
        ctx.close()
    # destroy leaves nothing behind
    ctx, page, _ = mount(browser, FIX['overflow-row'], 'arrow')
    try:
        check(page.evaluate("!!document.querySelector('.nvt-range-notice')"), 'notice not shown before destroy (test vacuous)')
        page.evaluate('NVT.instances.host.visual.destroy()')
        left = page.evaluate("[document.querySelectorAll('#host svg').length, document.querySelectorAll('.nvt-range-notice').length]")
        check(left == [0, 0], f'after destroy: svg/notice counts {left}')
    finally:
        ctx.close()


# ── T12 ──────────────────────────────────────────────────────────────────────────
def t12(browser):
    # Negative control: with the reproducer's constant identity the distinct-key assertion (T07's) must FAIL.
    for mode in COMET:
        info = collect_identity(browser, 'sort', mode, extra={'constantIdentity': True})
        try:
            assert_distinct_keys(info, f'{mode}/constant')
        except Failure:
            continue
        raise Failure(f'{mode}: the identity assertion PASSED with a constant identity, so it cannot see a broken identity')



# ── T13: trail gridlines never touch text ───────────────────────────────────────
def rects_js():
    return """() => {
        const box = e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
        const lines = Array.from(document.querySelectorAll('.axis-gridline')).map(box);
        const texts = Array.from(document.querySelectorAll('svg text')).filter(t => t.textContent.trim()).map(t => ({t: t.textContent, b: box(t)}));
        const hits = [];
        for (const l of lines) for (const x of texts) {
            const w = Math.max(l[2], l[0]) - Math.min(l[0], l[2]);
            if (l[0] <= x.b[2] && l[2] >= x.b[0] && l[1] <= x.b[3] && l[3] >= x.b[1]) hits.push(x.t);
        }
        return {lines: lines.length, texts: texts.length, hits};
    }"""


def t13(browser):
    seen = 0
    for fx in ('normal', 'longlabels', 'shortmove', 'negequal'):
        for theme in ('light', 'dark', 'hc'):
            for vp in ('narrow', 'wide'):
                ctx, page, _ = mount(browser, FIX[fx], 'trail', theme, vp)
                try:
                    info = page.evaluate(rects_js())
                    check(info['lines'] > 0, f'trail {fx} {theme} {vp}: no gridline ticks drawn (test would pass vacuously)')
                    check(not info['hits'], f'trail {fx} {theme} {vp}: gridline crosses text {info["hits"][:3]}')
                    seen += info['lines']
                finally:
                    ctx.close()
    print(f'   trail gridline ticks checked against all text boxes: {seen}')


# ── T14: arrow heads are legible, tip at Now, no head on equal rows ─────────────
ARROW_JS = """() => Array.from(document.querySelectorAll('.metric-row')).map(g => {
    const d = g.__data__;
    const head = g.querySelector('.nvt-arrowhead');
    const out = {category: d.category, change: d.change, hasHead: !!head};
    if (head) {
        const b = head.getBBox();
        const pts = head.getAttribute('d').match(/-?[0-9.]+/g).map(Number);
        out.tipX = pts[0]; out.baseX = pts[2]; out.bboxW = b.width;
        const m = g.querySelector('.nvt-now-value');
    }
    return out;
})"""


def t14(browser):
    checked = 0
    for fx in ('normal', 'shortmove', 'negequal', 'bands'):
        for theme in ('light', 'dark', 'hc'):
            for vp in ('narrow', 'wide'):
                ctx, page, _ = mount(browser, FIX[fx], 'arrow', theme, vp)
                try:
                    rows = page.evaluate(ARROW_JS)
                    # Independent Now x: the Then rings (and the equal rows' heads) sit at scale(value) on the
                    # shared axis, so fit x = a*value + b through them and predict scale(now) for each row.
                    pts = page.evaluate("""() => Array.from(document.querySelectorAll('.metric-row')).map(g => {
                        const d = g.__data__;
                        const ring = g.querySelector('circle.nvt-then');
                        const eq = d.change === 0;
                        const x = ring ? Number(ring.getAttribute('cx')) : null;
                        return {then: d.thenValue, now: d.nowValue, x, eq}; })""")
                    refs = [(p_['then'], p_['x']) for p_ in pts if p_['x'] is not None and not p_['eq']]
                    check(len(refs) >= 2, f'arrow {fx} {theme} {vp}: fewer than two reference rings')
                    (v0, x0), (v1, x1) = refs[0], max(refs, key=lambda r_: abs(r_[0] - refs[0][0]))
                    a = (x1 - x0) / (v1 - v0)
                    for v, x in refs:
                        check(abs((x0 + a * (v - v0)) - x) <= 0.5, f'arrow {fx} {theme} {vp}: scale is not shared/linear, reference fit failed')
                    nowx = [x0 + a * (p_['now'] - v0) for p_ in pts]
                    for row, nx in zip(rows, nowx):
                        label = f'arrow {fx} {theme} {vp} {row["category"]}'
                        if row['change'] == 0:
                            check(not row['hasHead'], f'{label}: equal row draws an arrowhead')
                            continue
                        check(row['hasHead'], f'{label}: no arrowhead for change {row["change"]}')
                        travel = row['tipX'] - row['baseX']  # sign gives the direction, magnitude the head length
                        check(abs(travel) >= 5, f'{label}: head only {abs(travel):.2f}px long')
                        check(abs(row['bboxW']) >= 5, f'{label}: head bbox only {row["bboxW"]:.2f}px wide')
                        up = row['change'] > 0
                        check(travel * (1 if up else -1) > 0, f'{label}: head points the wrong way (tip-base {travel:.2f}, change {row["change"]})')
                        check(abs(row['tipX'] - nx) <= 0.5, f'{label}: tip {row["tipX"]} != Now x {nx}')
                        checked += 1
                finally:
                    ctx.close()
    print(f'   arrowheads checked (non-zero rows, 3 themes, 2 viewports): {checked}')


TESTS = [('T04', '1180.2.4 battery, all modes', t04), ('T05', 'overflow, all modes', t05), ('T06', 'comet geometry', t06),
         ('T07', 'cross-mode identity', t07), ('T08', 'events', t08), ('T09', 'gradient ids + high contrast', t09),
         ('T10', 'formatting model', t10), ('T11', 'cleanup and motion', t11), ('T12', 'negative control: constant identity', t12),
         ('T13', 'trail gridlines never touch text', t13), ('T14', 'arrow heads legible, tip at Now', t14)]


def main():
    if not bundle.exists():
        sys.exit(f'missing bundle {bundle}: run node tests/build.cjs first')
    results = []
    passed = failed = 0
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        for tid, name, fn in TESTS:
            try:
                fn(browser)
                print(f'PASS {tid} {name}')
                results.append({'test': tid, 'name': name, 'result': 'PASS'})
                passed += 1
            except Exception as error:  # Failure or an unexpected error: both are test failures
                print(f'FAIL {tid} {name}: {error}')
                results.append({'test': tid, 'name': name, 'result': 'FAIL', 'reason': str(error)})
                failed += 1
        browser.close()
    print(f'{passed} passed, {failed} failed')
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'receipts' / 'comet-results.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({'passed': passed, 'failed': failed, 'tests': results}, indent=1) + '\n')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
