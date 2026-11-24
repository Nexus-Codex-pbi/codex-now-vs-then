# Now vs Then test harness

Everything here sits outside the product bundle: `tsconfig.json` has one compile root (`src/visual.ts`), nothing in `src/` imports from `tests/`, and `tests/package_check.sh` greps the unzipped `.pbiviz` for a sentinel planted in `host.js`.

Bundles are written to `$NVT_OUT` (default `/tmp/nvt-comet-harness`), never into the repo.

Prerequisites already on the machine: Node, the global `powerbi-visuals-tools` (found with `npm root -g`), this repo's installed `node_modules`, Python Playwright, and Google Chrome at `/usr/bin/google-chrome` (override with `NVT_CHROME`). Nothing is installed by this harness.

## Run

```bash
node tests/build.cjs                      # bundle the current source (not a typecheck: run `npx tsc --noEmit -p tsconfig.json` too)
bash tests/control.sh                     # THE CONTROL: legacy baseline vs markStyle absent / dumbbell / bogus
bash tests/mutation_check.sh              # can the baseline fail? two source mutations that must change 30/30 cases
python3 tests/comet_tests.py              # Comet behaviour tests T04-T14
bash tests/package_check.sh               # pbiviz package, package contents, shipped artefact restored
python3 tests/pane_check.py               # PANE: format pane vs unchanged main, known additions excluded by name
python3 tests/padding_tests.py            # Content padding tests P01-P07 (P01 builds the pre-change head 10d453e)
bash tests/padding_mutations.sh           # can P02-P06 fail? one source mutation each
python3 tests/padding_measure.py          # print the canvas and ink insets per mode / side / size
python3 tests/keep_bg_tests.py            # C00 head control, Keep report colours K01-K04, Show Background B01-B05
python3 tests/desk12_cases.py             # desk round 12: forced Light/Dark text inks D12-1..D12-4 (NVT_OUT bundle)
node tests/desk12-unit.cjs                # desk round 12: hueKeptInk unit case (6 checks)
bash tests/keep_bg_mutations.sh           # can K01-K04 / B01-B05 fail? one source mutation each (MA1, MA3 (MA2 retired with the withdrawn toggle; MA4, MA5 retired in desk round 12, see tests/desk12_cases.py D12-3), MB1-MB6, MC2-MC7, MK1-MK3)
python3 tests/keep_bg_sheets.py           # the two review contact sheets (tests/screenshots/)
python3 tests/schema_check.py             # capabilities vs d8742a2: only the listed properties added, order kept
bash tests/comet_mutations.sh             # can the Comet tests T04-T24 fail? seven source mutations
```

## Keep report colours

