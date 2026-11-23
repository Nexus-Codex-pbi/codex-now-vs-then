#!/usr/bin/env python3
"""Comet behaviour tests T04-T12 on the Task 1 harness (T01-T03 are the three control variants in control.sh).

  node tests/build.cjs && python3 tests/comet_tests.py

Each test prints `PASS Txx` or `FAIL Txx <reason>`; the last line is `N passed, M failed`; exit 1 on any failure.
"All modes" means dumbbell, tapered, arrow and trail. Reduced motion is emulated unless a test says otherwise.
"""
import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
import legacy_extra  # noqa: E402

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
    page.set_content(render.DOCTYPE + '<html><head></head><body style="margin:0"></body></html>')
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
                const t = NVT.instances.host.receipts.tooltipShows; return t[t.length - 1].items.find(i => i[0] === 'Percentage Change')[1]; }""")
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


def comet_minus(value):
    """Item 1 (Desktop round 1): the dumbbell's sign hyphen is U+2212 in the Comet styles; nothing else differs."""
    return json.loads(re.sub(r'(?<![\w])-(?=[\d$])', '\u2212', json.dumps(value, ensure_ascii=False)))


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
                want = comet_minus(ref[field]) if field in ('aria', 'tooltips') else ref[field]
                check(got[field] == want, f'{mode}/{fx}: {field} differ from dumbbell\n  dumbbell {ref[field]}\n  {mode} {got[field]}')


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
    page.set_content(render.DOCTYPE + '<html><body style="margin:0"></body></html>')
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


# ── helpers for T15-T19 (review findings R1, R2, R3, R5) ─────────────────────────
ALL_MODES = ['dumbbell', 'tapered', 'arrow', 'trail']


def drawn_categories(page):
    return page.evaluate("Array.from(document.querySelectorAll('.metric-row')).map(g => g.__data__.category)")


def has_bad_numbers(dom):
    return 'Infinity' in dom or 'NaN' in dom


def notice_text(page, cls='.nvt-range-notice'):
    return page.evaluate("c => (document.querySelector(c) || {}).textContent || null", cls)


# ── T15 (R1): the range guard validates only the domains actually used ───────────
def t15(browser):
    percat = {'axisSettings': {'axisMode': 'perCategory'}}
    big_pad = {'axisSettings': {'axisMode': 'perCategory', 'perCategoryPadding': 200}}
    count = 0
    for mode in ALL_MODES:
        # finite on unchanged main: every one of these must keep drawing all its rows
        for name, (rows, objs) in legacy_extra.CASES.items():
            ctx, page, errors = mount(browser, rows, mode, objects=objs)
            try:
                cats = drawn_categories(page)
                check(cats == [r['category'] for r in rows], f'{mode} {name}: drew {cats}')
                check(not has_bad_numbers(dom_text(page)), f'{mode} {name}: Infinity/NaN')
                check(notice_text(page) is None, f'{mode} {name}: unexpected range notice {notice_text(page)!r}')
                check(STRINGS['Visual_UnsupportedRange_All'] not in dom_text(page), f'{mode} {name}: blanked with the all-values message')
                check(not errors and failed_count(page) == 0, f'{mode} {name}: page errors')
                count += 1
            finally:
                ctx.close()
        # independent axes: a row whose OWN domain is unrepresentable (padding 200% on a 1.5e308 span) is
        # omitted and counted; the other rows still render
        rows = [{'category': 'Normal', 'now': 20, 'then': 10}, {'category': 'Big', 'now': 1.5e308, 'then': 0}]
        ctx, page, _ = mount(browser, rows, mode, objects=big_pad)
        try:
            cats = drawn_categories(page)
            check(cats == ['Normal'], f'{mode} per-row omission: drew {cats}')
            check(notice_text(page) == STRINGS['Visual_UnsupportedRange_Row'].replace('{0}', '1'), f'{mode} per-row notice {notice_text(page)!r}')
            check(not has_bad_numbers(dom_text(page)), f'{mode} per-row omission: Infinity/NaN')
        finally:
            ctx.close()
        # nothing renderable: only then the all-values message
        ctx, page, _ = mount(browser, rows[1:], mode, objects=big_pad)
        try:
            check(drawn_categories(page) == [], f'{mode} all-unrepresentable drew rows')
            check(STRINGS['Visual_UnsupportedRange_All'] in dom_text(page), f'{mode} all-unrepresentable: no all-values message')
        finally:
            ctx.close()
        # shared axis: the shared domain itself overflows (finite changes) -> no row renderable
        rows = [{'category': 'A', 'now': 0.8e308, 'then': -0.8e308}, {'category': 'B', 'now': 1, 'then': 2}]
        ctx, page, _ = mount(browser, rows, mode)
        try:
            check(drawn_categories(page) == [], f'{mode} shared overflow drew rows')
            check(STRINGS['Visual_UnsupportedRange_All'] in dom_text(page), f'{mode} shared overflow: no all-values message')
            check(not has_bad_numbers(dom_text(page)), f'{mode} shared overflow: Infinity/NaN')
        finally:
            ctx.close()
    print(f'   finite-on-main fixtures drawn in full: {count}')


# ── T16 (R2): settings honoured in every comet style ─────────────────────────────
STYLE_JS = """sel => { const e = document.querySelector(sel); if (!e) return null;
    const c = getComputedStyle(e);
    return {size: c.fontSize, weight: c.fontWeight, style: c.fontStyle, deco: c.textDecorationLine, fill: c.fill, text: e.textContent}; }"""
COUNT_JS = "sel => document.querySelectorAll(sel).length"
HEADINGS_JS = "Array.from(document.querySelectorAll('.nvt-col-head')).map(e => e.textContent)"


