#!/usr/bin/env python3
"""Keep report colours (K cases) and Show Background (B cases), with the head control (C00).

  node tests/build.cjs && python3 tests/keep_bg_tests.py [OUT.json]
  NVT_ONLY=K01,B01 python3 tests/keep_bg_tests.py        # a subset (used by keep_bg_mutations.sh)

codexTheme.keepReportColours (bool, default false): with Dark / Light / Neon forced, every ink site that goes
through the shared forced-mode guard paints an explicitly set colour as set (a conditional-formatting rule and a
static swatch arrive on the same metadata.objects field, so they cannot be told apart); an untouched default still
takes the mode ink; high contrast still wins.

background.show (bool, default true): off paints no fill. Border, corner brackets, glow, the edge-to-edge root and
right-click on empty space are unchanged. With the fill off, every mode resolves what sits on the bare page (text,
track, gridlines, rings, pills, direction text) exactly as Automatic does from the host palette (foreground judged
against background), never from the saved Background Colour or the Codex surface; track and gridlines are lifted
toward the palette ink until they separate from the page (B05). A forced mode keeps only its accents: direction
marks, corner brackets, neon glow (B01). Keep report colours also keeps a report-set Track Color (K04).

C00 builds $KB_BASE_REF (default d8742a2, the head this work started from) in a temporary worktree under
$NVT_OUT/kb-base (removed afterwards) unless that bundle already exists, and requires DOM, PNG and host receipts
identical to it with the properties absent, show true, a stale keepReportColours (false or true: withdrawn in
e2a41a1, owner ruling 2026-11-21, so ignored), and both; with Dark / Neon / Light forced an explicitly set colour
draws as set since e2a41a1, so those cases are compared with the head's own absent render and must differ from base.
C00 also switches Show Background off and requires differences (teeth).
Each case prints `PASS Xnn` or `FAIL Xnn <reason>`; the last line is `N passed, M failed`; exit 1 on failure.
"""
import itertools
import json
import re
import os
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402
import legacy_deltas  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FIX = render.load_fixtures()
STRINGS = json.loads((REPO / 'stringResources' / 'en-US' / 'resources.resjson').read_text())
OUT = render.OUT_ROOT
BUNDLE = OUT / 'bundle' / 'visual.js'
BASE_REF = os.environ.get('KB_BASE_REF', 'd8742a2')
ONLY = {x for x in os.environ.get('NVT_ONLY', '').split(',') if x}

MARKS = {
    'dumbbell': {},
    'tapered': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'tapered'}},
    'arrow': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'arrow'}},
    'trail': {'comparisonSettings': {'markStyle': 'comet', 'cometStyle': 'trail'}},
}
FORCED = {'dark': {'mode': 'dark'}, 'neon': {'mode': 'dark', 'neon': True}, 'light': {'mode': 'light'}}
COLOURS = ['Green', 'Orange', 'Red', '#008000', '#D13438', '#FFA500']
CANON = {'Green': 'rgb(0, 128, 0)', 'Orange': 'rgb(255, 165, 0)', 'Red': 'rgb(255, 0, 0)',
         '#008000': 'rgb(0, 128, 0)', '#D13438': 'rgb(209, 52, 56)', '#FFA500': 'rgb(255, 165, 0)'}
TITLE = {'titleSettings': {'showTitle': True, 'titleText': 'Revenue by region'}}
SIZE = render.VIEWPORTS['wide']
ROWS = FIX['normal']


def solid(c):
    return {'solid': {'color': c}}


# Every forcedInk / isFxResolved call site in src (outside src/shared), grouped three to a render so each render
# can attribute a painted colour to one site (no two sites in a render share a canonical colour).
#   card: the property is delivered on metadata.objects (static swatch and selector-less rule look the same there).
#   instance: delivered on categories[0].objects[i] (the wildcard-selector rule path of Positive and Now Value).
GROUPS = {
    'ink-a': [('category', 'card', 'labelSettings', 'categoryColor'),
              ('now value', 'card', 'labelSettings', 'valueColor'),
              ('then value', 'card', 'labelSettings', 'thenColor')],
    'ink-b': [('badge', 'card', 'labelSettings', 'badgeColor'),
              ('endpoint label', 'card', 'labelSettings', 'endpointLabelColor'),
              ('title', 'card', 'titleSettings', 'titleColor')],
    'direction': [('positive', 'card', 'comparisonSettings', 'positiveColor'),
                  ('negative', 'card', 'comparisonSettings', 'negativeColor'),
                  ('neutral', 'card', 'comparisonSettings', 'neutralColor')],
    'instance': [('positive rule', 'instance', 'comparisonSettings', 'positiveColor'),
                 ('now value rule', 'instance', 'labelSettings', 'valueColor')],
}


def rounds(n_sites):
    """Six rounds; site j sees every colour once; no canonical colour twice in one round."""
    idx = list(range(6))
    perms = [list(idx)]
    for _ in range(1, n_sites):
        for p in itertools.permutations(idx):
            if all(CANON[COLOURS[p[r]]] not in {CANON[COLOURS[q[r]]] for q in perms} for r in idx):
                perms.append(list(p))
                break
        else:
            raise RuntimeError('no round assignment')
    return [[COLOURS[perms[j][r]] for j in range(n_sites)] for r in idx]


def group_objects(group, colours):
    card, inst = dict(TITLE), {}
    for (site, where, obj, prop), c in zip(GROUPS[group], colours):
        target = card if where == 'card' else inst
        target = render.deep_merge(target, {obj: {prop: solid(c)}})
        if where == 'card':
            card = target
        else:
            inst = target
    return card, inst


INKS = """() => {
  const root = document.getElementById('host');
  const out = [];
  for (const t of root.querySelectorAll('svg text')) {
    if (!t.textContent.trim() || t.closest('defs')) continue;
    out.push(getComputedStyle(t).fill);
  }
  const title = root.querySelector('.now-vs-then-title');
  if (title && title.style.display !== 'none' && title.textContent.trim()) out.push(getComputedStyle(title).color);
  return out;
}"""