`codexTheme.keepReportColours` (bool, default false, shown only when Dark / Light / Neon is forced). A conditional-formatting rule result and a static swatch arrive on the same `metadata.objects` field, so the forced-mode guard (`forcedInk`) cannot exempt a rule; with the toggle on, every `forcedInk` site paints an explicitly set colour as set (`guardInk` in `src/visual.ts`), and an explicitly set direction colour no longer arms the readability guard on its text. Untouched defaults still take the mode ink; high contrast still wins. The toggle also keeps a report-set Track Color verbatim in both `chrome()` wrappers (K04); the untouched sentinel still takes the mode token. K01 attributes painted text colours to sites by giving the three sites of one render three different canonical colours (Green and #008000 are the same colour, so they never share a render). `host.js` can deliver per-category objects (`instanceObjects`, the wildcard-selector rule path) and a palette foreground (`paletteForeground`).

Desk round 12 (owner rule 2026-11-23) supersedes the TEXT half of the above: under a forced mode every text paint goes through `forcedInk` against its surface, explicit colours included; `guardInk` no longer short-circuits, and direction text uses `directionText` (hue kept at a lighter/darker shade, `src/textInk.ts`). A colour name is judged as the colour it names (`cssHex`). Marks, the Track Color and conditional-formatting rule results stay as set. K01/K02 were re-expected to this rule.

## Show Background

`background.show` (bool, default true) is the Background card's top-level toggle. Off (never under high contrast) paints no fill in any mode, including the legacy Style background; border, corner brackets, glow, the edge-to-edge root and the empty-space context menu stay. With the fill off, every mode (Automatic, forced Light, Dark, Neon) resolves everything that sits on the bare page exactly as Automatic does: text, track, gridlines, Then rings, pills and direction text take their tone from the host palette (foreground lighter than background = dark tone, judged against the palette background), never from the saved Background Colour or the Codex surface. Track and gridlines that do not separate from the page (1.35:1 after their own opacity) are moved from the page colour toward the palette ink until they do (`pageChrome`). A forced mode keeps only its accents: the direction marks (including the neutral mark, judged on the mode's own surface), the corner brackets and the neon glow (`accentTheme`). B05 measures text >= 4.5:1 and track/gridline >= 1.3:1 against a light (#e8f0e0) and a dark (#101020) page in every mode and mark. A page coloured by hand (a dark canvas under a light report theme) is invisible to the visual: the palette background stays light, so the ink stays dark. B01-B05 cover it; `keep_bg_sheets.py` writes the two review contact sheets to `tests/screenshots/`.

C00 builds d8742a2 (`KB_BASE_REF`) and compares DOM, PNG and host receipts (a right-click on empty space and a row click) for 2 fixtures x 4 marks x 6 looks x 2 colour sets x 5 variants (absent, stale keep false, show true, both, stale keep true); it also switches Show Background off and requires differences. Keep report colours was withdrawn in e2a41a1 (owner ruling 2026-11-21), so a stale saved value must change nothing, and with Dark / Neon / Light forced a set colour draws as set: those forced/set cases are compared with the head's own absent render and at least one must differ from d8742a2. `schema_check.py` requires `codexTheme.keepReportColours` absent. `pane_check.py --main-ref d8742a2` with `PANE_DROP_EXCLUSION=comparisonSettings.markStyle,comparisonSettings.cometStyle,contentPadding` shows the two added slices as the only exclusions against the branch head.

Every mount in `keep_bg_tests.py` starts a new page realm: the Comet gradient ids count Visual instances, so a reused page gives different DOM for the same config.

## Content padding

`contentPadding.top/right/bottom/left` (px, 0-64, default 0) is padding on the scroll container, which stays edge to edge inside `options.element` (cert 1180.2.5); the title and the chart svg sit inside it and the width handed to the renderers shrinks by left + right. Background, border and corner brackets stay at the visual's edge. A right-click in the inset lands on the scroll container, whose listener is the empty-space handler. 0 on every side writes no style at all, so a report without the object is byte-identical (P01).

Starvation rule: when the requested padding leaves the content in a worse state than it has with no padding (Comet's dropped columns or fitted change text, or the Not-enough-space fallback in any mode), all four sides shrink by one factor, in eighths toward 0, to the largest padding that keeps the no-padding state. Axis tick thinning is width reflow, not a state.

`pane_check.py` excludes exactly the Comet Mode/Style slices (and their Reset-to-default entries) and the Content padding card; `PANE_DROP_EXCLUSION=contentPadding` shows that card as the only remaining difference.

## The legacy baseline (`tests/baselines/`)

30 cases rendered from the UNCHANGED source (commit recorded in `manifest.json`): six fixtures (`normal`, `sort`, `downgood`, `bands`, `negequal`, `longlabels`) x light and dark x narrow (360x520) and wide (1024x560), plus six high-contrast cases at wide. `dom/*.txt` is the normalised DOM, `png/*.png` the screenshot. The manifest records the toolchain and Chrome versions and a sha256 per DOM file.

`manifest.json` says whether the PNGs are part of the control. Two consecutive renders of unchanged source gave identical DOM and identical PNG bytes, so the PNGs are control, not just evidence.

Rendering uses `reduced_motion: reduce` (animation and stagger durations become 0 through the clamp in `src/visual.ts`), `device_scale_factor=1`, and a settle rule: licence resolved, `document.getAnimations()` empty, two animation frames, then 150 ms.

`control_compare.py` does the comparison for `control.sh`. Two classes are allowed and reported on the CONTROL line: a DOM equal only after Chrome 157's color-mix serialisation (the baselines are Chrome 152, which wrote `color-mix(in srgb, X 55%, transparent)`; 157 writes `transparent 45%`), PNG still byte-equal; and the case delta `zero-change-unsigned` in `legacy_deltas.py` (d130f59: an equal row prints `0.0%` / `Change 0%`, the certified visual printed `+0.0%` / `Change +0%`), which names its 25 cases and FAILS any of them that comes out identical without the rewrite ("registered but identical").

`defect-receipts.json` records the finite-overflow defect on unchanged `main` (Infinity text, NaN attributes). It is NOT part of the control: the overflow fix is the one sanctioned difference from legacy output.

## Normalisation (`normalize.js`)

The page subtree under `#host` is serialised depth-first, one line per element: indentation, lower-case tag, attributes sorted by name as `name="value"`, then trimmed non-empty text nodes on their own lines. The ONLY transformation is that decimal literals inside attribute values (`-?\d+\.\d+`) are rounded to 2 decimal places with trailing zeros stripped. Nothing is removed: ids, classes, inline styles, transforms, aria-labels and text stay verbatim.

Why this cannot hide a real change: the rounding absorbs at most 0.005 user units (under 1/200 px at device scale 1), and the 16 -> 16.5 margin mutation in `mutation_check.sh` proves that a half-pixel geometry move survives it. Text and attribute presence are untouched.

What it cannot see: computed styles that come from CSS files (this work does not change `style/visual.less`). The PNG comparison is the backstop for that.

## Mock host (`host.js`)

* `createSelectionIdBuilder` records the category index handed to `withCategory(column, index)` and returns an identity whose key is `cat:<index>`. The reproducer this was adapted from returned ONE constant identity, so every identity assertion passed vacuously; the constant identity is still available through `config.constantIdentity` for the negative control (T12).
* Localisation returns the key, so tests can assert on a resource key.
* Receipts: per-instance `started`, `finished`, `failed`, `selectCalls`, `tooltipShows`, `contextMenus`, `persistCalls`.
* `fixtures.json` encodes `undefined`, `Infinity`, `NaN`, `MAX_VALUE` and `false` as tagged strings (`@@undef`, `@@Inf`, `@@NaN`, `@@MAX`, `@@false`) that `host.js` decodes.

## Coordinator rulings, round desk5b (2026-11-24)

* Review matrix rule (c) (the Dumbbell's chart/fallback choice equals certified main 12d4e28 with the new settings absent) is retired for the Dumbbell: `tests/scrollbars.py` still measures it and prints the count as "rule (c) retired (desk5b), not judged"; the boundary sweep prints its disagreements but does not fail; planted control c now expects the rows-count rule.
* Review sequence step 1 (110x420) expects the title on one line (`data-nvt-fit="line"`): owner rule, the title stays on one line.
* (Recorded for the suite) Zone Gauge: the shorter Pressure Dial needle (e725e15) is accepted and goes to the owner's Desktop pass; he may veto.
