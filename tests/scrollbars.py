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
  const tol = 1;
  // 1. No horizontal scroll range anywhere; no scroll range at all on any ancestor of the row scroller.
  for (let e = root; e; e = e.parentElement) {
    const name = e === root ? '.now-vs-then-scroll' : (e.id ? '#' + e.id : e.tagName.toLowerCase());
    if (e.scrollWidth > e.clientWidth) out.push(`${name} horizontal scroll range: scrollWidth ${e.scrollWidth} > clientWidth ${e.clientWidth}`);
    if (e !== root && e.scrollHeight > e.clientHeight) out.push(`${name} ancestor scroll range: scrollHeight ${e.scrollHeight} > clientHeight ${e.clientHeight}`);
  }
  // 2. The row scroller paints inside the card.
  const hr = host.getBoundingClientRect(), rr = root.getBoundingClientRect();
  if (rr.left < hr.left - tol || rr.top < hr.top - tol || rr.right > hr.right + tol || rr.bottom > hr.bottom + tol)
    out.push(`row scroller paints outside the card: [${rr.left},${rr.top},${rr.right},${rr.bottom}] vs [${hr.left},${hr.top},${hr.right},${hr.bottom}]`);
  // 3. The viewport (the scroller's client box) at rest.
  const box = { l: rr.left + root.clientLeft, t: rr.top + root.clientTop };
  box.r = box.l + root.clientWidth; box.b = box.t + root.clientHeight;
  const rows = Array.from(root.querySelectorAll('.metric-row'));
  let rowsBottom = -Infinity;
  for (const g of rows) rowsBottom = Math.max(rowsBottom, g.getBoundingClientRect().bottom);
  // How far the rows reach past the room at rest (scrollTop 0). Rows only: the title, the notices and the
  // x axis caption are chrome; the tick row is part of the plot and sits under the rows. The room is the
  // scroller's content box: with content padding the scroll range always includes the bottom padding, so
  // rows that pass the content box (even while still painted inside the padding) are what makes it scroll.
  const roomBottom = box.b - parseFloat(getComputedStyle(root).paddingBottom || '0');
  const rowExcess = rows.length ? rowsBottom - roomBottom : -Infinity;
  const vRange = root.scrollHeight > root.clientHeight;
  const sy = getComputedStyle(root).overflowY;
  if (root.scrollTop !== 0) out.push(`not at rest: scrollTop ${root.scrollTop}`);
  let rowScroll = false;
  if (rowExcess > tol) {
    // Rows really exceed the room: they must be reachable by a real vertical scroller.
    if (!vRange || !/(auto|scroll)/.test(sy)) out.push(`rows unreachable: rows end ${rowExcess.toFixed(1)}px below the room, overflow-y ${sy}, scroll range ${vRange}`);
    else rowScroll = true;
  } else if (vRange) {
    out.push(`chrome-caused scroll range: scrollHeight ${root.scrollHeight} > clientHeight ${root.clientHeight} while every row fits (rows end ${(-rowExcess).toFixed(1)}px above the room's bottom)`);
  }
  // 4. Gutters: only the row scroller may paint one, and only while the rows scroll.
  let maxGutter = 0;
  for (const e of [host, ...host.querySelectorAll('*')]) {
    if (!(e instanceof HTMLElement)) continue;
    const s = getComputedStyle(e);
    const bx = parseFloat(s.borderLeftWidth) + parseFloat(s.borderRightWidth);
    const by = parseFloat(s.borderTopWidth) + parseFloat(s.borderBottomWidth);
    const g = Math.max(e.offsetWidth - e.clientWidth - bx, e.offsetHeight - e.clientHeight - by);
    if (g > 0.5 && /(auto|scroll)/.test(s.overflow + s.overflowX + s.overflowY)) {
      maxGutter = Math.max(maxGutter, g);
      if (!(e === root && rowScroll)) out.push(`${e.className || e.tagName} paints a ${g}px scrollbar gutter with nothing to scroll`);
    }
  }
  // 5. Half drawn at rest. Anything painted that crosses a viewport edge is half drawn, except a row
  //    (or a text inside a row) cut by the BOTTOM edge of a scroller whose rows scroll. Something wholly
  //    below the viewport is reachable by scrolling (only possible while rows scroll; otherwise 3 fails).
  const check = (el, name, inRow) => {
    const b = el.getBoundingClientRect();
    if (b.width === 0 && b.height === 0) return;
    const horiz = b.left < box.l - tol || b.right > box.r + tol;
    const bottomCut = b.top < box.b - tol && b.bottom > box.b + tol;
    const topCut = b.top < box.t - tol && b.bottom > box.t + tol;
    if (horiz || topCut || (bottomCut && !(inRow && rowScroll)))
      out.push(`${name} half drawn: [${b.left.toFixed(1)},${b.top.toFixed(1)},${b.right.toFixed(1)},${b.bottom.toFixed(1)}] crosses [${box.l},${box.t},${box.r},${box.b}]`);
  };
  const title = root.querySelector('.now-vs-then-title');
  const titleShown = !!title && getComputedStyle(title).display !== 'none' && title.dataset.nvtShed !== 'true';
  if (titleShown) check(title, 'title', false);
  for (const n of root.querySelectorAll('.nvt-range-notice, .nvt-data-notice')) if (n.dataset.nvtShed !== 'true') check(n, n.className, false);
  const svg = root.querySelector('svg.now-vs-then-svg');
  let caption = 'none';
  if (svg) {
    const sb = svg.getBoundingClientRect();
    if (sb.left < box.l - tol || sb.right > box.r + tol) out.push(`svg wider than the viewport: [${sb.left},${sb.right}] vs [${box.l},${box.r}]`);
    for (const t of svg.querySelectorAll('text')) {
      if (getComputedStyle(t).visibility === 'hidden') continue;
      check(t, 'text "' + (t.textContent || '').slice(0, 24) + '"', !!t.closest('.metric-row'));
    }
    const cap = svg.querySelector('.x-axis-title');
    if (cap) { const b = cap.getBoundingClientRect(); caption = b.bottom <= box.b + tol ? 'whole' : 'below'; }
  }
  const notEnough = !!svg && Array.from(svg.querySelectorAll('title')).some(t => /Not enough space|Enlarge to see/.test(t.textContent));
  return {problems: out, compat: document.compatMode, maxGutter, notEnough, rows: rows.length, rowScroll, caption,
          rowExcess: Number.isFinite(rowExcess) ? rowExcess : null,
          titleState: !title || getComputedStyle(title).display === 'none' ? 'off' : (title.dataset.nvtShed === 'true' ? 'shed' : (title.dataset.nvtFit || 'full')),
          scale: svg ? (svg.getAttribute('viewBox') ? 'scaled' : 'native') : 'none'};
}"""

# Planted controls (each must be reported, on a render that is clean before the plant).
# (a) chrome-caused overflow of a few px: the title grows until the content is 4 px taller than the box.
PLANT_CHROME = r"""() => { const root = document.querySelector('#host .now-vs-then-scroll');
  const d = document.createElement('div'); d.className = 'nvt-data-notice'; d.textContent = 'notice';
  const top = root.getBoundingClientRect().top + root.clientTop;
  const used = Math.max(...Array.from(root.children).filter(c => getComputedStyle(c).position !== 'absolute').map(c => c.getBoundingClientRect().bottom)) - top;
  d.style.height = Math.max(0, root.clientHeight - used + 4) + 'px'; d.style.overflow = 'hidden'; root.appendChild(d); }"""
# (b) over-wide.
PLANT_WIDE = r"""() => { const root = document.querySelector('#host .now-vs-then-scroll');
  const d = document.createElement('div'); d.style.width = '3000px'; d.style.height = '1px'; root.appendChild(d); }"""
# (c) the scrollbar suppressed while rows exceed the room (rows unreachable).
PLANT_SUPPRESS = r"""() => { document.querySelector('#host .now-vs-then-scroll').style.overflowY = 'hidden'; }"""
# (d) rows hidden behind a "+N more" line: the last rows leave the DOM and the svg shrinks to fit.
PLANT_SHED = r"""() => { const root = document.querySelector('#host .now-vs-then-scroll'); const svg = root.querySelector('svg.now-vs-then-svg');
  const rows = Array.from(svg.querySelectorAll('.metric-row')); const keep = 3;
  rows.slice(keep).forEach(r => r.remove());
  for (const t of svg.querySelectorAll('.x-axis-title, .axis-tick-label')) t.remove();
  const b = rows[keep - 1].getBoundingClientRect(), s = svg.getBoundingClientRect();
  svg.setAttribute('height', String(Math.ceil(b.bottom - s.top) + 18));
  const n = document.createElementNS('http://www.w3.org/2000/svg', 'text'); n.setAttribute('x', '16'); n.setAttribute('y', String(Math.ceil(b.bottom - s.top) + 12));
  n.setAttribute('font-size', '11px'); n.textContent = '+' + (rows.length - keep) + ' more'; svg.appendChild(n); }"""
# (e) a half-drawn caption: the x axis caption moved so the viewport's bottom edge cuts it (the svg clips it
#     there too, and no scroll range opens: only the half-drawn check can see it).
PLANT_HALF = r"""() => { const root = document.querySelector('#host .now-vs-then-scroll'); const svg = root.querySelector('svg.now-vs-then-svg');
  const t = svg.querySelector('.x-axis-title'); const rb = root.getBoundingClientRect(); const sb = svg.getBoundingClientRect();
  t.setAttribute('y', String(rb.top + root.clientTop + root.clientHeight - sb.top + 3)); }"""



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


# Forty rows: more than any small box holds, so the rows must scroll (and every one stay in the DOM).
ROWS40 = [dict(ROWS[i % len(ROWS)], category=f"{ROWS[i % len(ROWS)]['category']} {i + 1}") for i in range(40)]
CHARTS = ('dumbbell', 'tapered', 'arrow', 'trail')


# The Desktop sample report's settings (NowVsThen_devtest.pbix, both visuals), as in 5b.
SAMPLE = {
    'titleSettings': {'showTitle': True, 'titleText': 'CODEX NOW VS THEN', 'titleAlign': 'center'},
    'axisSettings': {'axisMode': 'perCategory', 'showAxisTitles': True, 'xAxisTitle': 'Now vs Then', 'perCategoryPadding': 21},
    'labelSettings': {'endpointLabelBold': True},
    'comparisonSettings': {'connectorWidth': 3, 'showVarianceBadge': True},
    'styleSettings': {'rowSpacing': 0, 'trackHeight': 6},
    'cardSignature': {'style': 'flatBar'},
    'visualBorder': {'show': True},
}


def sample_config(view, W, H, rows):
    objects = json.loads(json.dumps(SAMPLE))
    if view in ('tapered', 'arrow', 'trail'):
        objects['comparisonSettings'].update({'markStyle': 'comet', 'cometStyle': view})
    return {'width': W, 'height': H, 'rows': rows, 'objects': objects, 'pageBackground': '#ffffff', 'strings': STRINGS}


def config(view, W, H, pad, title, rows=None):
    # The x axis caption ("Now vs Then", as in the sample) and the default shared-axis tick row are on.
    objects = {'titleSettings': {'showTitle': title, 'titleText': TITLE if title else ''},
               'axisSettings': {'showAxisTitles': True, 'xAxisTitle': 'Now vs Then'}}
    if pad:
        objects['contentPadding'] = {'top': pad, 'right': pad, 'bottom': pad, 'left': pad}
    if view in ('tapered', 'arrow', 'trail'):
        objects['comparisonSettings'] = {'markStyle': 'comet', 'cometStyle': view}
    data = [] if view == 'setup' else (rows if rows is not None else ROWS)
    return {'width': W, 'height': H, 'rows': data, 'objects': objects, 'pageBackground': '#ffffff', 'strings': STRINGS}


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
    # Every data row is in the DOM (none hidden behind a "+N more"), unless the chart could not draw at all.
    want = len(cfg['rows'])
    if want and not m['notEnough'] and m['rows'] != want:
        m['problems'].append(f'rows in the DOM {m["rows"]} != data rows {want}')
    return m


def controls(pw, bundle):
    """Each plant must be reported on a render that is clean before it is planted."""
    ok_all = True
    b = launch(pw, False)
    plans = [
        ('a chrome-caused overflow of 4 px', config('tapered', 640, 360, 0, True), PLANT_CHROME, 'chrome-caused scroll range'),
        ('b over-wide', config('tapered', 640, 360, 0, False), PLANT_WIDE, 'horizontal scroll range'),
        ('c scrollbar suppressed while rows exceed', config('arrow', 640, 360, 0, False, ROWS40), PLANT_SUPPRESS, 'rows unreachable'),
        ('d rows hidden behind "+N more"', config('trail', 640, 360, 0, False, ROWS40), PLANT_SHED, 'rows in the DOM'),
        ('e caption half drawn', config('tapered', 640, 360, 0, False), PLANT_HALF, 'half drawn'),
    ]
    for name, cfg, plant, expect in plans:
        ctx, page, _ = make_page(b, False, bundle)
        clean = render(page, cfg, False)
        page.evaluate(plant)
        planted = page.evaluate(MEASURE)
        want = len(cfg['rows'])
        if want and planted['rows'] != want:
            planted['problems'].append(f'rows in the DOM {planted["rows"]} != data rows {want}')
        ok = (not clean['problems']) and any(expect in p for p in planted['problems'])
        ok_all = ok_all and ok
        print(f"CONTROL {'PASS' if ok else 'FAIL'} ({name}): unplanted {len(clean['problems'])} problems {clean['problems'][:1]}; "
              f"planted -> {[p for p in planted['problems'] if expect in p][:1] or planted['problems'][:2]}", flush=True)
        ctx.close()
    b.close()
    # Why the flag matters: under Playwright's default --hide-scrollbars a real row scroller paints no gutter.
    for hide in (False, True):
        b = launch(pw, hide)
        ctx, page, _ = make_page(b, False, bundle)
        m = render(page, config('dumbbell', 640, 360, 0, False, ROWS40), False)
        ok = m['rowScroll'] and ((m['maxGutter'] > 0) != hide)
        ok_all = ok_all and ok
        print(f"CONTROL {'PASS' if ok else 'FAIL'} (gutter, hide-scrollbars={hide}): 40 rows scroll={m['rowScroll']}, painted gutter {m['maxGutter']}px", flush=True)
        ctx.close()
        b.close()
    return ok_all


def named_cases(pw, bundle):
    """The Desktop cases by name, with the sample report's settings (5b is the Dev visual, Comet Tapered).
    Gate (must hold): no problem from MEASURE (so a scrollbar only when the rows themselves exceed the
    room, never for chrome; nothing half drawn; no horizontal or ancestor range) and every data row in the
    DOM unless the chart shows Not enough space. The brief's predictions are printed separately as
    HELD/FALSIFIED and never relaxed: 7 rows -> no scrollbar, caption whole or shed; 40 rows -> a row
    scrollbar with all 40 rows in the DOM."""
    ok_all = True
    b = launch(pw, False)
    for quirks in (False, True):
        for view in CHARTS:
            for rows, label in ((ROWS, '7 rows'), (ROWS40, '40 rows')):
                ctx, page, errors = make_page(b, quirks, bundle)
                m = render(page, sample_config(view, 300, 200, rows), False)
                ok = not m['problems'] and not errors and (m['notEnough'] or m['rows'] == len(rows))
                if rows is ROWS:
                    held = not m['rowScroll'] and m['caption'] in ('whole', 'none') and m['rows'] == 7
                else:
                    held = m['rowScroll'] and m['rows'] == 40
                ok_all = ok_all and ok
                excess = 'n/a' if m['rowExcess'] is None else f"{m['rowExcess']:.1f}px"
                print(f"NAMED {'PASS' if ok else 'FAIL'} prediction {'HELD' if held else 'FALSIFIED'} {m['compat']} {view} 300x200 {label}: "
                      f"rows in DOM {m['rows']}, not-enough-space {m['notEnough']}, row scrollbar {m['rowScroll']}, rows past the viewport {excess}, "
                      f"caption {m['caption']}, title {m['titleState']}, problems {m['problems'][:2]}", flush=True)
                ctx.close()
    b.close()
    return ok_all


# ── Review matrix (fix round 3, review 2 of 2026-11-19) ─────────────────────────────────────────────────
# The reviewer's independent matrix, at the tile viewport (the browser window is the tile, so an
# overflowing host would scroll the document): 5 sizes x 1/7/40/400 rows x 4 styles x padding 0/8/32 x
# title on/off x 3 host looks x both page modes, each (mode, look, size) one page with in-place updates.
# Every render must pass MEASURE above and three new rules:
#   (a) zero drawn rows -> zero scroll range on the root, every element inside the host and every
#       ancestor (a scrollbar with no rows to scroll, review finding 1);
#   (b) a populated input ends with rows or the Not-enough-space fallback with its SVG title (finding 2);
#   (c) dumbbell with every new setting absent (padding 0): the chart/fallback selection equals certified
#       main's for the same case (finding 3; main built from a git archive copy).
# Plus an in-place update sequence fit -> fallback -> fit at the finding-1 case, checked at every step,
# whose last step must equal the first in DOM (attributes in name order).
# Coordinator rulings, round desk5b (2026-11-24):
#   * rule (c) is RETIRED for the Dumbbell (the owner's scroll rule and small-card rounds since 12d4e28 change
#     the chart/fallback choice on purpose). It is still measured: each disagreement with main is counted as
#     "rule (c) retired" and printed, never a failure. Its planted control now expects the rows-count rule.
#   * sequence step 1 (110x420) expects the title on ONE line ('line'), owner rule: the title stays on one line.
RULE_C_RETIRED = True
STEP1_TITLE = 'line'
REVIEW_SIZES = [(90, 60), (110, 420), (300, 200), (333, 217), (1280, 720)]
REVIEW_ROWS = (1, 7, 40, 400)
REVIEW_PADS = (0, 8, 32)
LOOKS = {'light': '#ffffff', 'dark': '#101020', 'hc': '#000000'}
MAIN_REF = '12d4e28'
# Round 7: the fallback's svg title is the Enlarge wording; certified main still writes Not enough space.
FALLBACK_TITLE = r'Not enough space|Enlarge to see'

REVIEW_EXTRA = r"""() => {
  const host = document.getElementById('host');
  const root = host.querySelector('.now-vs-then-scroll');
  const ranges = [];
  // Inside the host: every box a reader can scroll (overflow auto or scroll on that axis). A one-line
  // ellipsized title is overflow hidden: its clipped text is not a scroll range anyone can reach.
  for (const e of [...host.querySelectorAll('*'), host]) {
    if (!(e instanceof HTMLElement)) continue;
    const s = getComputedStyle(e);
    const sx = /(auto|scroll)/.test(s.overflowX) && e.scrollWidth > e.clientWidth;
    const sy = /(auto|scroll)/.test(s.overflowY) && e.scrollHeight > e.clientHeight;
    if (sx || sy) ranges.push(`${e.className || e.tagName} ${e.scrollWidth}x${e.scrollHeight} in ${e.clientWidth}x${e.clientHeight}`);
  }
  // Every ancestor (the document scrolls whatever overflows it).
  for (let e = host.parentElement; e; e = e.parentElement)
    if (e.scrollHeight > e.clientHeight || e.scrollWidth > e.clientWidth)
      ranges.push(`${e.id ? '#' + e.id : e.tagName.toLowerCase()} ${e.scrollWidth}x${e.scrollHeight} in ${e.clientWidth}x${e.clientHeight}`);
  const svg = root && root.querySelector('svg.now-vs-then-svg');
  const fallback = !!svg && Array.from(svg.querySelectorAll('title')).some(t => /""" + FALLBACK_TITLE + r"""/.test(t.textContent));
  return {ranges, fallback, drawn: root ? root.querySelectorAll('.metric-row').length : 0};
}"""


def review_rows(n):
    return [{'category': f'Western depot maintenance line {i:04} section ' + ('North', 'South', 'West')[i % 3],
             'now': 32 + i * 7 % 47, 'then': 15 + i * 11 % 53} for i in range(n)]


def review_config(n, size, style, look, pad, title):
    c = config(style, size[0], size[1], pad, title, review_rows(n))
    c['objects']['titleSettings']['titleText'] = 'Monthly depot throughput' if title else ''
    c.update(highContrast=look == 'hc', pageBackground=LOOKS[look])
    return c


def review_render(page, cfg, first):
    page.evaluate("""async ([c, first]) => { if (first) { NVT.mountVisual(c); await NVT.instances.host.receipts.licence; }
        else NVT.updateVisual('host', c); document.querySelector('#host svg')?.getBoundingClientRect(); }""", [cfg, first])
    failed = page.evaluate('NVT.instances.host.receipts.failed.length')
    m = page.evaluate(MEASURE)
    m.update(page.evaluate(REVIEW_EXTRA))
    if failed:
        m['problems'].append(f'renderingFailed x{failed}')
    return m


def review_rules(m, n):
    """The new rules (a) and (b) on one render; MEASURE's problems are already in m['problems']."""
    out = list(m['problems'])
    if m['drawn'] == 0 and m['ranges']:
        out.append(f"(a) zero drawn rows with a scroll range: {m['ranges'][:2]}")
    if n and m['drawn'] == 0 and not m['fallback']:
        out.append('(b) populated input with neither rows nor the Not-enough-space fallback title')
    if n and m['drawn'] not in (0, n):
        out.append(f"rows in the DOM {m['drawn']} != data rows {n}")
    return out


