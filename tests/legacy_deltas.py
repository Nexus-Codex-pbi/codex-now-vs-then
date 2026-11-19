"""Registered legacy deltas: the ONLY differences the legacy dumbbell may show against the certified
baselines / main / the shipped package. Each is a named, reasoned DOM rewrite applied to the HEAD side
before comparing, so a comparison proves it is the only difference. PNGs are never rewritten.

name -> (reason, [(regex, replacement)])"""
import re

DELTAS = {
    # Desktop round 2: none. Round 1's 'scroll-overflow-y-hidden' is retired: the scroll container is
    # `overflow: hidden auto` again (rows scroll, as in the certified visual), so its rewrite has nothing
    # left to rewrite and legacy output must be identical to main and to the shipped 1.1.0.30 as it is.
}


def apply(text, names=tuple(DELTAS)):
    """Rewrite head DOM text with the named deltas; returns (text, number of substitutions)."""
    count = 0
    for name in names:
        for pat, rep in DELTAS[name][1]:
            text, n = re.subn(pat, rep, text)
            count += n
    return text, count