def t16(browser):
    # 1) Show Now/Then Labels hides the Then and Now VALUE text (and Arrow's Then/Now headings) only
    for style in COMET:
        ctx, page, _ = mount(browser, FIX['normal'], style, objects={'labelSettings': {'showLabels': False}})
        try:
            for sel in ('.nvt-then-value', '.nvt-now-value', '.nvt-to'):
                n = page.evaluate(COUNT_JS, sel)
                check(n == 0, f'{style} showLabels=false still draws {n} x {sel}')
            if style == 'arrow':
                heads = page.evaluate(HEADINGS_JS)
                check(heads == ['CHANGE'], f'arrow showLabels=false headings {heads}')
                check(page.evaluate(COUNT_JS, '.nvt-pill') == len(FIX['normal']), 'arrow showLabels=false lost the change pills')
            if style == 'trail':
                check('+20.0%' in (notice_text(page, '.nvt-change') or ''), 'trail showLabels=false lost the change text')
        finally:
            ctx.close()
        ctx, page, _ = mount(browser, FIX['normal'], style, objects={'labelSettings': {'showLabels': True}})
        try:
            for sel in ('.nvt-then-value', '.nvt-now-value'):
                check(page.evaluate(COUNT_JS, sel) > 0, f'{style} showLabels=true draws no {sel}')
        finally:
            ctx.close()
    # the change heading follows the badge setting only
    ctx, page, _ = mount(browser, FIX['normal'], 'arrow', objects={'comparisonSettings': {'showVarianceBadge': False}})
    try:
        heads = page.evaluate(HEADINGS_JS)
        check('CHANGE' not in heads and 'THEN' in heads and 'NOW' in heads, f'arrow badge off headings {heads}')
        check(page.evaluate(COUNT_JS, '.nvt-pill') == 0, 'arrow badge off still draws pills')
    finally:
        ctx.close()

    # 2) Then / Now / badge font settings reach the matching text in every style
    labels = {'labelSettings': {
        'thenColor': {'solid': {'color': '#aa00ff'}}, 'thenBold': True, 'thenItalic': True, 'thenUnderline': True, 'thenFontSize': 15, 'thenFontFamily': 'Georgia',
        'valueColor': {'solid': {'color': '#00aa55'}}, 'valueBold': True, 'valueItalic': True, 'valueUnderline': True, 'valueFontSize': 17, 'valueFontFamily': 'Georgia',
        'badgeItalic': True, 'badgeUnderline': True, 'badgeFontSize': 12, 'badgeBold': True}}
    for style in COMET:
        ctx, page, _ = mount(browser, FIX['normal'], style, objects=labels)
        try:
            then = page.evaluate(STYLE_JS, '.nvt-then-value')
            now = page.evaluate(STYLE_JS, '.nvt-now-value')
            check(then and now, f'{style}: Then/Now value text missing')
            check((then['size'], then['weight'], then['style'], then['deco'], then['fill']) == ('15px', '700', 'italic', 'underline', 'rgb(170, 0, 255)'), f'{style} Then style {then}')
            check((now['size'], now['weight'], now['style'], now['deco'], now['fill']) == ('17px', '700', 'italic', 'underline', 'rgb(0, 170, 85)'), f'{style} Now style {now}')
            if style in ('arrow', 'trail'):
                sel = '.nvt-pill-text' if style == 'arrow' else '.nvt-change-text'
                badge = page.evaluate(STYLE_JS, sel)
                check(badge and (badge['size'], badge['style'], badge['deco']) == ('12px', 'italic', 'underline'), f'{style} badge style {badge}')
        finally:
            ctx.close()

    # 3) Tapered has no badge: badge settings must not change its layout
    heights = {}
    for label, objects in (('badge8', {'labelSettings': {'badgeFontSize': 8}}), ('badge20', {'labelSettings': {'badgeFontSize': 20}}),
                           ('nobadge', {'comparisonSettings': {'showVarianceBadge': False}})):
        ctx, page, _ = mount(browser, FIX['normal'], 'tapered', objects=objects)
        try:
            heights[label] = page.evaluate("Number(document.querySelector('svg.now-vs-then-svg').getAttribute('height'))")
        finally:
            ctx.close()
    check(len(set(heights.values())) == 1, f'tapered height depends on badge settings: {heights}')

    # 4) Connector Width: Arrow shaft stroke, Trail band thickness, Tapered tail width (default = current look)
    def measure(style, width):
        ctx, page, _ = mount(browser, FIX['normal'], style, objects={'comparisonSettings': {'connectorWidth': width}})
        try:
            if style == 'arrow':
                return page.evaluate("Number(document.querySelector('.nvt-shaft').getAttribute('stroke-width'))")
            if style == 'trail':
                return page.evaluate("Number(document.querySelector('.nvt-trail').getAttribute('height'))")
            return page.evaluate("""() => { const n = document.querySelector('.nvt-tail').getAttribute('d').match(/-?[0-9.]+/g).map(Number);
                return Math.abs(n[5] - n[3]) / 2; }""")
        finally:
            ctx.close()
    for style, default in (('arrow', 2), ('trail', 6), ('tapered', 5.1)):
        d, lo, hi, far = measure(style, 3), measure(style, 1), measure(style, 6), measure(style, 400)
        check(abs(d - default) < 0.01, f'{style} default connector width changed the look: {d} (expected {default})')
        check(lo < d < hi, f'{style} connector width does not scale: 1 -> {lo}, 3 -> {d}, 6 -> {hi}')
        check(far <= 20 and far >= hi, f'{style} connector width not clamped sanely: 400 -> {far}')
    print('   connector width measured on arrow shaft, trail band and tapered tail')


# ── T17 (R3): incomplete-data notice, Comet only ─────────────────────────────────
def cap_constant():
    m = re.search(r'CATEGORY_CAP\s*=\s*(\d+)', (REPO / 'src' / 'cometStyles.ts').read_text())
    check(m is not None, 'CATEGORY_CAP constant not found in src/cometStyles.ts')
    return int(m.group(1))


def t17(browser):
    cap_caps = CAPS['dataViewMappings'][0]['categorical']['categories']['dataReductionAlgorithm']['top']['count']
    check(cap_constant() == cap_caps, f'CATEGORY_CAP {cap_constant()} != capabilities.json top.count {cap_caps}')
    want = STRINGS['Visual_IncompleteData']
    for mode in COMET:
        ctx, page, _ = mount(browser, FIX['normal'], mode)
        try:
            check(notice_text(page, '.nvt-data-notice') is None, f'{mode}: data notice without a reason')
            h0 = page.evaluate("Number(document.querySelector('svg.now-vs-then-svg').getAttribute('height'))")
        finally:
            ctx.close()
        ctx, page, _ = mount(browser, FIX['normal'], mode, extra={'segment': True})
        try:
            check(notice_text(page, '.nvt-data-notice') == want, f'{mode}: segment marker gave notice {notice_text(page, ".nvt-data-notice")!r}')
            check(not re.search(r'\d', want), 'incomplete-data wording must not carry a count')
            h1 = page.evaluate("Number(document.querySelector('svg.now-vs-then-svg').getAttribute('height'))")
            check(h1 == h0, f'{mode}: the notice shifted the chart ({h0} -> {h1})')
        finally:
            ctx.close()
    ctx, page, _ = mount(browser, FIX['normal'], 'dumbbell', extra={'segment': True})
    try:
        check(notice_text(page, '.nvt-data-notice') is None, 'dumbbell shows the data notice (legacy must not change)')
    finally:
        ctx.close()
    # the category cap: exactly the cap triggers, one below does not
    def rows_of(n):
        # n categories RECEIVED; only the first five carry readings (a row without them is skipped by
        # parseData), so the cap logic is exercised without drawing 30000 rows
        return [{'category': f'c{i}', 'now': i % 97 + 5 if i < 5 else None, 'then': i % 89 + 3 if i < 5 else None} for i in range(n)]
    for n, expect in ((cap_caps, True), (cap_caps - 1, False)):
        ctx, page, _ = mount(browser, rows_of(n), 'tapered', 'light', 'narrow')
        try:
            got = notice_text(page, '.nvt-data-notice') == want
            check(got == expect, f'{n} categories: notice {got}, expected {expect}')
        finally:
            ctx.close()


# ── T18 (R5) and T19: text never leaves the viewport ─────────────────────────────
BBOX_JS = """() => {
    const root = document.getElementById('host').getBoundingClientRect();
    const out = [];
    document.querySelectorAll('svg text').forEach(t => {
        if (!t.textContent.trim()) return;
        const r = t.getBoundingClientRect();
        if (r.width === 0 && r.height === 0) return;
        if (r.left < root.left - 0.5 || r.right > root.right + 0.5 || r.top < root.top - 0.5)
            out.push({text: t.textContent.slice(0, 60), left: Math.round(r.left * 100) / 100, right: Math.round(r.right * 100) / 100, top: Math.round(r.top * 100) / 100, width: Math.round(r.width * 100) / 100});
    });
    return {outside: out, viewportRight: root.right};
}"""
R5_ROWS = [{'category': 'Overflow', 'then': 1, 'now': 1e20}, {'category': 'Second category with a long name', 'then': 2, 'now': 3}]
R5_OBJECTS = {'comparisonSettings': {'varianceFormat': 'both', 'displayUnits': 'none', 'decimalPlaces': 6}, 'labelSettings': {'badgeFontSize': 20}}


def t18(browser):
    ctx, page, errors = mount(browser, R5_ROWS, 'trail', 'light', 'narrow', objects=R5_OBJECTS)
    try:
        info = page.evaluate(BBOX_JS)
        check(not info['outside'], f'R5 trail text outside the viewport: {info["outside"][:2]}')
        label = page.evaluate("document.querySelector('.metric-row').getAttribute('aria-label')")
        # 83091f5 + coordinator ruling 2026-11-23: from 1e21 the change prints in exponent form through the
        # shared formatter ("+1.0E+22%"), where toFixed printed "1e+22".
        check('Change' in label and 'Change +1.0E+22%' in label, f'R5 full change value missing from aria-label: {label!r}')
        check(not errors, f'R5 page errors {errors}')
    finally:
        ctx.close()