def build_main_archive():
    """Certified main from a git archive copy (no worktree), cached under $NVT_OUT/main-archive."""
    out = OUT_ROOT / 'main-archive'
    js = out / 'bundle' / 'visual.js'
    stamp = out / 'ref.txt'
    if js.exists() and stamp.exists() and stamp.read_text() == MAIN_REF:
        return js
    import shutil
    import subprocess
    tree = out / 'tree'
    shutil.rmtree(tree, ignore_errors=True)
    tree.mkdir(parents=True)
    repo = HERE.parent
    tar = subprocess.run(['git', 'archive', '--format=tar', MAIN_REF], cwd=repo, check=True, capture_output=True).stdout
    subprocess.run(['tar', '-x', '-C', str(tree)], input=tar, check=True)
    (tree / 'node_modules').symlink_to(repo / 'node_modules')
    (tree / 'tests').mkdir(exist_ok=True)
    for f in ('build.cjs', 'source-loader.cjs', 'style-loader.cjs'):
        shutil.copy(HERE / f, tree / 'tests' / f)
    # An archive copy is not a git checkout: the build's identity stamp takes the archived ref instead.
    stamp_src = (tree / 'tests' / 'build.cjs').read_text()
    git_head = "execSync('git rev-parse HEAD', { cwd: repoRoot }).toString().trim()"
    if stamp_src.count(git_head) != 1:
        raise RuntimeError('build.cjs identity stamp not found')
    (tree / 'tests' / 'build.cjs').write_text(stamp_src.replace(git_head, json.dumps(MAIN_REF)))
    subprocess.run(['node', str(tree / 'tests' / 'build.cjs')], cwd=tree, env=dict(os.environ, NVT_OUT=str(out)), check=True, capture_output=True)
    stamp.write_text(MAIN_REF)
    return js


