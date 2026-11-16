#!/usr/bin/env python3
"""Keep report colours (K cases) and Show Background (B cases), with the head control (C00).

  node tests/build.cjs && python3 tests/keep_bg_tests.py [OUT.json]
  NVT_ONLY=K01,B01 python3 tests/keep_bg_tests.py        # a subset (used by keep_bg_mutations.sh)

codexTheme.keepReportColours (bool, default false): with Dark / Light / Neon forced, every ink site that goes
through the shared forced-mode guard paints an explicitly set colour as set (a conditional-formatting rule and a
static swatch arrive on the same metadata.objects field, so they cannot be told apart); an untouched default still
takes the mode ink; high contrast still wins.

background.show (bool, default true): off paints no fill. Border, corner brackets, glow, the edge-to-edge root and
right-click on empty space are unchanged. Ink with the fill off: a forced mode keeps its own ink; Automatic takes
its tone from the host palette (foreground judged against background), not from the saved Background Colour.

C00 builds $KB_BASE_REF (default d8742a2, the head this work started from) in a temporary worktree under
$NVT_OUT/kb-base (removed afterwards) unless that bundle already exists, and requires DOM, PNG and host receipts
identical to it with the two properties absent, explicitly false / true, and both.
C00 also switches the properties the other way (keep true, show false) and requires differences (teeth).
Each case prints `PASS Xnn` or `FAIL Xnn <reason>`; the last line is `N passed, M failed`; exit 1 on failure.
"""
import itertools
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402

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
            cfg['instanceObjects'] = [instance for _ in (rows or ROWS)]
        if palette_fg:
            cfg['paletteForeground'] = palette_fg
        self.page.goto('about:blank')  # a new document realm: no global from the previous mount survives
        self.page.set_content('<html><head></head><body style="margin:0"></body></html>')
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
VARIANTS = {'absent': {}, 'keep-false': {'codexTheme': {'keepReportColours': False}},
            'show-true': {'background': {'show': True}},
            'both': {'codexTheme': {'keepReportColours': False}, 'background': {'show': True}}}
# Teeth: the same comparison with the properties switched the other way must find differences.
NEGATIVE = {'keep-true': {'codexTheme': {'keepReportColours': True}}, 'show-false': {'background': {'show': False}}}


def interact(rig):
    """Host calls: right-click on empty space (top-left corner), then a click on the first row."""
    rig.page.evaluate(RIGHT_CLICK, [3, 3])
    rig.page.evaluate("() => { const g = document.querySelector('#host g.metric-row rect'); if (g) g.dispatchEvent(new MouseEvent('click', {bubbles: true})); }")
    return rig.page.evaluate(RECEIPTS)


@case('C00', 'CONTROL: properties absent / keepReportColours false / show true / both = the head, DOM + PNG + host calls')
def c00(browser):
    base = Rig(browser, build_base())
    cur = Rig(browser, BUNDLE)
    n, bad = 0, []
    neg = {k: 0 for k in NEGATIVE}
    try:
        for fx in ('normal', 'bands'):
            for mark, mobj in MARKS.items():
                for look, (theme, codex) in LOOKS.items():
                    for cs, cobj in COLOUR_SETS.items():
                        objs = render.deep_merge(render.deep_merge(mobj, cobj), {'codexTheme': codex} if codex else {})
                        base.mount(objs, theme, rows=FIX[fx])
                        want = (base.dom(), base.png(), interact(base))
                        for v, vobj in VARIANTS.items():
                            o = render.deep_merge(objs, vobj)
                            cur.mount(o, theme, rows=FIX[fx])
                            got = (cur.dom(), cur.png(), interact(cur))
                            n += 1
                            what = [k for k, a, b in zip(('dom', 'png', 'host'), want, got) if a != b]
                            if what:
                                bad.append(f'{fx}/{mark}/{look}/{cs}/{v}: {"+".join(what)}')
                        for v, vobj in NEGATIVE.items():
                            cur.mount(render.deep_merge(objs, vobj), theme, rows=FIX[fx])
                            if (cur.dom(), cur.png()) != want[:2]:
                                neg[v] += 1
    finally:
        base.close()
        cur.close()
    print(f'  C00 {n - len(bad)}/{n} identical to {BASE_REF} (2 fixtures x 4 marks x 6 looks x 2 colour sets x 4 variants)')
    print(f'  C00 teeth (must be > 0): {neg} of {n // len(VARIANTS)} cases differ from {BASE_REF} with the properties switched')
    check(not bad, f'{len(bad)} differ: {bad[:6]}')
    check(all(neg.values()), f'a switched property changed nothing anywhere (the control cannot see it): {neg}')