PROBE = """() => {
  const root = document.getElementById('host');
  const sc = root.querySelector('.now-vs-then-scroll');
  const rr = root.getBoundingClientRect(), sr = sc.getBoundingClientRect();
  const rcs = getComputedStyle(root), scs = getComputedStyle(sc);
  const firstText = Array.from(root.querySelectorAll('svg g.metric-row text')).find(t => t.textContent.trim());
  return { bg: scs.backgroundColor, rootPadding: rcs.padding, rootMargin: rcs.margin,
           root: [rr.left, rr.top, rr.width, rr.height], sc: [sr.left, sr.top, sr.width, sr.height],
           border: [scs.borderTopWidth, scs.borderTopStyle, scs.borderTopColor],
           category: firstText ? getComputedStyle(firstText).fill : null };
}"""

RIGHT_CLICK = """([x, y]) => {
  const el = document.elementFromPoint(x, y);
  el.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 2 }));
  const r = NVT.instances.host.receipts;
  return { tag: el.tagName.toLowerCase() + (el.className && el.className.baseVal === undefined ? '.' + el.className : ''), menus: r.contextMenus.slice() };
}"""

RECEIPTS = """() => { const r = NVT.instances.host.receipts;
  return { failed: r.failed, started: r.started, finished: r.finished, selectCalls: r.selectCalls, tooltipShows: r.tooltipShows,
           contextMenus: r.contextMenus, persistCalls: r.persistCalls }; }"""


class Failure(Exception):
    pass


def check(cond, message):
    if not cond:
        raise Failure(message)


class Rig:
    """One browser context per bundle; every mount reloads the page and the bundle, so module state (the comet
    gradient-id counter counts Visual instances) starts fresh and a mount never depends on the mounts before it."""

    def __init__(self, browser, bundle):
        self.bundle = bundle
        self.context, self.page, self.errors = render.make_page(browser, SIZE[0], SIZE[1], bundle)

    def mount(self, objects, theme='light', instance=None, palette_fg=None, rows=None):
        cfg = render.deep_merge({'width': SIZE[0], 'height': SIZE[1], 'rows': rows or ROWS, 'objects': objects,
                                 'strings': STRINGS}, render.THEMES[theme])
        if instance:
            cfg['instanceObjects'] = instance if isinstance(instance, list) else [instance for _ in (rows or ROWS)]
        if palette_fg:
            cfg['paletteForeground'] = palette_fg
        self.page.goto('about:blank')  # a new document realm: no global from the previous mount survives
        self.page.set_content(render.DOCTYPE + '<html><head></head><body style="margin:0"></body></html>')
        for script in (self.bundle, HERE / 'host.js', HERE / 'normalize.js'):
            self.page.add_script_tag(path=str(script))
        self.page.evaluate('c => NVT.mountVisual(c)', cfg)
        self.page.evaluate('NVT.settle()')
        check(not self.errors, f'page errors: {self.errors[:2]}')

    def inks(self):
        return self.page.evaluate(INKS)

    def dom(self):
        return self.page.evaluate('nvtSerialize()')

    def png(self):
        return self.page.screenshot()

    def close(self):
        self.context.close()


def count(inks, colour):
    return sum(1 for i in inks if i == CANON[colour])


def build_base():
    bundle = OUT / 'kb-base' / 'bundle' / 'visual.js'
    stamp = OUT / 'kb-base' / 'ref.txt'
    if bundle.exists() and stamp.exists() and stamp.read_text().strip() == BASE_REF:
        return bundle
    wt = OUT / 'wt-kb-base'
    subprocess.run(['git', 'worktree', 'remove', '--force', str(wt)], cwd=REPO, capture_output=True)
    shutil.rmtree(wt, ignore_errors=True)
    subprocess.run(['git', 'worktree', 'add', '--detach', str(wt), BASE_REF], cwd=REPO, check=True, capture_output=True)
    try:
        (wt / 'node_modules').symlink_to(REPO / 'node_modules')
        env = dict(os.environ, NVT_OUT=str(OUT / 'kb-base'))
        subprocess.run(['node', str(wt / 'tests' / 'build.cjs')], cwd=wt, env=env, check=True, capture_output=True)
        stamp.write_text(BASE_REF)
    finally:
        (wt / 'node_modules').unlink(missing_ok=True)
        subprocess.run(['git', 'worktree', 'remove', '--force', str(wt)], cwd=REPO, capture_output=True)
    return bundle


CASES = []


def case(cid, title):
    def wrap(fn):
        CASES.append((cid, title, fn))
        return fn
    return wrap


# ─── C00: the control against the head this work started from ──────────────────────────────────────────────────────
LOOKS = {'auto-light': ('light', {}), 'auto-dark': ('dark', {}), 'dark': ('light', FORCED['dark']),
         'neon': ('light', FORCED['neon']), 'light': ('dark', FORCED['light']), 'hc': ('hc', {})}
COLOUR_SETS = {
    'none': {},
    'set': {'labelSettings': {'categoryColor': solid('Green'), 'valueColor': solid('#D13438'), 'thenColor': solid('Orange'),
                              'badgeColor': solid('#FFA500'), 'endpointLabelColor': solid('Red')},
            'comparisonSettings': {'positiveColor': solid('#008000')},
            'titleSettings': {'titleColor': solid('Red')},
            'background': {'backgroundColor': solid('#123456'), 'transparency': 0},
            'visualBorder': {'show': True}},
}
# Keep report colours was withdrawn (e2a41a1; owner, Neil 2026-11-21: "Keep report colours wasn't what the setting
# was before we started this work. It was simply what colours to apply the neon highlights."). A value saved by a
# branch build is now ignored, so a stale keepReportColours, false or true, must leave the render identical
# (re-expected as pbiHeatmapMatrix 18f43ba did): 'keep-true' moved from the teeth into the variants.
VARIANTS = {'absent': {}, 'keep-false': {'codexTheme': {'keepReportColours': False}},
            'show-true': {'background': {'show': True}},
            'both': {'codexTheme': {'keepReportColours': False}, 'background': {'show': True}},
            'stale-keep-true': {'codexTheme': {'keepReportColours': True}}}