def review_page(browser, quirks, bundle, size):
    ctx, page, errors = make_page(browser, quirks, bundle)
    page.set_viewport_size({'width': size[0], 'height': size[1]})
    return ctx, page, errors


def review_cases():
    for n in REVIEW_ROWS:
        for style in CHARTS:
            for pad in REVIEW_PADS:
                for title in (False, True):
                    yield n, style, pad, title


def review_main_selection(browser, main_bundle):
    """Main's fallback/chart selection for every dumbbell padding-0 case (new settings absent)."""
    sel = {}
    for quirks in (False, True):
        for look in LOOKS:
            for size in REVIEW_SIZES:
                ctx, page, _ = review_page(browser, quirks, main_bundle, size)
                first = True
                for n in REVIEW_ROWS:
                    for title in (False, True):
                        m = review_render(page, review_config(n, size, 'dumbbell', look, 0, title), first)
                        first = False
                        sel[(quirks, look, size, n, title)] = 'fallback' if m['fallback'] else ('chart' if m['drawn'] else 'blank')
                ctx.close()
    return sel


def selection_of(m):
    return 'fallback' if m['fallback'] else ('chart' if m['drawn'] else 'blank')


# Planted controls for the new rules, each on a render that is clean before the plant.
# (a) a fallback render given a scroll range: the svg grows 8 px past the room.
PLANT_A = r"""() => { const root = document.querySelector('#host .now-vs-then-scroll'); const svg = root.querySelector('svg.now-vs-then-svg');
  svg.setAttribute('height', String(root.clientHeight + 8)); svg.getBoundingClientRect(); }"""