# ─── K: Keep report colours ────────────────────────────────────────────────────────────────────────────────────────
def site_counts(rig, group, colours, codex, keep, mark):
    card, inst = group_objects(group, colours)
    objs = render.deep_merge(render.deep_merge(MARKS[mark], card),
                             {'codexTheme': dict(codex, **({'keepReportColours': keep} if keep is not None else {}))} if codex else {})
    rig.mount(objs, 'light', instance=inst or None)
    inks = rig.inks()
    return [count(inks, c) for c in colours]


@case('K01', 'Keep report colours on: every guarded site keeps its set colour (static or rule, hex or name) in Dark, Neon, Light')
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
                        for j, (site, *_rest) in enumerate(sites):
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
                            if on[j] != auto[j]:
                                per_site[key][2] += 1
                                bad.append(f'{site} {mname} {mark} {colours[j]}: on {on[j]} auto {auto[j]}')
    finally:
        rig.close()
    for site, (tot, off_rep, on_bad) in per_site.items():
        print(f'  K01 {site}: {tot} site-renders; keep off replaced in {off_rep}; keep on differs from Automatic in {on_bad}')
    print(f'  K01 keep OFF (today\'s guard): {replaced_off}/{n_off} site-renders paint fewer texts in the set colour than Automatic')
    idle_pairs = sorted(set(idle))
    if idle_pairs:
        print(f'  K01 not drawn as text in that mark (skipped, Automatic paints 0): {idle_pairs}')
    vacuous = [site for g in GROUPS.values() for site, *_r in g if all((site, m) in idle_pairs for m in MARKS)]
    check(not vacuous, f'site paints no text in its colour in any mark, even in Automatic (vacuous): {vacuous}')
    check(not bad, f'{len(bad)}/{n} site-renders lose the set colour with the toggle on: {bad[:6]}')


@case('K02', 'Keep report colours: the owner case, Value Color Green / Orange / Red on Dark, as rule-shaped card-level objects')
def k02(browser):
    rig = Rig(browser, BUNDLE)
    try:
        got = {}
        for keep in (None, True):
            for c in ('Green', 'Orange', 'Red'):
                cx = {'mode': 'dark', **({'keepReportColours': True} if keep else {})}
                rig.mount({'labelSettings': {'valueColor': solid(c)}, 'codexTheme': cx})
                got[(keep, c)] = rig.page.evaluate("() => Array.from(document.querySelectorAll('#host g.metric-row text')).filter(t => /^[0-9]/.test(t.textContent.trim()) && t.getAttribute('font-weight') === '700').map(t => getComputedStyle(t).fill)")
    finally:
        rig.close()
    bad = []
    for c in ('Green', 'Orange', 'Red'):
        print(f'  K02 {c}: off {sorted(set(got[(None, c)]))} on {sorted(set(got[(True, c)]))}')
        if not got[(True, c)] or set(got[(True, c)]) != {CANON[c]}:
            bad.append(f'{c}: {sorted(set(got[(True, c)]))}')
    check(not bad, f'Now value on Dark with the toggle on: {bad}')