# Teeth: the same comparison with Show Background switched the other way must find differences.
NEGATIVE = {'show-false': {'background': {'show': False}}}
# Registered move (e2a41a1, same ruling): with Dark / Neon / Light forced, an explicitly set colour draws as set,
# where the base guarded it. Those renders are compared with the head's own 'absent' render (DOM + PNG; host calls
# still against the base), and at least one must differ from the base, so the control can see the ruling.
FORCED_LOOKS = ('dark', 'neon', 'light')
# Coordinator ruling 2026-11-23 (round 3, item 3): d130f59 prints an equal row's change unsigned ("0.0%", the base
# printed "+0.0%"). 'normal' carries an equal row (East 1320/1320), so its renders are compared with the head's own
# 'absent' render (DOM + PNG; host calls still against the base); 'bands' has no equal row and keeps the base.
EQUAL_ROW_FIXTURES = ('normal', 'sort', 'downgood', 'negequal', 'longlabels')


def interact(rig):
    """Host calls: right-click on empty space (top-left corner), then a click on the first row."""
    rig.page.evaluate(RIGHT_CLICK, [3, 3])
    rig.page.evaluate("() => { const g = document.querySelector('#host g.metric-row rect'); if (g) g.dispatchEvent(new MouseEvent('click', {bubbles: true})); }")
    return rig.page.evaluate(RECEIPTS)


@case('C00', 'CONTROL: properties absent / stale keepReportColours / show true / both = the head, DOM + PNG + host calls')
def c00(browser):
    base = Rig(browser, build_base())
    cur = Rig(browser, BUNDLE)
    n, bad, rewritten, minus = 0, [], 0, 0
    neg = {k: 0 for k in NEGATIVE}
    moved, moved_n, own_n = 0, 0, 0
    reg = {name: [0, 0, 0] for name in legacy_deltas.C00_CASE_DELTAS}  # cases, differed unmasked, plants flagged
    reg_bad = []
    try:
        for fx in ('normal', 'bands'):
            for mark, mobj in MARKS.items():
                for look, (theme, codex) in LOOKS.items():
                    for cs, cobj in COLOUR_SETS.items():
                        objs = render.deep_merge(render.deep_merge(mobj, cobj), {'codexTheme': codex} if codex else {})
                        base.mount(objs, theme, rows=FIX[fx])
                        want = (base.dom(), base.png(), interact(base))
                        head_png = None
                        is_moved = look in FORCED_LOOKS and cs == 'set'
                        own_row = fx in EQUAL_ROW_FIXTURES
                        head_ref = None
                        for v, vobj in VARIANTS.items():
                            o = render.deep_merge(objs, vobj)
                            cur.mount(o, theme, rows=FIX[fx])
                            # registered legacy deltas are rewritten on the head DOM only (tests/legacy_deltas.py)
                            dom, k = legacy_deltas.apply(cur.dom())
                            rewritten += 1 if k else 0
                            png = cur.png()
                            w = want
                            if '\u2212' in dom and mark != 'dumbbell':
                                # Desktop round 1 item 1 (comet only): negatives use U+2212; the base predates it.
                                # DOM read back with '-'; PNG (glyphs differ) against the head's first variant.
                                dom = dom.replace('\u2212', '-')
                                head_png = head_png or png
                                w = (want[0], head_png, want[2])
                                minus += 1
                            got = (dom, png, interact(cur))
                            want_v = w
                            if is_moved or own_row:
                                if head_ref is None:  # the 'absent' variant: the head's own reference
                                    head_ref = got
                                    own_n += 1 if own_row else 0
                                    if is_moved:
                                        moved_n += 1
                                        moved += 1 if got[:2] != w[:2] else 0
                                want_v = (head_ref[0], head_ref[1], w[2])
                            names = legacy_deltas.c00_registered((fx, mark, look, cs, v))
                            if names:
                                # registered C00 case delta: only the named attribute on the named lines may move
                                raw_differs = got[0] != want_v[0]
                                head_m, hits = legacy_deltas.c00_mask(got[0], names)
                                base_m, _ = legacy_deltas.c00_mask(want_v[0], names)
                                # plant: the same case with one more attribute moved on a masked line must be flagged
                                plant = re.sub(r'(class="[^"]*nvt-pill-text[^"]*"[^\n]*?) x="', r'\1 x="9', got[0], count=1)
                                plant_m, _ = legacy_deltas.c00_mask(plant, names)
                                for name in names:
                                    reg[name][0] += 1
                                    reg[name][1] += 1 if raw_differs else 0
                                    reg[name][2] += 1 if (plant != got[0] and plant_m != base_m) else 0
                                if not raw_differs or not hits:
                                    reg_bad.append(f'{fx}/{mark}/{look}/{cs}/{v}: registered but identical')
                                got = (head_m, got[1], got[2])
                                want_v = (base_m, want_v[1], want_v[2])
                            n += 1
                            what = [k for k, a, b in zip(('dom', 'png', 'host'), want_v, got) if a != b]
                            if what:
                                bad.append(f'{fx}/{mark}/{look}/{cs}/{v}: {"+".join(what)}')
                        for v, vobj in NEGATIVE.items():
                            cur.mount(render.deep_merge(objs, vobj), theme, rows=FIX[fx])
                            if (legacy_deltas.apply(cur.dom())[0].replace('\u2212', '-'), cur.png()) != want[:2]:
                                neg[v] += 1
    finally:
        base.close()
        cur.close()
    print(f'  C00 {n - len(bad)}/{n} identical to {BASE_REF} (2 fixtures x 4 marks x 6 looks x 2 colour sets x {len(VARIANTS)} variants); '
          f'registered deltas {list(legacy_deltas.DELTAS)} applied in {rewritten}/{n}; comet renders with U+2212 read back: {minus}')
    print(f'  C00 teeth (must be > 0): {neg} of {n // len(VARIANTS)} cases differ from {BASE_REF} with the properties switched')
    print(f'  C00 registered move (e2a41a1, set colours drawn as set under a forced mode): {moved} of {moved_n} forced/set '
          f'cases differ from {BASE_REF}; their variants are compared with the head\'s absent render')
    print(f'  C00 equal-row fixtures (d130f59 unsigned zero change): {own_n} cases compared with the head\'s own absent '
          f'render (DOM + PNG; host calls against {BASE_REF})')
    for name, (c, d, p) in reg.items():
        print(f'  C00 registered case delta {name!r} ({legacy_deltas.C00_CASE_DELTAS[name][2]} '
              f'{legacy_deltas.C00_CASE_DELTAS[name][3]} only): {c} cases, {d} differ unmasked, '
              f'plant (one more attribute moved) flagged in {p}/{c}')
    check(not bad, f'{len(bad)} differ: {bad[:6]}')
    check(not reg_bad, f'{reg_bad[:6]}')
    check(all(c == len(legacy_deltas.C00_CASE_DELTAS[name][1]) and p == c for name, (c, d, p) in reg.items()),
          f'a registered C00 case delta was not exercised in full or its plant passed: {reg}')
    check(all(neg.values()), f'a switched property changed nothing anywhere (the control cannot see it): {neg}')
    check(moved > 0, f'no forced/set case differs from {BASE_REF}: the control cannot see the e2a41a1 ruling')