# (b) the fallback's accessible explanation removed (the blank tile of finding 2).
PLANT_B = r"""() => { for (const t of document.querySelectorAll('#host svg.now-vs-then-svg title')) t.remove(); }"""
# (c) a fallback turned into a plotted row (what finding 3's head did at 90x60 with the title on).
PLANT_C = r"""() => { const svg = document.querySelector('#host svg.now-vs-then-svg');
  for (const t of svg.querySelectorAll('title')) t.remove();
  const g = document.createElementNS('http://www.w3.org/2000/svg', 'g'); g.setAttribute('class', 'metric-row'); svg.appendChild(g); }"""


def review_controls(browser, bundle, main_sel):
    ok_all = True
    size, n, style, look, pad, title = (90, 60), 7, 'dumbbell', 'light', 0, True
    plans = [('a scroll range with zero rows', PLANT_A, '(a) zero drawn rows'),
             ('b fallback explanation removed', PLANT_B, '(b) populated input'),
             ('c fallback turned into a chart', PLANT_C, 'rows in the DOM' if RULE_C_RETIRED else '(c) selection')]
    for name, plant, expect in plans:
        ctx, page, _ = review_page(browser, False, bundle, size)
        cfg = review_config(n, size, style, look, pad, title)
        clean = review_render(page, cfg, True)
        want = main_sel[(False, look, size, n, title)]
        cp = review_rules(clean, n) + ([] if RULE_C_RETIRED or selection_of(clean) == want else [f'(c) selection {selection_of(clean)} != main {want}'])
        page.evaluate(plant)
        planted = page.evaluate(MEASURE)
        planted.update(page.evaluate(REVIEW_EXTRA))
        pp = review_rules(planted, n) + ([] if RULE_C_RETIRED or selection_of(planted) == want else [f'(c) selection {selection_of(planted)} != main {want}'])
        ok = not cp and any(expect in p for p in pp)
        ok_all = ok_all and ok
        print(f"REVIEW CONTROL {'PASS' if ok else 'FAIL'} ({name}): unplanted {len(cp)} problems {cp[:1]}; "
              f"planted -> {[p for p in pp if expect in p][:1] or pp[:2]}", flush=True)
        ctx.close()
    return ok_all