def t19(browser):
    cases = 0
    fixtures = ['normal', 'sort', 'downgood', 'bands', 'negequal', 'longlabels', 'shortmove']
    for style in COMET:
        for fx in fixtures:
            for theme in ('light', 'dark', 'hc'):
                for vp in ('narrow', 'wide'):
                    ctx, page, _ = mount(browser, FIX[fx], style, theme, vp)
                    try:
                        info = page.evaluate(BBOX_JS)
                        check(not info['outside'], f'{style} {fx} {theme} {vp}: text outside viewport {info["outside"][:2]}')
                        cases += 1
                    finally:
                        ctx.close()
        # stress: Both format, long numbers, maximum badge font, narrow widths
        for objects in (R5_OBJECTS,
                        {'comparisonSettings': {'varianceFormat': 'both', 'valueFormat': 'currency', 'displayUnits': 'none', 'decimalPlaces': 6}, 'labelSettings': {'badgeFontSize': 20, 'valueFontSize': 24, 'thenFontSize': 24, 'categoryFontSize': 30}},
                        {'comparisonSettings': {'varianceFormat': 'absolute', 'displayUnits': 'none', 'decimalPlaces': 6}, 'labelSettings': {'badgeFontSize': 20}}):
            for vp in ('narrow', 'wide'):
                ctx, page, _ = mount(browser, R5_ROWS, style, 'light', vp, objects=objects)
                try:
                    info = page.evaluate(BBOX_JS)
                    check(not info['outside'], f'{style} stress {vp}: text outside viewport {info["outside"][:2]}')
                    cases += 1
                finally:
                    ctx.close()
    print(f'   text boxes checked inside the viewport over {cases} comet cases')


# ── T20: high-contrast Trail, the Then tick is distinguishable from the grid ticks ─
def t20(browser):
    for vp in ('narrow', 'wide'):
        ctx, page, _ = mount(browser, FIX['normal'], 'trail', 'hc', vp)
        try:
            info = page.evaluate("""() => {
                const h = e => Math.abs(Number(e.getAttribute('y2')) - Number(e.getAttribute('y1')));
                const grid = Array.from(document.querySelectorAll('.axis-gridline'));
                const thens = Array.from(document.querySelectorAll('line.nvt-then'));
                return {gridW: Math.max(...grid.map(e => Number(e.getAttribute('stroke-width')))), gridH: Math.max(...grid.map(h)),
                        gridOpacity: Math.max(...grid.map(e => Number(e.getAttribute('opacity')))),
                        thenW: Math.min(...thens.map(e => Number(e.getAttribute('stroke-width')))), thenH: Math.min(...thens.map(h)),
                        trackH: Number(document.querySelector('.nvt-track').getAttribute('height')), n: grid.length, m: thens.length}; }""")
            check(info['n'] > 0 and info['m'] > 0, f'hc trail {vp}: no grid or Then ticks found {info}')
            check(info['thenW'] > info['gridW'], f'hc trail {vp}: Then tick not wider than grid ticks {info}')
            check(info['thenH'] > info['gridH'], f'hc trail {vp}: Then tick not taller than grid ticks {info}')
            check(info['gridH'] <= info['trackH'] + 0.01 and info['gridOpacity'] <= 0.5, f'hc trail {vp}: grid ticks exceed the track height or 0.5 opacity {info}')
        finally:
            ctx.close()
    # light and dark keep the established ticks
    for theme in ('light', 'dark'):
        ctx, page, _ = mount(browser, FIX['normal'], 'trail', theme, 'wide')
        try:
            w = page.evaluate("Number(document.querySelector('line.nvt-then').getAttribute('stroke-width'))")
            check(w == 1.5, f'{theme} trail Then tick changed: {w}')
        finally:
            ctx.close()


# ── T21: Trail change text is inked against the card surface, not the badge tint ──
# On a #f0f0f0 card the default negative colour (200, 29, 107) reads on the card but not on the 12% tint of
# itself, so the two surfaces give different inks: Trail (text on the card) keeps the colour, Arrow (text on
# the pill) goes dark. Found by sweeping card colours; on white the two agree.
def t21(browser):
    bg = {'pageBackground': '#f0f0f0'}
    ctx, page, _ = mount(browser, FIX['normal'], 'trail', 'light', 'wide', extra=bg)
    try:
        trail = page.evaluate("Array.from(document.querySelectorAll('.nvt-change-text')).map(e => getComputedStyle(e).fill)")
    finally:
        ctx.close()
    ctx, page, _ = mount(browser, FIX['normal'], 'arrow', 'light', 'wide', extra=bg)
    try:
        arrow = page.evaluate("Array.from(document.querySelectorAll('.nvt-pill-text')).map(e => getComputedStyle(e).fill)")
    finally:
        ctx.close()
    pink = 'rgb(200, 29, 107)'
    check(pink in trail, f'trail change text never takes the colour that reads on the card: {sorted(set(trail))}')
    check(pink not in arrow, f'arrow pill text must keep the pill-tint ink: {sorted(set(arrow))}')

# ── T22 (Fix C): a change value with a unit shows whole or ends in an ellipsis; Both loses its second part first ──
def t22(browser):
    rows = [{'category': 'A', 'then': 0, 'now': 1e10}, {'category': 'Second', 'then': 2, 'now': 3}, {'category': 'Third', 'then': 5, 'now': 4}]
    shapes = {'whole': 0, 'ellipsis': 0, 'first-part': 0, 'hidden': 0}
    for fmt in ('absolute', 'both'):
        objects = {'comparisonSettings': {'valueFormat': 'percent', 'varianceFormat': fmt, 'displayUnits': 'none', 'decimalPlaces': 6},
                   'labelSettings': {'badgeFontSize': 20}}
        for width in range(220, 521, 20):
            ctx, page, _ = mount(browser, rows, 'trail', 'light', 'narrow', objects=objects, extra={'width': width})
            try:
                got = page.evaluate("""() => Array.from(document.querySelectorAll('.metric-row')).map(g => ({
                    aria: g.getAttribute('aria-label'),
                    text: (g.querySelector('.nvt-change-text') || {}).textContent || ''}))""")
            finally:
                ctx.close()
            for row in got:
                check('; Change ' in (row['aria'] or ''), f'trail {fmt} width {width}: aria has no "; Change " part: {row["aria"]!r}')
                full = row['aria'].split('Change ', 1)[1]
                text = row['text']
                if text == '':
                    shapes['hidden'] += 1
                    continue
                first = full.split(' ')[0] if fmt == 'both' else None
                if text == full:
                    shapes['whole'] += 1
                elif text.endswith('\u2026'):
                    shapes['ellipsis'] += 1
                    check(full.startswith(text[:-1]), f'{fmt} w{width}: ellipsized {text!r} is not a prefix of {full!r}')
                elif first is not None and text == first:
                    shapes['first-part'] += 1
                else:
                    check(False, f'{fmt} w{width}: {text!r} is a shortened form of {full!r} with no ellipsis')
    check(shapes['ellipsis'] > 0, f'sweep never reached the ellipsis case {shapes}')
    check(shapes['first-part'] > 0, f'sweep never reached the Both first-part case {shapes}')
    check(shapes['whole'] > 0, f'sweep never reached the whole case {shapes}')
    print(f'   change text shapes over the width sweep: {shapes}')

# ── T23 (Fix E): the tooltip row that carries the percentage is "Percentage Change" in every mode;
#    and the Comet default style is Tapered ─────────────────────────────────────────────────────────
def t23(browser):
    for mode in MODES:
        ctx, page, _ = mount(browser, FIX['normal'], mode)
        try:
            names = page.evaluate("""() => { const g = document.querySelector('.metric-row');
                g.dispatchEvent(new MouseEvent('mousemove', {bubbles: true, clientX: 5, clientY: 5}));
                const t = NVT.instances.host.receipts.tooltipShows; return t[t.length - 1].items.map(i => i[0]); }""")
            check('Percentage Change' in names and 'Change' not in names, f'{mode}: tooltip row names {names}')
        finally:
            ctx.close()
    # Tapered stays the default Comet style: comet with no style chosen renders as the explicit tapered style
    ctx, page, _ = mount(browser, FIX['normal'], 'tapered')
    explicit = dom_text(page)
    ctx.close()
    ctx, page, _ = mount(browser, FIX['normal'], 'dumbbell', objects={'comparisonSettings': {'markStyle': 'comet'}})
    try:
        page.evaluate("NVT.settle()")
        default_dom = dom_text(page)
    finally:
        ctx.close()
    check(explicit == default_dom, 'comet with no cometStyle does not render as Tapered')
    check('nvt-tail' in explicit, 'tapered render carries no tapered tail (test would be vacuous)')

# ── T24 (Fix F): Arrow column headings never touch or overlap, whatever the custom Then/Now labels ──
F_ROWS = [{'category': 'Online', 'then': 58, 'now': 91}, {'category': 'Retail', 'then': 64, 'now': 52}, {'category': 'Wholesale', 'then': 30, 'now': 77}]
HEAD_JS = """() => Array.from(document.querySelectorAll('.nvt-col-head')).map(e => {
    const b = e.getBBox(); return {t: e.textContent, l: b.x, r: b.x + b.width}; })"""


