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
4. `dataReductionAlgorithm.top.count` 30000 → **1000**. Beyond 1,000 rows Power BI applies its
   standard data reduction and shows its own "not all data is shown" indicator.

Rendering is unchanged. Screenshots at 10, 50 and 200 rows, with short, long and very long
category labels, match v1.1.0.30 pixel for pixel (0 differing pixels) with identical SVG.

## Measured (headless Chrome, same harness for every build)

| Rows | v1.1.0.30 | v1.1.0.31 |
|---|---|---|
| 1,000 (new cap) | 3.7 s | 1.2 s |
| 4,000 | 35.6 s | 3.7 s |
| 30,000 | did not finish within 240 s | 28.4 s |

## Also

- `npm audit fix` (brace-expansion advisory, devDependency only): `npm audit` reports 0 vulnerabilities.
- No network calls, no `eval`, no `innerHTML` added. Production GUID unchanged.