# The host subtree with every element's attributes in name order: re-applying a fitted title adds its title
# and data attributes after its style on an update, where the first mount added them before (measured at
# ff5bba6 and at the fix, arrow 640x360: the only difference between the first and last steps).
CANON_DOM = r"""() => { const walk = n => n.nodeType === 3 ? n.data : n.nodeType !== 1 ? '' :
  '<' + n.tagName + Array.from(n.attributes).map(a => ' ' + a.name + '=' + JSON.stringify(a.value)).sort().join('') + '>' +
  Array.from(n.childNodes).map(walk).join('') + '</' + n.tagName + '>';
  return walk(document.getElementById('host')); }"""


STEP1_REEXPECTED = []


def review_sequence(browser, bundle):
    """Finding 1 in place: fit (640x360) -> fallback (110x420) -> fit (640x360), tapered and arrow, 7 rows,
    padding 32, title on, both page modes. Every step passes the rules; the last equals the first in DOM."""
    bad = 0
    for quirks in (False, True):
        for style in ('tapered', 'arrow'):
            ctx, page, _ = review_page(browser, quirks, bundle, (640, 360))
            doms, notes = [], []
            for i, size in enumerate([(640, 360), (110, 420), (640, 360)]):
                page.set_viewport_size({'width': size[0], 'height': size[1]})
                m = review_render(page, review_config(7, size, style, 'light', 32, True), i == 0)
                probs = review_rules(m, 7)
                if i == 1:
                    # Padding yields first (the starvation rule keeps the largest padding without a scroll range),
                    # so here, where some padding fits, the title stays whole and some padding stays.
                    pad_top = page.evaluate("parseFloat(getComputedStyle(document.querySelector('#host .now-vs-then-scroll')).paddingTop)")
                    if m['titleState'] != 'full':
                        STEP1_REEXPECTED.append(f"{'quirks' if quirks else 'standards'} {style}: title {m['titleState']}")
                    if not (pad_top > 0 and m['titleState'] == STEP1_TITLE):
                        probs.append(f"padding did not yield first: padding-top {pad_top}px, title {m['titleState']}")
                doms.append(page.evaluate(CANON_DOM))
                notes.append(f"{size[0]}x{size[1]} {selection_of(m)}")
                if probs:
                    bad += 1
                    print(f"FAIL review sequence {'quirks' if quirks else 'standards'} {style} step {i} {size}: {probs[:3]}", flush=True)
            if [n.split()[1] for n in notes] != ['chart', 'fallback', 'chart']:
                bad += 1
                print(f"FAIL review sequence {'quirks' if quirks else 'standards'} {style}: steps {notes}, wanted chart, fallback, chart", flush=True)
            if doms[0] != doms[2]:
                bad += 1
                print(f"FAIL review sequence {'quirks' if quirks else 'standards'} {style}: the last fit differs from the first in DOM", flush=True)
            print(f"REVIEW SEQUENCE {'quirks' if quirks else 'standards'} {style}: {' -> '.join(notes)}; last == first DOM {doms[0] == doms[2]}", flush=True)
            ctx.close()
    return bad


