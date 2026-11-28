"use strict";

import powerbi from "powerbi-visuals-api";
import { FormattingSettingsService } from "powerbi-visuals-utils-formattingmodel";
import { select, Selection } from "d3-selection";
import { scaleLinear } from "d3-scale";
import { interpolate } from "d3-interpolate";
import "d3-transition";
import "./../style/visual.less";

import VisualConstructorOptions = powerbi.extensibility.visual.VisualConstructorOptions;
import VisualUpdateOptions = powerbi.extensibility.visual.VisualUpdateOptions;
import IVisual = powerbi.extensibility.visual.IVisual;
import IVisualEventService = powerbi.extensibility.IVisualEventService;
import IVisualHost = powerbi.extensibility.visual.IVisualHost;
import ILocalizationManager = powerbi.extensibility.ILocalizationManager;
import ISelectionManager = powerbi.extensibility.ISelectionManager;
import ISelectionId = powerbi.visuals.ISelectionId;
import ITooltipService = powerbi.extensibility.ITooltipService;
import VisualTooltipDataItem = powerbi.extensibility.VisualTooltipDataItem;
import ISandboxExtendedColorPalette = powerbi.extensibility.ISandboxExtendedColorPalette;
import DataView = powerbi.DataView;

import { VisualFormattingSettingsModel, alignSelfFor, textAlignFor, CONTENT_PADDING_MAX } from "./settings";
import { formatValue, fixedPattern, printsNonZero, unitScale, clamp } from "./utils";
import { formatModelNumber, formatModelNumberInUnits, formatModelNumberInUnitsCompact } from "./shared/numberFormat";
import {
    resolveMarkStyle, resolveCometStyle, nextCometInstance, renderComet, computeCometContentHeight, CATEGORY_CAP, cometMinus, enlargeText,
    CometContext, CometRow, RowColors, TextStyle,
} from "./cometStyles";

import { dataViewWildcard } from "powerbi-visuals-utils-dataviewutils";
import { ColorHelper } from "powerbi-visuals-utils-colorutils";
import { toRgba, compositeOver, contrastInk, contrastRatio, mutedInk } from "./shared/colorHelpers";
import { hueKeptInk, cssHex, keepName } from "./textInk";

// v3 appearance engine (frozen, 01-15) — band engine (direction-law
// tokens + the violet target/accent markers), design tokens (dim-theme
// surfaces + channel-linear mix()), the corner-bracket card signature,
// the capped/reduced-motion-aware settle() helper, and the single HC
// fallback rule. Consumed read-only (D-11).
import { Theme, accentToken, targetToken, directionColor } from "./shared/bandEngine";
import { mix, surfaceTokens, TABULAR_NUMS } from "./shared/designTokens";
import { applyBorder } from "./shared/borderSettings";
import { makeCornerBrackets, CardSignatureHandle } from "./shared/cardSignature";
import { applyCardSignature } from "./shared/cardSignatureSettings";
import {
    ResolvedCodexTheme, resolveCodexTheme, neonColorFor, neonFilter, flareHexFor, forcedInk,
    forcedChrome, isFxResolved } from "./shared/codexThemeSettings";
import { settle, MOTION_MAX_MS } from "./shared/motion";
import { applyHighContrast } from "./shared/highContrast";
import { LicenseGate } from "./shared/licensing";

// ─── Content padding: an inset of the content block (title + chart svg), applied as padding on the
// scroll container, which itself stays edge to edge inside options.element (cert 1180.2.5: the root
// carries no padding or margin, and a right-click in the inset lands on the scroll container, whose
// contextmenu listener is the visual's empty-space handler). 0 on every side writes nothing, so a
// saved report without the object renders exactly as before.
type ContentPadding = { top: number; right: number; bottom: number; left: number };
const PADDING_SIDES = ["top", "right", "bottom", "left"] as const;
const ZERO_PADDING: ContentPadding = { top: 0, right: 0, bottom: 0, left: 0 };
/** Starvation search resolution: padding yields in eighths of the requested value. */
const PADDING_STEPS = 8;

/** Number or numeric string -> integer px in [0, CONTENT_PADDING_MAX]; anything else (text, NaN,
 *  ±Infinity, booleans, null) -> 0, the default. */
function sanitizePadding(value: unknown): number {
    const n = typeof value === "number" ? value
        : (typeof value === "string" && value.trim() !== "" ? Number(value) : NaN);
    if (!Number.isFinite(n)) return 0;
    return Math.min(CONTENT_PADDING_MAX, Math.max(0, Math.round(n)));
}

function paddingIsZero(p: ContentPadding): boolean {
    return p.top === 0 && p.right === 0 && p.bottom === 0 && p.left === 0;
}

function scalePadding(p: ContentPadding, step: number): ContentPadding {
    const f = (v: number): number => Math.floor(v * step / PADDING_STEPS);
    return { top: f(p.top), right: f(p.right), bottom: f(p.bottom), left: f(p.left) };
}

/** What the content looks like after a render: drawn or the Not-enough-space fallback, and for
 *  Comet how many layout degradations (dropped columns / fitted text) the renderer took. */
interface ContentState { rendered: boolean; level: number; fallbackText: boolean; scrolls: boolean }

/** The fallback's accessible explanation (both renderers write the same SVG title). */

/** Fit state for the starvation rule (added to a renderer's layout level, kept below the 1e6
 *  fallback): drawn below the minimum and scaled down is worse than drawn at its own size, so padding
 *  yields before it forces the scale. Rows that scroll are not a worse state in themselves (Desktop
 *  round 2: rows scroll as in the certified visual), so a list that scrolls with no padding keeps the
 *  padding the user set; but a scrollbar that only the padding causes (every row fits at padding 0) is
 *  the tie-break below every other degradation, so padding yields until it goes. */
const FIT_SCALED = 100000;

/** Lower is better. A drawn chart beats the fallback; fewer degradations beat more. Among fallbacks
 *  (review 2, fix round 3): one with a scroll range (a scrollbar with no rows to scroll) is worse than one
 *  without visible text. */
function padScore(state: ContentState): number {
    return state.rendered ? state.level * 2 + (state.scrolls ? 1 : 0)
        : 1e6 + (state.scrolls ? 2 : 0) + (state.fallbackText ? 0 : 1);
}

interface MetricRow {
    category: string;
    nowValue: number;
    thenValue: number;
    sortOrder: number | null;
    change: number;
    /** Relative change, or null for a nonzero reading against a zero baseline. */
    changePct: number | null;
    rowFormat: string | null;       // "number" | "currency" | "percent" | null (use global)
    rowDirection: string | null;    // "upIsGood" | "downIsGood" | null (default upIsGood)
    direction: "positive" | "negative" | "neutral";
    selectionId: ISelectionId | null;
    categoryIndex: number;
    targetRangeLow: number | null;
    targetRangeHigh: number | null;
}

/** Mirrors motion.ts's own `prefers-reduced-motion` gate for this
 * visual's bespoke multi-element stagger choreography (connector +
 * then/now dots + labels + badge), which doesn't map onto a single
 * settle() keyframe call the way a text-only value swap does. The
 * now/then VALUE TEXT settle below does use settle() directly. */
function prefersReducedMotion(): boolean {
    try {
        return typeof window !== "undefined"
            && typeof window.matchMedia === "function"
            && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    } catch {
        return false;
    }
}


/** The "no value" glyph this visual already renders through utils.formatValue()
 *  for a null/NaN reading. Reused for an undefined relative change so the two
 *  gaps read identically (NEXUS cycle-09 §1). */
const NO_VALUE = "—";

/** A probe's font: the presentation attributes the measured text carries. */
interface ProbeFont { size: number; family: string; weight: string; style?: string; decoration?: string; tabular?: boolean }
interface TextBox { x: number; width: number }

/** Keep a left/right text pair inside [min, max] and at least 8px apart.
 *  Takes each text's x attribute and measured box; returns the new x
 *  attributes (1180.2.4 — computed before the row is drawn). */
function fitPairX(leftX: number, a: TextBox, rightX: number, b: TextBox, min: number, max: number): [number, number] {
    const gap = 8;
    let x = clamp(a.x, min, max - a.width);
    let y = clamp(b.x, min, max - b.width);
    if (x + a.width + gap > y) {
        x = clamp((x + a.width + y) / 2 - gap / 2 - a.width, min, max - a.width - b.width - gap);
        y = Math.max(y, x + a.width + gap);
    }
    return [leftX + x - a.x, rightX + y - b.x];
}

/** A per-row Format value the visual knows, normalised; anything else is null (use the global Value Format). */
function rowFormatOf(raw: string | null): "number" | "currency" | "percent" | null {
    const key = raw === null ? "" : raw.trim().toLowerCase();
    return key === "number" || key === "currency" || key === "percent" ? key : null;
}

/** #657 — resolve the display unit. "default" reproduces the previous hardcoded per-format
 *  behaviour exactly (currency -> auto, number -> none, otherwise auto). */
function unitFor(setting: string, effectiveFmt: string): string {
    if (setting && setting !== "default") return setting;
    return effectiveFmt === "number" ? "none" : "auto";
}

export class Visual implements IVisual {
    private target: HTMLElement;
    private host: IVisualHost;
    private eventService: IVisualEventService;
    private selectionManager: ISelectionManager;
    private tooltipService: ITooltipService;
    private localizationManager: ILocalizationManager;
    private scrollContainer: Selection<HTMLDivElement, unknown, null, undefined>;
    private titleEl: HTMLDivElement;
    private svg: Selection<SVGSVGElement, unknown, null, undefined>;
    private formattingSettings: VisualFormattingSettingsModel = new VisualFormattingSettingsModel();
    private formattingSettingsService: FormattingSettingsService;
    private previousData: string = "";
    private isHighContrast: boolean = false;
    private highContrastForeground: string = "";
    private highContrastBackground: string = "";

    // Conditional formatting (fx) state — Positive Colour (TRANS-04)
    private categoricalCategories: powerbi.DataViewCategoryColumn | undefined;
    private metadataObjects: powerbi.DataViewObjects | undefined;
    private wildcardInkCache = new Map<string, string>();
    private positiveColorHelper: ColorHelper | null = null;

    // Conditional formatting (fx) state — Now Value Colour (TEXT-02)
    private valueColorHelper: ColorHelper | null = null;

    // v3 card signature — one accent-tinted corner-bracket pair for the
    // whole card (this is a multi-row list visual, like Progress Bar
    // Card — the accent cyan is the card's own identity, distinct from
    // any row's direction colour).
    private cornerSignature: CardSignatureHandle | null = null;

    // v3 theme captured for renderTitle() (D-16 adaptive title default).
    private currentTheme: Theme = "light";
    /** The theme the accents (direction marks, corner brackets, glow) take: the forced mode's own, also with the
     *  fill off; otherwise currentTheme. */
    private accentTheme: Theme = "light";
    private fillOff = false;
    private pageInk = "#000000";
    /** The forced mode's own surface with the fill off (the neutral mark is judged on it); otherwise the surface. */
    private accentSurface = "#ffffff";
    /** Show Background off under a forced mode (never under high contrast). */
    private forcedOff = false;
    private currentSurface = "#ffffff";

    // Nexus Codex Theme (#819): the ONE resolved theme object for this
    // update(), resolved once in resolveTheme() and read by every renderer
    // (row list, title, empty state) — never resolved a second time.
    private codex: ResolvedCodexTheme | null = null;
    // The single background paint string that resolveTheme() produced, so
    // the row renderer repaints the container with the SAME answer rather
    // than deriving the surface again.
    private currentBackgroundCss = "";

    // Gradient-def bookkeeping so the beveled "now" dot's SVG
    // <radialGradient> defs are only (re)created once per row per
    // update(), not per attribute read.
    private gradientDefs: Selection<SVGDefsElement, unknown, null, undefined>;
    private borderRect: Selection<SVGRectElement, unknown, null, undefined>;

    private licenseGate: LicenseGate;

    private lastUpdateOptions: VisualUpdateOptions | null = null;
    private destroyed = false;

    // Comet mode: this instance's id-prefix number, and the count of rows parseData left out
    // because their change (or the domain they imply) overflows a finite double (1180.2.4).
    private readonly cometInstance: number = nextCometInstance();
    private unsupportedRangeRows = 0;

    /** The content padding applied by the last render (after clamping and the starvation rule). */
    private contentPadding: ContentPadding = ZERO_PADDING;
    /** Below the minimum drawing size the renderers lay out at a virtual height (Desktop round 1). */
    private freeHeightOverride: number | null = null;
    /** Desktop round 2: the x axis caption, then the tick-label row, are left out when they alone would
     *  make content that otherwise fits scroll (yieldChrome). */
    private captionShed = false;
    private ticksShed = false;
    /** Chrome yield forced after a draw showed the chrome cut at rest or causing the scroll range (see
     *  renderAt): 1 caption, 2 + tick labels, 3..6 the yieldChrome steps for notices and title. */
    private forcedShed = 0;
    /** Dumbbell only (review 2, finding 3): the width certified main chose between the chart and the
     *  Not-enough-space fallback at. A chart that main would not draw is not drawn, whatever width chrome
     *  yielding or below-minimum scaling hands the renderer; null outside a dumbbell render. */
    private certifiedWidth: number | null = null;

    private readonly contextMenuHandler = (event: MouseEvent): void => {
        const element = event.target instanceof Element ? event.target.closest(".metric-row") : null;
        const row = element ? select(element).datum() as MetricRow : undefined;
        this.selectionManager.showContextMenu(row?.selectionId || {}, { x: event.clientX, y: event.clientY });
        event.preventDefault();
        event.stopPropagation();
    };

    /** Selection as Power BI's own visuals behave (owner rule 2026-11-21): a click on empty space clears it. Row
     *  clicks stop propagation, so only clicks outside every row reach this. */
    private readonly emptyClickHandler = (event: MouseEvent): void => {
        if (event.target instanceof Element && event.target.closest(".metric-row")) return;
        event.stopPropagation();
        this.selectionManager.clear().then(() => this.applySelectionDim([]));
    };

    /** A row click or Enter/Space: ctrl, cmd or shift adds to the selection; the dimming follows the result. */
    private readonly selectRow = (id: ISelectionId, event: MouseEvent | KeyboardEvent): void => {
        this.selectionManager.select(id, event.ctrlKey || event.metaKey || event.shiftKey)
            .then(ids => this.applySelectionDim(ids as ISelectionId[]));
    };

    /** While a selection exists the selected rows draw at full strength and every other row dims, as Power BI's
     *  own visuals do. Opacity only, so no colour is rewritten; high contrast dims less so a dimmed row stays
     *  legible. With no selection the rows are left untouched. Runs after every render (an update equals a fresh
     *  mount) and from the host's select callback (bookmarks, another visual clearing it). */
    private applySelectionDim(ids?: ISelectionId[]): void {
        const selected = ids ?? (this.selectionManager.getSelectionIds() as ISelectionId[]) ?? [];
        const active = selected.length > 0;
        const dimmed = this.isHighContrast ? "0.6" : "0.4";
        this.svg?.selectAll<SVGGElement, MetricRow>(".metric-row").each(function (row) {
            const on = !active || (!!row?.selectionId && selected.some(id => id.equals(row.selectionId)));
            if (!on) this.style.opacity = dimmed;
            else if (this.style.opacity) this.style.removeProperty("opacity");
        });
    }

    constructor(options: VisualConstructorOptions) {

        // NO FREE TIER — an unlicensed user gets the whole visual blocked.

        // The check is async, so re-run the last update once it resolves.

        this.licenseGate = new LicenseGate(options.host, () => {

            if (this.lastUpdateOptions) this.update(this.lastUpdateOptions);

        }, "now-vs-then");
        this.target = options.element;
        this.host = options.host;
        this.eventService = options.host.eventService;
        this.selectionManager = options.host.createSelectionManager();
        this.tooltipService = options.host.tooltipService;
        this.localizationManager = options.host.createLocalizationManager();
        // The localization manager resolves displayNameKey only; no card before Content padding sets one,
        // so every other pane label is exactly what it was.
        this.formattingSettingsService = new FormattingSettingsService(this.localizationManager);

        this.scrollContainer = select(this.target)
            .append("div")
            .classed("now-vs-then-scroll", true)
            .style("width", "100%")
            .style("height", "100%")
            // overflow-y only. The chart is always sized to fit the container
            // width, so a HORIZONTAL scrollbar is never legitimate here — and
            // with plain `auto` one appeared permanently as soon as content was
            // taller than the viewport: the vertical scrollbar consumed ~15px of
            // inner width while the SVG was still set to the FULL viewport width
            // (Neil, 2026-07-30). The width is also reduced below; this is the
            // backstop.
            .style("overflow-x", "hidden")
            .style("overflow-y", "auto")
            .style("position", "relative");

        // Context menu. Listener on target AND on the inner scrollContainer —
        // the scrollContainer's padding/scroll-gutter regions don't bubble
        // contextmenu events reliably in PBI's sandbox, so a direct listener
        // is required to cover right-clicks in empty padding (Policy 1180.2.5).
        this.target.addEventListener("contextmenu", this.contextMenuHandler);
        (this.scrollContainer.node() as HTMLElement).addEventListener("contextmenu", this.contextMenuHandler);
        // Empty-space click clears the selection, on the same two elements for the same reason.
        this.target.addEventListener("click", this.emptyClickHandler);
        (this.scrollContainer.node() as HTMLElement).addEventListener("click", this.emptyClickHandler);
        this.selectionManager.registerOnSelectCallback((ids: ISelectionId[]) => this.applySelectionDim(ids));

        // Internal title (rendered inside iframe so right-click on it
        // satisfies Policy 1180.2.5 — same shared-card approach as
        // pbiKpiCard/pbiCallbackCard, D-13/D-14). A persistent HTML div,
        // NOT an SVG child — created before the svg so it stacks above the
        // chart in normal document flow inside scrollContainer (which is
        // in-flow, not the contextmenu-bearing target, so it cannot swallow
        // empty-space right-clicks, T-11-01).
        this.titleEl = this.scrollContainer.append("div")
            .classed("now-vs-then-title", true)
            .style("display", "none")
            .node() as HTMLDivElement;

        this.svg = this.scrollContainer
            .append("svg")
            .classed("now-vs-then-svg", true);

        this.gradientDefs = this.svg.append("defs") as unknown as
            Selection<SVGDefsElement, unknown, null, undefined>;

        this.borderRect = this.svg.append("rect")
            .classed("nvt-border", true)
            .attr("fill", "none")
            .style("pointer-events", "none") as unknown as
            Selection<SVGRectElement, unknown, null, undefined>;

        // Corner-bracket card signature — accent-tinted (the card's own
        // cyan identity, not any single row's direction colour), appended
        // to the scroll container (an HTML overlay above the SVG,
        // pointer-events:none) so it paints above every row.
        this.cornerSignature = makeCornerBrackets(
            this.scrollContainer.node() as HTMLElement,
            accentToken("dark"),
            { variant: "cornerBracket", mirror: true }
        );
    }

