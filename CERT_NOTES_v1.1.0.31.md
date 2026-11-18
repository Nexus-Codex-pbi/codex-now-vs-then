# Codex Now vs Then — Cert Notes v1.1.0.31

**Addresses:** Policy **1180.2.4 Data Types**, Many Rows. Prepared in advance for v1.1.0.30,
which measures text per row and becomes unresponsive on a large dataset in our harness.

## Cause

v1.1.0.30 measured text with SVG `getBBox()` inside the row loop: the category-label fit (a
binary search per row) and the Then/Now caption and value pair fit. Each read forces a browser
layout of the growing chart, so render time grew with the square of the row count.

## Fix

1. All text is measured **before** any row is drawn. The probes are appended together and
   every box is read in one layout. Each probe carries the drawn text's own position and
   anchor, so the measured numbers are unchanged.
2. Category truncation estimates the cut point from the probe and then verifies it with real
   measurement. The result is the same truncation as before.
3. Caption and value positions are computed from the pre-measured boxes, so there are no
   reads inside the row loop.
4. `dataReductionAlgorithm.top.count` is unchanged at **30000**, and `capabilities.json` is
   identical to the submitted version. Render time is now linear in the row count, so the
   visual finishes at the full 30,000 rows (table below).

Rendering is unchanged. Screenshots at 10, 50 and 200 rows, with short, long and very long
category labels, match v1.1.0.30 pixel for pixel (0 differing pixels) with identical SVG.

## Measured (headless Chrome, same harness for every build)

| Rows | v1.1.0.30 | v1.1.0.31 |
|---|---|---|
| 1,000 | 4.0 s | 1.1 s |
| 4,000 | 35.6 s | 4.2 s |
| 30,000 | did not finish within 240 s | 29.3 s |

## Also

- `npm audit fix` (brace-expansion advisory, devDependency only): `npm audit` reports 0 vulnerabilities.
- No network calls, no `eval`, no `innerHTML` added. Production GUID unchanged.