SWEEP_WIDTHS = range(150, 262, 2)


def review_sweep(browser, bundle, main_bundle):
    """Rule (c) across the dumbbell's chart/fallback boundary, widths 150..260 px in 2 px steps, title on/off,
    both page modes: 40 depot rows in a 200 px tall tile (the rows scroll, so the scrollbar takes its width on
    main) and 7 rows in a 150 px tile (on main the title and caption alone make it scroll, where the fix
    yields that chrome: measured at ff5bba6, head plotted rows at 242..252 px where main showed the
    fallback). Selection must equal main's at every width. Returns (compared, disagreements, both)."""
    sel = {}
    for tag, bnd in (('head', bundle), ('main', main_bundle)):
        for quirks in (False, True):
            for n, H in ((40, 200), (7, 150)):
                ctx, page, _ = review_page(browser, quirks, bnd, (300, H))
                first = True
                for w in SWEEP_WIDTHS:
                    for title in (False, True):
                        page.set_viewport_size({'width': w, 'height': H})
                        m = review_render(page, review_config(n, (w, H), 'dumbbell', 'light', 0, title), first)
                        first = False
                        sel[(tag, quirks, n, H, w, title)] = selection_of(m)
                ctx.close()
    keys = [k[1:] for k in sel if k[0] == 'head']
    bad = [k for k in keys if sel[('head',) + k] != sel[('main',) + k]]
    both = Counter(sel[('main',) + k] for k in keys)
    for k in bad[:10]:
        print(f"FAIL review sweep {'quirks' if k[0] else 'standards'} rows {k[1]} {k[3]}x{k[2]} title {k[4]}: head {sel[('head',) + k]}, main {sel[('main',) + k]}", flush=True)
    return len(keys), len(bad), dict(both)


