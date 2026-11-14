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
```

## The legacy baseline (`tests/baselines/`)

30 cases rendered from the UNCHANGED source (commit recorded in `manifest.json`): six fixtures (`normal`, `sort`, `downgood`, `bands`, `negequal`, `longlabels`) x light and dark x narrow (360x520) and wide (1024x560), plus six high-contrast cases at wide. `dom/*.txt` is the normalised DOM, `png/*.png` the screenshot. The manifest records the toolchain and Chrome versions and a sha256 per DOM file.

`manifest.json` says whether the PNGs are part of the control. Two consecutive renders of unchanged source gave identical DOM and identical PNG bytes, so the PNGs are control, not just evidence.

Rendering uses `reduced_motion: reduce` (animation and stagger durations become 0 through the clamp in `src/visual.ts`), `device_scale_factor=1`, and a settle rule: licence resolved, `document.getAnimations()` empty, two animation frames, then 150 ms.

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