# ─── K: Keep report colours ────────────────────────────────────────────────────────────────────────────────────────
def site_counts(rig, group, colours, codex, keep, mark):
    card, inst = group_objects(group, colours)
    objs = render.deep_merge(render.deep_merge(MARKS[mark], card),
                             {'codexTheme': dict(codex, **({'keepReportColours': keep} if keep is not None else {}))} if codex else {})
    rig.mount(objs, 'light', instance=inst or None)
    inks = rig.inks()
    return [count(inks, c) for c in colours]


# Desk round 12 (owner rule 2026-11-23, superseding the 2026-11-21 "set colours drawn as set" ruling for TEXT): under a
# forced mode a set text colour is kept only while it reads (4.5:1) on its surface; a direction colour that does not
# read keeps its hue at a lighter/darker shade; a conditional-formatting rule on a row (instance) is data, as set.
# Forced surfaces (measured, desk12_cases.py): Dark / Neon #0d0d24, Light #ffffff.
FORCED_SURFACE = {'dark': [13, 13, 36], 'neon': [13, 13, 36], 'light': [255, 255, 255]}


@case('K01', 'Set text colours under Dark, Neon, Light: a stale Keep report colours changes nothing; a colour that reads (>= 5.5:1 on the card) is kept, a rule on a row is kept, one that does not read may be replaced')
def k01(browser):
    rig = Rig(browser, BUNDLE)
    n, bad, replaced_off, n_off, idle = 0, [], 0, 0, []
    per_site = {}
    try:
        for group, sites in GROUPS.items():
            for colours in rounds(len(sites)):
                for mark in MARKS:
                    auto = site_counts(rig, group, colours, None, None, mark)
                    for j, (site, *_rest) in enumerate(sites):
                        if auto[j] == 0:
                            idle.append((site, mark))
                    for mname, codex in FORCED.items():
                        on = site_counts(rig, group, colours, codex, True, mark)
                        off = site_counts(rig, group, colours, codex, None, mark)
                        for j, (site, where, *_rest) in enumerate(sites):
                            if auto[j] == 0:
                                continue  # this mark draws no text for this site (listed below)
                            n += 1
                            n_off += 1
                            key = f'{site}'
                            per_site.setdefault(key, [0, 0, 0])
                            per_site[key][0] += 1
                            if off[j] < auto[j]:
                                replaced_off += 1
                                per_site[key][1] += 1
                            reads = ratio(rgba(CANON[colours[j]])[0], FORCED_SURFACE[mname]) >= 5.5
                            if on[j] != off[j]:
                                per_site[key][2] += 1
                                bad.append(f'{site} {mname} {mark} {colours[j]}: stale keep {on[j]} absent {off[j]}')
                            elif (where == 'instance' or reads) and off[j] != auto[j]:
                                per_site[key][2] += 1
                                bad.append(f'{site} {mname} {mark} {colours[j]} (reads or rule): {off[j]} auto {auto[j]}')
    finally:
        rig.close()
    for site, (tot, off_rep, on_bad) in per_site.items():
        print(f'  K01 {site}: {tot} site-renders; the guard replaced the set colour in {off_rep}; wrong in {on_bad}')
    print(f'  K01 forced guard: {replaced_off}/{n_off} site-renders paint fewer texts in the set colour than Automatic')
    idle_pairs = sorted(set(idle))
    if idle_pairs:
        print(f'  K01 not drawn as text in that mark (skipped, Automatic paints 0): {idle_pairs}')
    vacuous = [site for g in GROUPS.values() for site, *_r in g if all((site, m) in idle_pairs for m in MARKS)]
    check(not vacuous, f'site paints no text in its colour in any mark, even in Automatic (vacuous): {vacuous}')
    check(replaced_off, 'no set colour was ever replaced (the guard would be untested)')
    check(not bad, f'{len(bad)}/{n} site-renders wrong: {bad[:6]}')


@case('K02', 'The owner case, Value Color Green / Orange / Red (names) on Dark: Orange and Red read and stay; Green (3.7:1) takes the ink; a stale toggle changes nothing')
def k02(browser):
    # Bold text starting with a digit = the Now values. Since d130f59 a zero change prints unsigned ("0%"), so the
    # variance badge of the equal row also starts with a digit; it ends in "%" and is excluded (default formats
    # here: no Now value ends in "%").
    rig = Rig(browser, BUNDLE)
    try:
        got = {}
        for keep in (None, True):
            for c in ('Green', 'Orange', 'Red'):
                cx = {'mode': 'dark', **({'keepReportColours': True} if keep else {})}
                rig.mount({'labelSettings': {'valueColor': solid(c)}, 'codexTheme': cx})
                got[(keep, c)] = rig.page.evaluate("() => Array.from(document.querySelectorAll('#host g.metric-row text')).filter(t => /^[0-9]/.test(t.textContent.trim()) && !/%$/.test(t.textContent.trim()) && t.getAttribute('font-weight') === '700').map(t => getComputedStyle(t).fill)")
    finally:
        rig.close()
    bad = []
    for c in ('Green', 'Orange', 'Red'):
        print(f'  K02 {c}: off {sorted(set(got[(None, c)]))} on {sorted(set(got[(True, c)]))}')
        reads = ratio(rgba(CANON[c])[0], FORCED_SURFACE['dark']) >= 4.5
        inks = set(got[(None, c)])
        if not inks or got[(True, c)] != got[(None, c)] or (reads and inks != {CANON[c]}) \
                or any(ratio(rgba(x)[0], FORCED_SURFACE['dark']) < 4.5 for x in inks):
            bad.append(f'{c} (reads {reads}): {sorted(inks)}')
    check(not bad, f'Now value on Dark: {bad}')


