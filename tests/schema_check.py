#!/usr/bin/env python3
"""SCHEMA: capabilities.json against the head this work started from.

  python3 tests/schema_check.py [--base-ref d8742a2]

Parses both files keeping key order. Every property in ADDED must be absent at the base and present here with
exactly the listed definition; once those are removed, the two files must be identical INCLUDING the order of
every key (nothing else added, changed or reordered). Exit 0 when all of that holds.
"""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ADDED = {
    ('background', 'show'): {'displayName': 'Show Background', 'type': {'bool': True}},
}
# Withdrawn on this branch before certification: must be absent here. codexTheme.keepReportColours left in e2a41a1
# (owner, Neil 2026-11-21: "Keep report colours wasn't what the setting was before we started this work. It was
# simply what colours to apply the neon highlights."); re-expected as pbiHeatmapMatrix 18f43ba did.
WITHDRAWN = [('codexTheme', 'keepReportColours')]
# Teeth: --only some.other.prop checks no addition, so background.show must then show as a difference.
_only = {tuple(k.split('.')) for k in sys.argv[sys.argv.index('--only') + 1].split(',')} if '--only' in sys.argv else None


def pairs(items):
    return [list(p) for p in items]  # a list of [key, value] keeps order and makes order part of equality


def load(text):
    return json.loads(text, object_pairs_hook=pairs)


def get(tree, key):
    for k, v in tree:
        if k == key:
            return v
    return None


def main():
    ref = sys.argv[sys.argv.index('--base-ref') + 1] if '--base-ref' in sys.argv else 'd8742a2'
    base_text = subprocess.run(['git', 'show', f'{ref}:capabilities.json'], cwd=REPO, check=True,
                               capture_output=True, text=True).stdout
    base, cur = load(base_text), load((REPO / 'capabilities.json').read_text())
    added = {k: v for k, v in ADDED.items() if _only is None or k in _only}
    bad = []
    for (obj, prop), want in added.items():
        b_props = get(get(get(base, 'objects'), obj) or [], 'properties') or []
        c_props = get(get(get(cur, 'objects'), obj) or [], 'properties') or []
        if get(b_props, prop) is not None:
            bad.append(f'{obj}.{prop} already exists at {ref}')
        got = get(c_props, prop)
        if got is None:
            bad.append(f'{obj}.{prop} missing')
            continue
        if json.dumps(got) != json.dumps(load(json.dumps(want))):
            bad.append(f'{obj}.{prop} = {json.dumps(got)}')
        c_props[:] = [p for p in c_props if p[0] != prop]
    for obj, prop in WITHDRAWN:
        if get(get(get(get(cur, 'objects'), obj) or [], 'properties') or [], prop) is not None:
            bad.append(f'{obj}.{prop} is back (withdrawn in e2a41a1)')
    same = json.dumps(base) == json.dumps(cur)
    if not same:
        bad.append('capabilities differ beyond the listed additions (content or key order)')
    n_obj = len(get(cur, 'objects'))
    print(f'SCHEMA vs {ref}: {len(added)} added properties checked; {len(WITHDRAWN)} withdrawn absent; objects {n_obj}; '
          f'identical after removing them (order included): {same}')
    for line in bad:
        print('  BAD', line)
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
