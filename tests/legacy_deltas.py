"""Registered legacy deltas: the ONLY differences the legacy dumbbell may show against the certified
baselines / main / the shipped package. Each is a named, reasoned DOM rewrite applied to the HEAD side
before comparing, so a comparison proves it is the only difference. PNGs are never rewritten.

name -> (reason, [(regex, replacement)])"""
import re

DELTAS = {
    'scroll-overflow-y-hidden': (
        'Desktop round 1 item 2: the scroll container is overflow-y hidden (was auto) so the visual can '
        'never paint a scrollbar; rows, title and notices are fitted to the height instead. Only the '
        'root container style changes; no legacy case overflowed, so every PNG is unchanged.',
        [(r'(<div class="now-vs-then-scroll" style="[^"]*?)overflow: hidden;', r'\1overflow: hidden auto;')]),
}


def apply(text, names=tuple(DELTAS)):
    """Rewrite head DOM text with the named deltas; returns (text, number of substitutions)."""
    count = 0
    for name in names:
        for pat, rep in DELTAS[name][1]:
            text, n = re.subn(pat, rep, text)
            count += n
    return text, count