# The mode's track token (src/shared/designTokens.ts SURFACE_TOKENS[theme].track): an untouched Track Color (the D-16
# sentinel #1c1c3a) under a forced mode must paint this, never the sentinel. Dark's token IS the sentinel, so only
# forced Light can tell a sentinel leak from the token (MK3-track-keep-takes-sentinel).
TRACK_TOKEN = {'dark': 'rgb(28, 28, 58)', 'neon': 'rgb(28, 28, 58)', 'light': 'rgb(226, 228, 239)'}


@case('K03', 'Untouched defaults under Dark / Neon / Light take the mode ink: every text >= 4.5:1 on the forced surface; an untouched track takes the mode token; high contrast wins')
def k03(browser):
    # Re-expected for the withdrawn Keep report colours (e2a41a1; owner ruling 2026-11-21), as pbiHeatmapMatrix 18f43ba
    # did: the toggle is gone, so K03 no longer compares it on and off (C00 covers a stale saved value). What is left of
    # its job is the untouched-default half of the guard: with no colour set, a forced mode must still give every text
    # the mode's ink (guardInk's isDefault path through forcedInk), so nothing reads dark on dark or light on light.
    # Forced Dark / Neon sit on a light page and Light on a dark page, so a default painted as the page would give it
    # fails. High contrast still wins over a forced mode with colours set.
    rig = Rig(browser, BUNDLE)
    n, bad, lows, lowest, tracks_seen = 0, [], [], [], {}
    try:
        for mark in MARKS:
            for mname, codex in FORCED.items():
                page = 'dark' if mname == 'light' else 'light'
                rig.mount(render.deep_merge(render.deep_merge(MARKS[mark], TITLE), {'codexTheme': codex}), page)
                g = rig.page.evaluate(GATHER)
                tracks = rig.page.evaluate(TRACKS_JS)
                if tracks:
                    tracks_seen[mname] = tracks_seen.get(mname, 0) + 1
                    if set(tracks) != {TRACK_TOKEN[mname]}:
                        bad.append(f'{mark} {mname}: untouched track {sorted(set(tracks))} want the mode token {TRACK_TOKEN[mname]}')
                (r, gr, bl), alpha = rgba(g['bg'])
                n += 1
                if alpha < 1:
                    bad.append(f'{mark} {mname}: forced surface not opaque {g["bg"]} (test would be vacuous)')
                    continue
                texts = contrast_report(g, '#%02x%02x%02x' % (round(r), round(gr), round(bl)))[0]
                if not texts:
                    bad.append(f'{mark} {mname}: no text measured (vacuous)')
                    continue
                low = min(texts)
                lows.append(round(low[0], 2))
                lowest.append(f'{mark} {mname}: {low[1]!r} {low[2]} at {low[0]:.2f}:1')
                if mark == 'arrow':
                    pills = [t for t in texts if re.fullmatch(r'[+\u2212]?[0-9.,]+%', t[1] or '')]
                    if pills:
                        p = min(pills)
                        print(f'  K03 arrow {mname}: lowest change-pill text {p[1]!r} {p[2]} at {p[0]:.2f}:1')
                if low[0] < 4.5:
                    bad.append(f'{mark} {mname} on a {page} page: {low[1]!r} {low[2]} at {low[0]:.2f}:1 on {g["bg"]}')
            rig.mount(render.deep_merge(render.deep_merge(MARKS[mark], COLOUR_SETS['set']), {'codexTheme': {'mode': 'dark'}}), 'hc')
            inks = set(rig.inks())
            n += 1
            if inks != {'rgb(255, 255, 255)'}:
                bad.append(f'hc {mark}: {inks}')
    finally:
        rig.close()
    print(f'  K03 marks drawing an untouched track, per forced mode: {tracks_seen}')
    check(tracks_seen.get('light'), 'no mark drew a track under forced Light (the token check would be vacuous)')
    print(f'  K03 {n - len(bad)}/{n} hold; lowest text contrast per forced render: {lows}; lowest overall: {min(lowest, key=lambda t: float(t.rsplit(" at ", 1)[1][:-2])) if lowest else None}')
    check(not bad, f'{bad[:6]}')


# Track colours that fail the forced guard (< 1.3:1 against that mode's surface), so the guard replaces them today.
LOW_TRACK = {'dark': ['#141432', '#16163a'], 'neon': ['#141432', '#16163a'], 'light': ['#f2f2f2', '#fafafa']}
TRACKS_JS = """() => Array.from(document.querySelectorAll('#host g.metric-row rect')).filter(r => {
  const cls = r.getAttribute('class') || ''; const cs = getComputedStyle(r);
  return /nvt-track/.test(cls) || (!cls && cs.opacity === '1' && /^rgb\\(/.test(cs.fill)); }).map(r => getComputedStyle(r).fill)"""


@case('K04', 'Keep report colours on: a Track Color set by the report is kept verbatim in Dark, Neon, Light (toggle off: the guard replaces it)')
def k04(browser):
    rig = Rig(browser, BUNDLE)
    n, bad, replaced_off, lines = 0, [], 0, []
    try:
        for mark in MARKS:
            for mname, codex in FORCED.items():
                for colour in LOW_TRACK[mname]:
                    want = 'rgb({}, {}, {})'.format(*hex_rgb(colour))
                    got = {}
                    for keep in (None, True, False):
                        cx = dict(codex, **({'keepReportColours': keep} if keep is not None else {}))
                        rig.mount(render.deep_merge(MARKS[mark], {'styleSettings': {'trackColor': solid(colour)}, 'codexTheme': cx}))
                        got[keep] = rig.page.evaluate(TRACKS_JS)
                    if not got[True]:
                        continue  # this mark draws no track
                    n += 1
                    if set(got[None]) != {want}:
                        replaced_off += 1
                    if got[False] != got[None]:
                        bad.append(f'{mark} {mname} {colour}: keep false {sorted(set(got[False]))} != absent {sorted(set(got[None]))}')
                    if set(got[True]) != {want}:
                        bad.append(f'{mark} {mname} {colour}: on {sorted(set(got[True]))} want {want}')
                    lines.append(f'{mark} {mname} {colour}: off {sorted(set(got[None]))} on {sorted(set(got[True]))}')
    finally:
        rig.close()
    for line in lines[::6]:
        print('  K04', line)
    print(f'  K04 keep OFF: guard replaced the set track in {replaced_off}/{n}; keep ON wrong in {len([b for b in bad if ": on " in b])}/{n}')
    check(n > 0, 'no mark drew a track (vacuous)')
    check(not bad, f'{len(bad)}/{n}: {bad[:6]}')