    public update(options: VisualUpdateOptions): void {
        if (this.destroyed) return;
        this.eventService.renderingStarted(options);
        this.lastUpdateOptions = options;

        if (this.licenseGate.blockedThisFrame(options.dataViews)) {
            this.target.style.display = "none";
            this.eventService.renderingFinished(options);
            return;
        }
        this.target.style.display = "";

        try {
            // High contrast detection
            const colorPalette = this.host.colorPalette as ISandboxExtendedColorPalette;
            this.isHighContrast = colorPalette.isHighContrast;
            if (this.isHighContrast) {
                this.highContrastForeground = colorPalette.foreground.value;
                this.highContrastBackground = colorPalette.background.value;
            }

            const dataView: DataView = options.dataViews && options.dataViews[0];
            this.formattingSettings = this.formattingSettingsService.populateFormattingSettingsModel(
                VisualFormattingSettingsModel, dataView
            );
            // Comet mode: a persisted enum value the visual never declared populates the slice as
            // undefined (formattingmodel getPropertyValue), so reset it to the first item before
            // anything reads `.value.value`. Visibility follows the resolved mode only; nothing is
            // persisted, so a hidden Style value survives a mode round trip.
            const cometCard = this.formattingSettings.comparisonCard;
            if (!cometCard.markStyle.value) cometCard.markStyle.value = cometCard.markStyle.items[0];
            if (!cometCard.cometStyle.value) cometCard.cometStyle.value = cometCard.cometStyle.items[0];
            cometCard.cometStyle.visible = resolveMarkStyle(cometCard.markStyle) === "comet";
            const requestedPadding = this.resolveContentPadding();

            const width = Math.max(0, options.viewport.width);
            const height = Math.max(0, options.viewport.height);
            // Set viewport size on scroll container
            this.scrollContainer.style("width", width + "px").style("height", height + "px");

            // The range notice (if any) belongs to the previous update only.
            this.removeRangeNotice();

            // Clear (re-creates <defs> below — selectAll("*") also removes it)
            this.svg.node()?.getAnimations({ subtree: true }).forEach(animation => animation.cancel());
            this.svg.selectAll("*").interrupt().on("mousemove mouseleave click keydown", null).remove();
            this.svg.attr("width", 0).attr("height", 0);
            this.clearScale();
            this.gradientDefs = this.svg.append("defs") as unknown as
                Selection<SVGDefsElement, unknown, null, undefined>;

            // ─── v3 theme pick + single HC fallback rule, computed once
            // and reused everywhere colour is resolved below (§8, D-16).
            // The ink is judged against the surface that is actually
            // VISIBLE — the Background card composited over the legacy
            // colour and the report theme behind it — not against a raw
            // fill hex that may be painted at any transparency, including
            // one that makes it invisible (NEXUS cycle-09 §4). The old
            // ladder trusted any non-white hex even at 100% transparency.
            // Nexus Codex Theme (#819) sits ABOVE that automatic pick:
            // resolveTheme() returns the auto answer untouched in Auto, and
            // the forced Codex surface/token set in Dark/Light/Neon.
            const background = this.resolveTheme();
            const codex = background.codex;
            this.codex = codex;
            this.currentSurface = background.surfaceHex;
            this.currentBackgroundCss = background.css;
            const theme: Theme = background.theme;
            this.currentTheme = theme;
            this.accentTheme = background.accentTheme;
            this.fillOff = background.fillOff;
            this.accentSurface = background.accentSurface;
            this.forcedOff = background.fillOff && this.formattingSettings.codexTheme.currentMode() !== "auto";
            // A forced mode owns the text inks (category labels, Now/Then
            // values, the visual title, axis titles) it was never given — an
            // untouched pane default is not a choice about the Codex surface —
            // and GUARDS the ones it was: forcedInk keeps an explicit ink that
            // still reads at 4.5:1 there. Direction/band/fx colours stay the
            // user's. Auto keeps every pane ink as-is.
            const hc = applyHighContrast(colorPalette, { fallbackColor: accentToken(theme) });
            const sc = this.scrollContainer.node() as HTMLElement;
            sc.style.boxSizing = "border-box";
            sc.style.backgroundColor = background.css;
            applyBorder(sc, this.formattingSettings.visualBorder, {
                hcActive: this.isHighContrast,
                hcColor: this.highContrastForeground,
                palette: this.host.colorPalette,
                metadataObjects: dataView?.metadata?.objects,
            });
            // Padding can never be larger than the box (border-box: the container would grow past
            // the viewport); each axis scales down to fit, the pane value is left as set.
            const borderX = sc.offsetWidth - sc.clientWidth;
            const borderY = sc.offsetHeight - sc.clientHeight;
            const fitPadding = (p: ContentPadding): ContentPadding => {
                const sx = Math.min(1, Math.max(0, width - borderX) / Math.max(1, p.left + p.right));
                const sy = Math.min(1, Math.max(0, height - borderY) / Math.max(1, p.top + p.bottom));
                if (sx === 1 && sy === 1) return p;
                return { top: Math.floor(p.top * sy), right: Math.floor(p.right * sx), bottom: Math.floor(p.bottom * sy), left: Math.floor(p.left * sx) };
            };
            this.applyContentPadding(sc, fitPadding(requestedPadding));

            // Corner-bracket re-tint each update (created once in the constructor).
            applyCardSignature(this.cornerSignature, this.formattingSettings.cardSignature, {
                autoHex: neonColorFor(accentToken(this.accentTheme), codex),
                flareHex: flareHexFor(codex),
                hcActive: hc.active,
                hcColor: hc.color,
                mirror: true,
                // Neon hands the card signature the card's glow budget; every
                // other mode keeps the shipped dark-only 55 / light-only 0.
                glowMix: hc.active ? 0 : codex.neon ? codex.glow : (this.accentTheme === "dark" ? 55 : 0),
                muted: false,
            });

            this.categoricalCategories = dataView?.categorical?.categories?.[0];
            this.metadataObjects = dataView?.metadata?.objects;
            this.wildcardInkCache.clear();

            let rows = this.parseData(dataView);
            // 1180.2.4: a reading that cannot be placed on the domain the renderer actually uses
            // is never drawn as Infinity/NaN or as zero. Only the domains in use are checked:
            // independent axes check each row's own domain (an unplaceable row is omitted and
            // counted, the others render); the shared axis checks the shared domain and its
            // padding. Target bounds enter a domain wherever the renderers put them (always,
            // shown or not), exactly as before the guard existed.
            const axisMode = (this.formattingSettings.axisCard.axisMode.value?.value as string) || "shared";
            if (axisMode === "perCategory") {
                rows = rows.filter(row => {
                    if (this.rowDomainUsable(row)) return true;
                    this.unsupportedRangeRows++;
                    return false;
                });
            }
            const rangeOverflow = rows.length > 0 && axisMode !== "perCategory" && !this.sharedDomainUsable(rows);
            if (rows.length === 0 || rangeOverflow) {
                this.titleEl.style.display = "none";
                applyCardSignature(this.cornerSignature, this.formattingSettings.cardSignature, {
                    autoHex: neonColorFor(accentToken(this.accentTheme), codex), hcActive: hc.active, hcColor: hc.color, mirror: true, muted: true,
                    flareHex: flareHexFor(codex),
                });
                const ep = fitPadding(requestedPadding);
                this.renderEmpty(Math.max(0, sc.clientWidth - ep.left - ep.right),
                    Math.max(0, sc.clientHeight - ep.top - ep.bottom), theme,
                    rangeOverflow || this.unsupportedRangeRows > 0 ? "Visual_UnsupportedRange_All" : "Visual_EmptyState");
                this.eventService.renderingFinished(options);
                return;
            }

            this.renderTitle();

            // ─── Conditional formatting (fx) wiring — Positive Colour
            // (TRANS-04). A bare `instanceKind: ConstantOrRule` declaration
            // in settings.ts does not make the fx button functional on its
            // own (Pitfall 5) — it also needs a `selector` (dataViewWildcard,
            // so a rule can match this measure's category instances/totals)
            // and an `altConstantSelector` bound to a concrete selectionId
            // for the "set for all" swatch edit path. Resolved per-row at
            // render via ColorHelper.getColorForMeasure against each
            // category's own per-instance object overrides
            // (categoricalCategories.objects[categoryIndex]).
            const positiveColorSlice = this.formattingSettings.comparisonCard.positiveColor;
            positiveColorSlice.selector = dataViewWildcard.createDataViewWildcardSelector(
                dataViewWildcard.DataViewWildcardMatchingOption.InstancesAndTotals
            );
            positiveColorSlice.altConstantSelector = undefined; // card-level constant persistence: swatch edits apply to ALL instances + round-trip into the pane (first-instance binding persisted a row-0-only override); fx rules stay per-instance via the wildcard selector;
            // Untouched positive default -> the direction law (lime), so
            // the fx helper (which returns its seed when no rule) resolves
            // to the design colour, not the legacy teal (#007064).
            const posSeed = positiveColorSlice.value.value === "#007064"
                ? directionColor(1, this.accentTheme) : positiveColorSlice.value.value;
            this.positiveColorHelper = new ColorHelper(
                this.host.colorPalette,
                { objectName: "comparisonSettings", propertyName: "positiveColor" },
                posSeed
            );

            // ─── Conditional formatting (fx) wiring — Now Value Colour
            // (TEXT-02). Same wildcard-selector + altConstantSelector +
            // ColorHelper.getColorForMeasure pattern as Positive Colour
            // above, targeting the "nowValue" measure role so a fx rule
            // resolves against the bound Now Value field.
            const valueColorSlice = this.formattingSettings.labelCard.valueColor;
            valueColorSlice.selector = dataViewWildcard.createDataViewWildcardSelector(
                dataViewWildcard.DataViewWildcardMatchingOption.InstancesAndTotals
            );
            valueColorSlice.altConstantSelector = undefined; // card-level constant persistence: swatch edits apply to ALL instances + round-trip into the pane (first-instance binding persisted a row-0-only override); fx rules stay per-instance via the wildcard selector;
            // Seed with the theme-ADAPTED default: the Now value reads
            // getColorForMeasure (returns this seed when no fx rule), so a
            // raw #333333 seed made the value dark-on-dark (Neil 2026-07-13).
            // #819: a forced Codex mode adapts this seed too — otherwise a
            // report whose Now value ink was picked for a white card seeds the
            // fx helper with near-black text on the Codex dark surface. Rule 3
            // (forcedInk): an EXPLICIT seed survives a forced mode when it still
            // reads on that mode's surface. Only the constant swatch passes
            // through here — an fx RULE resolves later in getColorForMeasure and
            // is never overridden.
            const adaptedValueDefault = this.guardInk(
                valueColorSlice.value.value,
                this.readableInk(theme === "dark" ? surfaceTokens("dark").text : "#333333"),
                codex, valueColorSlice.value.value === "#333333");
            this.valueColorHelper = new ColorHelper(
                this.host.colorPalette,
                { objectName: "labelSettings", propertyName: "valueColor" },
                adaptedValueDefault
            );

            // Check if data actually changed (to decide whether to animate)
            const dataKey = JSON.stringify(rows.map(r => [r.category, r.nowValue, r.thenValue]));
            const shouldAnimate = dataKey !== this.previousData;
            this.previousData = dataKey;

            // Axis title settings
            const axisSettings = this.formattingSettings.axisCard;
            const showAxisTitles = axisSettings.showAxisTitles.value;
            const xAxisTitleText = axisSettings.xAxisTitle.value || "";
            const yAxisTitleText = axisSettings.yAxisTitle.value || "";

            // Let the browser allocate border and scrollbar space, including
            // the title's actual wrapped height, before measuring the plot.
            // Content padding narrows the width handed to the renderers; with no padding every
            // measurement below is the one made before the setting existed.
            const isDumbbell = resolveMarkStyle(this.formattingSettings.comparisonCard.markStyle) === "dumbbell";
            const cometStyle = resolveCometStyle(this.formattingSettings.comparisonCard.cometStyle);
            // Comet only: the host marked the data as segmented, or the category cap was reached,
            // so the rows received may not be all the rows there are.
            let cometIncomplete = false;
            if (!isDumbbell) {
                cometIncomplete = !!dataView?.metadata?.segment
                    || (this.categoricalCategories?.values?.length ?? 0) >= CATEGORY_CAP;
            }
            // 1180.2.4: rows left out for overflow are announced, never drawn as zero. The notices go
            // in before the chart is laid out so their height is part of the fit (Desktop round 1).
            if (this.unsupportedRangeRows > 0) this.appendRangeNotice();
            if (cometIncomplete) this.appendDataNotice();
            const draw = (list: MetricRow[], drawWidth: number): { drawn: boolean; level: number } => {
                if (isDumbbell) {
                    this.svg.attr("height", this.computeContentHeight(list));
                    this.svg.attr("width", drawWidth);
                    const drawn = this.renderDumbbell(list, drawWidth, shouldAnimate, showAxisTitles, this.captionShed ? "" : xAxisTitleText, yAxisTitleText, theme, hc);
                    return { drawn, level: this.dumbbellLevel };
                }
                // Comet: the same rows, scales, formatters and interactions, drawn by cometStyles.ts.
                const ctx = this.buildCometContext(list, drawWidth, shouldAnimate, theme, hc);
                this.svg.attr("height", computeCometContentHeight(cometStyle, list.length, ctx));
                this.svg.attr("width", drawWidth);
                const drawn = renderComet(cometStyle, ctx, this.contentFreeHeight());
                return { drawn, level: ctx.layoutLevel ?? 0 };
            };
            // Content height of the whole list. It does not depend on the width (rows, fonts and the
            // axis extras only), so it is known before the scrollbar question is settled.
            const heightOf = (list: MetricRow[]): number => isDumbbell
                ? this.computeContentHeight(list)
                : computeCometContentHeight(cometStyle, list.length, this.buildCometContext(list, 0, false, theme, hc));
            let renders = 0;
            const renderAt = (requestedP: ContentPadding): ContentState => {
                if (renders++ > 0) this.resetSvg();
                const p = fitPadding(requestedP);
                this.applyContentPadding(sc, p);
                // Only with no content padding requested (the setting main does not have): a padded card has
                // no certified counterpart, and the starvation rule judges it against its own padding-0 render.
                this.certifiedWidth = isDumbbell && paddingIsZero(requestedPadding)
                    ? this.certifiedDrawWidth(sc, p, () => heightOf(rows)) : null;
                this.fitChrome(p);
                this.captionShed = this.forcedShed >= 1;
                this.ticksShed = this.forcedShed >= 2;
                this.chromeSteps().slice(0, Math.max(0, this.forcedShed - 2)).forEach(step => step());
                // Desktop round 2 (owner, 2026-11-19: "the scrollbars should be there if the window isn't
                // wide enough to show the details"): every row is drawn and the rows scroll, exactly as in
                // the certified visual. Chrome (title, notices, the x axis caption) is never the reason for
                // a scrollbar: when the rows alone would fit but the chrome pushes the content past the
                // box, the chrome yields one step at a time until it fits.
                const inner = Math.max(0, sc.clientHeight - p.top - p.bottom);
                let contentH = heightOf(rows);
                const yielded = this.yieldChrome(inner, contentH, (level: number) => {
                    this.captionShed = level >= 1 || this.forcedShed >= 1;
                    this.ticksShed = level >= 2 || this.forcedShed >= 2;
                    contentH = heightOf(rows);
                    return contentH;
                }, () => heightOf(rows.slice(0, 1)));
                const free = Math.max(0, this.contentFreeHeight());
                // Round 6 (T27, owner Desktop round 2: every row stays in the DOM and the rows scroll, no
                // "+N more" notice): rows are always drawn at their own size, never shrunk. Only when not even
                // the first row fits the room is the card small: the title gives up its wrap first (one
                // ellipsized line) and the axis caption and tick-label row yield (chromeSteps order); if a row
                // then fits, every row is drawn and they scroll; if not, the body says "Enlarge to see N rows"
                // (drawEnlargeMessage). Round 7: the last row in view may be cut by the bottom edge, as in Power
                // BI's own table: that cut row is the cue that more rows scroll (no whole-row clip, no snap).
                const h1 = heightOf(rows.slice(0, 1));
                let small = free < h1 - 0.5 && h1 > 0;
                let fitLevel = 0;
                let smallCard = false;
                if (small && free > 0) {
                    smallCard = true;
                    fitLevel = FIT_SCALED;
                    const titleFlows = this.titleEl.style.display !== "none" && this.titleEl.getAttribute("data-nvt-shed") !== "true";
                    if (titleFlows && this.titleEl.getAttribute("data-nvt-fit") !== "line") this.chromeToLine(this.titleEl);
                    this.captionShed = true;
                    this.ticksShed = true;
                    contentH = heightOf(rows);
                    small = heightOf(rows.slice(0, 1)) > Math.max(0, this.contentFreeHeight()) + 0.5;
                }
                // The scrollbar (if any) takes its width before the width is read: the svg gets its final
                // height first, so a horizontal scroll range never opens (same order as the certified build).
                this.svg.attr("height", small ? 0 : contentH);
                const drawWidth = Math.max(0, sc.clientWidth - p.left - p.right);
                let result: { drawn: boolean; level: number };
                if (!small) {
                    result = draw(rows, drawWidth);
                } else {
                    // Not one row fits, or no height at all is left for the drawing (review 2, finding 2): the
                    // fallback still carries its accessible explanation, as both renderers write it.
                    this.svg.append("title").text(enlargeText(rows.length)); // the fallback's accessible name
                    result = { drawn: false, level: 0 };
                }
                const fitted = [this.titleEl, ...this.notices()].some(el => el.hasAttribute("data-nvt-fit"));
                if (!result.drawn && !smallCard && (yielded || fitted)) {
                    // The chart does not draw at all (too narrow), so nothing is gained by yielding or fitting
                    // the chrome: the Not-enough-space screen keeps the chrome as the certified visual draws
                    // it when that fits the box whole, and otherwise as fitChrome alone leaves it.
                    this.resetSvg();
                    this.restoreChrome(p, inner);
                    this.captionShed = false;
                    this.ticksShed = false;
                    contentH = heightOf(rows);
                    this.svg.attr("height", contentH);
                    result = draw(rows, Math.max(0, sc.clientWidth - p.left - p.right));
                }
                // yieldChrome judges the unscaled content. Below the minimum the drawing is scaled, so the
                // drawn result is checked too: (a) while the rows scroll, the caption and the tick-label row
                // scroll with them below the rows, as in the certified visual, but squeezed rows can leave one
                // of them straddling the viewport's bottom edge at rest: it is left out instead of half drawn;
                // (b) a scroll range while every row fits the room is chrome-caused: the chrome yields one
                // more step (caption, tick labels, notices, title) and the content is drawn again.
                let need = 0;
                if (result.drawn) {
                    need = this.chromeCutAtRest(sc);
                    // A notice (below the chart, in flow) straddling the bottom edge: one line, then shed.
                    const edge = sc.getBoundingClientRect().top + sc.clientTop + sc.clientHeight;
                    if (this.forcedShed < 4 && this.notices().some(n => {
                        if (n.style.display === "none" || n.getAttribute("data-nvt-shed") === "true") return false;
                        const b = n.getBoundingClientRect();
                        return b.top < edge - 0.5 && b.bottom > edge + 0.5;
                    })) need = Math.max(need, 3, this.forcedShed + 1);
                    const lastRow = this.svg.selectAll<SVGGElement, unknown>(".metric-row").nodes().pop();
                    const roomBottom = sc.getBoundingClientRect().top + sc.clientTop + sc.clientHeight - p.bottom;
                    if (sc.scrollHeight > sc.clientHeight && lastRow && lastRow.getBoundingClientRect().bottom <= roomBottom + 0.5
                        && this.forcedShed < 2 + this.chromeSteps().length) {
                        need = Math.max(need, this.forcedShed + 1);
                    }
                }
                if (need > this.forcedShed) {
                    const before = this.forcedShed;
                    this.forcedShed = need;
                    try {
                        return renderAt(requestedP);
                    } finally {
                        this.forcedShed = before;
                    }
                }
                // The fallback is sized here, not after the padding search (review 2, finding 1), so the
                // scroll range the search judges is the settled one: after the svg takes the room left under
                // the title, the gutter changes and the title rewraps.
                if (!result.drawn) {
                    this.sizeFallback(sc);
                    // Round 5 item 2: a card too small for one row never leaves an empty body.
                    if (this.svg.select("text").empty()) this.drawEnlargeMessage(sc, rows.length, theme);
                }
                this.appendShedTitle();
                return { rendered: result.drawn, level: result.level + fitLevel, fallbackText: !this.svg.select("text").empty(),
                    scrolls: result.drawn ? sc.scrollHeight > sc.clientHeight : this.hasScrollRange(sc) };
            };
            // Starvation rule: padding yields before the content does. When the requested padding
            // leaves the content in a worse state (a dropped column, fitted text, scaled below the
            // minimum, the Not-enough-space fallback) than it has with no padding, all four sides shrink
            // by the same factor, in eighths toward 0, to the largest padding that keeps that state.
            const requested = requestedPadding;
            let state = renderAt(requested);
            if (padScore(state) > 0 && !paddingIsZero(requested)) {
                const floor = padScore(renderAt(ZERO_PADDING));
                if (padScore(state) > floor) {
                    let lo = 0, hi = PADDING_STEPS;
                    while (hi - lo > 1) {
                        const mid = (lo + hi) >> 1;
                        if (padScore(renderAt(scalePadding(requested, mid))) <= floor) lo = mid; else hi = mid;
                    }
                    state = renderAt(scalePadding(requested, lo));
                } else {
                    state = renderAt(requested);
                }
            }
            // A view with zero drawn rows has zero scroll range (review 2, finding 1): padding yields first,
            // then the notices and the title, one step at a time, re-sized at the settled width after each.
            if (!state.rendered && state.scrolls && !paddingIsZero(this.contentPadding)) state = renderAt(ZERO_PADDING);
            if (!state.rendered && state.scrolls) {
                for (const step of this.chromeSteps()) {
                    if (!this.hasScrollRange(sc)) break;
                    step();
                    this.sizeFallback(sc);
                }
                this.svg.selectAll("title.nvt-shed-title").remove();
                this.appendShedTitle();
            }

            this.applySelectionDim();
            this.eventService.renderingFinished(options);
        } catch (e) {
            this.eventService.renderingFailed(options, String(e));
        }
    }