def t24(browser):
    cases = [('short custom, bold', 'DEC 25', 'MAR 26', {'endpointLabelBold': True}),
             ('long custom', 'Last financial year', 'This financial year', {}),
             ('long custom, bold, max heading font', 'Last financial year', 'This financial year', {'endpointLabelBold': True, 'endpointLabelFontSize': 24}),
             ('short custom, max heading font', 'DEC 25', 'MAR 26', {'endpointLabelFontSize': 24})]
    sizes = [('533x300', {'width': 533, 'height': 300}, 'narrow'), ('narrow', {}, 'narrow'), ('wide', {}, 'wide')]
    shown = 0
    for name, then, now, extra_labels in cases:
        for sz_name, extra, vp in sizes:
            labels = dict({'thenLabel': then, 'nowLabel': now}, **extra_labels)
            ctx, page, _ = mount(browser, F_ROWS, 'arrow', 'dark', vp, objects={'labelSettings': labels}, extra=extra)
            try:
                heads = sorted(page.evaluate(HEAD_JS), key=lambda h: h['l'])
                for a, b in zip(heads, heads[1:]):
                    check(b['l'] - a['r'] >= 4, f'{name} @ {sz_name}: headings {a["t"]!r} and {b["t"]!r} gap {b["l"] - a["r"]:.1f}px (boxes {heads})')
                if len(heads) >= 3:
                    shown += 1
                    label_boxes = [h['t'] for h in heads]
                    check(any(t.startswith(then.upper()[:3]) for t in label_boxes) and any(t.startswith(now.upper()[:3]) for t in label_boxes), f'{name} @ {sz_name}: a heading vanished {label_boxes}')
            finally:
                ctx.close()
    check(shown >= 6, f'only {shown} cases showed all three headings (test would be vacuous)')
    print(f'   arrow custom-label cases with all three headings: {shown}')


# ── T25 (Desktop 1, item 1; Tapered draws no pill): Comet negatives use U+2212 on every surface; the dumbbell keeps the hyphen ──
MINUS_ROWS = [{'category': 'Delta', 'now': -40, 'then': -60}, {'category': 'Swing', 'now': 30, 'then': -30},
              {'category': 'Drop', 'now': -1250, 'then': 400}]
MINUS_OBJECTS = {'comparisonSettings': {'varianceFormat': 'both', 'displayUnits': 'none'},
                 'axisSettings': {'showAxisGridlines': True, 'axisMode': 'shared'}}
MINUS_JS = """() => {
    const T = sel => Array.from(document.querySelectorAll(sel)).map(e => e.textContent);
    const g = document.querySelectorAll('.metric-row');
    const tips = [];
    g.forEach(r => { r.dispatchEvent(new MouseEvent('mousemove', {bubbles: true, clientX: 5, clientY: 5}));
        const t = NVT.instances.host.receipts.tooltipShows; tips.push(t[t.length - 1].items.map(i => i[1]).join(' | ')); });
    return {pill: T('.nvt-pill-text'), change: T('.nvt-change-text, .nvt-change'), values: T('.nvt-then-value, .nvt-now-value'),
            ticks: T('.axis-tick-label'), aria: Array.from(g).map(r => r.getAttribute('aria-label') || ''), tips,
            all: T('svg text')};
}"""
HYPHEN_NUM = re.compile(r'-\s?[$\d.]')


def t25(browser):
    surfaces = {'tapered': ['values', 'ticks', 'aria', 'tips'], 'arrow': ['pill', 'values', 'ticks', 'aria', 'tips'],
                'trail': ['change', 'values', 'ticks', 'aria', 'tips']}
    checked = 0
    currency = render.deep_merge(MINUS_OBJECTS, {'comparisonSettings': {'valueFormat': 'currency'}})
    for style, names in surfaces.items():
        for fmt_name, objects in (('number', MINUS_OBJECTS), ('currency', currency)):
            ctx, page, _ = mount(browser, MINUS_ROWS, style, 'light', 'wide', objects=objects)
            try:
                info = page.evaluate(MINUS_JS)
                for name in names + ['all']:
                    joined = ' '.join(info[name])
                    check(not HYPHEN_NUM.search(joined), f'{style} {fmt_name} {name}: hyphen-minus on a number {joined[:160]!r}')
                    if name != 'all':
                        check('\u2212' in joined, f'{style} {fmt_name} {name}: no U+2212 on a negative (test would be vacuous) {joined[:160]!r}')
                        checked += 1
            finally:
                ctx.close()
    # the legacy dumbbell is untouched: same rows still print ASCII hyphen-minus and never U+2212
    ctx, page, _ = mount(browser, MINUS_ROWS, 'dumbbell', 'light', 'wide', objects=MINUS_OBJECTS)
    try:
        info = page.evaluate(MINUS_JS)
        joined = ' '.join(info['all'] + info['aria'] + info['tips'])
        check(HYPHEN_NUM.search(joined) and '\u2212' not in joined, f'dumbbell: legacy minus changed {joined[:160]!r}')
    finally:
        ctx.close()
    print(f'   comet negative surfaces carrying U+2212 and no hyphen-minus: {checked}')


# ── T26 (item 0, 1180.2.4 Many Rows): 4000 dumbbell rows, all drawn, inside the time budget ──
MANY_ROWS = [{'category': f'Metric {i:05d} region', 'now': 1000 + (i * 37) % 900, 'then': 1000 + (i * 53) % 900} for i in range(4000)]
MANY_ROWS_BUDGET_MS = 6000


def t26(browser):
    # The host viewport is tall enough for every row (no fitting), the browser window is not.
    width, _ = render.VIEWPORTS['wide']
    config = {'width': width, 'height': 4000 * 90, 'rows': MANY_ROWS, 'objects': {}, 'strings': STRINGS, 'pageBackground': '#ffffff'}
    context = browser.new_context(viewport={'width': width, 'height': 560}, device_scale_factor=1, reduced_motion='reduce')
    page = context.new_page()
    try:
        page.set_content(render.DOCTYPE + '<html><head></head><body style="margin:0"></body></html>')
        page.add_script_tag(path=str(bundle))
        page.add_script_tag(path=str(render.HERE / 'host.js'))
        page.evaluate('c => { window.__cfg = c; }', config)
        ms = page.evaluate('() => { const t = performance.now(); NVT.mountVisual(window.__cfg); return performance.now() - t; }')
        drawn = page.evaluate("document.querySelectorAll('#host .metric-row').length")
        check(drawn == 4000, f'{drawn} of 4000 rows drawn (the timing would not be of the full list)')
        check(failed_count(page) == 0, 'renderingFailed')
        check(ms < MANY_ROWS_BUDGET_MS, f'4000 rows took {ms:.0f} ms, budget {MANY_ROWS_BUDGET_MS} ms')
        print(f'   4000 dumbbell rows drawn in {ms:.0f} ms (budget {MANY_ROWS_BUDGET_MS} ms)')
    finally:
        context.close()


# ── T27 (Desktop round 2): rows scroll, chrome never does; nothing half drawn; shed chrome reachable ──
SB_ROWS = [
    {'category': 'Revenue', 'now': 247900, 'then': 197600, 'format': 'currency'},
    {'category': 'Active Users', 'now': 1847, 'then': 1520},
    {'category': 'Conversion Rate', 'now': 12.8, 'then': 10.9, 'format': 'percent'},
    {'category': 'Error Rate', 'now': 2.3, 'then': 3.8, 'format': 'percent', 'direction': 'downIsGood'},
    {'category': 'Avg Response Time', 'now': 142, 'then': 186.2, 'direction': 'downIsGood'},
    {'category': 'Churn Rate', 'now': 5.8, 'then': 5.1, 'format': 'percent', 'direction': 'downIsGood'},
    {'category': 'NPS Score', 'now': 42, 'then': 42},
]
# Forty rows on one shared axis whose LAST row holds the extreme: a scale taken from the drawn (visible)
# rows only would place the first rows differently from a scale taken from all rows.
SCALE_ROWS = [{'category': f'Region {i + 1:02d}', 'now': 100 + (i * 37) % 300, 'then': 100 + (i * 53) % 300} for i in range(39)] \
    + [{'category': 'Region 40', 'now': 9000, 'then': 150}]