# ─── B: Show Background ────────────────────────────────────────────────────────────────────────────────────────────
TRANSPARENT = ('rgba(0, 0, 0, 0)', 'transparent')


def lines_differing(a, b):
    la, lb = a.splitlines(), b.splitlines()
    if len(la) != len(lb):
        return None
    return [(x, y) for x, y in zip(la, lb) if x != y]


def only_chrome_colour(x, y):
    """A track rect or a gridline whose only difference is its fill / stroke colour."""
    import re
    if not (('axis-gridline' in x) or ('<rect' in x and ('nvt-track' in x or 'class=' not in x))):
        return False
    strip = lambda s: re.sub(r'(fill|stroke)="[^"]+"', r'\1="X"', s)  # noqa: E731
    return strip(x) == strip(y)


def only_scroll_bg(diff):
    """True when every differing line is the scroll container and differs only in its background-color."""
    import re
    for x, y in diff:
        if 'now-vs-then-scroll' not in x:
            return False
        strip = lambda s: re.sub(r'background-color: [^;]+;', 'background-color: X;', s)  # noqa: E731
        if strip(x) != strip(y):
            return False
    return True


# Pages for the fill-off cases: the light page the owner's sheet showed the failure on, and a dark page. The host
# palette background is the page colour (host.js), the foreground is the report theme's text colour.
PAGES = {'page-light': ('#e8f0e0', '#14141f'), 'page-dark': ('#101020', '#ffffff')}
for _name, (_bg, _fg) in PAGES.items():
    render.THEMES[_name] = {'pageBackground': _bg}
MODES = {'auto': {}, **FORCED}
SHOWN = {'axisSettings': {'showAxisTitles': True, 'showAxisGridlines': True}, 'cardSignature': {'show': True}}

# Everything painted, by role, in document order. Text: every glyph run (a tspan with its own text, else the text).
# Fills: solid-filled shapes, for the backdrop under a text. Track: comet `nvt-track`, or the dumbbell's unclassed
# opaque rect in a row. Ring: a circle with a solid fill and a stroke (the hollow Then ring). Marks: the direction
# marks and the card signature (the accents a forced mode keeps).
GATHER = """() => {
  const root = document.getElementById('host');
  const box = e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const eff = e => { let o = 1; for (let p = e; p && p !== root; p = p.parentElement) o *= parseFloat(getComputedStyle(p).opacity); return o; };
  const solid = c => /^rgba?\\(/.test(c) && !/,\\s*0\\)$/.test(c);
  const out = { texts: [], fills: [], grid: [], tracks: [], rings: [], pills: [], marks: [] };
  let i = 0;
  for (const e of root.querySelectorAll('svg *')) {
    i++;
    if (e.closest('defs')) { if (e.tagName === 'stop') out.marks.push(['stop', getComputedStyle(e).stopColor]); continue; }
    const cs = getComputedStyle(e), tag = e.tagName, cls = e.getAttribute('class') || '';
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    const op = eff(e), inRow = !!e.parentElement.closest('g.metric-row');
    if (tag === 'text' || tag === 'tspan') {
      const ownSpans = tag === 'text' && Array.from(e.children).some(c => c.tagName === 'tspan' && c.textContent.trim());
      if (!ownSpans && e.textContent.trim()) out.texts.push({ i, t: e.textContent.trim().slice(0, 24), c: cs.fill, a: op * parseFloat(cs.fillOpacity), b: box(e) });
      continue;
    }
    if (['rect', 'path', 'circle', 'ellipse', 'polygon'].includes(tag) && solid(cs.fill))
      out.fills.push({ i, c: cs.fill, a: op * parseFloat(cs.fillOpacity), b: box(e) });
    if (/grid/.test(cls)) out.grid.push({ c: cs.stroke, a: op * parseFloat(cs.strokeOpacity) });
    if (tag === 'rect' && (/nvt-track/.test(cls) || (inRow && !cls && solid(cs.fill) && op * parseFloat(cs.fillOpacity) === 1)))
      out.tracks.push({ c: cs.fill, a: op * parseFloat(cs.fillOpacity) });
    if (tag === 'circle' && solid(cs.fill) && cs.stroke !== 'none') out.rings.push({ c: cs.fill });
    if (/nvt-pill\\b/.test(cls) || (tag === 'rect' && inRow && !cls && op < 1)) out.pills.push([cs.fill, cs.stroke]);
    if (/nvt-shaft|nvt-arrowhead|nvt-head|nvt-trail|nvt-taper|nvt-now/.test(cls) || (inRow && !cls && (tag === 'line' || (tag === 'circle' && !solid(cs.fill)))))
      out.marks.push([tag + '.' + cls, cs.fill, cs.stroke, cs.filter]);
  }
  for (const e of root.querySelectorAll('[class*=signature], [class*=bracket]')) { const cs = getComputedStyle(e); out.marks.push(['sig', cs.borderColor, cs.filter, cs.boxShadow]); }
  const title = root.querySelector('.now-vs-then-title');
  if (title && title.style.display !== 'none' && title.textContent.trim())
    out.texts.push({ i: -1, t: 'title', c: getComputedStyle(title).color, a: 1, b: box(title) });
  out.bg = getComputedStyle(root.querySelector('.now-vs-then-scroll')).backgroundColor;
  return out;
}"""


def rgba(css):
    v = [float(x) for x in css[css.index('(') + 1:-1].split(',')]
    return v[:3], (v[3] if len(v) > 3 else 1.0)


def hex_rgb(h):
    h = h.lstrip('#')
    return [int(h[k:k + 2], 16) for k in (0, 2, 4)]


def over(css, alpha, under):
    c, a0 = rgba(css)
    a = a0 * alpha
    return [c[k] * a + under[k] * (1 - a) for k in range(3)]


