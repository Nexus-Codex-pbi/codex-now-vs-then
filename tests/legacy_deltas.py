"""Registered legacy deltas: the ONLY differences the legacy dumbbell may show against the certified
baselines / main / the shipped package. Each is a named, reasoned DOM rewrite applied to the HEAD side
before comparing, so a comparison proves it is the only difference. PNGs are never rewritten.

DELTAS: name -> (reason, [(regex, replacement)]), applied to every compared head DOM (apply()).
CASE_DELTAS: name -> (reason, cases, [(regex, replacement)]), applied by control.sh only and only to the named
legacy baseline cases (apply_case()). A registered case that comes out identical WITHOUT the rewrite is a failure
("registered but identical"): the register is a claim that the case differs, and a claim nobody can falsify is
not a control."""
import re

DELTAS = {
    # Desktop round 2: none. Round 1's 'scroll-overflow-y-hidden' is retired: the scroll container is
    # `overflow: hidden auto` again (rows scroll, as in the certified visual), so its rewrite has nothing
    # left to rewrite and legacy output must be identical to main and to the shipped 1.1.0.30 as it is.
}

# The five legacy fixtures carrying an equal row (East 1320/1320, Charlie 70/70, Stock 500/500, Zero 0/0, Flat A,
# Flat B, Customer success 780/780), each at light/dark narrow and wide plus high contrast wide: 25 cases.
_EQUAL_ROW_FIXTURES = ('normal', 'sort', 'downgood', 'negequal', 'longlabels')
_EQUAL_ROW_CASES = tuple(f'{f}__{look}' for f in _EQUAL_ROW_FIXTURES
                         for look in ('dark__narrow', 'dark__wide', 'hc__wide', 'light__narrow', 'light__wide'))

CASE_DELTAS = {
    'zero-change-unsigned': (
        'd130f59 (coordinator ruling 2026-11-23): a change that prints as zero carries no sign and no arrow. The '
        'certified visual printed an equal row as "+0.0%" (badge) and "Change +0%" (aria); head prints "0.0%" and '
        '"Change 0%". The rewrite puts the certified "+" back on exactly those two strings.',
        _EQUAL_ROW_CASES,
        [(r'(?m)^(\s*)"0\.0%"$', r'\1"+0.0%"'),
         (r'; Change 0%"', '; Change +0%"')]),
}


def apply(text, names=tuple(DELTAS)):
    """Rewrite head DOM text with the named deltas; returns (text, number of substitutions)."""
    count = 0
    for name in names:
        for pat, rep in DELTAS[name][1]:
            text, n = re.subn(pat, rep, text)
            count += n
    return text, count


def registered(case):
    """Names of the case deltas registered for one legacy baseline case."""
    return [name for name, (_, cases, _) in CASE_DELTAS.items() if case in cases]


def apply_case(text, case):
    """Rewrite head DOM text with the case deltas registered for `case`; returns (text, substitutions)."""
    count = 0
    for name in registered(case):
        for pat, rep in CASE_DELTAS[name][2]:
            text, n = re.subn(pat, rep, text)
            count += n
    return text, count