FIT_JS = """() => {
    const root = document.querySelector('#host .now-vs-then-scroll');
    const svg = root.querySelector('svg.now-vs-then-svg');
    const title = root.querySelector('.now-vs-then-title');
    return {overflowY: getComputedStyle(root).overflowY, rows: root.querySelectorAll('.metric-row').length,
            fitNotice: !!root.querySelector('.nvt-fit-notice'),
            titleState: title.dataset.nvtShed === 'true' ? 'shed' : (title.dataset.nvtFit || 'full'),
            titleTip: title.getAttribute('title'), shedTitleTip: svg.querySelector('title.nvt-shed-title') ? svg.querySelector('title.nvt-shed-title').textContent : null,
            viewBox: svg.getAttribute('viewBox')};
}"""
ROWS_JS = "() => Array.from(document.querySelectorAll('#host .metric-row')).map(g => g.outerHTML)"


def t27(browser):
    import scrollbars  # the permanent gate's measurement, here on a small fast matrix
    title = 'Codex Now vs Then quarterly operating comparison'
    seen = {'rows scroll': 0, 'rows fit': 0, 'not enough space': 0, 'title line': 0, 'title shed': 0, 'notice fitted': 0}
    for mode in MODES:
        for (w, h) in ((300, 200), (320, 180), (90, 60), (200, 150), (480, 120), (640, 360), (360, 520)):
            for pad in (0, 32):
                for rows in (SB_ROWS, SB_ROWS[:3]):
                    objects = {'titleSettings': {'showTitle': True, 'titleText': title}, 'axisSettings': {'showAxisTitles': True, 'xAxisTitle': 'Now vs Then'}}
                    if pad:
                        objects['contentPadding'] = {'top': pad, 'right': pad, 'bottom': pad, 'left': pad}
                    extra = {'width': w, 'height': h, 'segment': mode != 'dumbbell'}
                    ctx, page, _ = mount(browser, rows, mode, objects=objects, extra=extra)
                    try:
                        m = page.evaluate(scrollbars.MEASURE)
                        f = page.evaluate(FIT_JS)
                        label = f'{mode} {w}x{h} pad {pad} rows {len(rows)}'
                        check(not m['problems'], f'{label}: {m["problems"][:3]}')
                        check(f['overflowY'] == 'auto', f'{label}: root overflow-y {f["overflowY"]} (the certified row scroller is overflow-y auto)')
                        check(not f['fitNotice'], f'{label}: a "+N more" row notice is drawn')
                        check(m['notEnough'] or f['rows'] == len(rows), f'{label}: {f["rows"]} of {len(rows)} rows in the DOM')
                        seen['not enough space' if m['notEnough'] else ('rows scroll' if m['rowScroll'] else 'rows fit')] += 1
                        if f['titleState'] == 'line':
                            seen['title line'] += 1
                            check(f['titleTip'] == title, f'{label}: one-line title tooltip {f["titleTip"]!r}')
                        if f['titleState'] == 'shed':
                            seen['title shed'] += 1
                            check(f['shedTitleTip'] == title, f'{label}: shed title has no tooltip ({f["shedTitleTip"]!r})')
                        if mode != 'dumbbell' and page.evaluate("!!document.querySelector('.nvt-data-notice[data-nvt-fit]')"):
                            seen['notice fitted'] += 1
                    finally:
                        ctx.close()
    # The Desktop 5b case by name (sample report settings, 300x200, 7 rows; 5b is the Dev visual, Tapered):
    # every row fits, so no scrollbar; the caption is whole or shed. Arrow (Desktop round 3, coordinator call,
    # re-expected from round 7's title drop): it draws its rows at 300 px (round 7's fourth step), keeps its title on
    # one line (never shed: the title and one row fit) and the rows scroll.
    for mode in ('tapered', 'arrow'):
        cfg = scrollbars.sample_config(mode, 300, 200, SB_ROWS)
        ctx, page, _ = mount(browser, SB_ROWS, mode, objects=cfg['objects'], extra={'width': 300, 'height': 200})
        try:
            m = page.evaluate(scrollbars.MEASURE)
            if mode == 'tapered':
                check(not m['problems'] and not m['rowScroll'] and m['rows'] == 7 and m['caption'] in ('whole', 'none'),
                      f'5b {mode} 300x200: rows {m["rows"]} scrollbar {m["rowScroll"]} caption {m["caption"]} problems {m["problems"][:2]}')
            else:
                check(not m['problems'] and not m['notEnough'] and m['rows'] == 7 and m['titleState'] in ('full', 'line')
                      and m['rowScroll'],
                      f'5b {mode} 300x200: not enough space {m["notEnough"]} rows {m["rows"]} title {m["titleState"]} '
                      f'scrollbar {m["rowScroll"]} problems {m["problems"][:2]}')
        finally:
            ctx.close()
    # Forty rows in a short box, with REAL scrollbars: every row is in the DOM, the rows scroll, the chrome
    # is left as it is (the caption stays, below the rows), no horizontal range opens (the scrollbar takes its
    # width before the width is read), and the scale is the one taken from all rows: each row's markup equals
    # the same row in a box tall enough for all forty at the same drawing width.
    real = browser.browser_type.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'],
                                       ignore_default_args=['--hide-scrollbars'])
    scale = {}
    try:
        for mode in MODES:
            objects = {'titleSettings': {'showTitle': True, 'titleText': title}, 'axisSettings': {'showAxisTitles': True, 'xAxisTitle': 'Now vs Then'}}
            short_ctx, short, _ = mount(real, SCALE_ROWS, mode, objects=objects, extra={'width': 400, 'height': 200})
            try:
                m = short.evaluate(scrollbars.MEASURE)
                gutter = short.evaluate("() => { const r = document.querySelector('#host .now-vs-then-scroll'); return r.offsetWidth - r.clientWidth; }")
                a = short.evaluate(ROWS_JS)
            finally:
                short_ctx.close()
            tall_ctx, tall, _ = mount(real, SCALE_ROWS, mode, objects=objects, extra={'width': 400 - gutter, 'height': 6000})
            try:
                t = tall.evaluate(scrollbars.MEASURE)
                b2 = tall.evaluate(ROWS_JS)
            finally:
                tall_ctx.close()
            check(not m['problems'] and m['rowScroll'] and len(a) == 40 and gutter > 0,
                  f'{mode} 400x200 40 rows: rows {len(a)} scrollbar {m["rowScroll"]} gutter {gutter} problems {m["problems"][:2]}')
            check(m['caption'] == 'below' and t['caption'] == 'whole', f'{mode} 400x200 40 rows: caption {m["caption"]} (tall {t["caption"]}): chrome yielded while rows scroll')
            check(len(b2) == 40 and a == b2, f'{mode} 400x200: row markup differs from the {400 - gutter}x6000 render (scale not from all rows): '
                  f'{[i for i, (x, y) in enumerate(zip(a, b2)) if x != y][:5]}')
            scale[mode] = (len(a), gutter)
    finally:
        real.close()
    # Starvation rule, scrolling design: padding is honoured when the rows scroll (scrolling is not a worse
    # state), and yields when it would push one row below the minimum (the scaled state).
    PAD_JS = "() => parseFloat(getComputedStyle(document.querySelector('#host .now-vs-then-scroll')).paddingTop)"
    def probe(rows, w, h, pad):
        objects = {'contentPadding': {'top': pad, 'right': pad, 'bottom': pad, 'left': pad}} if pad else {}
        ctx, page, _ = mount(browser, rows, 'dumbbell', objects=objects, extra={'width': w, 'height': h})
        try:
            f = page.evaluate(FIT_JS)
            return f['rows'], page.evaluate(PAD_JS), page.evaluate(
                "() => document.querySelector('#host svg.now-vs-then-svg').getBoundingClientRect().height"), f['viewBox'], page.evaluate(scrollbars.MEASURE)
        finally:
            ctx.close()
    one = SB_ROWS[:1]
    _, _, natural, _, _ = probe(one, 400, 1000, 0)
    tight_h = int(natural) + 20  # one row fits at padding 0, not at 32 (it needs natural + 64)
    r0, p0, _, vb0, _ = probe(one, 400, tight_h, 0)
    r32, p32, _, vb32, _ = probe(one, 400, tight_h, 32)
    check(r0 == 1 and r32 == 1 and vb0 is None and vb32 is None and 0 < p32 < 32,
          f'400x{tight_h}: rows {r0}/{r32} viewBox {vb0}/{vb32} applied padding {p32} (padding must yield to keep the row unscaled)')
    l32, lp32, _, _, lm = probe(SB_ROWS, 400, 240, 32)
    check(l32 == len(SB_ROWS) and lp32 == 32 and lm['rowScroll'] and not lm['problems'],
          f'400x240 long list: rows {l32} applied padding {lp32} scrollbar {lm["rowScroll"]} (rows scroll: padding must be honoured)')
    counts = {'yield': (tight_h, r32, p32), 'honour': (l32, lp32)}
    # Setup screen (no fields): the one-line message is wider than a small visual. It must wrap / shrink
    # inside the box, with the full message as tooltip and accessible name; at a roomy size it is unchanged.
    SETUP_JS = """() => { const sc = document.querySelector('#host .now-vs-then-scroll'); const b = sc.getBoundingClientRect();
        const t = sc.querySelector('svg.now-vs-then-svg text'); const r = t.getBoundingClientRect();
        const tip = t.querySelector('title');
        return {inside: r.left >= b.left - 0.5 && r.right <= b.right + 0.5 && r.top >= b.top - 0.5 && r.bottom <= b.bottom + 0.5,
                box: [r.left, r.top, r.right, r.bottom], lines: t.querySelectorAll('tspan').length,
                tip: tip ? tip.textContent : null, aria: t.getAttribute('aria-label'), text: t.textContent}; }"""
    message = STRINGS['Visual_EmptyState']
    setup = {}
    for (w, h) in ((120, 80), (200, 150), (90, 60), (1024, 560)):
        ctx, page, _ = mount(browser, [], 'dumbbell', extra={'width': w, 'height': h})
        try:
            r = page.evaluate(SETUP_JS)
        finally:
            ctx.close()
        setup[f'{w}x{h}'] = r['lines']
        check(r['inside'], f'setup screen {w}x{h}: message drawn outside the box {r["box"]}')
        if w == 1024:
            check(r['lines'] == 0 and r['tip'] is None and r['text'] == message, f'setup screen 1024x560 changed: {r}')
        else:
            check(r['tip'] == message and r['aria'] == message and r['lines'] >= 1, f'setup screen {w}x{h}: fitted message not reachable {r}')
    counts['setup lines'] = setup
    for k, v in seen.items():
        check(v > 0, f'no case exercised {k!r} (test would be vacuous): {seen}')
    print(f'   cases: {seen}; 40 rows scroll with the all-rows scale (rows, gutter px) {scale}; padding yield (h, rows, applied) {counts["yield"]}; '
          f'scrolling list honoured (rows, applied) {counts["honour"]}; setup screen lines {counts["setup lines"]}')