@case('K03', 'Keep report colours: untouched defaults identical on/off (forced modes), Automatic identical on/off, high contrast wins')
def k03(browser):
    rig = Rig(browser, BUNDLE)
    n, bad = 0, []
    try:
        for mark in MARKS:
            for mname, codex in FORCED.items():
                doms = []
                for keep in (None, True):
                    rig.mount(render.deep_merge(render.deep_merge(MARKS[mark], TITLE), {'codexTheme': dict(codex, **({'keepReportColours': True} if keep else {}))}))
                    doms.append(rig.dom())
                n += 1
                if doms[0] != doms[1]:
                    bad.append(f'default {mark} {mname}')
            for theme, cx in (('light', {}), ('dark', {}), ('hc', {'mode': 'dark'})):
                doms = []
                for keep in (None, True):
                    objs = render.deep_merge(render.deep_merge(MARKS[mark], COLOUR_SETS['set']),
                                             {'codexTheme': dict(cx, **({'keepReportColours': True} if keep else {}))})
                    rig.mount(objs, theme)
                    doms.append(rig.dom())
                n += 1
                if doms[0] != doms[1]:
                    bad.append(f'colours set {mark} {theme} {cx}')
            # high contrast with the toggle on and a forced mode: every text is the system foreground
            rig.mount(render.deep_merge(render.deep_merge(MARKS[mark], COLOUR_SETS['set']), {'codexTheme': {'mode': 'dark', 'keepReportColours': True}}), 'hc')
            inks = set(rig.inks())
            n += 1
            if inks != {'rgb(255, 255, 255)'}:
                bad.append(f'hc {mark}: {inks}')
    finally:
        rig.close()
    print(f'  K03 {n - len(bad)}/{n} hold')
    check(not bad, f'{bad[:6]}')


# ─── B: Show Background ────────────────────────────────────────────────────────────────────────────────────────────
TRANSPARENT = ('rgba(0, 0, 0, 0)', 'transparent')


def lines_differing(a, b):
    la, lb = a.splitlines(), b.splitlines()
    if len(la) != len(lb):
        return None
    return [(x, y) for x, y in zip(la, lb) if x != y]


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


@case('B01', 'Show Background off, forced Dark / Neon / Light: no fill; everything else (border, brackets, glow, ink) identical to on')
def b01(browser):
    rig = Rig(browser, BUNDLE)
    n, bad = 0, []
    try:
        for mark in MARKS:
            for mname, codex in FORCED.items():
                for cs in ('none', 'set'):
                    base = render.deep_merge(render.deep_merge(render.deep_merge(MARKS[mark], COLOUR_SETS[cs]), TITLE),
                                             {'codexTheme': codex, 'cardSignature': {'show': True}})
                    rig.mount(render.deep_merge(base, {'background': {'show': True}}))
                    on_dom, on_probe = rig.dom(), rig.page.evaluate(PROBE)
                    rig.mount(render.deep_merge(base, {'background': {'show': False}}))
                    off_dom, off_probe = rig.dom(), rig.page.evaluate(PROBE)
                    n += 1
                    d = lines_differing(on_dom, off_dom)
                    if off_probe['bg'] not in TRANSPARENT:
                        bad.append(f'{mark} {mname} {cs}: off still paints {off_probe["bg"]}')
                    elif on_probe['bg'] in TRANSPARENT:
                        bad.append(f'{mark} {mname} {cs}: on paints nothing (vacuous)')
                    elif d is None or not d or not only_scroll_bg(d):
                        bad.append(f'{mark} {mname} {cs}: DOM differs beyond the fill: {(d or [])[:1]}')
    finally:
        rig.close()
    print(f'  B01 {n - len(bad)}/{n} hold')
    check(not bad, f'{bad[:6]}')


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
                print(f'FAIL {cid} {str(error)[:600]}')
                failed += 1
                results.append({'case': cid, 'pass': False, 'reason': str(error)})
            sys.stdout.flush()
        browser.close()
    out_json.write_text(json.dumps(results, indent=1))
    print(f'{passed} passed, {failed} failed')
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