def lum(c):
    ch = [x / 255 for x in c]
    ch = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in ch]
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def contrast_report(g, page_hex):
    """Lowest text contrast (against the page, or the solid shapes painted under the glyph), lowest track and
    gridline separation from the page, and rings whose fill is not the page colour."""
    page = hex_rgb(page_hex)
    texts = []
    for t in g['texts']:
        cx, cy = (t['b'][0] + t['b'][2]) / 2, (t['b'][1] + t['b'][3]) / 2
        under = page
        for f in g['fills']:
            if t['i'] != -1 and f['i'] < t['i'] and f['b'][0] <= cx <= f['b'][2] and f['b'][1] <= cy <= f['b'][3]:
                under = over(f['c'], f['a'], under)
        texts.append((ratio(over(t['c'], t['a'], under), under), t['t'], t['c']))
    tracks = [(ratio(over(x['c'], x['a'], page), page), x['c']) for x in g['tracks']]
    grid = [(ratio(over(x['c'], x['a'], page), page), x['c']) for x in g['grid']]
    rings = [r['c'] for r in g['rings'] if [round(v) for v in rgba(r['c'])[0]] != page]
    return texts, tracks, grid, rings


@case('B01', 'Show Background off, forced Dark / Neon / Light: no fill; text, track, gridline, ring and pill colours equal to Automatic off on the same page; marks, brackets and glow equal to the mode with the fill on')
def b01(browser):
    rig = Rig(browser, BUNDLE)
    n, bad = 0, []
    try:
        for page, (_bg, fg) in PAGES.items():
            for mark in MARKS:
                base = render.deep_merge(render.deep_merge(MARKS[mark], TITLE), SHOWN)
                rig.mount(render.deep_merge(base, {'background': {'show': False}}), page, palette_fg=fg)
                auto = rig.page.evaluate(GATHER)
                for mname, codex in FORCED.items():
                    cx = render.deep_merge(base, {'codexTheme': codex})
                    rig.mount(render.deep_merge(cx, {'background': {'show': True}}), page, palette_fg=fg)
                    on = rig.page.evaluate(GATHER)
                    rig.mount(render.deep_merge(cx, {'background': {'show': False}}), page, palette_fg=fg)
                    off = rig.page.evaluate(GATHER)
                    n += 1
                    tag = f'{page} {mark} {mname}'
                    if off['bg'] not in TRANSPARENT:
                        bad.append(f'{tag}: off still paints {off["bg"]}')
                    if on['bg'] in TRANSPARENT:
                        bad.append(f'{tag}: on paints nothing (vacuous)')
                    for role in ('tracks', 'grid', 'rings', 'pills'):
                        if off[role] != auto[role]:
                            bad.append(f'{tag}: {role} {off[role][:1]} != Automatic off {auto[role][:1]}')
                    ot, at = [(t['t'], t['c']) for t in off['texts']], [(t['t'], t['c']) for t in auto['texts']]
                    if ot != at:
                        diff = [(a, b) for a, b in zip(ot, at) if a != b]
                        bad.append(f'{tag}: text {diff[:2] or (len(ot), len(at))} != Automatic off')
                    if off['marks'] != on['marks']:
                        diff = [(a, b) for a, b in zip(off['marks'], on['marks']) if a != b]
                        bad.append(f'{tag}: marks/accents {diff[:1] or (len(off["marks"]), len(on["marks"]))} != the mode with the fill on')
    finally:
        rig.close()
    print(f'  B01 {n - sum(1 for _ in set(b.split(":")[0] for b in bad))}/{n} hold')
    check(not bad, f'{len(bad)} findings: {bad[:6]}')


@case('B05', 'Show Background off, every mode x light and dark page x 4 marks: text >= 4.5:1, track and gridline >= 1.3:1 against the page, rings filled with the page colour')
def b05(browser):
    rig = Rig(browser, BUNDLE)
    n, bad, worst = 0, [], {}
    try:
        for page, (bg, fg) in PAGES.items():
            for mname, codex in MODES.items():
                for mark in MARKS:
                    objs = render.deep_merge(render.deep_merge(render.deep_merge(MARKS[mark], TITLE), SHOWN),
                                             {'background': {'show': False}, **({'codexTheme': codex} if codex else {})})
                    rig.mount(objs, page, palette_fg=fg)
                    g = rig.page.evaluate(GATHER)
                    texts, tracks, grid, rings = contrast_report(g, bg)
                    n += 1
                    tag = f'{page} {mname} {mark}'
                    lo_t = min(texts) if texts else (0, 'none', '')
                    lo_k = min(tracks) if tracks else (99, '')
                    lo_g = min(grid) if grid else (99, '')
                    worst[tag] = (round(lo_t[0], 2), round(lo_k[0], 2), round(lo_g[0], 2), len(texts), len(tracks), len(grid))
                    if not texts:
                        bad.append(f'{tag}: no text measured (vacuous)')
                    if lo_t[0] < 4.5:
                        bad.append(f'{tag}: text {lo_t[1]!r} {lo_t[2]} {lo_t[0]:.2f}:1')
                    if lo_k[0] < 1.3:
                        bad.append(f'{tag}: track {lo_k[1]} {lo_k[0]:.2f}:1')
                    if lo_g[0] < 1.3:
                        bad.append(f'{tag}: gridline {lo_g[1]} {lo_g[0]:.2f}:1')
                    if rings:
                        bad.append(f'{tag}: ring fill {rings[0]} is not the page {bg}')
                    if g['bg'] not in TRANSPARENT:
                        bad.append(f'{tag}: paints {g["bg"]}')
    finally:
        rig.close()
    for tag, (t, k, gr, nt, nk, ng) in worst.items():
        print(f'  B05 {tag}: min text {t}:1 over {nt}; min track {k}:1 over {nk}; min gridline {gr}:1 over {ng}')
    failed = sorted(set(b.split(':')[0] for b in bad))
    print(f'  B05 {n - len(failed)}/{n} combinations hold')
    check(not bad, f'{len(bad)} findings in {len(failed)} combinations: {bad[:8]}')