# ── T28 (rule 7): Comet Many Rows: 4000 rows per Comet style, all drawn, inside the T26 budget ──
# Fix round 3: one mount on a busy host measured 6033 ms against the 6000 ms budget (the reviewer measured
# 5.69 s), so the budget is held by the MEDIAN of three fresh mounts per style. Each single mount must also
# stay under an absolute ceiling, checked first, so a quadratic regression fails on its first mount without
# two more (the restored per-node fit took 157 s for 4000 trail rows).
MANY_ROWS_RUNS = 3
MANY_ROWS_CEILING_MS = 3 * MANY_ROWS_BUDGET_MS


def t28(browser):
    width, _ = render.VIEWPORTS['wide']
    timings = {}
    for mode in COMET:
        config = {'width': width, 'height': 4000 * 90, 'rows': MANY_ROWS, 'objects': MODES[mode], 'strings': STRINGS, 'pageBackground': '#ffffff'}
        runs = []
        for _ in range(MANY_ROWS_RUNS):
            context = browser.new_context(viewport={'width': width, 'height': 560}, device_scale_factor=1, reduced_motion='reduce')
            page = context.new_page()
            try:
                page.set_content(render.DOCTYPE + '<html><head></head><body style="margin:0"></body></html>')
                page.add_script_tag(path=str(bundle))
                page.add_script_tag(path=str(render.HERE / 'host.js'))
                page.evaluate('c => { window.__cfg = c; }', config)
                ms = page.evaluate('() => { const t = performance.now(); NVT.mountVisual(window.__cfg); return performance.now() - t; }')
                drawn = page.evaluate("document.querySelectorAll('#host .metric-row').length")
                check(drawn == 4000, f'{mode}: {drawn} of 4000 rows drawn (the timing would not be of the full list)')
                check(failed_count(page) == 0, f'{mode}: renderingFailed')
            finally:
                context.close()
            runs.append(ms)
            if ms >= MANY_ROWS_CEILING_MS:
                break
        check(max(runs) < MANY_ROWS_CEILING_MS, f'{mode}: one mount of 4000 rows took {max(runs):.0f} ms, ceiling {MANY_ROWS_CEILING_MS} ms')
        median = sorted(runs)[len(runs) // 2]
        timings[mode] = [round(ms) for ms in runs]
        check(len(runs) == MANY_ROWS_RUNS and median < MANY_ROWS_BUDGET_MS,
              f'{mode}: 4000 rows took a median {median:.0f} ms over {len(runs)} mounts {timings[mode]}, budget {MANY_ROWS_BUDGET_MS} ms')
    print(f'   4000 comet rows drawn in ms {timings} (median of {MANY_ROWS_RUNS} under {MANY_ROWS_BUDGET_MS} ms, each under {MANY_ROWS_CEILING_MS} ms)')


# ── T29 (Desktop round 2, rule 7): the batched category fit is the longest prefix that fits ──
# Tapered and Arrow give every category label the same width, catW - 8, with the track starting at
# MARGIN.left + catW + 8, so the width is the track's x minus the label's x minus 16. A fitted label must
# measure inside that width, and one more character plus the ellipsis must not; an unfitted one fits whole.
FIT_ROWS = [{'category': f'{name} regional operations revenue line {i + 1}', 'now': 100 + i * 9, 'then': 120 + i * 5}
            for i, name in enumerate(['Northern Territory', 'Western Australia', 'Queensland', 'New South Wales', 'Victoria', 'Tasmania'])] \
    + [{'category': 'NPS', 'now': 42, 'then': 40}]
FIT_CHECK_JS = """() => {
    const out = {fitted: 0, whole: 0, problems: []};
    for (const g of document.querySelectorAll('#host .metric-row')) {
        const label = g.querySelector('text.nvt-cat'), track = g.querySelector('rect.nvt-track');
        if (!label || !track) { out.problems.push('row without a category label or track'); continue; }
        const W = Number(track.getAttribute('x')) - Number(label.getAttribute('x')) - 16;
        const probe = label.cloneNode(false);
        label.parentNode.appendChild(probe);
        const width = t => { probe.textContent = t; return probe.getBBox().width; };
        const full = label.getAttribute('aria-label');
        const shown = label.textContent;
        if (full === null) {
            out.whole += 1;
            if (width(shown) > W + 0.5) out.problems.push(`unfitted "${shown}" ${width(shown).toFixed(1)} > ${W}`);
        } else {
            out.fitted += 1;
            const chars = Array.from(full), k = Array.from(shown).length - 1;
            if (!shown.endsWith('\\u2026') || chars.slice(0, k).join('') + '\\u2026' !== shown) out.problems.push(`fitted "${shown}" is not a prefix of "${full}" plus an ellipsis`);
            else if (width(shown) > W + 0.5) out.problems.push(`fitted "${shown}" ${width(shown).toFixed(1)} > ${W}`);
            else if (k < chars.length && width(chars.slice(0, k + 1).join('') + '\\u2026') <= W) out.problems.push(`fitted "${shown}" is not the longest prefix: one more character fits in ${W}`);
        }
        probe.remove();
    }
    return out;
}"""


def t29(browser):
    for mode in ('tapered', 'arrow'):
        for w in (480, 640, 900):
            ctx, page, _ = mount(browser, FIT_ROWS, mode, extra={'width': w, 'height': 600})
            try:
                r = page.evaluate(FIT_CHECK_JS)
                check(r['fitted'] > 0 and r['whole'] > 0 and not r['problems'],
                      f'{mode} {w}px: fitted {r["fitted"]} whole {r["whole"]} problems {r["problems"][:2]}')
            finally:
                ctx.close()


SIGNED_ZERO_ROWS = [{'category': 'Down a hair', 'then': 1000, 'now': 999.99999},
                    {'category': 'Small number', 'then': 0.5, 'now': -0.001}]
SIGNED_ZERO_JS = r"""() => [...document.querySelectorAll('#host text, #host [aria-label]')]
    .map(e => e.tagName.toLowerCase() === 'text' ? e.textContent : e.getAttribute('aria-label'))"""


def t30(browser):
    # A value that rounds to zero prints "0.0", never "-0.0" (hyphen or U+2212), in every style's text and
    # aria-labels. Fails on 7bce364 (pre-shared-formatter): "Change -0.0% -0.0", "Now -0.0".
    objects = {'comparisonSettings': {'valueFormat': 'number', 'decimalPlaces': 1, 'varianceFormat': 'both'}}
    for mode in ('dumbbell', 'tapered', 'arrow', 'trail'):
        ctx, page, errors = mount(browser, SIGNED_ZERO_ROWS, mode, objects=objects)
        try:
            check(not errors, f'{mode}: page errors {errors[:2]}')
            texts = [t for t in page.evaluate(SIGNED_ZERO_JS) if t]
            bad = [t for t in texts if re.search('[-−]0\\.0(?![0-9]*[1-9])', t)]
            check(not bad, f'{mode}: signed zero printed: {bad[:3]}')
            check(any('0.0' in t for t in texts), f'{mode}: no zero value printed at all: {texts[:6]}')
        finally:
            ctx.close()


ZERO_CHANGE_ROWS = [{'category': 'Flat', 'now': 23750, 'then': 23750}, {'category': 'Hair up', 'now': 23750.2, 'then': 23750},
                    {'category': 'Hair down', 'now': 23749.8, 'then': 23750}, {'category': 'Up', 'now': 25000, 'then': 23750}]
ZERO_CHANGE_JS = """() => Array.from(document.querySelectorAll('.metric-row')).map(r => ({
  aria: r.getAttribute('aria-label') || '',
  text: Array.from(r.querySelectorAll('text, tspan')).filter(e => !e.querySelector('tspan')).map(e => (e.textContent || '').trim()).join(' ')}))"""


def t31(browser):
    # Coordinator ruling 2026-11-23: a change that prints as zero carries no sign and no up/down arrow, in the chart
    # text and the aria label, every style; a change that prints non-zero keeps both. Fails on 83091f5:
    # 'East ... +0.0% +$0K', 'Hair up ... \u25b2 +0.0%'.
    for fmt in ('both', 'percent'):
        objects = {'comparisonSettings': {'valueFormat': 'currency', 'displayUnits': 'thousands', 'varianceFormat': fmt}}
        for mode in ('dumbbell', 'tapered', 'arrow', 'trail'):
            ctx, page, errors = mount(browser, ZERO_CHANGE_ROWS, mode, objects=objects)
            try:
                check(not errors, f'{fmt}/{mode}: page errors {errors[:2]}')
                rows = page.evaluate(ZERO_CHANGE_JS)
                check(len(rows) == 4, f'{fmt}/{mode}: {len(rows)} rows drawn')
                for r in rows[:3]:
                    change = r['aria'].split('Change ', 1)[-1]
                    check(change.startswith('0.0%'), f'{fmt}/{mode}: zero change aria {r["aria"]!r}')
                    check('+' not in change and '-' not in change and '\u2212' not in change, f'{fmt}/{mode}: signed zero change {r["aria"]!r}')
                    check('\u25b2' not in r['text'] and '\u25bc' not in r['text'] and '+0' not in r['text'],
                          f'{fmt}/{mode}: arrow or sign on a zero change: {r["text"]!r}')
                up = rows[3]
                check('Change +5.3%' in up['aria'], f'{fmt}/{mode}: a real rise lost its sign: {up["aria"]!r}')
                if mode == 'dumbbell':
                    check('\u25b2' in up['text'], f'{fmt}/{mode}: a real rise lost its arrow: {up["text"]!r}')
            finally:
                ctx.close()


ZERO_INK_JS = """() => Array.from(document.querySelectorAll('.metric-row')).map(r => ({
  text: Array.from(r.querySelectorAll('text')).filter(e => (e.textContent || '').includes('%')).map(e => getComputedStyle(e).fill),
  pill: Array.from(r.querySelectorAll('rect')).filter(e => e.classList.contains('nvt-pill') || e.getAttribute('opacity') === '0.12')
    .map(e => e.getAttribute('fill'))}))"""


def t32(browser):
    # Coordinator ruling 2026-11-23 (round 3): a change that prints as zero takes the exact-zero row's neutral pill
    # and change-text colour, whatever its unrounded sign; a change that prints non-zero keeps its direction colour.
    # Fails on fee724d: 'Hair up' (+0.2 at $K, "0.0% $0K") draws its pill in the positive colour.
    objects = {'comparisonSettings': {'valueFormat': 'currency', 'displayUnits': 'thousands', 'varianceFormat': 'both'}}
    for theme in ('light', 'dark'):
        for mode in ('dumbbell', 'tapered', 'arrow', 'trail'):
            ctx, page, errors = mount(browser, ZERO_CHANGE_ROWS, mode, theme, objects=objects)
            try:
                check(not errors, f'{theme}/{mode}: page errors {errors[:2]}')
                rows = page.evaluate(ZERO_INK_JS)
                check(len(rows) == 4, f'{theme}/{mode}: {len(rows)} rows drawn')
                flat, up = rows[0], rows[3]
                if mode == 'tapered':  # Tapered draws no change text and no pill (the change is in its tooltip)
                    check(not any(r['text'] or r['pill'] for r in rows), f'{theme}/tapered: change text appeared {rows}')
                    continue
                check(flat['text'],f'{theme}/{mode}: no change text found on the equal row (test would be vacuous)')
                for name, r in zip(('Hair up', 'Hair down'), rows[1:3]):
                    check(r == flat, f'{theme}/{mode}: {name} pill/ink {r} differs from the equal row {flat}')
                check(up != flat, f'{theme}/{mode}: a real rise is drawn neutral {up} (test would be vacuous)')
            finally:
                ctx.close()


SMALL_CARD_JS = r"""() => {
  const root = NVT.instances.host.root;
  const sc = root.querySelector('.now-vs-then-scroll'); const r = sc.getBoundingClientRect();
  // Round 7: no whole-row clip; the last row in view may be cut by the bottom edge (Power BI's own scroll cue).
  const top = r.top + sc.clientTop, bot = top + sc.clientHeight, left = r.left + sc.clientLeft, right = left + sc.clientWidth;
  const t = root.querySelector('.now-vs-then-title'); const tb = t.getBoundingClientRect();
  const dom = root.querySelectorAll('.metric-row').length;
  // A row is drawn when more than 1.5px of its box is in view (a text box reaches 1px into the next row's band).
  const rows = Array.from(root.querySelectorAll('.metric-row')).map(e => e.getBoundingClientRect())
    .filter(b => b.height > 0 && Math.min(b.bottom, bot) - Math.max(b.top, top) > 1.5);
  const whole = rows.filter(b => b.top >= top - 0.5 && b.bottom <= bot + 0.5 && b.left >= left - 0.5 && b.right <= right + 0.5).length;
  const texts = Array.from(root.querySelectorAll('svg.now-vs-then-svg text')).filter(e => !e.closest('.metric-row'))
    .map(e => [e, e.getBoundingClientRect()]).filter(([e, b]) => b.height > 0 && b.width > 0 && (e.textContent || '').trim()
      && b.bottom > top + 0.5 && b.top < bot - 0.5)
    .map(([e, b]) => ({text: (e.textContent || '').trim(), inside: b.top >= top - 0.5 && b.bottom <= bot + 0.5 && b.left >= left - 0.5 && b.right <= right + 0.5,
                       belowTitle: b.top >= tb.bottom - 0.5 || t.getAttribute('data-nvt-shed') === 'true'}));
  return {visible: rows.length, whole, texts, dom};
}"""
SMALL_CARD_TITLE = {'titleSettings': {'showTitle': True, 'titleText': 'CODEX NOW VS THEN', 'titleAlign': 'center'}}
# Round 7: the owner's sample report (reconstructed: its DataModel is compressed): six rows with per-row Format and
# Direction and a target band, and the sample's own settings.
OWNER_ROWS = [
    {'category': 'Revenue', 'now': 1284350.75, 'then': 1150000, 'format': 'currency', 'direction': 'upIsGood', 'low': 1, 'high': 1},
    {'category': 'Orders', 'now': 18420, 'then': 17105, 'format': 'number', 'direction': 'upIsGood', 'low': 1, 'high': 1},
    {'category': 'Conversion', 'now': 3.4, 'then': 3.1, 'format': 'percent', 'direction': 'upIsGood', 'low': 1, 'high': 1},
    {'category': 'Avg Order Value', 'now': 69.73, 'then': 67.23, 'format': 'currency', 'direction': 'upIsGood', 'low': 1, 'high': 1},
    {'category': 'Returns', 'now': 412, 'then': 455, 'format': 'number', 'direction': 'downIsGood', 'low': 1, 'high': 1},
    {'category': 'Cost per Lead', 'now': 42.1, 'then': 38.75, 'format': 'currency', 'direction': 'downIsGood', 'low': 1, 'high': 1},
]
OWNER_OBJ = {'titleSettings': {'showTitle': True, 'titleText': 'CODEX NOW VS THEN', 'titleAlign': 'center'},
             'axisSettings': {'axisMode': 'perCategory', 'showAxisTitles': True, 'xAxisTitle': 'Now vs Then', 'perCategoryPadding': 21},
             'labelSettings': {'endpointLabelBold': True},
             'comparisonSettings': {'connectorWidth': 3, 'showVarianceBadge': True},
             'styleSettings': {'rowSpacing': 0, 'trackHeight': 6}, 'cardSignature': {'style': 'flatBar'}, 'visualBorder': {'show': True}}


def t33(browser):
    # Round 5 item 2: at 160x100 the owner sample drew only its wrapped title over an empty card (certified main
    # 12d4e28 and 29c32bc alike: the rows cannot draw that narrow and the fallback writes no text under 180 px).
    # A card too small for one row is never an empty body: it shows rows (each drawn row whole) or a visible
    # message inside the card, under the title. Fails on 29c32bc at 160x100 and 120x80 in every mode.
    bad = []
    n = 0
    seen = {'rows': 0, 'message': 0}
    for fx in ('normal', 'downgood'):
        for mode in MODES:
            for theme in ('light', 'dark'):
                for w, h in ((120, 80), (160, 100), (200, 120)):
                    ctx, page, errors = mount(browser, FIX[fx], mode, theme, objects=SMALL_CARD_TITLE,
                                              extra={'width': w, 'height': h})
                    try:
                        n += 1
                        tag = f'{fx}/{mode}/{theme}/{w}x{h}'
                        if errors:
                            bad.append(f'{tag}: page errors {errors[:1]}')
                            continue
                        r = page.evaluate(SMALL_CARD_JS)
                        shown = [x for x in r['texts'] if x['inside'] and x['belowTitle']]
                        if not r['visible'] and not shown:
                            bad.append(f'{tag}: empty body (texts {r["texts"]})')
                        # Round 7: at least one whole row is in view when rows draw (the last may be cut).
                        if r['visible'] and not r['whole']:
                            bad.append(f'{tag}: {r["visible"]} rows drawn and not one whole')
                        if any(not x['inside'] for x in r['texts']):
                            bad.append(f'{tag}: text outside the card {r["texts"]}')
                        # Round 6 (T27, owner Desktop round 2): rows that draw are all in the DOM and scroll; no
                        # "N more" line; the message only when not one row is drawn.
                        if any(re.search(r'\d+ more', x['text']) for x in r['texts']):
                            bad.append(f'{tag}: an "N more" line {r["texts"]}')
                        if r['visible'] and r['dom'] != len(FIX[fx]):
                            bad.append(f'{tag}: {r["dom"]} of {len(FIX[fx])} rows in the DOM')
                        if r['visible'] and any(x['text'].startswith('Enlarge to see') for x in shown):
                            bad.append(f'{tag}: the Enlarge message with {r["visible"]} rows drawn')
                        if not r['visible'] and shown and not any(x['text'].startswith('Enlarge to see') for x in shown):
                            bad.append(f'{tag}: no row drawn and the body says {[x["text"] for x in shown]}')
                        seen['rows' if r['visible'] else 'message'] += 1
                    finally:
                        ctx.close()
    # Round 7 item 2: the message is shown only when one row cannot fit, never because all rows do not. The owner's
    # sample in every style draws rows at 300x200 and 400x250 (b1a1194: Arrow at 300x200 said "Enlarge to see 6 rows").
    for mode in MODES:
        for theme in ('light', 'dark'):
            for w, h in ((300, 200), (400, 250)):
                ctx, page, errors = mount(browser, OWNER_ROWS, mode, theme, objects=OWNER_OBJ, extra={'width': w, 'height': h})
                try:
                    n += 1
                    tag = f'owner/{mode}/{theme}/{w}x{h}'
                    r = page.evaluate(SMALL_CARD_JS)
                    if errors or not r['whole'] or r['dom'] != len(OWNER_ROWS) or any(x['text'].startswith('Enlarge to see') for x in r['texts']):
                        bad.append(f'{tag}: rows drawn {r["visible"]} whole {r["whole"]} in DOM {r["dom"]} texts {[x["text"] for x in r["texts"]][:3]} errors {errors[:1]}')
                finally:
                    ctx.close()
    for b in bad:
        print(f'  T33 {b[:160]}')
    print(f'  T33 {n - len(bad)}/{n} small cards hold (2 fixtures x 4 modes x 2 themes x 120x80, 160x100, 200x120; owner x 4 modes x 2 themes x 300x200, 400x250)')
    print(f'  T33 bodies: {seen["rows"]} draw rows (one or more whole) that scroll, {seen["message"]} say Enlarge to see N rows')
    check(seen['rows'] and seen['message'], f'T33 would be vacuous: {seen}')
    check(not bad, f'{len(bad)} fail: {bad[:6]}')


TESTS = [('T04', '1180.2.4 battery, all modes', t04), ('T05', 'overflow, all modes', t05), ('T06', 'comet geometry', t06),
         ('T07', 'cross-mode identity', t07), ('T08', 'events', t08), ('T09', 'gradient ids + high contrast', t09),
         ('T10', 'formatting model', t10), ('T11', 'cleanup and motion', t11), ('T12', 'negative control: constant identity', t12),
         ('T13', 'trail gridlines never touch text', t13), ('T14', 'arrow heads legible, tip at Now', t14),
         ('T15', 'R1 range guard validates only the used domains', t15), ('T16', 'R2 settings honoured in comet', t16),
         ('T17', 'R3 incomplete-data notice', t17), ('T18', 'R5 trail change text fits', t18), ('T19', 'text inside the viewport, all comet cases', t19),
         ('T20', 'HC trail Then tick vs grid ticks', t20), ('T21', 'trail change ink against the card surface', t21),
         ('T22', 'Fix C change text keeps its unit or an ellipsis', t22),
         ('T23', 'Percentage Change tooltip label, Tapered default', t23),
         ('T24', 'Fix F arrow headings never overlap', t24),
         ('T25', 'Comet negatives use U+2212, dumbbell keeps the hyphen', t25),
         ('T26', 'Many Rows: 4000 dumbbell rows drawn inside the budget', t26),
         ('T27', 'rows scroll, chrome never does, nothing half drawn, shed chrome reachable', t27),
         ('T28', 'Many Rows: 4000 rows per Comet style drawn inside the budget', t28),
         ('T29', 'batched category fit is the longest prefix that fits', t29),
         ('T30', 'a value that rounds to zero never prints a signed zero', t30),
         ('T31', 'a change that prints as zero carries no sign and no arrow', t31),
         ('T32', 'a change that prints as zero takes the neutral pill and ink', t32),
         ('T33', 'a small card is never an empty body; a whole row in view and the rows scroll; the message only with no row', t33)]


def main():
    if not bundle.exists():
        sys.exit(f'missing bundle {bundle}: run node tests/build.cjs first')
    results = []
    passed = failed = 0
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
            except Exception as error:  # Failure or an unexpected error: both fail; an error is tagged HARNESS-ERROR
                tag = '' if isinstance(error, Failure) else f'HARNESS-ERROR {type(error).__name__}: '
                print(f'FAIL {tid} {name}: {tag}{error}')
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