def review_matrix(pw, bundle, dump=None):
    """Returns (renders, failing, fail lines, control ok)."""
    import hashlib
    main_bundle = build_main_archive()
    b = launch(pw, False)
    main_sel = review_main_selection(b, main_bundle)
    controls_ok = review_controls(b, bundle, main_sel)
    total = bad = 0
    fails = []
    counts = Counter()
    doms = {}
    for quirks in (False, True):
        mode = 'quirks' if quirks else 'standards'
        for look in LOOKS:
            for size in REVIEW_SIZES:
                ctx, page, errors = review_page(b, quirks, bundle, size)
                first = True
                for n, style, pad, title in review_cases():
                    m = review_render(page, review_config(n, size, style, look, pad, title), first)
                    first = False
                    total += 1
                    probs = review_rules(m, n)
                    sel = selection_of(m)
                    counts[sel] += 1
                    if m['rowScroll']:
                        counts['row scrollbar'] += 1
                    if style == 'dumbbell' and pad == 0:
                        want = main_sel[(quirks, look, size, n, title)]
                        counts['dumbbell-default compared'] += 1
                        if sel != want:
                            if RULE_C_RETIRED:
                                counts['rule (c) retired (desk5b), not judged'] += 1
                            else:
                                probs.append(f'(c) selection {sel} != main {want}')
                    if dump is not None:
                        doms[f'{mode} {look} {size[0]}x{size[1]} n{n} {style} pad{pad} title{title}'] = \
                            hashlib.sha256(page.evaluate("document.getElementById('host').outerHTML").encode()).hexdigest()
                    if probs:
                        bad += 1
                        for p in probs:
                            counts['rule ' + p.split(')')[0] + ')' if p.startswith('(') else 'MEASURE ' + p.split(':')[0][:40]] += 1
                        fails.append(f'{mode} {look} {size[0]}x{size[1]} rows {n} {style} pad {pad} title {title}: {probs[:3]}')
                if errors:
                    bad += 1
                    fails.append(f'{mode} {look} {size}: page errors {errors[:2]}')
                ctx.close()
    seq_bad = review_sequence(b, bundle)
    swept, sweep_bad, sweep_main = review_sweep(b, bundle, main_bundle)
    print(f'REVIEW SWEEP rule (c) at the boundary: {swept} dumbbell renders compared with main {sweep_main}; {sweep_bad} disagree'
          + (' (rule (c) retired for the Dumbbell, ruling desk5b: counted, not judged)' if RULE_C_RETIRED else ''), flush=True)
    print(f'REVIEW SEQUENCE step 1 re-expected to title {STEP1_TITLE!r} (ruling desk5b): {len(STEP1_REEXPECTED)} of 4 step-1 renders '
          f'are not the old \'full\' {STEP1_REEXPECTED}', flush=True)
    if not RULE_C_RETIRED:
        seq_bad += sweep_bad
    b.close()
    if dump is not None:
        Path(dump).write_text(json.dumps(doms, indent=0))
    print('REVIEW COUNTS', dict(counts), flush=True)
    return total, bad + seq_bad, fails, controls_ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bundle', default=str(OUT_ROOT / 'bundle' / 'visual.js'))
    ap.add_argument('--json', default='')
    ap.add_argument('result', nargs='?', default='')  # mutlib passes a result path; unused here
    args = ap.parse_args()
    bundle = Path(args.bundle)
    if not bundle.exists():
        sys.exit(f'missing bundle {bundle}: run node tests/build.cjs first')
    # NVT_ONLY=review runs only the review matrix (mutation runs); default runs everything.
    only = os.environ.get('NVT_ONLY', '')
    if only == 'review':
        with sync_playwright() as pw:
            rtotal, rbad, rfails, rctl = review_matrix(pw, bundle, os.environ.get('NVT_DOM_DUMP'))
        for f in rfails[:20]:
            print('FAIL review', f)
        print(f'REVIEW MATRIX {rtotal} renders + sequence: {rbad} failing; controls {"PASS" if rctl else "FAIL"}')
        print(f'{rtotal - rbad} passed, {rbad} failed')
        code = 0 if rctl and rbad == 0 else 1
        print(f'RESULT scrollbars review exit={code}', flush=True)
        sys.exit(code)
    total = bad = 0
    fails, records = [], []
    reached, scaled = Counter(), Counter()
    with sync_playwright() as pw:
        controls_ok = controls(pw, bundle)
        named_ok = named_cases(pw, bundle)
        rtotal, rbad, rfails, rctl = review_matrix(pw, bundle, os.environ.get('NVT_DOM_DUMP'))
        for f in rfails[:20]:
            print('FAIL review', f)
        print(f'REVIEW MATRIX {rtotal} renders + sequence: {rbad} failing; controls {"PASS" if rctl else "FAIL"}', flush=True)
        b = launch(pw, False)
        for quirks in (False, True):
            for view in VIEWS:
                # One page realm per view and mode; sizes and options re-run update() on it.
                ctx, page, errors = make_page(b, quirks, bundle)
                mode = page.evaluate('document.compatMode')
                mounted = False
                rowsets = [('7', ROWS)] + ([('40', ROWS40)] if view != 'setup' else [])
                for rkey, rows in rowsets:
                    for (W, H) in SIZES:
                        for pad in PADS:
                            for title in (False, True):
                                if rkey == '40' and pad == 16:
                                    continue
                                m = render(page, config(view, W, H, pad, title, rows), mounted)
                                mounted = True
                                total += 1
                                if m['notEnough']:
                                    reached[view] += 1
                                if m['scale'] == 'scaled':
                                    scaled[view] += 1
                                records.append({'mode': mode, 'view': view, 'rows': rkey, 'size': f'{W}x{H}', 'pad': pad, 'title': title,
                                                'problems': m['problems'], 'titleState': m['titleState'], 'scale': m['scale'],
                                                'notEnough': m['notEnough'], 'rowScroll': m['rowScroll'], 'caption': m['caption']})
                                if m['problems']:
                                    bad += 1
                                    fails.append(f"{mode} {view} {W}x{H} rows {rkey} pad {pad} title {title}: {m['problems'][:3]}")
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
    # screen (dumbbell and at least one comet style), every chart view must reach one of the two
    # below-minimum outcomes, and both row-scrolling and non-scrolling renders must occur in every chart view.
    coverage_ok = reached['dumbbell'] > 0 and any(reached[v] > 0 for v in CHARTS[1:]) \
        and all(reached[v] + scaled[v] > 0 for v in CHARTS) \
        and all(any(r['view'] == v and r['rowScroll'] for r in records) and any(r['view'] == v and not r['rowScroll'] for r in records) for v in CHARTS)
    print('NOT-ENOUGH-SPACE renders per view', dict(reached), 'SCALED renders per view', dict(scaled),
          'coverage', 'PASS' if coverage_ok else 'FAIL')
    print('TITLE STATES', dict(Counter(r['titleState'] for r in records)), 'SCALE', dict(Counter(r['scale'] for r in records)),
          'CAPTION', dict(Counter(r['caption'] for r in records)))
    with_sb = sum(1 for r in records if r['rowScroll'] and not r['problems'])
    without_sb = sum(1 for r in records if not r['rowScroll'] and not r['problems'])
    print(f'GATE TOTALS {total} renders: {with_sb} clean with a row scrollbar, {without_sb} clean without, {bad} failing')
    print(f'SCROLLBARS {total - bad}/{total} renders: rows scroll only when they exceed the room, chrome never scrolls, '
          f'no horizontal or ancestor range, nothing half drawn; {bad} failing; controls {"PASS" if controls_ok else "FAIL"}; '
          f'named cases {"PASS" if named_ok else "FAIL"}')
    code = 0 if controls_ok and named_ok and coverage_ok and bad == 0 and total > 0 and rctl and rbad == 0 else 1
    print(f'RESULT scrollbars exit={code}', flush=True)
    sys.exit(code)


if __name__ == '__main__':
    main()