    /** Content padding from the pane, clamped; the clamped value is what the pane then shows. */
    private resolveContentPadding(): ContentPadding {
        const card = this.formattingSettings.contentPadding;
        const p: ContentPadding = { ...ZERO_PADDING };
        for (const side of PADDING_SIDES) {
            p[side] = sanitizePadding(card[side].value);
            card[side].value = p[side];
        }
        return p;
    }

    /** The inset lives on the scroll container (inside the root, which stays edge to edge). */
    private applyContentPadding(sc: HTMLElement, p: ContentPadding): void {
        this.contentPadding = p;
        if (paddingIsZero(p)) sc.style.removeProperty("padding");
        else sc.style.padding = `${p.top}px ${p.right}px ${p.bottom}px ${p.left}px`;
    }

    /** Height left for the chart under the title, inside the content padding. */
    private contentFreeHeight(): number {
        if (this.freeHeightOverride !== null) return this.freeHeightOverride;
        const sc = this.scrollContainer.node() as HTMLElement;
        // Only in-flow chrome takes height: a shed title or notice is out of flow (fitChrome).
        const flow = (el: HTMLElement | null): number => el && el.getAttribute("data-nvt-shed") !== "true" ? el.offsetHeight : 0;
        let notices = 0;
        sc.querySelectorAll<HTMLElement>(".nvt-range-notice, .nvt-data-notice").forEach(n => { notices += flow(n); });
        return sc.clientHeight - this.contentPadding.top - this.contentPadding.bottom - flow(this.titleEl) - notices;
    }

    /** The width certified main judged the dumbbell at: the chrome as main draws it, in flow, and the svg at
     *  the whole list's height (caption and tick labels on) and zero width, so a layout that scrolls on main
     *  gives the scrollbar its width first. The svg goes back to zero size; fitChrome then refits the chrome. */
    private certifiedDrawWidth(sc: HTMLElement, p: ContentPadding, fullHeight: () => number): number {
        [this.titleEl, ...this.notices()].forEach(el => this.clearChromeFit(el));
        this.captionShed = false;
        this.ticksShed = false;
        this.svg.attr("width", 0).attr("height", fullHeight());
        const width = Math.max(0, sc.clientWidth - p.left - p.right);
        this.svg.attr("width", 0).attr("height", 0);
        return width;
    }

    /** The fallback takes the room left under the title, written once as certified main writes it (main's
     *  size can be stale once its write removes the gutter: measured at 110x420, seven rows, title on, main
     *  writes 344 where the settled room is 360; a second write would change that fitted legacy render).
     *  Whatever scroll range is left after the write is then judged by the caller. */
    private sizeFallback(sc: HTMLElement): void {
        const p = this.contentPadding;
        this.svg.attr("height", Math.max(0, this.contentFreeHeight()));
        this.svg.attr("width", Math.max(0, sc.clientWidth - p.left - p.right));
    }

    /** Round 5 item 2 (owner sample at 160x100 drew the wrapped title over an empty card): when not one row
     *  can be drawn and the fallback wrote no text, the title gives up its wrap first (one ellipsized line),
     *  then, if the body still has no line of room, it is shed; the body says "Enlarge to see N rows" in the
     *  mode ink, fitted as the setup message is (wrap, 14px down to 9px, ellipsis, full text as its title). */
    private drawEnlargeMessage(sc: HTMLElement, n: number, theme: Theme): void {
        const p = this.contentPadding;
        const inFlow = (): boolean => this.titleEl.style.display !== "none" && this.titleEl.getAttribute("data-nvt-shed") !== "true";
        if (inFlow() && this.titleEl.getAttribute("data-nvt-fit") !== "line") {
            this.chromeToLine(this.titleEl);
            this.sizeFallback(sc);
        }
        if (inFlow() && this.contentFreeHeight() < 9 * 1.25) {
            this.chromeToShed(this.titleEl);
            this.sizeFallback(sc);
        }
        const width = Math.max(0, sc.clientWidth - p.left - p.right);
        const height = Math.max(0, this.contentFreeHeight());
        const ink = this.isHighContrast ? this.highContrastForeground
            : this.readableInk(theme === "dark" ? surfaceTokens("dark").text : "#1a1a1a");
        this.svg.append("text").classed("nvt-enlarge", true)
            .attr("x", width / 2).attr("y", height / 2)
            .attr("text-anchor", "middle")
            .attr("dominant-baseline", "central")
            .attr("font-size", "14px")
            .attr("fill", ink)
            .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
            .text(enlargeText(n));
        this.fitEmptyMessage(width, height);
    }

    private hasScrollRange(sc: HTMLElement): boolean {
        return sc.scrollHeight > sc.clientHeight || sc.scrollWidth > sc.clientWidth;
    }

    /** Desktop round 1: the title and the notices fit the box or are shed, never half drawn. A title
     *  taller than 40% of the box becomes one ellipsized line (full text in its tooltip); a line still
     *  taller than half the box is shed visually and stays the accessible name. Notices do the same
     *  at 25% / 35%. Nothing here changes a box where the chrome already fits. */
    private fitChrome(p: ContentPadding): void {
        const sc = this.scrollContainer.node() as HTMLElement;
        const box = Math.max(0, sc.clientHeight - p.top - p.bottom);
        const fit = (el: HTMLElement, line: number, shed: number): void => {
            this.clearChromeFit(el);
            if (el.style.display === "none" || el.offsetHeight <= box * line) return;
            this.chromeToLine(el);
            if (el.offsetHeight <= box * shed) return;
            this.chromeToShed(el);
        };
        fit(this.titleEl, 0.4, 0.5);
        this.notices().forEach(n => fit(n, 0.25, 0.35));
    }

    /** The chrome as the certified visual draws it when that fits the box whole; otherwise fitChrome's. */
    private restoreChrome(p: ContentPadding, box: number): void {
        const chrome = [this.titleEl, ...this.notices()];
        chrome.forEach(el => this.clearChromeFit(el));
        const total = chrome.reduce((sum, el) => sum + (el.style.display === "none" ? 0 : el.offsetHeight), 0);
        if (total > box + 0.5) this.fitChrome(p);
    }

    private clearChromeFit(el: HTMLElement): void {
        for (const prop of ["white-space", "overflow", "text-overflow", "position", "top", "left", "width", "height", "clip-path", "pointer-events"]) el.style.removeProperty(prop);
        el.removeAttribute("title");
        el.removeAttribute("data-nvt-fit");
        el.removeAttribute("data-nvt-shed");
    }

    private notices(): HTMLElement[] {
        return Array.from((this.scrollContainer.node() as HTMLElement).querySelectorAll<HTMLElement>(".nvt-range-notice, .nvt-data-notice"));
    }

    /** One ellipsized line; the full text is the tooltip. */
    private chromeToLine(el: HTMLElement): void {
        el.style.whiteSpace = "nowrap";
        el.style.overflow = "hidden";
        el.style.textOverflow = "ellipsis";
        el.setAttribute("title", el.textContent || "");
        el.setAttribute("data-nvt-fit", "line");
    }

    /** Shed visually (out of flow, clipped to nothing); it stays the accessible name. */
    private chromeToShed(el: HTMLElement): void {
        if (el.getAttribute("data-nvt-fit") !== "line") this.chromeToLine(el);
        el.style.position = "absolute";
        el.style.top = "0";
        el.style.left = "0";
        el.style.width = "1px";
        el.style.height = "1px";
        el.style.clipPath = "inset(50%)";
        el.style.pointerEvents = "none";
        el.setAttribute("data-nvt-shed", "true");
    }

    /** Desktop round 2: chrome is never the reason for a scrollbar. When the content plus the in-flow
     *  title and notices is taller than the box but the rows alone would fit, the chrome yields in order
     *  until it fits: the x axis caption goes, then the tick-label row (the gridlines stay), the notices
     *  drop to one line, the notices are shed, the title drops to one line, the title is shed. When the
     *  rows alone do not fit, they scroll and the chrome is left exactly as it was (the certified layout).
     *  `setShed(level)` re-measures the content height: 0 everything, 1 without the caption, 2 without
     *  the caption and the tick labels. */
    private yieldChrome(inner: number, contentH: number, setShed: (level: number) => number, oneRow: () => number): boolean {
        const flow = (el: HTMLElement): number => el.style.display === "none" || el.getAttribute("data-nvt-shed") === "true" ? 0 : el.offsetHeight;
        let h = contentH;
        const fits = (): boolean => flow(this.titleEl) + this.notices().reduce((sum, n) => sum + flow(n), 0) + h <= inner + 0.5;
        if (fits()) return false;
        if (setShed(2) > inner + 0.5) {
            setShed(0);
            return false;
        }
        h = setShed(1);
        if (fits()) return true;
        h = setShed(2);
        const steps = this.chromeSteps();
        for (const [i, step] of steps.entries()) {
            if (fits()) return true;
            // Desktop round 3 (coordinator call, owner may veto; Arrow 300x200, 7 rows): the one-line title stays and
            // the rows scroll; the title is shed only when the title and one row cannot both fit.
            if (i === steps.length - 1 && flow(this.titleEl) + this.notices().reduce((sum, n) => sum + flow(n), 0)
                + oneRow() <= inner + 0.5) return true;
            step();
        }
        return true;
    }

    /** The chrome yield steps after the caption and the tick labels, in order: the notices drop to one
     *  line, the notices are shed, the title drops to one line, the title is shed. */
    private chromeSteps(): Array<() => void> {
        const flow = (el: HTMLElement): number => el.style.display === "none" || el.getAttribute("data-nvt-shed") === "true" ? 0 : el.offsetHeight;
        return [
            () => this.notices().forEach(n => { if (flow(n) > 0 && n.getAttribute("data-nvt-fit") !== "line") this.chromeToLine(n); }),
            () => this.notices().forEach(n => { if (flow(n) > 0) this.chromeToShed(n); }),
            () => { if (flow(this.titleEl) > 0 && this.titleEl.getAttribute("data-nvt-fit") !== "line") this.chromeToLine(this.titleEl); },
            () => { if (flow(this.titleEl) > 0) this.chromeToShed(this.titleEl); },
        ];
    }

    /** 2 when a tick label, 1 when the x axis caption, is cut by the scroll viewport's bottom edge at rest
     *  (top above the edge, bottom below it); 0 when neither is. */
    private chromeCutAtRest(sc: HTMLElement): number {
        const edge = sc.getBoundingClientRect().top + sc.clientTop + sc.clientHeight;
        const cut = (selector: string): boolean => Array.from(this.svg.node()?.querySelectorAll(selector) ?? []).some(el => {
            const b = el.getBoundingClientRect();
            return (b.width > 0 || b.height > 0) && b.top < edge - 0.5 && b.bottom > edge + 0.5;
        });
        return cut(".axis-tick-label") ? 2 : cut(".x-axis-title") ? 1 : 0;
    }

    /** The shed title stays reachable by tooltip over the chart. */
    private appendShedTitle(): void {
        if (this.titleEl.getAttribute("data-nvt-shed") === "true" && this.titleEl.textContent) {
            this.svg.insert("title", ":first-child").classed("nvt-shed-title", true).text(this.titleEl.textContent);
        }
    }

    /** Remove a previous render's below-minimum scaling (no attribute is written when none was set). */
    private clearScale(): void {
        const node = this.svg.node();
        if (!node) return;
        node.removeAttribute("viewBox");
        node.removeAttribute("preserveAspectRatio");
    }

    /** The same clear update() makes, for a re-render inside one update (starvation rule). */
    private resetSvg(): void {
        this.svg.node()?.getAnimations({ subtree: true }).forEach(animation => animation.cancel());
        this.svg.selectAll("*").interrupt().on("mousemove mouseleave click keydown", null).remove();
        this.svg.attr("width", 0).attr("height", 0);
        this.clearScale();
        this.gradientDefs = this.svg.append("defs") as unknown as
            Selection<SVGDefsElement, unknown, null, undefined>;
    }

    private parseData(dataView: DataView): MetricRow[] {
        this.unsupportedRangeRows = 0;
        if (!dataView?.categorical?.categories?.[0]?.values?.length) return [];

        const catColumn = dataView.categorical.categories[0];
        const cats = catColumn.values;
        const vals = dataView.categorical.values || [];

        // Build role → column index map by checking ALL role keys per column
        const roleMap: Record<string, number> = {};
        for (let i = 0; i < vals.length; i++) {
            const roles = vals[i].source.roles;
            if (roles) {
                for (const roleName of Object.keys(roles)) {
                    if (roles[roleName]) {
                        roleMap[roleName] = i;
                    }
                }
            }
        }

        const rows: MetricRow[] = [];
        for (let r = 0; r < cats.length; r++) {
            const getNum = (role: string): number | null => {
                if (roleMap[role] === undefined) return null;
                const raw = vals[roleMap[role]].values[r];
                if (raw === null || raw === undefined) return null;
                if (typeof raw !== "number" && typeof raw !== "string") return null;
                if (typeof raw === "string" && raw.trim() === "") return null;
                const n = Number(raw);
                return Number.isFinite(n) ? n : null;
            };

            const getStr = (role: string): string | null => {
                if (roleMap[role] === undefined) return null;
                const raw = vals[roleMap[role]].values[r];
                if (raw === null || raw === undefined) return null;
                return String(raw);
            };

            const nowVal = getNum("nowValue");
            const thenVal = getNum("thenValue");
            if (nowVal === null || thenVal === null) continue;

            const change = nowVal - thenVal;
            // 1180.2.4: two finite readings can still differ by more than a double holds
            // (MAX_VALUE - -MAX_VALUE is Infinity). Such a row has no honest geometry or
            // change: leave it out and count it for the notice, never draw it as zero.
            if (!Number.isFinite(change)) { this.unsupportedRangeRows++; continue; }
            // A zero baseline has no relative change to express. The old
            // fallback reported EVERY rise from zero as "+0.0%" — 0 -> 10 read
            // as no movement at all (NEXUS cycle-09 §1). null means "no
            // baseline": the badge and the tooltip render the same em-dash
            // utils.formatValue() already uses for a missing reading. The raw
            // `change` is untouched and still drives arrow/direction/absolute.
            const changePctRaw = thenVal !== 0 ? (change / Math.abs(thenVal)) * 100 : nowVal === 0 ? 0 : null;
            // 1180.2.4: a finite change over a tiny base can overflow to Infinity. No value
            // (the same em-dash path as a zero baseline), never "Infinity%" and never zero.
            const changePct = changePctRaw !== null && !Number.isFinite(changePctRaw) ? null : changePctRaw;

            // Per-row format and direction from data roles
            // Registered change: a per-row Format the visual does not know (a typo, "bogus", "auto") falls back
            // to the global Value Format, as the user guide states; it no longer prints as a plain number.
            // Letter case and surrounding spaces are not a different format ("Currency " is currency).
            const rowFormat = rowFormatOf(getStr("format"));
            const rowDirection = getStr("direction");

            // Determine visual direction based on change sign + downIsGood semantics
            let direction: "positive" | "negative" | "neutral";
            if (change === 0) {
                direction = "neutral";
            } else if (rowDirection === "downIsGood") {
                // For metrics like cost/stockouts, a decrease is good (positive)
                direction = change < 0 ? "positive" : "negative";
            } else {
                // Default: upIsGood — an increase is positive
                direction = change > 0 ? "positive" : "negative";
            }

            const selectionId = this.host.createSelectionIdBuilder()
                .withCategory(catColumn, r)
                .createSelectionId();

            rows.push({
                category: String(cats[r] ?? ""),
                nowValue: nowVal,
                thenValue: thenVal,
                sortOrder: getNum("sortOrder"),
                change,
                changePct,
                rowFormat,
                rowDirection,
                direction,
                selectionId,
                categoryIndex: r,
                targetRangeLow: getNum("targetRangeLow"),
                targetRangeHigh: getNum("targetRangeHigh")
            });
        }

        // Sort by sortOrder if available
        rows.sort((a, b) => {
            if (a.sortOrder !== null && b.sortOrder !== null) return a.sortOrder - b.sortOrder;
            if (a.sortOrder !== null) return -1;
            if (b.sortOrder !== null) return 1;
            return 0;
        });

        return rows;
    }

    /** The ONE effective background (NEXUS cycle-09 §4).
     *
     *  Layer order, explicit rather than emergent from paint order: the legacy
     *  Style-card colour is the BASE (opaque when set), the shared Background
     *  card paints on top of it at its own transparency, and whatever is behind
     *  the visual — the report theme's palette background — shows through when
     *  neither is opaque.
     *
     *  `surfaceHex` is that stack composited: the colour a viewer actually
     *  sees, and therefore the only honest thing to judge adaptive ink against.
     *  A fill nobody can see no longer votes on the theme — black at 100%
     *  transparency over a white page chose light-on-white text before.
     *
     *  `css` is painted once, by the scroll container alone. With a legacy
     *  colour underneath the stack is opaque, so the composited hex IS the
     *  surface; without one the card must stay exactly as see-through as the
     *  user asked, so the alpha is preserved instead of being flattened. */
    private resolveBackground(): { css: string; surfaceHex: string } {
        if (this.isHighContrast) {
            return { css: this.highContrastBackground, surfaceHex: this.highContrastBackground };
        }
        const palette = this.host.colorPalette as ISandboxExtendedColorPalette;
        const behindHex = palette?.background?.value || "#ffffff";
        const legacyHex = (this.formattingSettings.styleCard.backgroundColor.value?.value || "").trim();
        const bgHex = this.formattingSettings.background.backgroundColor.value?.value ?? "#ffffff";
        const bgTransparencyPct = this.formattingSettings.background.transparency.value ?? 100;
        return {
            css: legacyHex
                ? compositeOver(bgHex, bgTransparencyPct, legacyHex)
                : toRgba(bgHex, bgTransparencyPct),
            surfaceHex: compositeOver(bgHex, bgTransparencyPct, legacyHex || behindHex),
        };
    }