@case('B02', 'Show Background off, Automatic: no fill; text tone from the host palette, not the saved Background Colour')
def b02(browser):
    rig = Rig(browser, BUNDLE)
    bad, lines = [], []
    try:
        # (page theme, palette foreground, saved background colour, expected category ink tone with the fill off)
        combos = [('light', '#14141f', '#123456', 'dark'), ('dark', '#ffffff', '#ffffff', 'light'),
                  ('light', '#14141f', '#ffffff', 'dark'), ('dark', '#ffffff', '#07071a', 'light')]
        for mark in MARKS:
            for theme, fg, saved, tone in combos:
                base = render.deep_merge(render.deep_merge(MARKS[mark], TITLE),
                                         {'background': {'backgroundColor': solid(saved), 'transparency': 0}})
                rig.mount(render.deep_merge(base, {'background': {'show': True}}), theme, palette_fg=fg)
                on = rig.page.evaluate(PROBE)
                rig.mount(render.deep_merge(base, {'background': {'show': False}}), theme, palette_fg=fg)
                off, off_dom = rig.page.evaluate(PROBE), rig.dom()
                # the same report with its fill invisible (transparency 100): what an unfilled report looks like on
                # this page and palette. Off must equal it except for the fill line (the theme behind every token,
                # not just the black/white rescue that readableInk applies to the category text).
                rig.mount(render.deep_merge(base, {'background': {'transparency': 100}}), theme, palette_fg=fg)
                d = lines_differing(rig.dom(), off_dom)
                # With the fill off the track and gridlines are lifted to separate from the page (B05); those lines
                # may differ in their colour attribute only.
                d = d if d is None else [(x, y) for x, y in d if not only_chrome_colour(x, y)]
                if d is None or not only_scroll_bg(d):
                    bad.append(f'{mark} {theme} {saved}: off differs from the unfilled report beyond the fill: {(d or [["", ""]])[0][1][:160]}')
                rgb = [int(v) for v in off['category'][4:-1].split(',')]
                lum = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255
                got = 'dark' if lum < 0.5 else 'light'
                lines.append(f'{mark} page {theme} fg {fg} saved {saved}: on bg {on["bg"]} ink {on["category"]}; off bg {off["bg"]} ink {off["category"]}')
                if off['bg'] not in TRANSPARENT:
                    bad.append(f'{mark} {theme} {saved}: off paints {off["bg"]}')
                if got != tone:
                    bad.append(f'{mark} {theme} {saved}: off ink {off["category"]} is {got}, want {tone}')
    finally:
        rig.close()
    for line in lines[:4]:
        print('  B02', line)
    check(not bad, f'{bad[:6]}')


@case('B03', 'Show Background off: root edge to edge, border and brackets kept, right-click on empty space reaches the handler')
def b03(browser):
    rig = Rig(browser, BUNDLE)
    bad = []
    try:
        for mark in MARKS:
            for look, (theme, codex) in LOOKS.items():
                base = render.deep_merge(render.deep_merge(MARKS[mark], {'visualBorder': {'show': True}, 'cardSignature': {'show': True}}),
                                         {'codexTheme': codex} if codex else {})
                res = {}
                for show in (True, False):
                    rig.mount(render.deep_merge(base, {'background': {'show': show}}), theme)
                    p = rig.page.evaluate(PROBE)
                    brackets = rig.page.evaluate("() => document.querySelectorAll('#host [class*=signature], #host [class*=bracket]').length")
                    rc = rig.page.evaluate(RIGHT_CLICK, [3, 3])
                    res[show] = (p, brackets, rc)
                (p1, b1, r1), (p0, b0, r0) = res[True], res[False]
                tag = f'{mark} {look}'
                if p0['rootPadding'] != '0px' or p0['rootMargin'] != '0px' or p0['root'] != p0['sc']:
                    bad.append(f'{tag}: root not edge to edge {p0["rootPadding"]} {p0["root"]} {p0["sc"]}')
                if p0['border'][:2] != p1['border'][:2] or (look != 'hc' and p0['border'][0] == '0px'):
                    bad.append(f'{tag}: border {p1["border"]} -> {p0["border"]}')
                if b0 != b1 or (look != 'hc' and b0 == 0):
                    bad.append(f'{tag}: brackets {b1} -> {b0}')
                if r0['menus'] != r1['menus'] or len(r0['menus']) != 1:
                    bad.append(f'{tag}: right-click {r1} -> {r0}')
                if look == 'hc' and p0['bg'] != p1['bg']:
                    bad.append(f'{tag}: high contrast fill changed {p1["bg"]} -> {p0["bg"]}')
    finally:
        rig.close()
    check(not bad, f'{bad[:6]}')


@case('B04', 'Show Background off under high contrast: DOM identical to on (high contrast unchanged)')
def b04(browser):
    rig = Rig(browser, BUNDLE)
    bad = []
    try:
        for mark in MARKS:
            doms = []
            for show in (True, False):
                rig.mount(render.deep_merge(render.deep_merge(MARKS[mark], COLOUR_SETS['set']), {'background': {'show': show}}), 'hc')
                doms.append(rig.dom())
            if doms[0] != doms[1]:
                bad.append(mark)
    finally:
        rig.close()
    check(not bad, f'differs in {bad}')


def main():
    out_json = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT / 'keep-bg-results.json'
    if not BUNDLE.exists():
        sys.exit(f'missing bundle {BUNDLE}: run node tests/build.cjs first')
    results, passed, failed = [], 0, 0
    with sync_playwright() as runner:
        browser = runner.chromium.launch(executable_path=render.CHROME, headless=True, args=['--no-sandbox'])
        for cid, title, fn in CASES:
            if ONLY and cid not in ONLY:
                continue
            try:
                fn(browser)
                print(f'PASS {cid} {title}')
                passed += 1
                results.append({'case': cid, 'pass': True})
            except Exception as error:  # a failure or an exception is reported, never swallowed
                tag = '' if isinstance(error, Failure) else f'HARNESS-ERROR {type(error).__name__}: '
                print(f'FAIL {cid} {tag}{str(error)[:600]}')
                failed += 1
                results.append({'case': cid, 'pass': False, 'reason': str(error)})
            sys.stdout.flush()
        browser.close()
    out_json.write_text(json.dumps(results, indent=1))
    print(f'{passed} passed, {failed} failed')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