    /** The ONE theme resolution per update() (#819).
     *
     *  resolveBackground() above is the AUTOMATIC answer — the surface this
     *  visual painted before the Codex Theme card existed, and still the
     *  control: Mode = Automatic returns it byte-for-byte, including its
     *  alpha-preserving `css` and its high-contrast early return.
     *
     *  Dark / Light / Neon swap the fill for the Codex card token at the
     *  card's own Surface Transparency while keeping the SAME layer order as
     *  the auto path: a legacy Style-card colour is still the opaque base
     *  underneath (so a forced mode can never make it vanish and let the page
     *  show through), and only without one is the alpha preserved. High
     *  contrast never reaches here as a forced mode — the shared resolver
     *  collapses to Auto whenever the host is in HC, which is the one HC rule
     *  this file does not restate. */
    private resolveTheme(): { css: string; surfaceHex: string; theme: Theme; codex: ResolvedCodexTheme; accentTheme: Theme; accentSurface: string; fillOff: boolean } {
        const auto = this.resolveBackground();
        let autoTheme: Theme = contrastInk(auto.surfaceHex, "#000000", "#ffffff") === "#000000" ? "light" : "dark";
        const palette = this.host.colorPalette as ISandboxExtendedColorPalette;
        // Background > Show Background off: no fill in any mode (high contrast unchanged). Everything that sits on
        // the bare page (text, track, gridlines, rings, pills) is resolved exactly as Automatic resolves it from the
        // host palette: the saved Background Colour is not painted, so the tone comes from the palette (foreground
        // lighter than background = dark tone) judged against the palette background. A forced mode keeps only its
        // accents: the direction marks, the corner brackets and the neon glow (accentTheme).
        // What the visual cannot see: a page coloured by hand (a dark canvas under a light report theme) leaves the
        // palette background light, so the ink stays dark there.
        const fillOff = !this.isHighContrast && this.formattingSettings.background.show.value === false;
        let autoSurface = auto.surfaceHex;
        if (fillOff) {
            autoSurface = palette?.background?.value || "#ffffff";
            const fgHex = palette?.foreground?.value;
            autoTheme = fgHex
                ? (contrastRatio(fgHex, "#000000") > contrastRatio(autoSurface, "#000000") ? "dark" : "light")
                : (contrastInk(autoSurface, "#000000", "#ffffff") === "#000000" ? "light" : "dark");
        }
        const legacyHex = (this.formattingSettings.styleCard.backgroundColor.value?.value || "").trim();
        const codex = resolveCodexTheme(this.formattingSettings.codexTheme, {
            hcActive: this.isHighContrast,
            autoTheme,
            autoBgHex: this.formattingSettings.background.backgroundColor.value?.value ?? "#ffffff",
            autoTransparencyPct: this.formattingSettings.background.transparency.value ?? 100,
            behindHex: legacyHex || palette?.background?.value || "#ffffff",
        });
        if (fillOff) {
            const fgHex = palette?.foreground?.value;
            this.pageInk = fgHex && contrastRatio(fgHex, autoSurface) >= 3 ? fgHex
                : contrastInk(autoSurface, "#000000", "#ffffff");
            return {
                css: "transparent", surfaceHex: autoSurface, theme: autoTheme, fillOff,
                accentTheme: codex.mode === "auto" ? autoTheme : codex.theme,
                accentSurface: codex.mode === "auto" ? autoSurface : codex.surfaceHex,
                codex: { ...codex, mode: "auto", theme: autoTheme, surfaceHex: autoSurface },
            };
        }
        if (codex.mode === "auto") {
            return { css: auto.css, surfaceHex: auto.surfaceHex, theme: autoTheme, codex, accentTheme: autoTheme, accentSurface: auto.surfaceHex, fillOff };
        }
        return {
            css: legacyHex
                ? compositeOver(codex.bgHex, codex.transparencyPct, legacyHex)
                : toRgba(codex.bgHex, codex.transparencyPct),
            surfaceHex: codex.surfaceHex,
            theme: codex.theme,
            codex,
            accentTheme: codex.theme,
            accentSurface: codex.surfaceHex,
            fillOff,
        };
    }

    /** Show Background off: a track or gridline sits on the bare page, so a token that does not separate from the
     *  page (1.35:1 after its own opacity; 1.3 is the floor) is replaced by the page colour moved toward the palette
     *  ink until it does. Fill on: the token unchanged. */
    private pageChrome(css: string, opacity: number): string {
        if (!this.fillOff) return css;
        const page = this.currentSurface;
        const m = /^rgba?\(([^)]+)\)$/.exec(css.replace(/\s/g, ""));
        let hex = css;
        let alpha = 1;
        if (m) {
            const p = m[1].split(",").map(Number);
            hex = "#" + p.slice(0, 3).map(v => Math.round(v).toString(16).padStart(2, "0")).join("");
            alpha = p.length > 3 ? p[3] : 1;
        }
        const separates = (h: string, a: number): boolean => contrastRatio(mix(page, h, a * opacity), page) >= 1.35;
        if (separates(hex, alpha)) return css;
        for (let step = 1; step < 20; step++) {
            const lifted = mix(page, this.pageInk, step / 20);
            if (separates(lifted, 1)) return lifted;
        }
        return this.pageInk;
    }

    /** A TEXT ink under the resolved mode: the shared forcedInk, judged on `codex.surfaceHex` (callers whose text
     *  sits on a pill pass that surface). Desk round 12 (owner rule 2026-11-23, superseding the 2026-11-21 "painted
     *  as set" short-circuit): under a forced mode an explicit text colour (title, category, value, then, badge,
     *  endpoint label) is kept only while it reads at 4.5:1 on its surface, else it takes the mode's ink. Automatic:
     *  as set. Callers keep high contrast ahead of this. */
    private guardInk(userHex: string, modeDefaultHex: string, codex: ResolvedCodexTheme, isDefault: boolean): string {
        // A colour NAME (an fx rule's "Orange") is judged as the colour it names, and kept in its own spelling.
        return keepName(userHex, forcedInk(cssHex(userHex), modeDefaultHex, codex, isDefault));
    }

    /** The text paint for a direction colour (badge, change text, endpoint caption). Automatic colours get the
     *  readable ink, as before. Desk round 12 (owner rule 2026-11-24, "keep green as a lighter shade"): under a forced
     *  mode an explicit pane colour keeps its mark, and its text keeps the hue at a lighter / darker shade until it
     *  reads (hueKeptInk), or takes the readable ink when near-neutral. An fx-resolved colour (`fx`) is data: as set. */
    private directionText(colour: string, automatic: boolean, forced: boolean, fx: boolean, surface: string = this.currentSurface): string {
        if (automatic) return this.readableInk(colour, surface);
        if (!forced || fx) return colour;
        const hex = cssHex(colour);
        return keepName(colour, hueKeptInk(hex, this.readableInk(hex, surface), surface));
    }

    private readableInk(preferred: string, surface = this.currentSurface): string {
        return contrastRatio(preferred, surface) >= 4.5
            ? preferred : contrastInk(surface, "#000000", "#ffffff");
    }

    /** Desktop can persist a plain Value Color only in the wildcard selector, without a global swatch.
     * Use a uniform result only in that ambiguous default-swatch case; per-row rules remain as authored. */
    private uniformWildcardNowInk(): string | undefined {
        if (!this.codex || this.codex.mode === "auto"
            || this.formattingSettings.labelCard.valueColor.value.value.toLowerCase() !== "#333333") return undefined;
        const instances = this.categoricalCategories?.objects;
        if (!instances?.length || !this.valueColorHelper) return undefined;
        let uniform: string | undefined;
        for (const objects of instances) {
            const value = this.valueColorHelper.getColorForMeasure(objects, "nowValue");
            if (!value) return undefined;
            if (uniform && isFxResolved(value, uniform)) return undefined;
            uniform = value;
        }
        return uniform;
    }

    private resolveNowValueInk(objects: powerbi.DataViewObjects | undefined, guardedInk: string,
        uniformWildcard: string | undefined): string {
        if (this.isHighContrast) return this.highContrastForeground;
        const resolved = this.valueColorHelper?.getColorForMeasure(objects, "nowValue");
        const authored = this.formattingSettings.labelCard.valueColor.value.value;
        if (!resolved || !isFxResolved(resolved, authored)) return guardedInk;
        const codex = this.codex;
        if (codex && uniformWildcard && !isFxResolved(resolved, uniformWildcard)) {
            return this.guardInk(resolved, guardedInk, codex, false);
        }
        return resolved;
    }

    /** Desktop 2026-11-28 wildcard constant (Lyra, test-report-f785b98c): Power BI Desktop saves a CONSTANT swatch for
     *  a wildcard-selector slice only as per-instance objects, so metadata.objects carries nothing and every category
     *  row arrives with the same colour, which isFxResolved reads as an fx rule and the direction TEXT painted
     *  verbatim (#F5F5F5 change text on forced Light, 1.09:1). A colour identical on every row, with nothing saved in
     *  metadata.objects, is the author's constant: under a forced mode its TEXT takes the guard a saved swatch takes.
     *  The mark keeps the colour. "" when the rows differ, any row lacks the property, the property is saved in
     *  metadata.objects, or the mode is Automatic. Cached per dataView. */
    private wildcardConstantInk(objectName: string, propertyName: string): string {
        const codex = this.codex;
        if (!codex || codex.mode === "auto") return "";
        const key = objectName + "." + propertyName;
        const hit = this.wildcardInkCache.get(key);
        if (hit !== undefined) return hit;
        let common = "";
        const instances = this.categoricalCategories?.objects;
        if (!this.metadataObjects?.[objectName]?.[propertyName] && instances?.length) {
            for (const objects of instances) {
                const c = (objects?.[objectName]?.[propertyName] as powerbi.Fill | undefined)?.solid?.color;
                if (!c || (common && c.toLowerCase() !== common.toLowerCase())) { common = ""; break; }
                common = c;
            }
        }
        this.wildcardInkCache.set(key, common);
        return common;
    }

    private secondaryInk(): string {
        return mutedInk(contrastInk(this.currentSurface, "#000000", "#ffffff"), this.currentSurface);
    }

    // ─── Finite-overflow guards (1180.2.4) ────────────────────────────────────────
    /** A padded domain is usable when its ends and its width are finite doubles. */
    private domainUsable(lo: number, hi: number, pad: number): boolean {
        const a = lo - pad;
        const b = hi + pad;
        return Number.isFinite(pad) && Number.isFinite(a) && Number.isFinite(b) && Number.isFinite(b - a);
    }

    /** The shared domain: every reading and target bound, padded 8% (custom min/max replace it). */
    private sharedDomainUsable(rows: MetricRow[]): boolean {
        const axisCard = this.formattingSettings.axisCard;
        const customMin = parseFloat(axisCard.customAxisMin.value || "");
        const customMax = parseFloat(axisCard.customAxisMax.value || "");
        const custom = Number.isFinite(customMin) && Number.isFinite(customMax) && customMax > customMin;
        let min = Infinity;
        let max = -Infinity;
        const take = (v: number | null): void => {
            if (v === null) return;
            if (v < min) min = v;
            if (v > max) max = v;
        };
        for (let i = 0; i < rows.length; i++) {
            take(rows[i].nowValue);
            take(rows[i].thenValue);
            take(rows[i].targetRangeLow);
            take(rows[i].targetRangeHigh);
        }
        if (custom) {
            // The domain is the typed pair: a reading is placeable while its position stays finite.
            const width = customMax - customMin;
            const place = (v: number): number => Math.abs(v - customMin) / width;
            return Number.isFinite(width) && place(min) < 1e300 && place(max) < 1e300;
        }
        const span = max - min;
        return Number.isFinite(span) && this.domainUsable(min, max, span * 0.08 || 1);
    }

    /** One row's own domain (independent axes): its readings and target bounds with the row padding. */
    private rowDomainUsable(row: MetricRow): boolean {
        const padPct = clamp(this.formattingSettings.axisCard.perCategoryPadding.value, 0, 200) / 100;
        const values = [row.nowValue, row.thenValue, row.targetRangeLow, row.targetRangeHigh];
        let lo = Infinity;
        let hi = -Infinity;
        for (let i = 0; i < values.length; i++) {
            const v = values[i];
            if (v === null) continue;
            if (v < lo) lo = v;
            if (v > hi) hi = v;
        }
        const span = hi - lo;
        if (!Number.isFinite(span)) return false;
        return this.domainUsable(lo, hi, span > 0 ? span * padPct : (Math.abs(hi) * padPct || 1));
    }

    private removeRangeNotice(): void {
        this.scrollContainer?.selectAll(".nvt-range-notice, .nvt-data-notice").remove();
    }

    private appendRangeNotice(): void {
        const message = this.localizationManager.getDisplayName(this.unsupportedRangeRows === 1 ? "Visual_UnsupportedRange_Row" : "Visual_UnsupportedRange_Rows")
            .replace("{0}", String(this.unsupportedRangeRows));
        this.scrollContainer.append("div")
            .classed("nvt-range-notice", true)
            .style("font", "11px Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
            .style("padding", "6px 16px 8px")
            .style("color", this.isHighContrast ? this.highContrastForeground : this.secondaryInk())
            .text(message);
    }

    private appendDataNotice(): void {
        this.scrollContainer.append("div")
            .classed("nvt-data-notice", true)
            .style("font", "11px Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
            .style("padding", "6px 16px 8px")
            .style("color", this.isHighContrast ? this.highContrastForeground : this.secondaryInk())
            .text(this.localizationManager.getDisplayName("Visual_IncompleteData"));
    }

    // ─── Comet mode: the same resolution renderDumbbell makes, handed to cometStyles.ts ───
    private buildCometContext(rows: MetricRow[], width: number, animate: boolean,
        theme: Theme, hc: ReturnType<typeof applyHighContrast>): CometContext {
        const comp = this.formattingSettings.comparisonCard;
        const lbl = this.formattingSettings.labelCard;
        const style = this.formattingSettings.styleCard;
        const axisCard = this.formattingSettings.axisCard;

        const codex = this.codex;
        const inkOverride = codex ? codex.mode !== "auto" : false;
        // Owner rule 2026-11-21: under a forced mode an explicitly set track / mark colour is drawn as set (chrome
        // below). Direction TEXT is guarded (desk round 12): see directionText.
        const keepColours = this.formattingSettings.codexTheme.keepsReportColours();
        const ink = (userHex: string, modeDefaultHex: string, sentinelHex: string): string =>
            codex ? this.guardInk(userHex, modeDefaultHex, codex, userHex === sentinelHex)
                : (userHex === sentinelHex ? modeDefaultHex : userHex);
        const chrome = (userHex: string, modeTokenHex: string, sentinelHex: string): string =>
            codex && codex.mode !== "auto"
                ? (keepColours && userHex !== sentinelHex ? userHex : forcedChrome(userHex, modeTokenHex, codex, userHex === sentinelHex))
                : (userHex === sentinelHex ? modeTokenHex : userHex);

        // Direction law: untouched defaults take the design colours, a user pick still wins.
        let positiveColor = comp.positiveColor.value.value === "#007064"
            ? directionColor(1, this.accentTheme) : comp.positiveColor.value.value;
        let negativeColor = comp.negativeColor.value.value === "#e60e22"
            ? directionColor(-1, this.accentTheme) : comp.negativeColor.value.value;
        // Show Background off under a forced mode: direction TEXT (badge, change text, Now caption, pill) sits on
        // the page and takes the page's direction colours, as Automatic would; the marks keep the mode's.
        const pageDirections = this.forcedOff;
        const textPositive = comp.positiveColor.value.value === "#007064" ? directionColor(1, theme) : positiveColor;
        const textNegative = comp.negativeColor.value.value === "#e60e22" ? directionColor(-1, theme) : negativeColor;
        let neutralColor = comp.neutralColor.value.value === "#5e5d5a"
            ? this.secondaryInk() : comp.neutralColor.value.value;
        // ...and the neutral MARK keeps the mode's muted ink (judged on the mode's own surface), while neutral text
        // stays the page's.
        const neutralMark = this.forcedOff && comp.neutralColor.value.value === "#5e5d5a"
            ? mutedInk(contrastInk(this.accentSurface, "#000000", "#ffffff"), this.accentSurface) : neutralColor;
        const dotRadius = Math.max(3, comp.dotRadius.value);

        const reducedMotion = prefersReducedMotion();
        const dur = reducedMotion ? 0 : Math.min(Math.max(0, comp.animationDuration.value), MOTION_MAX_MS);
        const stagger = reducedMotion ? 0 : Math.max(0, comp.staggerDelay.value);

        const catFontSize = clamp(lbl.categoryFontSize.value, 8, 30);
        let catColor = ink(lbl.categoryColor.value.value,
            this.readableInk(theme === "dark" ? surfaceTokens("dark").text : "#1a1a1a"), "#1a1a1a");
        const valFontSize = clamp(lbl.valueFontSize.value, 8, 24);
        let valColor = ink(lbl.valueColor.value.value,
            this.readableInk(theme === "dark" ? surfaceTokens("dark").text : "#333333"), "#333333");
        const uniformWildcardNowInk = this.uniformWildcardNowInk();
        const thenFontSize = clamp(lbl.thenFontSize.value, 8, 24);
        let thenValueColor = ink(lbl.thenColor.value.value, this.secondaryInk(), "#5e5d5a");
        const badgeFontSize = clamp(lbl.badgeFontSize.value, 8, 20);
        const badgeColorOverride = (lbl.badgeColor.value?.value || "").trim();

        const weightFor = (bold: boolean | undefined, restWeight: string): string => bold ? "700" : restWeight;
        const stack = "Segoe UI, Tahoma, Geneva, Verdana, sans-serif";

        let trackColor = chrome(style.trackColor.value.value, this.pageChrome(surfaceTokens(theme).track, 1), "#1c1c3a");
        if (this.isHighContrast) {
            trackColor = this.highContrastForeground;
            positiveColor = this.highContrastForeground;
            negativeColor = this.highContrastForeground;
            neutralColor = this.highContrastForeground;
            catColor = this.highContrastForeground;
            valColor = this.highContrastForeground;
            thenValueColor = this.highContrastForeground;
        }
        this.scrollContainer.style("background-color", this.currentBackgroundCss);

        const cat: TextStyle = {
            size: catFontSize, weight: weightFor(lbl.categoryBold.value, "600"),
            style: lbl.categoryItalic.value ? "italic" : "normal",
            decoration: lbl.categoryUnderline.value ? "underline" : "none",
            family: lbl.categoryFontFamily.value || stack, color: catColor,
        };
        const val: TextStyle = {
            size: valFontSize, weight: weightFor(lbl.valueBold.value, "400"),
            style: lbl.valueItalic.value ? "italic" : "normal",
            decoration: lbl.valueUnderline.value ? "underline" : "none",
            family: lbl.valueFontFamily.value || stack, color: valColor,
        };
        const then: TextStyle = {
            size: thenFontSize, weight: weightFor(lbl.thenBold.value, "400"),
            style: lbl.thenItalic.value ? "italic" : "normal",
            decoration: lbl.thenUnderline.value ? "underline" : "none",
            family: lbl.thenFontFamily.value || stack, color: thenValueColor,
        };
        const badge: TextStyle = {
            size: badgeFontSize, weight: weightFor(lbl.badgeBold.value, "400"),
            style: lbl.badgeItalic.value ? "italic" : "normal",
            decoration: lbl.badgeUnderline.value ? "underline" : "none",
            family: lbl.badgeFontFamily.value || stack, color: valColor,
        };

        const endpointRaw = (lbl.endpointLabelColor.value?.value || "").trim();
        const endpointOverride = endpointRaw && codex
            ? this.guardInk(endpointRaw, contrastInk(this.currentSurface, "#000000", "#ffffff"), codex, false)
            : endpointRaw;

        const wcPositive = this.wildcardConstantInk("comparisonSettings", "positiveColor");
        const colors = (row: CometRow): RowColors => {
            const instanceObjects = this.categoricalCategories?.objects?.[row.categoryIndex];
            const resolvedPositive = this.isHighContrast
                ? this.highContrastForeground
                : (this.positiveColorHelper?.getColorForMeasure(instanceObjects, "nowValue") ?? positiveColor);
            const dir = row.direction === "positive" ? resolvedPositive
                : row.direction === "negative" ? negativeColor : (this.forcedOff ? neutralMark : neutralColor);
            const fxRow = row.direction === "positive" && isFxResolved(resolvedPositive, positiveColor);
            // Desktop 2026-11-28 wildcard constant: a row-uniform Positive Colour is the author's swatch, so its TEXT
            // is guarded like a saved one; the mark (dir) keeps it verbatim. See wildcardConstantInk.
            const fxText = fxRow && !(wcPositive && resolvedPositive.toLowerCase() === wcPositive.toLowerCase());
            const automaticDirection = (row.direction === "positive"
                ? comp.positiveColor.value.value === "#007064" && !fxRow
                : row.direction === "negative" ? comp.negativeColor.value.value === "#e60e22"
                    : comp.neutralColor.value.value === "#5e5d5a");
            const { noBaselineOnly, printsZero } = this.formatVariance(row as MetricRow);
            const textDir = !pageDirections ? dir
                : row.direction === "positive" ? (isFxResolved(resolvedPositive, positiveColor) ? resolvedPositive : textPositive)
                    : row.direction === "negative" ? textNegative : neutralColor;
            // A change that prints as zero colours its pill and change text as an exact zero row does (the same
            // two expressions textDir and automaticDirection give a neutral row), so "0.0% $0K" is never green.
            const zeroText = !pageDirections ? (this.forcedOff ? neutralMark : neutralColor) : neutralColor;
            const automaticZero = comp.neutralColor.value.value === "#5e5d5a";
            const badgeDir = noBaselineOnly ? neutralColor : printsZero ? zeroText : textDir;
            // Arrow's pill fills at fill-opacity 0.14 (cometStyles.ts), so its ink is judged on that composite (86%
            // transparent), not the dumbbell chip's 12% tint: judged on 12%, a negative pill under forced Light passed
            // an ink that measured 4.36:1 on the pill actually drawn.
            const badgeSurface = compositeOver(badgeDir, 86, this.currentSurface);
            const automaticBadge = noBaselineOnly ? comp.neutralColor.value.value === "#5e5d5a"
                : printsZero ? automaticZero : automaticDirection;
            // The same ink rule against a given surface: the badge tint for Arrow's pill, the card
            // surface for Trail's change text (which has no pill behind it).
            const inkOn = (surfaceHex: string): string => {
                const overrideInk = badgeColorOverride && codex
                    ? this.guardInk(badgeColorOverride, contrastInk(surfaceHex, "#000000", "#ffffff"),
                        { ...codex, surfaceHex }, false)
                    : badgeColorOverride;
                return this.isHighContrast
                    ? this.highContrastForeground
                    : (overrideInk || this.directionText(badgeDir, automaticBadge, inkOverride, fxText && badgeDir === resolvedPositive, surfaceHex));
            };
            const badgeInk = inkOn(badgeSurface);
            const changeInk = inkOn(this.currentSurface);
            const nowInk = this.resolveNowValueInk(instanceObjects, valColor, uniformWildcardNowInk);
            return { dir, nowInk, badgeDir, badgeInk, changeInk };
        };

        // Scale: shared across rows or per category, custom min/max, the same rules and pads as the
        // dumbbell. min/max by loop, never a spread over the row array.
        const axisMode = (axisCard.axisMode.value?.value as string) || "shared";
        const perCatPadPct = clamp(axisCard.perCategoryPadding.value, 0, 200) / 100;
        const customMinRaw = parseFloat(axisCard.customAxisMin.value || "");
        const customMaxRaw = parseFloat(axisCard.customAxisMax.value || "");
        const hasCustomDomain = Number.isFinite(customMinRaw) && Number.isFinite(customMaxRaw) && customMaxRaw > customMinRaw;
        let gMin = Infinity;
        let gMax = -Infinity;
        const take = (v: number | null): void => {
            if (v === null) return;
            if (v < gMin) gMin = v;
            if (v > gMax) gMax = v;
        };
        for (let i = 0; i < rows.length; i++) {
            take(rows[i].nowValue); take(rows[i].thenValue);
            take(rows[i].targetRangeLow); take(rows[i].targetRangeHigh);
        }
        const sharedPad = (gMax - gMin) * 0.08 || 1;
        const scaleFor = (row: CometRow | null, range: [number, number]) => {
            if (row === null || axisMode !== "perCategory") {
                return hasCustomDomain
                    ? scaleLinear().domain([customMinRaw, customMaxRaw]).range(range)
                    : scaleLinear().domain([gMin - sharedPad, gMax + sharedPad]).range(range);
            }
            let lo = Infinity;
            let hi = -Infinity;
            const rv = [row.nowValue, row.thenValue, row.targetRangeLow, row.targetRangeHigh];
            for (let i = 0; i < rv.length; i++) {
                const v = rv[i];
                if (v === null) continue;
                if (v < lo) lo = v;
                if (v > hi) hi = v;
            }
            const span = hi - lo;
            const pad = span > 0 ? span * perCatPadPct : (Math.abs(hi) * perCatPadPct || 1);
            return scaleLinear().domain([lo - pad, hi + pad]).range(range);
        };

        // Extra content height: the same rules computeContentHeight applies.
        let extraHeight = 0;
        if (axisCard?.showAxisTitles?.value && axisCard?.xAxisTitle?.value && !this.captionShed) extraHeight += catFontSize + 8;
        const showGridlines = !!axisCard.showAxisGridlines.value;
        if (showGridlines && axisMode === "shared" && !this.ticksShed) extraHeight += 18;

        const glowMix = hc.active ? 0 : codex?.neon ? codex.glow : (this.accentTheme === "dark" ? 55 : 0);
        const measured = new Map<string, number>();

        return {
            svg: this.svg,
            defs: this.gradientDefs,
            prefix: `nvt-c${this.cometInstance}-`,
            width,
            rows: rows as CometRow[],
            hc: { active: hc.active, color: hc.color, background: hc.background },
            surface: this.currentSurface,
            animate,
            dur,
            stagger,
            cat, val, then, badge,
            nowLabel: lbl.nowLabel.value || "Now",
            thenLabel: lbl.thenLabel.value || "Then",
            showLabels: lbl.showLabels.value,
            showBadge: comp.showVarianceBadge.value,
            endpointFontSize: clamp(lbl.endpointLabelFontSize.value, 6, 24),
            endpointBold: lbl.endpointLabelBold.value,
            endpointInk: this.isHighContrast ? null : (endpointOverride || null),
            connectorWidth: Math.max(1, comp.connectorWidth.value),
            dotRadius,
            trackHeight: Math.max(1, style.trackHeight.value),
            rowSpacing: Math.max(4, style.rowSpacing.value),
            trackColor,
            thenRing: hc.active ? hc.color : this.secondaryInk(),
            thenFill: hc.active ? hc.background : this.currentSurface,
            mutedInk: this.isHighContrast ? this.highContrastForeground : this.secondaryInk(),
            targetColor: targetToken(theme),
            showTargetRange: !!axisCard.showTargetRange.value,
            sharedAxis: axisMode === "shared",
            showGridlines,
            showTickLabels: !this.ticksShed,
            gridColor: this.isHighContrast ? this.highContrastForeground : this.pageChrome(surfaceTokens(theme).border, 0.7),
            tickColor: this.isHighContrast ? this.highContrastForeground : this.secondaryInk(),
            showAxisTitles: !!axisCard.showAxisTitles.value,
            xAxisTitle: this.captionShed ? "" : axisCard.xAxisTitle.value || "",
            yAxisTitle: axisCard.yAxisTitle.value || "",
            axisTitleColor: this.isHighContrast ? this.highContrastForeground : valColor,
            axisTitleSize: catFontSize,
            extraHeight,
            colors,
            scaleFor,
            // Comet negatives use U+2212 (pill, trail line, values, ticks, tooltip, aria); the
            // dumbbell keeps formatRowValue / formatVariance untouched.
            fmt: (value, row) => cometMinus(this.formatRowValue(value, row as MetricRow)),
            fmtFull: (value, row) => cometMinus(this.formatRowValue(value, row as MetricRow, false, true)),
            changePct: (row) => cometMinus(this.formatChangePct(row as MetricRow)),
            variance: (row, full) => {
                const v = this.formatVariance(row as MetricRow, !!full);
                const parts = v.parts.map(cometMinus);
                return { ...v, parts, varText: parts.join(" ") };
            },
            // Desktop round 2 (rule 7): widths are memoised per render and many-row callers measure in one
            // batch (one layout) before any row is drawn, so render time stays linear in the row count.
            // The numbers are the same getBBox reads on the same probe attributes as before.
            measure: (t, size, family, weight) => {
                const key = `${size}\u0000${family}\u0000${weight}\u0000${t}`;
                let w = measured.get(key);
                if (w === undefined) {
                    w = this.measureTextWidth(t, size, family, weight);
                    measured.set(key, w);
                }
                return w;
            },
            prefetch: (texts, size, family, weight) => {
                const key = (t: string): string => `${size}\u0000${family}\u0000${weight}\u0000${t}`;
                const missing = Array.from(new Set(texts)).filter(t => !measured.has(key(t)));
                if (missing.length === 0) return;
                const widths = this.measureTextWidths(missing, { size, family, weight, tabular: true });
                missing.forEach((t, i) => measured.set(key(t), widths[i]));
            },
            fitLabel: (node, w) => this.fitCategoryLabel(node, w),
            fitTexts: (texts, widths, font) => this.fitTextsBatched(texts, widths, font),
            glow: (hex) => glowMix > 0
                ? (codex?.neon ? neonFilter(hex, glowMix) : `drop-shadow(0 0 6px color-mix(in srgb, ${hex} ${glowMix}%, transparent))`)
                : "none",
            tooltip: this.tooltipService,
            selection: this.selectionManager,
            selectRow: this.selectRow,
        };
    }

    private computeContentHeight(rows: MetricRow[]): number {
        const lbl = this.formattingSettings.labelCard;
        const showLabels = lbl.showLabels.value;
        const catFontSize = Math.max(8, Math.min(30, lbl.categoryFontSize.value));
        const valFontSize = Math.max(8, Math.min(24, lbl.valueFontSize.value));
        const comp = this.formattingSettings.comparisonCard;
        const dotRadius = Math.max(3, comp.dotRadius.value);
        const style = this.formattingSettings.styleCard;
        const rowSpacing = Math.max(4, style.rowSpacing.value);
        const trackHeight = Math.max(1, style.trackHeight.value);

        const endpointLabelFontSize = Math.max(6, Math.min(24, lbl.endpointLabelFontSize.value));
        const labelRowHeight = showLabels ? Math.max(12, endpointLabelFontSize + 4) : 0;
        const valueRowHeight = Math.max(valFontSize, clamp(lbl.thenFontSize.value, 8, 24)) + 4;
        const dumbbellHeight = Math.max(dotRadius * 2 + 4, trackHeight + 8);
        const singleRowHeight = catFontSize + 4 + dumbbellHeight + valueRowHeight + labelRowHeight;
        const totalRowHeight = singleRowHeight + rowSpacing;

        let contentH = 12 + rows.length * totalRowHeight; // margin.top + rows

        // Axis titles add extra height
        const axisSettings = this.formattingSettings.axisCard;
        if (axisSettings?.showAxisTitles?.value && axisSettings?.xAxisTitle?.value && !this.captionShed) {
            contentH += catFontSize + 8;
        }

        // v2 numeric axis tick-label row (Shared axis mode only) — mirrors
        // pbiProgressBarCard's own "axis caption" extra-height convention.
        const axisModeForHeight = (axisSettings?.axisMode?.value?.value as string) || "shared";
        if (axisSettings?.showAxisGridlines?.value && axisModeForHeight === "shared" && !this.ticksShed) {
            contentH += 18;
        }

        return contentH;
    }

    /** A row value through the shared formatter (owner ruling 2026-11-21). `full` is the tooltip and
     *  screen-reader text (formatModelNumberInUnits, "$12.50K"); otherwise in-chart text, which under
     *  display units drops a currency value's trailing zeros (formatModelNumberInUnitsCompact, "$12.5K"). */
    private formatRowValue(value: number, row: MetricRow, difference = false, full = false): string {
        const comp = this.formattingSettings.comparisonCard;
        const format = row.rowFormat || String(comp.valueFormat.value?.value || "auto");
        const decimals = clamp(comp.decimalPlaces.value, 0, 6);
        const locale = this.host.locale;
        if (format === "percent") return formatModelNumber(value, fixedPattern(decimals, value), locale) + (difference ? " pp" : "%");
        const units = unitFor(String(comp.displayUnits.value?.value || "default"), format);
        if (format === "currency") {
            // Owner rule 2026-11-22: currency always prints 2 decimals, under display units too ("$1.23M"),
            // through the shared formatter. The sign stays outside the symbol as before ("-$2.50K").
            // From 1e21 (printed, after the display unit) the exponent form, as fixedPattern gives every
            // other number ("$1.00E+308"), so a huge currency row keeps a label short enough to draw.
            const { divisor, suffix } = unitScale(Math.abs(value), units);
            const pattern = Math.abs(value) / divisor >= 1e21 ? "$0.00E+0" : "$#,0.00";
            const magnitude = (full ? formatModelNumberInUnits : formatModelNumberInUnitsCompact)(Math.abs(value), pattern, divisor, suffix, locale);
            const sign = value < 0 && /[1-9]/.test(magnitude) ? "-" : "";
            return sign + magnitude;
        }
        return formatValue(value, units, decimals, locale);
    }

    /** Percentage change, one decimal, through the shared formatter; "+" on a rise that prints as a
     *  non-zero number (a change that prints as zero carries no sign: "0.0%", never "+0.0%"). */
    private formatChangePct(row: MetricRow): string {
        if (row.changePct === null) return NO_VALUE;
        const text = formatModelNumber(row.changePct, fixedPattern(1, row.changePct), this.host.locale);
        return (row.change > 0 && printsNonZero(text) ? "+" : "") + text + "%";
    }

    private formatVariance(row: MetricRow, full = false): { varText: string; parts: string[]; arrow: string; noBaselineOnly: boolean; printsZero: boolean } {
        const format = String(this.formattingSettings.comparisonCard.varianceFormat.value?.value || "percent");
        const noBaselineOnly = row.changePct === null && format === "percent";
        const parts: string[] = [];
        if (format === "percent" || format === "both") {
            parts.push(this.formatChangePct(row));
        }
        if (format === "absolute" || format === "both") {
            const text = this.formatRowValue(row.change, row, true, full);
            parts.push((row.change > 0 && printsNonZero(text) ? "+" : "") + text);
        }
        // Coordinator ruling 2026-11-23: a change that prints as zero in every part shown ("0.0% $0K")
        // carries no up/down arrow, as it carries no sign.
        const shownMoves = parts.some(printsNonZero);
        return {
            varText: parts.join(" "),
            parts,
            arrow: noBaselineOnly || !shownMoves ? "" : row.change > 0 ? "\u25B2" : row.change < 0 ? "\u25BC" : "",
            noBaselineOnly,
            // Coordinator ruling 2026-11-23 (round 3): the pill / change text of a change that prints as zero takes
            // the neutral colour an exact zero takes, whatever the unrounded sign. The marks keep the row direction.
            printsZero: !noBaselineOnly && !shownMoves
        };
    }

    private measureTextWidth(text: string, size: number, family: string, weight: string): number {
        const probe = this.svg.append("text")
            .attr("font-size", size + "px").attr("font-family", family).attr("font-weight", weight)
            .style("font-feature-settings", TABULAR_NUMS).style("visibility", "hidden").text(text);
        const width = probe.node().getBBox().width;
        probe.remove();
        return width;
    }

    /** Comet only (cometStyles.ts fitLabel): one drawn label truncated in place. The Dumbbell
     *  path uses the batched fitCategoryLabels below (1180.2.4); the Comet renderers keep the
     *  per-node fit they were built and tested with. */
    private fitCategoryLabel(node: SVGTextElement, width: number): void {
        if (node.getBBox().width <= width) return;
        const full = node.textContent || "";
        node.setAttribute("aria-label", full);
        const chars = Array.from(full);
        let lo = 0, hi = chars.length;
        while (lo < hi) {
            const mid = Math.ceil((lo + hi) / 2);
            node.textContent = chars.slice(0, mid).join("") + "…";
            if (node.getBBox().width <= width) lo = mid;
            else hi = mid - 1;
        }
        node.textContent = chars.slice(0, lo).join("") + "…";
    }

    /** Comet (Desktop round 2, rule 7): fitCategoryLabel for many labels at once, each with its own width.
     *  The same binary search, step for step (full text fits -> null; else the longest prefix whose
     *  "prefix\u2026" measures <= width), run in lockstep over every label so each step is one layout
     *  on probes in the still-empty svg instead of one layout per label inside the growing chart.
     *  Probes carry the drawn label's font attributes, so every width read is the one the per-node fit
     *  read. Returns the fitted text per label, or null when the full text fits. */
    private fitTextsBatched(texts: string[], widths: number[], font: ProbeFont): (string | null)[] {
        const out: (string | null)[] = texts.map(() => null);
        const full = this.measureTextWidths(texts, font);
        const jobs: { i: number; chars: string[]; lo: number; hi: number }[] = [];
        texts.forEach((text, i) => {
            if (full[i] <= widths[i]) return;
            const chars = Array.from(text);
            jobs.push({ i, chars, lo: 0, hi: chars.length });
        });
        let active = jobs.filter(job => job.lo < job.hi);
        while (active.length > 0) {
            const step = active.map(job => {
                const mid = Math.ceil((job.lo + job.hi) / 2);
                return { job, mid, probe: this.appendProbe(job.chars.slice(0, mid).join("") + "\u2026", font) };
            });
            const stepWidths = step.map(({ probe }) => probe.getBBox().width);
            step.forEach(({ job, mid, probe }, k) => {
                probe.remove();
                if (stepWidths[k] <= widths[job.i]) job.lo = mid;
                else job.hi = mid - 1;
            });
            active = active.filter(job => job.lo < job.hi);
        }
        jobs.forEach(job => { out[job.i] = job.chars.slice(0, job.lo).join("") + "\u2026"; });
        return out;
    }

    // Policy 1180.2.4 (Many Rows): every getBBox() after a DOM change is a
    // forced layout. v1.1.0.30 measured each row's strings one probe at a time
    // and fitted each row's labels after inserting it into the growing chart,
    // so render time grew with the square of the row count and the reviewer's
    // 30,000-row table hung the visual. Per-row measurement now goes through
    // the batched helpers below: append every probe, read them all in one
    // layout, then remove them. Same getBBox numbers, one layout per pass.
    private appendProbe(text: string, font: ProbeFont, x?: number, anchor?: string): SVGTextElement {
        const probe = this.svg.append("text")
            .attr("font-size", font.size + "px").attr("font-family", font.family).attr("font-weight", font.weight);
        if (font.style) probe.attr("font-style", font.style);
        if (font.decoration) probe.attr("text-decoration", font.decoration);
        if (font.tabular) probe.style("font-feature-settings", TABULAR_NUMS);
        if (x !== undefined) probe.attr("x", x).attr("text-anchor", anchor);
        return probe.style("visibility", "hidden").text(text).node();
    }

    /** getBBox of texts placed at their own x and anchor, in one layout, one
     *  probe per distinct (x, anchor, text) — the box is in the text's own
     *  user space, so a probe with the same attributes reads the same box as
     *  the drawn text (1180.2.4). */
    private measureAnchoredBoxes(font: ProbeFont, items: [string, number, string][]): TextBox[] {
        const keys = items.map(([text, x, anchor]) => `${x}\u0000${anchor}\u0000${text}`);
        const probes = new Map<string, SVGTextElement>();
        items.forEach(([text, x, anchor], i) => {
            if (!probes.has(keys[i])) probes.set(keys[i], this.appendProbe(text, font, x, anchor));
        });
        const boxes = new Map<string, TextBox>();
        probes.forEach((probe, key) => { const box = probe.getBBox(); boxes.set(key, { x: box.x, width: box.width }); });
        probes.forEach(probe => probe.remove());
        return keys.map(key => boxes.get(key));
    }

    /** Widths of many strings in one font, in one layout (1180.2.4). */
    private measureTextWidths(texts: string[], font: ProbeFont): number[] {
        const unique = Array.from(new Set(texts));
        const probes = unique.map(text => this.appendProbe(text, font));
        const widths = new Map(unique.map((text, i) => [text, probes[i].getBBox().width]));
        probes.forEach(probe => probe.remove());
        return texts.map(text => widths.get(text));
    }

    /** Truncate category names to `width` with an ellipsis, all rows at once
     *  (1180.2.4), on probes in the still-empty svg rather than on labels
     *  inside the full chart. The answer is still the longest prefix whose
     *  measured "prefix\u2026" fits, but the search starts at the prefix the full
     *  probe's own advances predict (getSubStringLength, no extra layout), so
     *  most labels need two measured candidates instead of a whole binary
     *  search; a wrong guess falls back to bisecting what is left. */
    private fitCategoryLabels(texts: string[], width: number, font: ProbeFont): Map<string, string | null> {
        const unique = Array.from(new Set(texts));
        const probes = unique.map(text => this.appendProbe(text, font));
        const ellipsisProbe = this.appendProbe("\u2026", font);
        const fitted = new Map<string, string | null>();
        const fullWidths = probes.map(probe => probe.getBBox().width);
        const ellipsisWidth = ellipsisProbe.getBBox().width;
        ellipsisProbe.remove();
        // lo: longest prefix known to fit (0 needs no proof); hi: shortest known not to.
        const jobs: { text: string; chars: string[]; lo: number; hi: number; tests: number[] }[] = [];
        unique.forEach((text, i) => {
            if (fullWidths[i] <= width) { fitted.set(text, null); return; }
            const chars = Array.from(text);
            const units: number[] = [0];
            chars.forEach(ch => units.push(units[units.length - 1] + ch.length));
            const addressable = probes[i].getNumberOfChars();
            const predicted = (k: number) => probes[i].getSubStringLength(0, Math.min(units[k], addressable)) + ellipsisWidth;
            let guess = 0;
            for (let step = 1 << 30, k = 0; step > 0; step >>= 1) {
                if (k + step < chars.length && predicted(k + step) <= width) { k += step; guess = k; }
            }
            const tests = [guess, guess + 1].filter(k => k > 0 && k < chars.length);
            jobs.push({ text, chars, lo: 0, hi: chars.length, tests });
        });
        probes.forEach(probe => probe.remove());
        let active = jobs.filter(job => job.hi - job.lo > 1);
        while (active.length > 0) {
            const pending: { job: typeof jobs[number]; k: number; probe: SVGTextElement }[] = [];
            active.forEach(job => {
                const tests = job.tests.filter(k => k > job.lo && k < job.hi);
                if (tests.length === 0) tests.push(Math.ceil((job.lo + job.hi) / 2));
                job.tests = [];
                tests.forEach(k => pending.push({ job, k, probe: this.appendProbe(job.chars.slice(0, k).join("") + "\u2026", font) }));
            });
            const stepWidths = pending.map(({ probe }) => probe.getBBox().width);
            pending.forEach(({ job, k, probe }, i) => {
                probe.remove();
                if (stepWidths[i] <= width) job.lo = Math.max(job.lo, k);
                else job.hi = Math.min(job.hi, k);
            });
            active = active.filter(job => job.hi - job.lo > 1);
        }
        jobs.forEach(job => fitted.set(job.text, job.chars.slice(0, job.lo).join("") + "\u2026"));
        return fitted;
    }

    /** The Dumbbell's layout degradation at the last draw (0 as certified; 1 the track starts at the left
     *  margin; 2 the value texts are left out), read by the starvation rule as a Comet's layoutLevel is. */
    private dumbbellLevel = 0;

    private renderDumbbell(rows: MetricRow[], width: number, animate: boolean,
        showAxisTitles: boolean = false, xAxisTitleText: string = "", yAxisTitleText: string = "",
        theme: Theme = "dark", hc: ReturnType<typeof applyHighContrast> = applyHighContrast(null)): boolean {
        const comp = this.formattingSettings.comparisonCard;
        const lbl = this.formattingSettings.labelCard;
        const style = this.formattingSettings.styleCard;

        // #819: the ONE Codex resolution update() already made for this
        // render — read, never re-resolved. `inkOverride` is the bare forced-mode
        // flag; since pass 2 the ink and chrome rules are the guarded `ink()` /
        // `chrome()` wrappers below and its ONLY remaining reader is the
        // direction-colour readability guard (:1003). `flare()` is the Neon
        // accent rule (flare scope tints, "all" scope keeps the hue).
        const codex = this.codex;
        const inkOverride = codex ? codex.mode !== "auto" : false;
        // Owner rule 2026-11-21: under a forced mode an explicitly set track / mark colour is drawn as set (chrome
        // below). Direction TEXT is guarded (desk round 12): see directionText.
        const keepColours = this.formattingSettings.codexTheme.keepsReportColours();
        const flare = (hex: string): string => codex ? neonColorFor(hex, codex) : hex;
        // Rule 3 in this file's idiom: the pane value, the forced mode's own
        // default, and the sentinel that says "the user never touched it".
        const ink = (userHex: string, modeDefaultHex: string, sentinelHex: string): string =>
            codex ? this.guardInk(userHex, modeDefaultHex, codex, userHex === sentinelHex)
                : (userHex === sentinelHex ? modeDefaultHex : userHex);
        // Rule 2, guarded, in the same idiom. NOTE the Auto branch is spelled
        // out rather than handed to forcedChrome: forcedChrome returns the
        // user's hex unconditionally in Auto, which is right for a picker whose
        // default is a real colour, but this visual's chrome pickers carry a
        // D-16 SENTINEL default that Auto already swaps for the theme's own
        // token. Passing Auto through forcedChrome would paint the sentinel.
        const chrome = (userHex: string, modeTokenHex: string, sentinelHex: string): string =>
            codex && codex.mode !== "auto"
                ? (keepColours && userHex !== sentinelHex ? userHex : forcedChrome(userHex, modeTokenHex, codex, userHex === sentinelHex))
                : (userHex === sentinelHex ? modeTokenHex : userHex);

        // Direction law (v2 design): increases lime, decreases magenta,
        // untouched only — a user pick still wins.
        let positiveColor = comp.positiveColor.value.value === "#007064"
            ? directionColor(1, this.accentTheme) : comp.positiveColor.value.value;
        let negativeColor = comp.negativeColor.value.value === "#e60e22"
            ? directionColor(-1, this.accentTheme) : comp.negativeColor.value.value;
        // Show Background off under a forced mode: direction TEXT (badge, change text, Now caption, pill) sits on
        // the page and takes the page's direction colours, as Automatic would; the marks keep the mode's.
        const pageDirections = this.forcedOff;
        const textPositive = comp.positiveColor.value.value === "#007064" ? directionColor(1, theme) : positiveColor;
        const textNegative = comp.negativeColor.value.value === "#e60e22" ? directionColor(-1, theme) : negativeColor;
        let neutralColor = comp.neutralColor.value.value === "#5e5d5a"
            ? this.secondaryInk() : comp.neutralColor.value.value;
        // ...and the neutral MARK keeps the mode's muted ink (judged on the mode's own surface), while neutral text
        // stays the page's.
        const neutralMark = this.forcedOff && comp.neutralColor.value.value === "#5e5d5a"
            ? mutedInk(contrastInk(this.accentSurface, "#000000", "#ffffff"), this.accentSurface) : neutralColor;
        const connectorWidth = Math.max(1, comp.connectorWidth.value);
        const dotRadius = Math.max(3, comp.dotRadius.value);
        // v3 motion (§6): the now-dot's travel settles ONCE, capped at
        // MOTION_MAX_MS (400ms) regardless of the user's own configured
        // Animation Duration, and skipped entirely under
        // prefers-reduced-motion — mirrors motion.ts's own settle()
        // contract for this visual's bespoke multi-element (connector +
        // both dots + labels + badge) stagger choreography, which doesn't
        // map onto a single settle() keyframe call the way a text-only
        // value swap does (the now/then value TEXT settle below calls
        // settle() directly).
        const reducedMotion = prefersReducedMotion();
        const animDuration = reducedMotion ? 0 : Math.min(Math.max(0, comp.animationDuration.value), MOTION_MAX_MS);
        const staggerDelay = reducedMotion ? 0 : Math.max(0, comp.staggerDelay.value);
        const showBadge = comp.showVarianceBadge.value;

        const catFontSize = clamp(lbl.categoryFontSize.value, 8, 30);
        // #819 rule 3 ink sites: forcedInk is the ONE rule — Auto leaves the
        // pane value alone, a forced mode takes its own default when the pane
        // is untouched, and an explicit ink survives the forced mode whenever
        // it still reads at 4.5:1 on that mode's surface. Body text — these
        // never glow.
        let catColor = ink(lbl.categoryColor.value.value,
            this.readableInk(theme === "dark" ? surfaceTokens("dark").text : "#1a1a1a"), "#1a1a1a");
        const valFontSize = clamp(lbl.valueFontSize.value, 8, 24);
        let valColor = ink(lbl.valueColor.value.value,
            this.readableInk(theme === "dark" ? surfaceTokens("dark").text : "#333333"), "#333333");
        const uniformWildcardNowInk = this.uniformWildcardNowInk();
        const thenFontSize = clamp(lbl.thenFontSize.value, 8, 24);
        let thenValueColor = ink(lbl.thenColor.value.value, this.secondaryInk(), "#5e5d5a");
        const badgeFontSize = clamp(lbl.badgeFontSize.value, 8, 20);
        const nowLabelText = lbl.nowLabel.value || "Now";
        const thenLabelText = lbl.thenLabel.value || "Then";
        const showLabels = lbl.showLabels.value;
        const endpointLabelFontSize = clamp(lbl.endpointLabelFontSize.value, 6, 24);
        const endpointLabelBold = lbl.endpointLabelBold.value;
        const endpointLabelColorOverride = (lbl.endpointLabelColor.value?.value || "").trim();
        const badgeColorOverride = (lbl.badgeColor.value?.value || "").trim();

        // ─── Text treatment (font family/weight/style/decoration,
        // TEXT-01/TEXT-02) — `?? default` reproduces each surface's
        // PRE-EXISTING hardcoded style exactly when an old saved report has
        // none of these new properties set (D-06):
        //   category: was hardcoded font-weight 600 -> categoryBold defaults true
        //   Now value: was hardcoded font-weight 700 -> valueBold defaults true
        //   Then value: had no font-weight set       -> thenBold defaults false
        //   badge/delta: was hardcoded font-weight 700 -> badgeBold defaults true
        const weightFor = (bold: boolean | undefined, restWeight: string): string => bold ? "700" : restWeight;

        const categoryFontFamily = lbl.categoryFontFamily.value || "Segoe UI, Tahoma, Geneva, Verdana, sans-serif";
        const categoryWeight = weightFor(lbl.categoryBold.value, "600");
        const categoryStyle = lbl.categoryItalic.value ? "italic" : "normal";
        const categoryDecoration = lbl.categoryUnderline.value ? "underline" : "none";

        const valueFontFamily = lbl.valueFontFamily.value || "Segoe UI, Tahoma, Geneva, Verdana, sans-serif";
        const valueWeight = weightFor(lbl.valueBold.value, "400");
        const valueStyle = lbl.valueItalic.value ? "italic" : "normal";
        const valueDecoration = lbl.valueUnderline.value ? "underline" : "none";

        const thenFontFamily = lbl.thenFontFamily.value || "Segoe UI, Tahoma, Geneva, Verdana, sans-serif";
        const thenWeightBase = weightFor(lbl.thenBold.value, "400");
        const thenStyleBase = lbl.thenItalic.value ? "italic" : "normal";
        const thenDecoration = lbl.thenUnderline.value ? "underline" : "none";

        const badgeFontFamily = lbl.badgeFontFamily.value || "Segoe UI, Tahoma, Geneva, Verdana, sans-serif";
        const badgeWeight = weightFor(lbl.badgeBold.value, "400");
        const badgeStyle = lbl.badgeItalic.value ? "italic" : "normal";
        const badgeDecoration = lbl.badgeUnderline.value ? "underline" : "none";

        // #819 rule 2, now GUARDED (forcedChrome): the dumbbell track is CHROME,
        // not data — it carries no value, it is the groove the marks travel in.
        // A forced mode re-tones an UNTOUCHED track to that mode's own token, so
        // a report that never picked one doesn't keep a pale bar on the Codex
        // dark surface — but a track colour the author DID pick survives the
        // forced mode whenever it still separates from that mode's surface at
        // 1.3:1 (a track only has to be visible, not readable), instead of the
        // picker going inert. Auto is untouched, and the marks, band and chip
        // fills stay the user's.
        let trackColor = chrome(style.trackColor.value.value, this.pageChrome(surfaceTokens(theme).track, 1), "#1c1c3a");
        const trackHeight = Math.max(1, style.trackHeight.value);
        const rowSpacing = Math.max(4, style.rowSpacing.value);

        // High contrast overrides
        if (this.isHighContrast) {
            trackColor = this.highContrastForeground;
            positiveColor = this.highContrastForeground;
            negativeColor = this.highContrastForeground;
            neutralColor = this.highContrastForeground;
            catColor = this.highContrastForeground;
            valColor = this.highContrastForeground;
            thenValueColor = this.highContrastForeground;
        }

        // ─── Dedicated background layer (D-05), painted ONCE ───────────
        // Was: the shared Background card painted BOTH an SVG rect and the
        // scroll container behind it, so a translucent colour composited over
        // itself — black at 50% measured RGB 63/63/63 inside the chart against
        // 127/127/127 on the same container just below it. And the legacy
        // Style-card rect was painted last, so it covered the shared card on
        // the chart but not behind the title (NEXUS cycle-09 §4).
        //
        // Now resolveBackground() resolves ONE effective surface with the layer
        // order made explicit — legacy base, shared card above it, report theme
        // behind both — and the scroll container is the single element that
        // paints it, which is also what puts it behind the TITLE div (a DOM
        // sibling above the svg — Neil 2026-07-13: "the title didn't get the
        // dark background"). D-06 still holds: an old report that never touched
        // the new card carries transparency 100, which composites to exactly
        // what is behind it and paints alpha 0 — pixel-identical to before.
        // #819: repaint from the ONE answer update() already resolved — a
        // second resolveBackground() here would re-derive the auto surface and
        // silently undo a forced Codex mode.
        this.scrollContainer.style("background-color", this.currentBackgroundCss);

        // Layout calculations
        const margin = { left: 16, right: 16, top: 12, bottom: 8 };
        const categoryWidth = Math.min(width * 0.25, 160);
        const badgeTextWidths = this.measureTextWidths(rows.map(row => {
            const { arrow, varText } = this.formatVariance(row);
            return `${arrow} ${varText}`;
        }), { size: badgeFontSize, family: badgeFontFamily, weight: badgeWeight, tabular: true });
        const badgeWidths = badgeTextWidths.map(w => Math.max(60, Math.ceil(w) + 20));
        const badgeWidth = showBadge ? Math.max(...badgeWidths) + 12 : 0;
        let chartLeft = margin.left + categoryWidth;
        const chartRight = width - margin.right - badgeWidth;
        let chartWidth = chartRight - chartLeft;
        const captionFamily = "Segoe UI, Tahoma, Geneva, Verdana, sans-serif";
        const captionWidth = showLabels
            ? this.measureTextWidth(thenLabelText, endpointLabelFontSize, captionFamily, endpointLabelBold ? "700" : "400")
                + this.measureTextWidth(nowLabelText, endpointLabelFontSize, captionFamily, endpointLabelBold ? "700" : "600") + 12
            : 0;
        const thenWidths = this.measureTextWidths(rows.map(row => this.formatRowValue(row.thenValue, row)),
            { size: thenFontSize, family: thenFontFamily, weight: thenWeightBase, tabular: true });
        const nowWidths = this.measureTextWidths(rows.map(row => this.formatRowValue(row.nowValue, row)),
            { size: valFontSize, family: valueFontFamily, weight: valueWeight, tabular: true });
        const valueWidths = rows.map((_, i) => thenWidths[i] + nowWidths[i] + 12);
        const minChart = Math.max(dotRadius * 2 + 16, captionWidth, ...valueWidths);
        // Review 2, finding 3: the chart-or-fallback choice is the one certified main made at its own width.
        const cw = this.certifiedWidth;
        const certifiedChart = cw === null
            || (cw - margin.right - badgeWidth) - (margin.left + Math.min(cw * 0.25, 160)) >= minChart;
        // Desktop round 3 (owner's 7-row sample at 300x200 said "Enlarge to see 7 rows"; the message is only for a
        // card where one row cannot fit): as Arrow's round 7 step, a card too narrow for the certified layout first
        // starts the track at the left margin (the category name is on its own line above the track, so the column
        // under it is empty), then leaves out the Then and Now value texts under the dots (they stay in the row's
        // tooltip and accessible name; the Then / Now captions stay). Only when even that leaves no plot is the
        // card too small. A layout that fits as certified is drawn exactly as before.
        let showValues = true;
        this.dumbbellLevel = 0;
        if (chartWidth < minChart || !certifiedChart) {
            chartLeft = margin.left;
            chartWidth = chartRight - chartLeft;
            if (chartWidth < minChart) showValues = false;
            // a degradation for the starvation rule (padScore): padding yields before the names or the values do
            this.dumbbellLevel = showValues ? 1 : 2;
            if (chartWidth < (showValues ? minChart : Math.max(dotRadius * 2 + 16, captionWidth))) {
                // Round 7: one presentation. The visible message is drawn by the caller (drawEnlargeMessage: centred,
                // mode ink, title one line), the same at every size; the renderer writes only the accessible name.
                this.svg.append("title").text(enlargeText(rows.length));
                return false;
            }
        }

        // Vertical layout
        const labelRowHeight = showLabels ? Math.max(12, endpointLabelFontSize + 4) : 0;
        const valueRowHeight = Math.max(valFontSize, thenFontSize) + 4;
        const dumbbellHeight = Math.max(dotRadius * 2 + 4, trackHeight + 8);
        const singleRowHeight = catFontSize + 4 + dumbbellHeight + valueRowHeight + labelRowHeight;
        const totalRowHeight = singleRowHeight + rowSpacing;

        // Scale: shared across rows, or independent per category
        const axisCard = this.formattingSettings.axisCard;
        const axisMode = (axisCard.axisMode.value?.value as string) || "shared";
        const perCatPadPct = clamp(axisCard.perCategoryPadding.value, 0, 200) / 100;
        const xRange: [number, number] = [dotRadius + 2, chartWidth - dotRadius - 2];

        // Custom axis min/max (blank = auto, D-06): both must parse to a
        // finite pair with max > min, otherwise falls back to the
        // existing auto-computed domain unchanged.
        const customMinRaw = parseFloat(axisCard.customAxisMin.value || "");
        const customMaxRaw = parseFloat(axisCard.customAxisMax.value || "");
        const hasCustomDomain = Number.isFinite(customMinRaw) && Number.isFinite(customMaxRaw) && customMaxRaw > customMinRaw;

        const sharedScale = (() => {
            if (hasCustomDomain) {
                return scaleLinear().domain([customMinRaw, customMaxRaw]).range(xRange);
            }
            // The target-range band is part of the plotted content, so its
            // bounds MUST enter the domain. They used to be excluded, so a band
            // extending past the now/then extent — the normal case, since a
            // target is usually beyond where you currently are — scaled to an x
            // greater than chartWidth and pushed the SVG wider than the scroll
            // container, giving a permanent horizontal scrollbar (Neil,
            // 2026-07-30, the moment the roles were first bound).
            const allValues = rows.flatMap(r => [
                r.nowValue, r.thenValue,
                ...(r.targetRangeLow !== null ? [r.targetRangeLow] : []),
                ...(r.targetRangeHigh !== null ? [r.targetRangeHigh] : []),
            ]);
            const minVal = Math.min(...allValues);
            const maxVal = Math.max(...allValues);
            const pad = (maxVal - minVal) * 0.08 || 1;
            return scaleLinear().domain([minVal - pad, maxVal + pad]).range(xRange);
        })();

        const scaleForRow = (row: MetricRow) => {
            if (axisMode !== "perCategory") return sharedScale;
            // Per-category mode has the same requirement as the shared scale:
            // include the row's target band or it plots outside its own axis.
            const rowVals = [row.nowValue, row.thenValue,
                ...(row.targetRangeLow !== null ? [row.targetRangeLow] : []),
                ...(row.targetRangeHigh !== null ? [row.targetRangeHigh] : [])];
            const lo = Math.min(...rowVals);
            const hi = Math.max(...rowVals);
            const span = hi - lo;
            // Pad either side. When Now == Then, fall back to a magnitude-based pad
            // so the dot still lands centred rather than at a degenerate domain edge.
            const pad = span > 0 ? span * perCatPadPct : (Math.abs(hi) * perCatPadPct || 1);
            return scaleLinear().domain([lo - pad, hi + pad]).range(xRange);
        };

        // Helper for tooltip value formatting
        const fmtRowVal = (v: number, row: MetricRow): string => this.formatRowValue(v, row);
        const fmtRowFull = (v: number, row: MetricRow): string => this.formatRowValue(v, row, false, true);
        const changePctText = (row: MetricRow): string => this.formatChangePct(row);

        // ── v2 numeric axis gridlines (Shared axis mode only — Independent
        // per-category has no single scale to tick against; matches the
        // Progress Bar Card precedent of confining new v2 chrome to the
        // layout/mode the design board actually specifies). Rendered
        // BEFORE the row list so tracks/dots paint above the faint lines.
        const gridRowsHeight = rows.length * totalRowHeight;
        const showGridlines = axisCard.showAxisGridlines.value && axisMode === "shared";
        let lastTickRight = chartLeft - 8;
        const gridTickValues = showGridlines ? sharedScale.ticks(6).filter(value => {
            const x = chartLeft + sharedScale(value);
            const half = this.measureTextWidth(fmtRowVal(value, rows[0]), 10.5, captionFamily, "600") / 2;
            if (x - half < lastTickRight + 8 || x + half > chartRight) return false;
            lastTickRight = x + half;
            return true;
        }) : [];
        if (showGridlines) {
            const gridColor = this.isHighContrast ? this.highContrastForeground : this.pageChrome(surfaceTokens(theme).border, 0.7);
            gridTickValues.forEach((v) => {
                this.svg.append("line")
                    .classed("axis-gridline", true)
                    .attr("x1", chartLeft + sharedScale(v)).attr("x2", chartLeft + sharedScale(v))
                    .attr("y1", margin.top).attr("y2", margin.top + gridRowsHeight)
                    .attr("stroke", gridColor)
                    .attr("stroke-width", 1)
                    .attr("opacity", this.isHighContrast ? 1 : 0.7);
            });
        }

        // 1180.2.4 Many Rows: every row's text is fitted before any row is
        // drawn — category names truncated in one batch, and each Then/Now
        // caption and value pair kept inside the plot and apart from probes
        // that carry the drawn text's own x, anchor and font.
        // Narrowed (Desktop round 3): the name is on its own line above a track that starts at the left margin,
        // so it may run to the card's right margin (the badge sits on the track's line, below it) instead of the
        // empty name column's width.
        const categoryFit = this.fitCategoryLabels(rows.map(row => String(row.category)),
            this.dumbbellLevel > 0 ? width - margin.right - margin.left : categoryWidth - 8,
            { size: catFontSize, family: categoryFontFamily, weight: categoryWeight, style: categoryStyle, decoration: categoryDecoration });
        const rowGeometry = rows.map(row => {
            const rowScale = scaleForRow(row);
            const thenX = chartLeft + rowScale(row.thenValue);
            const nowX = chartLeft + rowScale(row.nowValue);
            const dotsClose = Math.abs(nowX - thenX) < 60;
            const thenOnLeft = thenX <= nowX;
            return {
                rowScale, thenX, nowX, dotsClose, thenOnLeft,
                thenTextX: thenX + (dotsClose ? (thenOnLeft ? -4 : 4) : 0),
                nowTextX: nowX + (dotsClose ? (thenOnLeft ? 4 : -4) : 0),
                // Anchor each side away from the other when the dots are close.
                thenAnchor: dotsClose ? (thenOnLeft ? "end" : "start") : "middle",
                nowAnchor: dotsClose ? (thenOnLeft ? "start" : "end") : "middle",
            };
        });
        const fitPairs = (thenFont: ProbeFont, thenTexts: string[], nowFont: ProbeFont, nowTexts: string[]): [number, number][] => {
            const thenBoxes = this.measureAnchoredBoxes(thenFont, rowGeometry.map((geo, i) => [thenTexts[i], geo.thenTextX, geo.thenAnchor]));
            const nowBoxes = this.measureAnchoredBoxes(nowFont, rowGeometry.map((geo, i) => [nowTexts[i], geo.nowTextX, geo.nowAnchor]));
            return rowGeometry.map((geo, i) => {
                if (geo.thenOnLeft) return fitPairX(geo.thenTextX, thenBoxes[i], geo.nowTextX, nowBoxes[i], chartLeft + 2, chartRight - 2);
                const [nowX, thenX] = fitPairX(geo.nowTextX, nowBoxes[i], geo.thenTextX, thenBoxes[i], chartLeft + 2, chartRight - 2);
                return [thenX, nowX];
            });
        };
        const captionX = showLabels ? fitPairs(
            { size: endpointLabelFontSize, family: captionFamily, weight: endpointLabelBold ? "700" : "400" }, rows.map(() => thenLabelText),
            { size: endpointLabelFontSize, family: captionFamily, weight: endpointLabelBold ? "700" : "600" }, rows.map(() => nowLabelText)) : [];
        const valueX = fitPairs(
            { size: thenFontSize, family: thenFontFamily, weight: thenWeightBase, style: thenStyleBase, decoration: thenDecoration, tabular: true },
            rows.map(row => fmtRowVal(row.thenValue, row)),
            { size: valFontSize, family: valueFontFamily, weight: valueWeight, style: valueStyle, decoration: valueDecoration, tabular: true },
            rows.map(row => fmtRowVal(row.nowValue, row)));

        const wcPositive = this.wildcardConstantInk("comparisonSettings", "positiveColor");
        // Render each row
        rows.forEach((row, idx) => {
            const yBase = margin.top + idx * totalRowHeight;
            const delay = animate ? idx * staggerDelay : 0;
            const dur = animate ? animDuration : 0;

            const instanceObjects = this.categoricalCategories?.objects?.[row.categoryIndex];
            const resolvedPositiveColor = this.isHighContrast
                ? this.highContrastForeground
                : (this.positiveColorHelper?.getColorForMeasure(instanceObjects, "nowValue") ?? positiveColor);
            const dirColor = row.direction === "positive" ? resolvedPositiveColor
                : row.direction === "negative" ? negativeColor : (this.forcedOff ? neutralMark : neutralColor);
            const textDir = !pageDirections ? dirColor
                : row.direction === "positive" ? (isFxResolved(resolvedPositiveColor, positiveColor) ? resolvedPositiveColor : textPositive)
                    : row.direction === "negative" ? textNegative : neutralColor;
            // #819: a forced Codex mode also arms the readability guard that
            // the automatic direction colour already gets — the guard only
            // ever applies to the TEXT (endpoint caption, badge label); the
            // mark itself keeps whatever colour the user or the fx rule chose.
            // #819 third decision: `!instanceObjects?.comparisonSettings
            // ?.positiveColor` was this file's own fx idiom — "did something
            // other than the pane choose this row's colour?" — spelled as an
            // object-presence test. isFxResolved is the suite's ONE name for
            // that question, and it asks it of the value that was actually
            // resolved, so a rule reaching the row by any path the presence
            // test cannot see still counts as data.
            const fxRow = row.direction === "positive" && isFxResolved(resolvedPositiveColor, positiveColor);
            // Desktop 2026-11-28 wildcard constant: a row-uniform Positive Colour is the author's swatch, so its TEXT
            // (endpoint caption, badge) is guarded like a saved one; the mark keeps it verbatim. See wildcardConstantInk.
            const fxText = fxRow && !(wcPositive && resolvedPositiveColor.toLowerCase() === wcPositive.toLowerCase());
            const automaticDirection = (row.direction === "positive"
                ? comp.positiveColor.value.value === "#007064" && !fxRow
                : row.direction === "negative" ? comp.negativeColor.value.value === "#e60e22"
                    : comp.neutralColor.value.value === "#5e5d5a");

            const g = this.svg.append("g")
                .datum(row)
                .classed("metric-row", true)
                .attr("tabindex", 0)
                .attr("role", "button")
                .attr("aria-label", `${row.category}; ${thenLabelText} ${fmtRowFull(row.thenValue, row)}; ${nowLabelText} ${fmtRowFull(row.nowValue, row)}; Change ${this.formatVariance(row, true).varText}`)
                .style("color", catColor)
                .attr("transform", `translate(0, ${yBase})`);

            // Invisible hit rect for tooltip and cross-filter
            g.append("rect")
                .attr("x", 0).attr("y", 0)
                .attr("width", width)
                .attr("height", singleRowHeight)
                .attr("fill", "transparent")
                .style("cursor", "pointer");

            // Tooltip on row hover
            const rowRef = row;
            const tooltipSvc = this.tooltipService;
            g.on("mousemove", function (event: MouseEvent) {
                const items: VisualTooltipDataItem[] = [
                    { displayName: "Category", value: rowRef.category },
                    { displayName: nowLabelText, value: fmtRowFull(rowRef.nowValue, rowRef) },
                    { displayName: thenLabelText, value: fmtRowFull(rowRef.thenValue, rowRef) },
                    { displayName: "Percentage Change", value: changePctText(rowRef) }
                ];
                tooltipSvc.show({
                    coordinates: [event.clientX, event.clientY],
                    isTouchEvent: false,
                    dataItems: items,
                    identities: rowRef.selectionId ? [rowRef.selectionId] : []
                });
            });
            g.on("mouseleave", function () {
                tooltipSvc.hide({ isTouchEvent: false, immediately: false });
            });

            // Cross-filter on click
            const selMgr = this.selectionManager;
            const selectRow = this.selectRow;
            g.on("click", function (event: MouseEvent) {
                if (rowRef.selectionId) {
                    selectRow(rowRef.selectionId, event);
                }
                event.stopPropagation();
            });
            g.on("keydown", function (event: KeyboardEvent) {
                if (event.key === "Enter" || event.key === " ") {
                    if (rowRef.selectionId) selectRow(rowRef.selectionId, event);
                } else if (event.key === "ContextMenu" || (event.key === "F10" && event.shiftKey)) {
                    const bounds = this.getBoundingClientRect();
                    selMgr.showContextMenu(rowRef.selectionId || {}, { x: bounds.x + 8, y: bounds.y + 8 });
                } else if (["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) {
                    const targets = Array.from(this.parentElement.querySelectorAll<SVGGElement>(".metric-row"));
                    const index = targets.indexOf(this);
                    const next = event.key === "Home" ? 0 : event.key === "End" ? targets.length - 1
                        : clamp(index + (event.key === "ArrowUp" ? -1 : 1), 0, targets.length - 1);
                    targets[next]?.focus();
                } else {
                    return;
                }
                event.preventDefault();
                event.stopPropagation();
            });

            // ── Category name ──
            const categoryLabel = g.append("text")
                .attr("x", margin.left)
                .attr("y", catFontSize)
                .attr("font-size", catFontSize + "px")
                .attr("font-weight", categoryWeight)
                .attr("font-style", categoryStyle)
                .attr("text-decoration", categoryDecoration)
                .attr("fill", catColor)
                .attr("font-family", categoryFontFamily)
                .text(row.category);
            const fittedCategory = categoryFit.get(String(row.category));
            if (fittedCategory !== null) {
                categoryLabel.node().setAttribute("aria-label", categoryLabel.node().textContent || "");
                categoryLabel.node().textContent = fittedCategory;
            }

            // ── Dumbbell area ──
            const dumbbellY = catFontSize + 8 + labelRowHeight + dumbbellHeight / 2;

            // Background track — the v2 board's own "dim track" default
            // (settings.ts trackColor now ships the v3 dim-surface token)
            // means this no longer needs an extra 0.5 alpha multiply on
            // top; a user-set bright override still reads at full
            // strength (D-16).
            g.append("rect")
                .attr("x", chartLeft)
                .attr("y", dumbbellY - trackHeight / 2)
                .attr("width", chartWidth)
                .attr("height", trackHeight)
                .attr("rx", trackHeight / 2)
                .attr("fill", trackColor)
                .attr("opacity", 1);

            // Mark coordinates always represent the scale; only labels may move.
            const { rowScale, thenX, nowX, thenAnchor, nowAnchor } = rowGeometry[idx];

            // ── Per-row target range band (violet target token, §2) ──
            // Only when BOTH Target Range Low/High are bound for this row
            // and the toggle is on — absent data renders nothing (matches
            // the design's own norange/no-data-bound behaviour).
            if (axisCard.showTargetRange.value && row.targetRangeLow !== null && row.targetRangeHigh !== null) {
                // Clamp to the plot box as well as widening the domain above:
                // belt and braces, so no future data shape can push the band
                // past the container and reintroduce the scrollbar.
                const clampX = (x: number) => Math.max(chartLeft, Math.min(chartLeft + chartWidth, x));
                const rngLo = clampX(chartLeft + rowScale(Math.min(row.targetRangeLow, row.targetRangeHigh)));
                const rngHi = clampX(chartLeft + rowScale(Math.max(row.targetRangeLow, row.targetRangeHigh)));
                // The target band is a painted surface too: its violet token is
                // a hue the HC palette never authorised, so in high contrast it
                // routes to the system foreground like every other mark here
                // (NEXUS cycle-09 §5, same class — found by the literal/token
                // sweep, not by the report's own text-colour probes).
                const tgt = hc.active ? hc.color : targetToken(theme);
                g.append("rect")
                    .attr("x", rngLo)
                    .attr("y", dumbbellY - dumbbellHeight / 2 + 2)
                    .attr("width", Math.max(0, rngHi - rngLo))
                    .attr("height", dumbbellHeight - 4)
                    .attr("rx", 3)
                    .attr("fill", tgt)
                    .attr("opacity", 0.15);
                [rngLo, rngHi].forEach((x) => {
                    g.append("line")
                        .attr("x1", x).attr("x2", x)
                        .attr("y1", dumbbellY - dumbbellHeight / 2 + 2)
                        .attr("y2", dumbbellY + dumbbellHeight / 2 - 2)
                        .attr("stroke", tgt)
                        .attr("stroke-width", 1.5);
                });
            }

            const leftX = Math.min(thenX, nowX);
            const rightX = Math.max(thenX, nowX);

            // ── Animated connector line — opacity settles at 55% (§2 board
            // note: "reads as travel, not a bar") ──
            const connector = g.append("line")
                .attr("y1", dumbbellY).attr("y2", dumbbellY)
                .attr("stroke", dirColor)
                .attr("stroke-width", connectorWidth)
                .attr("stroke-linecap", "round");

            if (dur > 0) {
                connector
                    .attr("x1", thenX).attr("x2", thenX)
                    .attr("opacity", 0)
                    .transition()
                    .delay(delay)
                    .duration(dur * 0.3)
                    .attr("opacity", 0.55)
                    .transition()
                    .duration(dur * 0.7)
                    .attr("x1", leftX).attr("x2", rightX);
            } else {
                connector.attr("x1", leftX).attr("x2", rightX).attr("opacity", 0.55);
            }

            // (v2 design: the 55%-opacity connector IS the "travel" — no
            // chevron arrow; removed 2026-07-13 to match the design board.)

            // ── Then dot: HOLLOW RING (baseline) — a muted/unit-token
            // stroke on the card surface colour, deliberately NOT
            // direction-tinted, so the beveled glow "now" dot always
            // dominates (§2 board language). ──
            const thenRingColor = hc.active ? hc.color : this.secondaryInk();
            const thenFillColor = hc.active ? hc.background : this.currentSurface;
            const thenDot = g.append("circle")
                .attr("cx", thenX).attr("cy", dumbbellY)
                .attr("r", dotRadius)
                .attr("fill", thenFillColor)
                .attr("stroke", thenRingColor)
                .attr("stroke-width", 2.5);

            if (dur > 0) {
                thenDot.attr("r", 0).attr("opacity", 0)
                    .transition().delay(delay).duration(dur * 0.3)
                    .attr("r", dotRadius).attr("opacity", 1);
            }

            // ── Now dot: beveled, band/direction-tinted, glowing —
            // gauge-hub language flattened to a chart (§2/§4). A per-row
            // <radialGradient> def (id keyed by row index — the colour
            // can vary per row via the fx-resolved dirColor) gives the
            // "circle at 35% 30%" bevel highlight. `this.gradientDefs`
            // is torn down and recreated fresh at the top of every
            // update() (svg.selectAll("*").remove() also clears <defs>),
            // so each row's gradient is (re)built here every render — no
            // stale defs to reuse. HC swaps to a flat system-slot fill
            // with no glow (§8).
            const nowGradId = `nvt-now-grad-${idx}`;
            if (!hc.active) {
                const grad = this.gradientDefs.append("radialGradient")
                    .attr("id", nowGradId)
                    .attr("cx", "35%").attr("cy", "30%").attr("r", "75%");
                grad.append("stop").attr("offset", "0%").attr("stop-color", mix(dirColor, "#ffffff", 0.35));
                grad.append("stop").attr("offset", "55%").attr("stop-color", dirColor);
                grad.append("stop").attr("offset", "100%").attr("stop-color", mix(dirColor, "#000000", 0.55));
            }
            const nowFill = hc.active ? hc.color : `url(#${nowGradId})`;
            // #819 glow site: Neon hands this marker the card's glow budget.
            // Rule 1 — the now dot IS the good/bad reading, so its glow burns
            // in the direction hue in every scope; the flare never tints it.
            // The BEVEL fill was already the direction colour for the same
            // reason. Outside Neon the shipped dark-only 55 / light-only 0
            // budget is unchanged, and high contrast gets no glow at all (§8).
            const glowMix = hc.active ? 0 : codex?.neon ? codex.glow : (this.accentTheme === "dark" ? 55 : 0);
            const glowHex = dirColor;
            const nowDot = g.append("circle")
                .attr("cx", nowX).attr("cy", dumbbellY)
                .attr("r", dotRadius + 1)
                .attr("fill", nowFill)
                // The bevel's white ring is dot CHROME, not data — the one
                // accent on this marker, and hueless, so rule 1 leaves it on
                // the flare: under "Flare colour only" it takes the flare hue
                // and is what still says "Neon" now that the glow above burns
                // in the direction hue. `flare()` returns "#ffffff" unchanged
                // in every other mode and in "All selected colours" scope.
                .attr("stroke", hc.active ? hc.color : flare("#ffffff"))
                .attr("stroke-width", hc.active ? hc.borderWidth : 2)
                .style("filter", glowMix > 0
                    ? (codex?.neon
                        ? neonFilter(glowHex, glowMix)
                        : `drop-shadow(0 0 6px color-mix(in srgb, ${glowHex} ${glowMix}%, transparent))`)
                    : "none");

            if (dur > 0) {
                nowDot.attr("r", 0).attr("opacity", 0)
                    .transition().delay(delay + dur * 0.7).duration(dur * 0.3)
                    .attr("r", dotRadius + 1).attr("opacity", 1);
            }

            // ── Value format helper — per-row format overrides global ──
            const fmtVal = (v: number): string => fmtRowVal(v, row);

            // ── Labels above dots: "Then" label + value, "Now" label + value ──
            const labelY = dumbbellY - dotRadius - 6;

            if (showLabels) {

                // High contrast wins over the user's Endpoint Label Color, the
                // same way the badge and the numeric values already yield to it
                // (NEXUS cycle-09 §5): a black override on the black HC canvas
                // painted both captions invisible, because the override was
                // applied AFTER the HC colours had been resolved.
                // #819 rule 3: an explicit endpoint-label colour is still the
                // user's choice, so a forced Codex mode does not replace it —
                // the guard this visual already had, now spelled with the
                // shared forcedInk so the suite has ONE rule. The caption has
                // no mode default of its own (empty falls back to the direction
                // colour below), so the fallback is the same black/white
                // readableInk() would have picked for this surface.
                const endpointOverrideInk = endpointLabelColorOverride && codex
                    ? this.guardInk(endpointLabelColorOverride,
                        contrastInk(this.currentSurface, "#000000", "#ffffff"), codex, false)
                    : endpointLabelColorOverride;
                const thenFill = this.isHighContrast
                    ? this.highContrastForeground
                    : (endpointOverrideInk || neutralColor);
                const nowFill = this.isHighContrast
                    ? this.highContrastForeground
                    : (endpointOverrideInk || this.directionText(textDir, automaticDirection, inkOverride, fxText && textDir === resolvedPositiveColor));
                const thenWeight = endpointLabelBold ? "700" : "400";
                const nowWeight = endpointLabelBold ? "700" : "600";

                const thenLbl = g.append("text")
                    .attr("x", captionX[idx][0]).attr("y", labelY)
                    .attr("text-anchor", thenAnchor)
                    .attr("font-size", endpointLabelFontSize + "px")
                    .attr("font-weight", thenWeight)
                    .attr("fill", thenFill)
                    .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
                    .text(thenLabelText);

                const nowLbl = g.append("text")
                    .attr("x", captionX[idx][1]).attr("y", labelY)
                    .attr("text-anchor", nowAnchor)
                    .attr("font-size", endpointLabelFontSize + "px")
                    .attr("font-weight", nowWeight)
                    .attr("fill", nowFill)
                    .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
                    .text(nowLabelText);

                if (dur > 0) {
                    thenLbl.attr("opacity", 0).transition().delay(delay).duration(dur * 0.3).attr("opacity", 1);
                    nowLbl.attr("opacity", 0).transition().delay(delay + dur * 0.7).duration(dur * 0.3).attr("opacity", 1);
                }
            }

            // ── Value labels below dots (left out on a narrow card: Desktop round 3) ──
            const valY = dumbbellY + dotRadius + Math.max(valFontSize, thenFontSize) + 4;
            if (showValues) {

                // Then value: anchored away from Now (rowGeometry)
                const thenValText = g.append("text")
                    .attr("x", valueX[idx][0]).attr("y", valY)
                    .attr("text-anchor", thenAnchor)
                    .attr("font-size", thenFontSize + "px")
                    .attr("font-weight", thenWeightBase)
                    .attr("font-style", thenStyleBase)
                    .attr("text-decoration", thenDecoration)
                    .attr("fill", thenValueColor)
                    .attr("opacity", 1)
                    .attr("font-family", thenFontFamily)
                    .style("font-feature-settings", TABULAR_NUMS)
                    .text(fmtVal(row.thenValue));

                // Now value: anchor away from Then. Colour resolves via fx
                // (valueColorHelper, TEXT-02) against this row's own per-
                // instance object overrides, falling back to the static Value
                // Color swatch when no rule is bound.
                const resolvedNowValueColor = this.resolveNowValueInk(instanceObjects, valColor, uniformWildcardNowInk);
                const nowValText = g.append("text")
                    .attr("x", valueX[idx][1]).attr("y", valY)
                    .attr("text-anchor", nowAnchor)
                    .attr("font-size", valFontSize + "px")
                    .attr("font-weight", valueWeight)
                    .attr("font-style", valueStyle)
                    .attr("text-decoration", valueDecoration)
                    .attr("fill", resolvedNowValueColor)
                    .attr("font-family", valueFontFamily)
                    .style("font-feature-settings", TABULAR_NUMS)
                    .text(fmtVal(row.nowValue));

                // v3 motion (§6): the Then/Now value text settles via the
                // shared settle() helper (capped at MOTION_MAX_MS, skipped
                // under prefers-reduced-motion internally) rather than the
                // bespoke d3-transition stagger used for the connector/dots/
                // labels above — this is the visual's literal "value settle"
                // moment, matching the KPI/Sparkline/Progress-Bar-Card
                // precedent of calling settle() directly on a value node.
                if (dur > 0) {
                    settle(thenValText.node() as unknown as SVGElement, [
                        { opacity: 0, transform: "translateY(3px)" },
                        { opacity: 1, transform: "translateY(0)" },
                    ], { duration: Math.min(220, dur) });
                    settle(nowValText.node() as unknown as SVGElement, [
                        { opacity: 0, transform: "translateY(3px)" },
                        { opacity: 1, transform: "translateY(0)" },
                    ], { duration: Math.min(220, dur) });
                }
            }

            // ── Variance badge ──
            if (showBadge) {
                const badgeX = chartRight + 12;
                const badgeY = dumbbellY;

                // Build variance text
                // Arrow reflects raw numeric movement (Now vs Then), independent of
                // the good/bad colour semantics. e.g. a downIsGood metric trending up
                // shows \u25B2 in red \u2014 value went up, but that's bad for this metric.
                // No baseline (Then is zero) -> no percentage. When the
                // percentage is the ONLY thing this badge carries, the badge
                // has nothing to report: em-dash, no arrow, neutral ink
                // (NEXUS cycle-09 \u00A71). In absolute/both mode the raw change is
                // still a real reading, so it keeps its arrow and direction
                // colour and only the percent slot goes to the em-dash.
                const { varText, arrow, noBaselineOnly, printsZero } = this.formatVariance(row);
                // A change that prints as zero ("0.0% $0K") takes the exact-zero row's neutral pill and ink,
                // whatever its unrounded sign (coordinator ruling 2026-11-23, round 3); the marks keep the direction.
                const zeroText = !pageDirections ? (this.forcedOff ? neutralMark : neutralColor) : neutralColor;
                const badgeDirColor = noBaselineOnly ? neutralColor : printsZero ? zeroText : textDir;

                // Badge background pill
                const pillWidth = badgeWidths[idx];
                const pillHeight = badgeFontSize + 10;

                const pill = g.append("rect")
                    .attr("x", badgeX)
                    .attr("y", badgeY - pillHeight / 2)
                    .attr("width", pillWidth)
                    .attr("height", pillHeight)
                    .attr("rx", pillHeight / 2)
                    .attr("fill", badgeDirColor)
                    .attr("opacity", 0.12);
                // #819 glow site (NEW — this chip had no glow before): Neon
                // flares the delta CHIP'S EDGE, not its label and not its
                // 12%-opacity fill. Measured at glowStrength 55: a drop-shadow
                // cast by a 12%-opacity rect is a diffuse haze behind the
                // badge, not a flare — a full-strength hairline outline
                // carrying the same filter reads as a chip at every budget.
                // The badge text is body-sized and this visual has no
                // headline, so nothing here earns a text glow.
                // Rule 1 — the chip carries the delta's direction, so its edge
                // and halo stay in that hue; the flare never tints them.
                let pillEdge: typeof pill | null = null;
                if (codex?.neon && !hc.active) {
                    const edgeHex = badgeDirColor;
                    pillEdge = g.append("rect")
                        .attr("x", badgeX)
                        .attr("y", badgeY - pillHeight / 2)
                        .attr("width", pillWidth)
                        .attr("height", pillHeight)
                        .attr("rx", pillHeight / 2)
                        .attr("fill", "none")
                        .attr("stroke", edgeHex)
                        .attr("stroke-width", 1.25)
                        .style("filter", neonFilter(edgeHex, codex.glow));
                }

                // Badge text — badgeColorOverride follows the same "empty =
                // use the derived direction colour" idiom as
                // endpointLabelColorOverride above (D-06 default preserves
                // the existing dirColor-per-row behaviour exactly).
                const badgeSurface = compositeOver(badgeDirColor, 88, this.currentSurface);
                const automaticBadge = noBaselineOnly ? comp.neutralColor.value.value === "#5e5d5a"
                    : printsZero ? comp.neutralColor.value.value === "#5e5d5a" : automaticDirection;
                // #819 rule 3: same treatment as the endpoint-label override —
                // a forced mode guards an explicit badge ink rather than
                // overwriting it. The surface handed to forcedInk is the PILL,
                // not the card: this text sits on a 12%-opacity direction chip,
                // and judging it against the card behind the chip would pass an
                // ink that vanishes on the chip itself.
                const badgeOverrideInk = badgeColorOverride && codex
                    ? this.guardInk(badgeColorOverride, contrastInk(badgeSurface, "#000000", "#ffffff"),
                        { ...codex, surfaceHex: badgeSurface }, false)
                    : badgeColorOverride;
                const badgeFill = this.isHighContrast
                    ? this.highContrastForeground
                    : (badgeOverrideInk || this.directionText(badgeDirColor, automaticBadge, inkOverride, fxText && badgeDirColor === resolvedPositiveColor, badgeSurface));
                const badgeText = g.append("text")
                    .attr("x", badgeX + pillWidth / 2)
                    .attr("y", badgeY)
                    .attr("text-anchor", "middle")
                    .attr("dominant-baseline", "central")
                    .attr("font-size", badgeFontSize + "px")
                    .attr("font-weight", badgeWeight)
                    .attr("font-style", badgeStyle)
                    .attr("text-decoration", badgeDecoration)
                    .attr("fill", badgeFill)
                    .attr("font-family", badgeFontFamily)
                    .style("font-feature-settings", TABULAR_NUMS)
                    .text(`${arrow} ${varText}`);

                if (dur > 0) {
                    pill.attr("opacity", 0)
                        .transition().delay(delay + dur * 0.85).duration(dur * 0.3)
                        .attr("opacity", 0.12);
                    // The Neon edge settles on the same beat as the chip it outlines.
                    if (pillEdge) {
                        pillEdge.attr("opacity", 0)
                            .transition().delay(delay + dur * 0.85).duration(dur * 0.3)
                            .attr("opacity", 1);
                    }
                    badgeText.attr("opacity", 0)
                        .transition().delay(delay + dur * 0.85).duration(dur * 0.3)
                        .attr("opacity", 1);
                }
            }
        });

        // Numeric axis tick labels — one row below the last category row,
        // above any axis-title caption (Shared axis mode only, see the
        // gridlines block above).
        if (showGridlines && !this.ticksShed) {
            const tickColor = this.isHighContrast ? this.highContrastForeground : this.secondaryInk();
            const tickY = margin.top + gridRowsHeight + 12;
            gridTickValues.forEach((v) => {
                this.svg.append("text")
                    .classed("axis-tick-label", true)
                    .attr("x", chartLeft + sharedScale(v))
                    .attr("y", tickY)
                    .attr("text-anchor", "middle")
                    .attr("font-size", "10.5px")
                    .attr("font-weight", "600")
                    .attr("fill", tickColor)
                    .style("font-feature-settings", TABULAR_NUMS)
                    .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
                    .text(fmtRowVal(v, rows[0]));
            });
        }

        // Axis titles (X = value scale, Y = categories)
        if (showAxisTitles) {
            const axisTitleFontSize = catFontSize;
            const titleColor = this.isHighContrast ? this.highContrastForeground : valColor;
            if (xAxisTitleText) {
                this.svg.append("text")
                    .classed("axis-title x-axis-title", true)
                    .attr("x", chartLeft + chartWidth / 2)
                    .attr("y", this.computeContentHeight(rows) - 2)
                    .attr("text-anchor", "middle")
                    .attr("font-size", axisTitleFontSize + "px")
                    .attr("font-weight", "600")
                    .attr("fill", titleColor)
                    .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
                    .text(xAxisTitleText);
            }
            if (yAxisTitleText) {
                const chartMidY = margin.top + (rows.length * totalRowHeight) / 2;
                this.svg.append("text")
                    .classed("axis-title y-axis-title", true)
                    .attr("x", -chartMidY)
                    .attr("y", 12)
                    .attr("text-anchor", "middle")
                    .attr("transform", "rotate(-90)")
                    .attr("font-size", axisTitleFontSize + "px")
                    .attr("font-weight", "600")
                    .attr("fill", titleColor)
                    .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
                    .text(yAxisTitleText);
            }
        }
        return true;
    }

    // ─── Visual Title (TITLE-01, D-13/D-14) — sourced from the shared
    // _shared/formatting/titleSettings.ts card. Rendered as a plain HTML
    // div (this.titleEl, created in the constructor before this.svg) so it
    // sits in normal document flow above the chart, never as an
    // absolutely-positioned overlay that could swallow empty-space
    // right-clicks (T-11-01).
    private renderTitle(): void {
        const t = this.formattingSettings.titleSettings;
        if (t?.showTitle?.value && t?.titleText?.value) {
            const titleAlignVal = String((t as any).titleAlign?.value || "left");
            this.titleEl.textContent = String(t.titleText.value);
            if (t.titleFontFamily?.value) this.titleEl.style.fontFamily = t.titleFontFamily.value;
            if (typeof t.titleFontSize?.value === "number") this.titleEl.style.fontSize = `${t.titleFontSize.value}px`;
            this.titleEl.style.fontWeight = t.titleBold?.value ? "700" : "400";
            this.titleEl.style.fontStyle = t.titleItalic?.value ? "italic" : "normal";
            this.titleEl.style.textDecoration = t.titleUnderline?.value ? "underline" : "none";
            this.titleEl.style.alignSelf = alignSelfFor(titleAlignVal);
            this.titleEl.style.textAlign = textAlignFor(titleAlignVal);
            // Adaptive default (D-16 sentinel): untouched shared-Title navy
            // swaps to the dark text token on dark surfaces.
            const setTitle = t.titleColor?.value?.value ?? "#1a1a2e";
            // #819 rule 3 ink site: a forced Codex mode owns the title ink
            // against its own surface when the pane is untouched, and guards
            // an explicit title colour rather than replacing it.
            const titleDefault = this.readableInk(
                this.currentTheme === "dark" ? surfaceTokens("dark").text : "#1a1a2e");
            const adaptiveTitle = this.codex
                ? this.guardInk(setTitle, titleDefault, this.codex, setTitle === "#1a1a2e")
                : (setTitle === "#1a1a2e" ? titleDefault : setTitle);
            this.titleEl.style.color = this.isHighContrast
                ? this.highContrastForeground
                : adaptiveTitle;
            this.titleEl.style.padding = "8px 12px 4px";
            this.titleEl.style.overflowWrap = "anywhere";
            this.titleEl.style.display = "";
        } else {
            this.titleEl.style.display = "none";
        }
    }

    private renderEmpty(width: number, height: number, theme: Theme = "dark", messageKey: string = "Visual_EmptyState"): void {
        this.svg.attr("width", width).attr("height", height);
        const fillColor = this.isHighContrast ? this.highContrastForeground : this.secondaryInk();
        this.svg.append("text")
            .attr("x", width / 2).attr("y", height / 2)
            .attr("text-anchor", "middle")
            .attr("dominant-baseline", "central")
            .attr("font-size", "14px")
            .attr("fill", fillColor)
            .attr("font-family", "Segoe UI, Tahoma, Geneva, Verdana, sans-serif")
            .text(this.localizationManager.getDisplayName(messageKey));
        this.fitEmptyMessage(width, height);
    }

    /** Desktop round 1 item 2: the setup / range message is one centred 14px line, which is wider than a
     *  small visual. When it does not fit (only then: the DOM is unchanged otherwise) it wraps on words and
     *  steps the font down to 9px; what still does not fit is cut with an ellipsis, and the full message
     *  stays in a <title> tooltip and the accessible name. Nothing is drawn outside the box. */
    private fitEmptyMessage(width: number, height: number): void {
        const textSel = this.svg.select<SVGTextElement>("text");
        const node = textSel.node();
        if (!node || typeof node.getComputedTextLength !== "function") return;
        const message = node.textContent || "";
        if (node.getComputedTextLength() <= width && height >= 14 * 1.25) return;
        const words = message.split(/\s+/).filter(w => w.length > 0);
        const measure = (t: string): number => { node.textContent = t; return node.getComputedTextLength(); };
        const ellipsize = (t: string): string => {
            if (measure(t) <= width) return t;
            let lo = 0, hi = t.length;
            while (lo < hi) { const mid = Math.ceil((lo + hi) / 2); if (measure(t.slice(0, mid) + "\u2026") <= width) lo = mid; else hi = mid - 1; }
            return lo > 0 ? t.slice(0, lo) + "\u2026" : "";
        };
        let lines: string[] = [];
        let size = 14;
        for (size = 14; size >= 9; size--) {
            textSel.attr("font-size", `${size}px`);
            lines = [];
            let cur = "";
            for (const w of words) {
                const next = cur ? `${cur} ${w}` : w;
                if (!cur || measure(next) <= width) cur = next; else { lines.push(cur); cur = w; }
            }
            if (cur) lines.push(cur);
            const fitsWide = lines.every(l => measure(l) <= width);
            if (fitsWide && lines.length * size * 1.25 <= height) break;
            if (size === 9) break;
        }
        const lineH = size * 1.25;
        const maxLines = Math.max(0, Math.floor(height / lineH));
        let shown = lines.slice(0, maxLines);
        if (shown.length < lines.length && shown.length > 0) shown[shown.length - 1] = shown[shown.length - 1] + "\u2026";
        shown = shown.map(ellipsize).filter(l => l.length > 0);
        node.textContent = "";
        textSel.attr("font-size", `${size}px`).attr("dominant-baseline", null).attr("y", null)
            .attr("aria-label", message).attr("data-nvt-fit", "wrap");
        const top = height / 2 - (shown.length * lineH) / 2;
        shown.forEach((l, i) => {
            textSel.append("tspan").attr("x", width / 2).attr("y", top + i * lineH + lineH / 2)
                .attr("dominant-baseline", "central").text(l);
        });
        textSel.append("title").text(message);
    }

    public getFormattingModel(): powerbi.visuals.FormattingModel {
        this.formattingSettings.codexTheme.reveal();
        return this.formattingSettingsService.buildFormattingModel(this.formattingSettings);
    }

    public destroy(): void {
        if (this.destroyed) return;
        this.destroyed = true;
        // Drop the in-flight licence check FIRST: its redraw callback replays
        // update() against a torn-down target otherwise (NEXUS lifecycle finding).
        this.licenseGate.dispose();
        this.lastUpdateOptions = null;
        this.previousData = "";
        this.target.removeEventListener("contextmenu", this.contextMenuHandler);
        this.scrollContainer.node()?.removeEventListener("contextmenu", this.contextMenuHandler);
        this.target.removeEventListener("click", this.emptyClickHandler);
        this.scrollContainer.node()?.removeEventListener("click", this.emptyClickHandler);
        this.svg.node()?.getAnimations({ subtree: true }).forEach(animation => animation.cancel());
        this.removeRangeNotice();
        this.svg.selectAll("*").interrupt().on("mousemove mouseleave click keydown", null).remove();
        this.svg.interrupt();
        this.tooltipService.hide({ isTouchEvent: false, immediately: true });
        this.cornerSignature?.destroy();
        this.cornerSignature = null;
        this.scrollContainer.remove();
        this.scrollContainer = null;
        this.titleEl = null;
        this.gradientDefs = null;
        this.borderRect = null;
        this.categoricalCategories = undefined;
        this.metadataObjects = undefined;
        this.wildcardInkCache.clear();
        this.codex = null;
        this.positiveColorHelper = null;
        this.valueColorHelper = null;
        this.svg = null;
        this.target = null;
    }
}
