"use strict";

// Comet mode: three ways to draw each category's Then -> Now travel.
//   tapered  A: a tail that widens from Then into a lit head at Now
//   arrow    B: a thin arrow with the change in a pill column
//   trail    C: a stacked row with a fading trail under the name
// Rows, scales, formatters, colours and interactions come from the Visual (CometContext),
// resolved by exactly the rules renderDumbbell uses, so numbers and identities read the same
// in every mode. Pure DOM through d3-selection (no HTML injection); string-literal unions and
// plain arrays only (no `enum` / `const enum`, TS2475 history). Every node gets class
// `nvt-comet` and hangs under the visual's svg / <defs>, so the existing clear in update()
// and destroy() removes it.

import powerbi from "powerbi-visuals-api";
import { Selection } from "d3-selection";
import "d3-transition";
import { ScaleLinear } from "d3-scale";

import { TABULAR_NUMS, mix } from "./shared/designTokens";
import { clamp } from "./utils";

import ISelectionId = powerbi.visuals.ISelectionId;
import ITooltipService = powerbi.extensibility.ITooltipService;
import ISelectionManager = powerbi.extensibility.ISelectionManager;
import VisualTooltipDataItem = powerbi.extensibility.VisualTooltipDataItem;

export type MarkStyle = "dumbbell" | "comet";
export type CometStyle = "tapered" | "arrow" | "trail";

interface SliceLike { value?: { value?: unknown } | undefined }

/** Comet only for the exact persisted value "comet"; absent, undefined or anything else is the legacy dumbbell. */
export function resolveMarkStyle(slice: SliceLike | undefined): MarkStyle {
    return slice?.value?.value === "comet" ? "comet" : "dumbbell";
}

/** The exact member, else tapered. */
export function resolveCometStyle(slice: SliceLike | undefined): CometStyle {
    const v = slice?.value?.value;
    return v === "arrow" || v === "trail" || v === "tapered" ? v : "tapered";
}

let cometInstanceCounter = 0;
/** Instance-unique id prefix source: each Visual takes one number in its constructor. */
export function nextCometInstance(): number {
    cometInstanceCounter += 1;
    return cometInstanceCounter;
}

export interface CometRow {
    category: string;
    nowValue: number;
    thenValue: number;
    sortOrder: number | null;
    change: number;
    changePct: number | null;
    rowFormat: string | null;
    rowDirection: string | null;
    direction: "positive" | "negative" | "neutral";
    selectionId: ISelectionId | null;
    categoryIndex: number;
    targetRangeLow: number | null;
    targetRangeHigh: number | null;
}

export interface TextStyle {
    size: number;
    weight: string;
    style: string;
    decoration: string;
    family: string;
    color: string;
}

export interface RowColors {
    /** Mark colour: positive / negative / neutral pane colour, fx-resolved, HC foreground in HC. */
    dir: string;
    /** Now value text ink. */
    nowInk: string;
    /** Change text and pill ink. */
    badgeInk: string;
    /** Trail's change text sits on the card surface, not on the badge tint: ink chosen against that surface. */
    changeInk: string;
    /** Pill / chip colour (neutral when there is no baseline to compare with). */
    badgeDir: string;
}

type Scale = ScaleLinear<number, number>;
type SvgSel = Selection<SVGSVGElement, unknown, null, undefined>;
type DefsSel = Selection<SVGDefsElement, unknown, null, undefined>;
type GSel = Selection<SVGGElement, CometRow, null, undefined>;
type AnySel = Selection<SVGElement, unknown, null, undefined>;

export interface CometContext {
    svg: SvgSel;
    /** Set by the renderer: how many layout degradations it took (Tapered/Arrow: the fallback attempt
     *  index; Trail: rows whose pair was dropped or whose change text was fitted). The content padding
     *  starvation rule compares it with the no-padding render. */
    layoutLevel?: number;
    defs: DefsSel;
    /** Instance-unique id prefix, e.g. "nvt-c1-". */
    prefix: string;
    width: number;
    rows: CometRow[];
    hc: { active: boolean; color: string; background: string };
    surface: string;
    animate: boolean;
    /** Already 0 under prefers-reduced-motion. */
    dur: number;
    stagger: number;
    cat: TextStyle;
    val: TextStyle;
    then: TextStyle;
    badge: TextStyle;
    nowLabel: string;
    thenLabel: string;
    showLabels: boolean;
    showBadge: boolean;
    endpointFontSize: number;
    endpointBold: boolean;
    /** Endpoint Label Color when the user set one (Arrow's column headings); null = muted ink. */
    endpointInk: string | null;
    /** Connector Width setting (px): Arrow shaft, Trail band, Tapered tail width. */
    connectorWidth: number;
    dotRadius: number;
    trackHeight: number;
    rowSpacing: number;
    trackColor: string;
    thenRing: string;
    thenFill: string;
    mutedInk: string;
    targetColor: string;
    showTargetRange: boolean;
    sharedAxis: boolean;
    showGridlines: boolean;
    /** False when the tick-label row was left out so content that fits does not scroll (Desktop round 2). */
    showTickLabels: boolean;
    gridColor: string;
    tickColor: string;
    showAxisTitles: boolean;
    xAxisTitle: string;
    yAxisTitle: string;
    axisTitleColor: string;
    axisTitleSize: number;
    /** Extra content height for the tick row and the x axis title (same rules as the dumbbell). */
    extraHeight: number;
    colors: (row: CometRow) => RowColors;
    /** Row scale for a range; row = null gives the shared scale. */
    scaleFor: (row: CometRow | null, range: [number, number]) => Scale;
    fmt: (value: number, row: CometRow) => string;
    /** Tooltip and screen-reader text: under display units a currency value keeps 2 decimals ("$12.50K"). */
    fmtFull: (value: number, row: CometRow) => string;
    /** Percentage change through the shared formatter, as the tooltip prints it. */
    changePct: (row: CometRow) => string;
    variance: (row: CometRow, full?: boolean) => { varText: string; parts: string[]; arrow: string; noBaselineOnly: boolean };
    measure: (text: string, size: number, family: string, weight: string) => number;
    /** Measure many strings in one layout so later measure() calls for them are cache hits (rule 7). */
    prefetch: (texts: string[], size: number, family: string, weight: string) => void;
    fitLabel: (node: SVGTextElement, width: number) => void;
    /** fitLabel's answer for many labels at once, before any row is drawn: the fitted text per label,
     *  or null when it fits whole (rule 7: one layout per search step instead of one per label). */
    fitTexts: (texts: string[], widths: number[], font: { size: number; weight: string; family: string; style?: string; decoration?: string }) => (string | null)[];
    glow: (hex: string) => string;
    tooltip: ITooltipService;
    selection: ISelectionManager;
    /** Row click / Enter / Space: select (ctrl, cmd or shift adds) and dim the other rows (the Visual's selectRow). */
    selectRow: (id: ISelectionId, event: MouseEvent | KeyboardEvent) => void;
}

/** U+2212 MINUS SIGN. The Comet styles write negatives with it (Desktop fix round 1, 2d): the ASCII
 *  hyphen is visibly narrower than "+". The legacy dumbbell keeps its certified hyphen. */
export const MINUS = "\u2212";

/** A formatted number's leading sign hyphen becomes U+2212 ("-5.2%" -> "−5.2%", "-$12" -> "−$12").
 *  Only a leading hyphen is a sign in this visual's formats, so nothing else is touched. */
export function cometMinus(text: string): string {
    return text.charAt(0) === "-" ? MINUS + text.slice(1) : text;
}

const MARGIN = { left: 16, right: 16, top: 12 };
const CAPTION_FAMILY = "Segoe UI, Tahoma, Geneva, Verdana, sans-serif";
const MIN_CHART = 96;
/** Desktop round 3 (owner's 7-row sample, 260x180: "Enlarge to see 7 rows" with room for rows): the last
 *  narrowing step of Tapered and Arrow narrows the name column to a fifth of the card and accepts a plot of
 *  72 px, so the Enlarge message is left for a card where one row cannot fit. */
const MIN_CHART_NARROW = 72;
/** Must equal capabilities.json dataViewMappings[0].categorical.categories.dataReductionAlgorithm.top.count
 *  (tests assert it). At this many received categories the host may have cut the data short. */
export const CATEGORY_CAP = 30000;
const DEFAULT_CONNECTOR = 3;
/** Arrowhead length in px: the minimum legible head, used for every non-zero move. */
const ARROW_HEAD = 7;

// ── geometry helpers ────────────────────────────────────────────────────────────

function headRadius(ctx: CometContext, style: CometStyle): number {
    return style === "trail" ? Math.max(3, ctx.dotRadius - 1) : Math.max(3, ctx.dotRadius);
}

/** Only Arrow carries a pill in a single line: Tapered has no badge, so badge settings never size it. */
function singleLineHeight(ctx: CometContext, style: CometStyle): number {
    return Math.max(ctx.cat.size, ctx.val.size, ctx.then.size, style === "arrow" && ctx.showBadge ? ctx.badge.size + 8 : 0, ctx.dotRadius * 2 + 4);
}

/** Connector Width relative to its default (3): the default renders the established look exactly. */
function connectorScale(ctx: CometContext): number {
    return clamp(ctx.connectorWidth, 1, 12) / DEFAULT_CONNECTOR;
}

function stackedHeights(ctx: CometContext): { nameH: number; trackBlockH: number } {
    const nameH = Math.max(ctx.cat.size, ctx.val.size, ctx.showBadge ? ctx.badge.size : 0) + 4;
    const trackBlockH = Math.max(ctx.dotRadius * 2 + 4, ctx.trackHeight + 10);
    return { nameH, trackBlockH };
}

/** The heading row exists while at least one heading does: THEN/NOW follow Show Now/Then Labels,
 *  CHANGE follows the badge setting. */
function arrowHeaderHeight(ctx: CometContext): number {
    return ctx.showLabels || ctx.showBadge ? ctx.endpointFontSize + 8 : 0;
}

function rowHeight(ctx: CometContext, style: CometStyle): number {
    if (style === "trail") {
        const { nameH, trackBlockH } = stackedHeights(ctx);
        return nameH + 4 + trackBlockH + ctx.rowSpacing;
    }
    return singleLineHeight(ctx, style) + ctx.rowSpacing;
}

/** Content height from the settings (no fixed multiplier); the tick row and axis title extras
 *  follow the dumbbell's own rules. */
export function computeCometContentHeight(style: CometStyle, rowCount: number, ctx: CometContext): number {
    const header = style === "arrow" ? arrowHeaderHeight(ctx) : 0;
    return MARGIN.top + header + rowCount * rowHeight(ctx, style) + ctx.extraHeight;
}

// ── shared drawing helpers ──────────────────────────────────────────────────────

/** The category labels fitted to their widths up front (what ctx.fitLabel did per drawn node). */
function fitCategories(ctx: CometContext, widths: number[]): (string | null)[] {
    return ctx.fitTexts(ctx.rows.map(row => row.category), widths, ctx.cat);
}

/** Write a precomputed fit onto a drawn label, as fitLabel would have: full text as aria-label. */
function applyFit(label: Selection<SVGTextElement, unknown, null, undefined>, fitted: string | null): void {
    if (fitted === null) return;
    const node = label.node();
    node.setAttribute("aria-label", node.textContent || "");
    node.textContent = fitted;
}

function mark<T extends AnySel | Selection<SVGElement, CometRow, null, undefined>>(sel: T, extra?: string): T {
    sel.classed("nvt-comet", true);
    if (extra) sel.classed(extra, true);
    return sel;
}

function text(parent: AnySel | GSel | SvgSel, ctx: CometContext, value: string, x: number, y: number,
    style: { size: number; weight: string; style?: string; decoration?: string; family: string; color: string },
    anchor: "start" | "middle" | "end", tabular: boolean, cls?: string): Selection<SVGTextElement, unknown, null, undefined> {
    const t = (parent as Selection<SVGElement, unknown, null, undefined>).append("text")
        .attr("x", x).attr("y", y)
        .attr("text-anchor", anchor)
        .attr("dominant-baseline", "central")
        .attr("font-size", style.size + "px")
        .attr("font-weight", style.weight)
        .attr("font-family", style.family)
        .attr("fill", ctx.hc.active ? ctx.hc.color : style.color)
        .text(value);
    if (style.style) t.attr("font-style", style.style);
    if (style.decoration) t.attr("text-decoration", style.decoration);
    if (tabular) t.style("font-feature-settings", TABULAR_NUMS);
    mark(t as unknown as AnySel, cls);
    return t as Selection<SVGTextElement, unknown, null, undefined>;
}

/** The row group: `<g class="metric-row">` with datum(row), so the Visual's context-menu handler
 *  (closest(".metric-row")) still resolves the identity. Decoration sits inside it. */
function bindRowInteractions(ctx: CometContext, row: CometRow, y: number, rowH: number): GSel {
    const fmt = (v: number): string => ctx.fmtFull(v, row);
    const g = ctx.svg.append("g")
        .datum(row)
        .classed("metric-row", true)
        .attr("tabindex", 0)
        .attr("role", "button")
        .attr("aria-label", `${row.category}; ${ctx.thenLabel} ${fmt(row.thenValue)}; ${ctx.nowLabel} ${fmt(row.nowValue)}; Change ${ctx.variance(row, true).varText}`)
        .style("color", ctx.cat.color)
        .attr("transform", `translate(0, ${y})`) as unknown as GSel;
    mark(g);

    mark(g.append("rect") as unknown as AnySel)
        .attr("x", 0).attr("y", 0)
        .attr("width", ctx.width)
        .attr("height", rowH)
        .attr("fill", "transparent")
        .style("cursor", "pointer");

    const rowRef = row;
    const tooltipSvc = ctx.tooltip;
    const selMgr = ctx.selection;
    g.on("mousemove", function (event: MouseEvent) {
        const items: VisualTooltipDataItem[] = [
            { displayName: "Category", value: rowRef.category },
            { displayName: ctx.nowLabel, value: fmt(rowRef.nowValue) },
            { displayName: ctx.thenLabel, value: fmt(rowRef.thenValue) },
            { displayName: "Percentage Change", value: rowRef.changePct === null ? "—" : ctx.changePct(rowRef) }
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
    g.on("click", function (event: MouseEvent) {
        if (rowRef.selectionId) {
            ctx.selectRow(rowRef.selectionId, event);
        }
        event.stopPropagation();
    });
    g.on("keydown", function (event: KeyboardEvent) {
        if (event.key === "Enter" || event.key === " ") {
            if (rowRef.selectionId) ctx.selectRow(rowRef.selectionId, event);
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
    return g;
}

function fadeIn(g: GSel, ctx: CometContext, idx: number): void {
    if (!ctx.animate || ctx.dur <= 0) return;
    g.style("opacity", 0)
        .transition().delay(idx * ctx.stagger).duration(Math.max(1, ctx.dur * 0.6))
        .style("opacity", 1);
}

function drawTrack(g: GSel, ctx: CometContext, x: number, y: number, w: number, h: number): void {
    mark(g.append("rect") as unknown as AnySel, "nvt-track")
        .attr("x", x).attr("y", y - h / 2)
        .attr("width", Math.max(0, w)).attr("height", h)
        .attr("rx", h / 2)
        .attr("fill", ctx.hc.active ? ctx.hc.color : ctx.trackColor)
        .attr("opacity", ctx.hc.active ? 0.35 : 1);
}

/** Target band by the dumbbell's own rule: both bounds bound for the row and the toggle on. */
function drawBand(g: GSel, ctx: CometContext, row: CometRow, scale: Scale, chartLeft: number, chartWidth: number, y: number, half: number): void {
    if (!ctx.showTargetRange || row.targetRangeLow === null || row.targetRangeHigh === null) return;
    const clampX = (x: number): number => Math.max(chartLeft, Math.min(chartLeft + chartWidth, x));
    const lo = clampX(chartLeft + scale(Math.min(row.targetRangeLow, row.targetRangeHigh)));
    const hi = clampX(chartLeft + scale(Math.max(row.targetRangeLow, row.targetRangeHigh)));
    const tgt = ctx.hc.active ? ctx.hc.color : ctx.targetColor;
    mark(g.append("rect") as unknown as AnySel, "nvt-band")
        .attr("x", lo).attr("y", y - half)
        .attr("width", Math.max(0, hi - lo)).attr("height", half * 2)
        .attr("rx", 3).attr("fill", tgt).attr("opacity", ctx.hc.active ? 0.3 : 0.15);
    [lo, hi].forEach((x) => {
        mark(g.append("line") as unknown as AnySel, "nvt-band")
            .attr("x1", x).attr("x2", x).attr("y1", y - half).attr("y2", y + half)
            .attr("stroke", tgt).attr("stroke-width", 1.5);
    });
}

/** The Then reading: a neutral hollow ring, never direction-tinted. */
function drawThen(g: GSel, ctx: CometContext, x: number, y: number, r: number): AnySel {
    return mark(g.append("circle") as unknown as AnySel, "nvt-then")
        .attr("cx", x).attr("cy", y).attr("r", r)
        .attr("fill", ctx.hc.active ? ctx.hc.background : ctx.thenFill)
        .attr("stroke", ctx.hc.active ? ctx.hc.color : ctx.thenRing)
        .attr("stroke-width", 1.75);
}

/** The Now head: a bevelled direction-colour dot (flat solid in high contrast, no glow). */
function drawHead(g: GSel, ctx: CometContext, idx: number, x: number, y: number, r: number, color: string): void {
    let fill: string;
    if (ctx.hc.active) {
        fill = ctx.hc.color;
    } else {
        const id = `${ctx.prefix}head-${idx}`;
        const grad = ctx.defs.append("radialGradient").attr("id", id)
            .attr("cx", "35%").attr("cy", "30%").attr("r", "75%");
        grad.append("stop").attr("offset", "0%").attr("stop-color", mix(color, "#ffffff", 0.35));
        grad.append("stop").attr("offset", "55%").attr("stop-color", color);
        grad.append("stop").attr("offset", "100%").attr("stop-color", mix(color, "#000000", 0.55));
        mark(grad as unknown as AnySel);
        fill = `url(#${id})`;
    }
    const head = mark(g.append("circle") as unknown as AnySel, "nvt-head")
        .attr("cx", x).attr("cy", y).attr("r", r)
        .attr("fill", fill)
        .attr("stroke", ctx.hc.active ? ctx.hc.background : "#ffffff")
        .attr("stroke-width", ctx.hc.active ? 1.5 : 1.5);
    head.style("filter", ctx.hc.active ? "none" : ctx.glow(color));
}

/** Equal readings draw no tail, arrow or trail and invent no direction: a neutral head with the
 *  Then ring OUTSIDE it (radius head + 2.5), so both readings stay visible. */
function drawEqual(g: GSel, ctx: CometContext, idx: number, x: number, y: number, r: number, color: string): void {
    drawThen(g, ctx, x, y, r + 2.5);
    drawHead(g, ctx, idx, x, y, r, color);
}

/** Right-aligned "Then -> Now" columns share their x positions across rows (tabular numerals). */
function widestValue(ctx: CometContext, pick: (row: CometRow) => string, style: TextStyle): number {
    ctx.prefetch(ctx.rows.map(pick), style.size, style.family, style.weight);
    let widest = 0;
    for (let i = 0; i < ctx.rows.length; i++) {
        widest = Math.max(widest, ctx.measure(pick(ctx.rows[i]), style.size, style.family, style.weight));
    }
    return widest;
}

function categoryWidth(ctx: CometContext, capFraction: number): number {
    const widest = widestValue(ctx, r => r.category, ctx.cat);
    return Math.min(ctx.width * capFraction, Math.ceil(widest) + 8);
}

/** Shared gridlines + tick labels + axis titles, drawn for the plot region of a style. */
function drawAxis(ctx: CometContext, chartLeft: number, chartWidth: number, rowsTop: number, rowsHeight: number, edge: number,
    bands?: { rowH: number; count: number; top: number; bottom: number }): (totalHeight: number) => void {
    const chartRight = chartLeft + chartWidth;
    const range: [number, number] = [edge, chartWidth - edge];
    const shared = ctx.scaleFor(null, range);
    let ticks: number[] = [];
    if (ctx.showGridlines && ctx.sharedAxis) {
        let lastRight = chartLeft - 8;
        ticks = shared.ticks(6).filter(value => {
            const x = chartLeft + shared(value);
            const half = ctx.measure(ctx.fmt(value, ctx.rows[0]), 10.5, CAPTION_FAMILY, "600") / 2;
            if (x - half < lastRight + 8 || x + half > chartRight) return false;
            lastRight = x + half;
            return true;
        });
        // With text above each track (trail) a full-height line would strike through it, so the
        // gridline becomes a short tick per row, confined to that row's track band.
        const spans: Array<[number, number]> = bands
            ? Array.from({ length: bands.count }, (_, i): [number, number] => [rowsTop + i * bands.rowH + bands.top, rowsTop + i * bands.rowH + bands.bottom])
            : [[rowsTop, rowsTop + rowsHeight]];
        ticks.forEach(v => {
            spans.forEach(([y1, y2]) => {
                mark(ctx.svg.append("line") as unknown as AnySel, "axis-gridline")
                    .attr("x1", chartLeft + shared(v)).attr("x2", chartLeft + shared(v))
                    .attr("y1", y1).attr("y2", y2)
                    .attr("stroke", ctx.gridColor).attr("stroke-width", 1)
                    .attr("opacity", ctx.hc.active ? (bands ? 0.5 : 1) : 0.7);
            });
        });
    }
    // Tick labels and titles are appended last, so marks paint above the lines.
    return (totalHeight: number): void => {
        if (ctx.showTickLabels) ticks.forEach(v => {
            text(ctx.svg, ctx, ctx.fmt(v, ctx.rows[0]), chartLeft + shared(v), rowsTop + rowsHeight + 12,
                { size: 10.5, weight: "600", family: CAPTION_FAMILY, color: ctx.tickColor }, "middle", true, "axis-tick-label");
        });
        if (ctx.showAxisTitles) {
            if (ctx.xAxisTitle) {
                text(ctx.svg, ctx, ctx.xAxisTitle, chartLeft + chartWidth / 2, totalHeight - ctx.axisTitleSize / 2 - 2,
                    { size: ctx.axisTitleSize, weight: "600", family: CAPTION_FAMILY, color: ctx.axisTitleColor }, "middle", false, "axis-title x-axis-title");
            }
            if (ctx.yAxisTitle) {
                const t = text(ctx.svg, ctx, ctx.yAxisTitle, -(rowsTop + rowsHeight / 2), 12,
                    { size: ctx.axisTitleSize, weight: "600", family: CAPTION_FAMILY, color: ctx.axisTitleColor }, "middle", false, "axis-title y-axis-title");
                t.attr("transform", "rotate(-90)");
            }
        }
    };
}

/** Round 6: every style prints one wording when its body cannot draw (the small-card message). */
export function enlargeText(n: number): string {
    return `Enlarge to see ${n} ${n === 1 ? "row" : "rows"}`;
}

/** The fallback when the body cannot draw, as the dumbbell's. Round 7: one presentation; the renderer writes only
 *  the accessible name, and the caller draws the visible message (drawEnlargeMessage) the same at every size. */
function notEnoughSpace(ctx: CometContext, clientHeightFree: number): false {
    ctx.svg.append("title").text(enlargeText(ctx.rows.length));
    return false;
}

// ── A: tapered comet ────────────────────────────────────────────────────────────

export function renderTapered(ctx: CometContext, clientHeightFree: number): boolean {
    const rows = ctx.rows;
    const r = headRadius(ctx, "tapered");
    const thenR = Math.max(3, Math.round(r * 0.6));
    const rowH = rowHeight(ctx, "tapered");
    const gap = 12;

    const arrowText = "→";
    const arrowW = ctx.measure(arrowText, ctx.val.size, ctx.val.family, "400");
    const thenW = Math.ceil(widestValue(ctx, row => ctx.fmt(row.thenValue, row), ctx.then));
    const nowW = Math.ceil(widestValue(ctx, row => ctx.fmt(row.nowValue, row), ctx.val));

    // Show Now/Then Labels off removes the Then and Now value text (the ring, head and tooltip keep both).
    const blockW = (withThen: boolean): number => !ctx.showLabels ? 0 : withThen ? thenW + 4 + arrowW + 4 + nowW : nowW;
    const blockGap = ctx.showLabels ? gap : 0;
    // Degrade in order: everything; drop the Then value (the ring and tooltip keep it); narrow the name.
    let chosen: { catW: number; showThenValue: boolean; chartLeft: number; chartRight: number; min: number } | null = null;
    const taperedAttempts = [{ frac: 0.35, then: true, min: MIN_CHART }, { frac: 0.35, then: false, min: MIN_CHART },
        { frac: 0.25, then: false, min: MIN_CHART }, { frac: 0.2, then: false, min: MIN_CHART_NARROW }];
    for (const [level, attempt] of taperedAttempts.entries()) {
        const catW = categoryWidth(ctx, attempt.frac);
        const chartLeft = MARGIN.left + catW + 8;
        const chartRight = ctx.width - MARGIN.right - blockW(attempt.then) - blockGap;
        chosen = { catW, showThenValue: attempt.then && ctx.showLabels, chartLeft, chartRight, min: attempt.min };
        ctx.layoutLevel = level;
        if (chartRight - chartLeft >= attempt.min) break;
    }
    const { catW, showThenValue, chartLeft, chartRight } = chosen;
    const chartWidth = chartRight - chartLeft;
    if (chartWidth < chosen.min) return notEnoughSpace(ctx, clientHeightFree);

    const rowsTop = MARGIN.top;
    const edge = r + 3;
    const xRange: [number, number] = [edge, chartWidth - edge];
    const axisLabels = drawAxis(ctx, chartLeft, chartWidth, rowsTop, rows.length * rowH, edge);

    const nowRight = ctx.width - MARGIN.right;
    const arrowX = nowRight - nowW - 4 - arrowW / 2;
    const thenRight = nowRight - nowW - 4 - arrowW - 4;
    const fittedCats = fitCategories(ctx, rows.map(() => catW - 8));

    rows.forEach((row, idx) => {
        const y = rowsTop + idx * rowH;
        const cy = rowH / 2;
        const g = bindRowInteractions(ctx, row, y, rowH);
        const col = ctx.colors(row);
        const scale = ctx.scaleFor(row, xRange);
        const thenX = chartLeft + scale(row.thenValue);
        const nowX = chartLeft + scale(row.nowValue);

        const label = text(g, ctx, row.category, MARGIN.left, cy, ctx.cat, "start", false, "nvt-cat");
        applyFit(label, fittedCats[idx]);

        drawTrack(g, ctx, chartLeft, cy, chartWidth, ctx.trackHeight);
        drawBand(g, ctx, row, scale, chartLeft, chartWidth, cy, Math.max(r, ctx.trackHeight / 2 + 2));

        if (row.change === 0) {
            drawEqual(g, ctx, idx, nowX, cy, r, col.dir);
        } else {
            // Tail: a point at the Then x widening to the head at the Now x (either direction).
            // Connector Width scales the tail's widest point (default = the established 0.85 r).
            const half = Math.max(1, Math.min(r * 0.85 * connectorScale(ctx), rowH / 2 - 1));
            mark(g.append("path") as unknown as AnySel, "nvt-tail")
                .attr("d", `M${thenX} ${cy}L${nowX} ${cy - half}L${nowX} ${cy + half}Z`)
                .attr("fill", ctx.hc.active ? ctx.hc.color : col.dir)
                .attr("fill-opacity", ctx.hc.active ? 1 : 0.55);
            const covered = Math.abs(nowX - thenX) < r + thenR + 2;
            if (!covered) drawThen(g, ctx, thenX, cy, thenR);
            drawHead(g, ctx, idx, nowX, cy, r, col.dir);
            if (covered) {
                // A move shorter than the head would hide the Then ring under it: draw the ring on
                // top, outline only, so both readings stay visible at the true positions.
                drawThen(g, ctx, thenX, cy, thenR).attr("fill", "none");
            }
        }

        // Right-aligned "Then -> Now" endpoint values (Show Now/Then Labels).
        if (showThenValue) {
            text(g, ctx, ctx.fmt(row.thenValue, row), thenRight, cy, ctx.then, "end", true, "nvt-then-value");
            text(g, ctx, arrowText, arrowX, cy,
                { size: ctx.val.size, weight: "400", family: ctx.val.family, color: ctx.mutedInk }, "middle", false, "nvt-to");
        }
        if (ctx.showLabels) {
            text(g, ctx, ctx.fmt(row.nowValue, row), nowRight, cy, { ...ctx.val, color: col.nowInk }, "end", true, "nvt-now-value");
        }
        fadeIn(g, ctx, idx);
    });
    axisLabels(computeCometContentHeight("tapered", rows.length, ctx));
    return true;
}

// ── B: arrow with change pill ───────────────────────────────────────────────────

export function renderArrow(ctx: CometContext, clientHeightFree: number): boolean {
    const rows = ctx.rows;
    const r = headRadius(ctx, "arrow");
    const thenR = Math.max(3, Math.round(r * 0.6));
    const rowH = rowHeight(ctx, "arrow");
    const headerH = arrowHeaderHeight(ctx);
    const gap = 12;

    // Column headings: each value column is at least as wide as its heading (own font, letter-spacing
    // included), capped so a very long custom label is ellipsized instead of taking the plot.
    const headStyle = { size: Math.max(6, ctx.endpointFontSize), weight: ctx.endpointBold ? "700" : "600", family: CAPTION_FAMILY };
    const headCap = Math.ceil(ctx.width * 0.2);
    const headW = (label: string): number => headerH > 0
        ? Math.min(headCap, Math.ceil(ctx.measure(label, headStyle.size, headStyle.family, headStyle.weight) + label.length * 0.08 * headStyle.size))
        : 0;
    const thenHead = ctx.thenLabel.toUpperCase();
    const nowHead = ctx.nowLabel.toUpperCase();
    const thenW = Math.max(Math.ceil(widestValue(ctx, row => ctx.fmt(row.thenValue, row), ctx.then)), headW(thenHead));
    const nowW = Math.max(Math.ceil(widestValue(ctx, row => ctx.fmt(row.nowValue, row), ctx.val)), headW(nowHead));
    const pillH = ctx.badge.size + 8;
    if (ctx.showBadge) ctx.prefetch(rows.map(row => ctx.variance(row).varText), ctx.badge.size, ctx.badge.family, ctx.badge.weight);
    const pillWidths = ctx.showBadge ? rows.map(row => {
        const v = ctx.variance(row).varText;
        return Math.max(40, Math.ceil(ctx.measure(v, ctx.badge.size, ctx.badge.family, ctx.badge.weight)) + 18);
    }) : [];
    const pillBodyW = ctx.showBadge ? Math.max(...pillWidths) : 0;
    // The pill column may be wider than the pill (a wide CHANGE heading); the pill is centred in it.
    const pillW = ctx.showBadge ? Math.max(pillBodyW, headW("CHANGE")) : 0;

    // Columns present, joined by gaps: the pill follows the badge setting; the Then and Now
    // value columns follow Show Now/Then Labels.
    const columnsW = (withThen: boolean, withNow: boolean): number => {
        const pieces: number[] = [];
        if (ctx.showBadge) pieces.push(pillW);
        if (ctx.showLabels && withNow) pieces.push(nowW);
        if (ctx.showLabels && withNow && withThen) pieces.push(thenW);
        return pieces.reduce((a, b) => a + b, 0) + gap * Math.max(0, pieces.length - 1);
    };
    let chosen: { catW: number; showThen: boolean; showNow: boolean; chartLeft: number; chartRight: number; min: number } | null = null;
    // Round 7: a last step drops the Now value column while the change pill stays (the Now value stays in the
    // row's tooltip and accessible name), so a narrow card draws its rows rather than the Enlarge message
    // (owner sample, 300 px wide: the third step left a 48 px plot). Only with the pill on: without it the
    // Now value is the row's only reading and is kept.
    const arrowAttempts = [{ frac: 0.35, then: true, now: true }, { frac: 0.35, then: false, now: true },
        { frac: 0.25, then: false, now: true }, { frac: 0.25, then: false, now: !ctx.showBadge },
        { frac: 0.2, then: false, now: !ctx.showBadge, min: MIN_CHART_NARROW }];
    for (const [level, attempt] of arrowAttempts.entries()) {
        const catW = categoryWidth(ctx, attempt.frac);
        const chartLeft = MARGIN.left + catW + 8;
        const trailing = ctx.showBadge || (ctx.showLabels && attempt.now) ? gap : 0;
        const chartRight = ctx.width - MARGIN.right - columnsW(attempt.then, attempt.now) - trailing;
        const min = attempt.min ?? MIN_CHART;
        chosen = { catW, showThen: attempt.then && attempt.now && ctx.showLabels, showNow: attempt.now && ctx.showLabels, chartLeft, chartRight, min };
        ctx.layoutLevel = level;
        if (chartRight - chartLeft >= min) break;
    }
    const { catW, showThen, showNow, chartLeft, chartRight } = chosen;
    const chartWidth = chartRight - chartLeft;
    if (chartWidth < chosen.min) return notEnoughSpace(ctx, clientHeightFree);

    // Column centres, from the right edge inward.
    let cursor = ctx.width - MARGIN.right;
    const pillX = ctx.showBadge ? cursor - pillW : cursor;
    if (ctx.showBadge) cursor = pillX - gap;
    const nowCx = showNow ? cursor - nowW / 2 : 0;
    if (showNow) cursor -= nowW;
    const thenCx = showThen ? cursor - gap - thenW / 2 : 0;

    const rowsTop = MARGIN.top + headerH;
    const edge = r + 3;
    const xRange: [number, number] = [edge, chartWidth - edge];

    if (headerH > 0) {
        const hs = { ...headStyle, color: ctx.endpointInk ?? ctx.mutedInk };
        const hy = MARGIN.top + headerH / 2;
        const header = (label: string, cx: number, colW: number, cls: string): void => {
            const t = text(ctx.svg, ctx, label, cx, hy, hs, "middle", false, cls).attr("letter-spacing", "0.08em");
            ctx.fitLabel(t.node(), colW);
        };
        if (showThen) header(thenHead, thenCx, thenW, "nvt-col-head");
        if (showNow) header(nowHead, nowCx, nowW, "nvt-col-head");
        if (ctx.showBadge) header("CHANGE", pillX + pillW / 2, pillW, "nvt-col-head");
    }
    const fittedCats = fitCategories(ctx, rows.map(() => catW - 8));
    const axisLabels = drawAxis(ctx, chartLeft, chartWidth, rowsTop, rows.length * rowH, edge);

    rows.forEach((row, idx) => {
        const y = rowsTop + idx * rowH;
        const cy = rowH / 2;
        const g = bindRowInteractions(ctx, row, y, rowH);
        const col = ctx.colors(row);
        const scale = ctx.scaleFor(row, xRange);
        const thenX = chartLeft + scale(row.thenValue);
        const nowX = chartLeft + scale(row.nowValue);

        const label = text(g, ctx, row.category, MARGIN.left, cy, ctx.cat, "start", false, "nvt-cat");
        applyFit(label, fittedCats[idx]);

        drawTrack(g, ctx, chartLeft, cy, chartWidth, ctx.trackHeight);
        drawBand(g, ctx, row, scale, chartLeft, chartWidth, cy, Math.max(r, ctx.trackHeight / 2 + 2));

        if (row.change === 0) {
            drawEqual(g, ctx, idx, nowX, cy, r, col.dir);
        } else {
            const dx = nowX - thenX;
            const s = dx >= 0 ? 1 : -1;
            // The head is always at Now, tip exactly on the Now x, at least ARROW_HEAD long (the
            // legibility floor), and drawn after the Then ring so the ring never covers it. The
            // shaft is omitted when the move is no longer than the head (never a backward shaft).
            const stroke = ctx.hc.active ? ctx.hc.color : col.dir;
            const shaftW = clamp(2 * connectorScale(ctx), 1, 6);
            drawThen(g, ctx, thenX, cy, thenR);
            if (Math.abs(dx) > ARROW_HEAD) {
                mark(g.append("line") as unknown as AnySel, "nvt-shaft")
                    .attr("x1", thenX).attr("x2", nowX - s * (ARROW_HEAD - 2))
                    .attr("y1", cy).attr("y2", cy)
                    .attr("stroke", stroke).attr("stroke-width", shaftW).attr("stroke-linecap", "round");
            }
            mark(g.append("path") as unknown as AnySel, "nvt-arrowhead")
                .attr("d", `M${nowX} ${cy}L${nowX - s * ARROW_HEAD} ${cy - 4.5}L${nowX - s * ARROW_HEAD} ${cy + 4.5}Z`)
                .attr("fill", stroke).attr("stroke", ctx.hc.active ? ctx.hc.background : "none").attr("stroke-width", 0.75);
        }

        if (showThen) {
            text(g, ctx, ctx.fmt(row.thenValue, row), thenCx, cy, ctx.then, "middle", true, "nvt-then-value");
        }
        if (showNow) {
            text(g, ctx, ctx.fmt(row.nowValue, row), nowCx, cy, { ...ctx.val, color: col.nowInk }, "middle", true, "nvt-now-value");
        }

        if (ctx.showBadge) {
            const w = pillW;
            mark(g.append("rect") as unknown as AnySel, "nvt-pill")
                .attr("x", pillX + (w - pillBodyW) / 2).attr("y", cy - pillH / 2).attr("width", pillBodyW).attr("height", pillH).attr("rx", pillH / 2)
                .attr("fill", ctx.hc.active ? ctx.hc.background : col.badgeDir)
                .attr("fill-opacity", ctx.hc.active ? 1 : 0.14)
                .attr("stroke", ctx.hc.active ? ctx.hc.color : col.badgeDir)
                .attr("stroke-opacity", ctx.hc.active ? 1 : 0.6)
                .attr("stroke-width", 1);
            text(g, ctx, ctx.variance(row).varText, pillX + w / 2, cy,
                { size: ctx.badge.size, weight: ctx.badge.weight, style: ctx.badge.style, decoration: ctx.badge.decoration, family: ctx.badge.family, color: col.badgeInk },
                "middle", true, "nvt-pill-text");
        }
        fadeIn(g, ctx, idx);
    });
    axisLabels(computeCometContentHeight("arrow", rows.length, ctx));
    return true;
}

// ── C: fading trail, stacked ────────────────────────────────────────────────────

/** Fit the change text into `allowed` px. Only the "Both" format (two parts) loses its second part, and
 *  it loses it first; a single value (Percentage or Absolute, unit included) shows whole or ends in an
 *  ellipsis, never shortened without a mark. The parts come from the variance format, not from spaces. */
function fitChange(parts: string[], allowed: number, width: (t: string) => number): string {
    const full = parts.join(" ");
    if (width(full) <= allowed) return full;
    const base = parts.length > 1 ? parts[0] : full;
    if (width(base) <= allowed) return base;
    let t = base;
    while (t.length > 1 && width(t + "…") > allowed) t = t.slice(0, -1);
    return width(t + "…") <= allowed ? t + "…" : "";
}

export function renderTrail(ctx: CometContext, clientHeightFree: number): boolean {
    const rows = ctx.rows;
    const r = headRadius(ctx, "trail");
    const { nameH, trackBlockH } = stackedHeights(ctx);
    const rowH = rowHeight(ctx, "trail");
    const th = ctx.trackHeight + 2;
    // Connector Width sets the trail band's thickness (default = the established track height + 2).
    const bandH = clamp((ctx.trackHeight + 2) * connectorScale(ctx), 2, 14);
    const bandHalf = Math.max(th, bandH) / 2;

    const chartLeft = MARGIN.left;
    const chartWidth = ctx.width - MARGIN.left - MARGIN.right;
    if (chartWidth < MIN_CHART) return notEnoughSpace(ctx, clientHeightFree);

    const rowsTop = MARGIN.top;
    const edge = r + 3;
    const xRange: [number, number] = [edge, chartWidth - edge];
    const trackCy = nameH + 4 + trackBlockH / 2;

    // Header line, right side: change text (badge font, direction ink) then the Then -> Now pair
    // (Then and Now fonts). Fit order when the line is too long: the category name truncates
    // first (down to nameMin), then the pair drops, then the change text itself is fitted (the
    // second component of "Both" goes, then it is ellipsized). The aria-label and tooltip keep
    // the full values. Laid out for every row before any row is drawn (rule 7): the strings are
    // measured in batches and no measurement waits on a layout of the growing chart.
    const avail = ctx.width - MARGIN.left - MARGIN.right;
    const nameMin = Math.min(ctx.width * 0.3, 90);
    const nameGap = 12;
    const sep = " → ";
    const sepStyle: TextStyle = { ...ctx.val, weight: "400" };
    const pairSize = Math.max(8, ctx.then.size);
    const right = ctx.width - MARGIN.right;
    const w = (t: string, st: TextStyle, size = st.size): number => ctx.measure(t, size, st.family, st.weight);
    const texts = rows.map(row => ({
        changeParts: ctx.showBadge ? ctx.variance(row).parts : [],
        thenText: ctx.fmt(row.thenValue, row),
        nowText: ctx.fmt(row.nowValue, row),
    }));
    ctx.prefetch(texts.map(t => t.thenText), pairSize, ctx.then.family, ctx.then.weight);
    ctx.prefetch([sep], pairSize, sepStyle.family, sepStyle.weight);
    ctx.prefetch(texts.map(t => t.nowText), ctx.val.size, ctx.val.family, ctx.val.weight);
    if (ctx.showBadge) ctx.prefetch(texts.map(t => t.changeParts.join(" ")).filter(t => t), ctx.badge.size, ctx.badge.family, ctx.badge.weight);
    const lines = texts.map(({ changeParts, thenText, nowText }) => {
        const fullChange = changeParts.join(" ");
        const pairW = w(thenText, ctx.then, pairSize) + w(sep, sepStyle, pairSize) + w(nowText, ctx.val);
        const changeW = fullChange ? w(fullChange, ctx.badge) : 0;
        let change = fullChange;
        let showPair = ctx.showLabels;
        let rightW = changeW + (change && showPair ? 8 : 0) + (showPair ? pairW : 0);
        if (showPair && avail - rightW - nameGap < nameMin) {
            showPair = false;
            rightW = changeW;
            ctx.layoutLevel = (ctx.layoutLevel ?? 0) + 1;
        }
        if (change && avail - rightW - nameGap < nameMin) {
            ctx.layoutLevel = (ctx.layoutLevel ?? 0) + 1;
            const allowed = Math.max(0, avail - nameMin - nameGap);
            change = fitChange(changeParts, allowed, t => w(t, ctx.badge));
            rightW = change ? w(change, ctx.badge) : 0;
        }
        const nameW = Math.max(0, right - MARGIN.left - rightW - (rightW > 0 ? nameGap : 0));
        return { thenText, nowText, change, showPair, nameW };
    });
    const fittedCats = fitCategories(ctx, lines.map(l => l.nameW));

    const axisLabels = drawAxis(ctx, chartLeft, chartWidth, rowsTop, rows.length * rowH, edge,
        ctx.hc.active
            // High contrast: ticks span the track height only, so the heavier Then tick stands apart from them.
            ? { rowH, count: rows.length, top: trackCy - ctx.trackHeight / 2, bottom: trackCy + ctx.trackHeight / 2 }
            : { rowH, count: rows.length, top: trackCy - bandHalf - 3, bottom: trackCy + bandHalf + 3 });

    rows.forEach((row, idx) => {
        const y = rowsTop + idx * rowH;
        const g = bindRowInteractions(ctx, row, y, rowH);
        const col = ctx.colors(row);
        const scale = ctx.scaleFor(row, xRange);
        const thenX = chartLeft + scale(row.thenValue);
        const nowX = chartLeft + scale(row.nowValue);
        const nameY = nameH / 2;
        const cy = nameH + 4 + trackBlockH / 2;
        const { thenText, nowText, change, showPair } = lines[idx];

        const label = text(g, ctx, row.category, MARGIN.left, nameY, ctx.cat, "start", false, "nvt-cat");
        applyFit(label, fittedCats[idx]);

        if (change || showPair) {
            const rt = text(g, ctx, "", right, nameY, { size: ctx.badge.size, weight: ctx.badge.weight, family: ctx.badge.family, color: col.changeInk }, "end", true, "nvt-change");
            const span = (value: string, st: TextStyle, fill: string, cls: string, size = st.size): Selection<SVGTSpanElement, unknown, null, undefined> => {
                const t = rt.append("tspan").text(value)
                    .attr("font-size", size + "px").attr("font-weight", st.weight).attr("font-family", st.family)
                    .attr("font-style", st.style).attr("text-decoration", st.decoration)
                    .attr("fill", ctx.hc.active ? ctx.hc.color : fill);
                mark(t as unknown as AnySel, cls);
                return t;
            };
            if (change) span(change, ctx.badge, col.changeInk, "nvt-change-text");
            if (showPair) {
                const first = span(thenText, ctx.then, ctx.then.color, "nvt-then-value", pairSize);
                if (change) first.attr("dx", 8);
                span(sep, sepStyle, ctx.mutedInk, "nvt-to", pairSize);
                span(nowText, ctx.val, col.nowInk, "nvt-now-value");
            }
        }

        drawTrack(g, ctx, chartLeft, cy, chartWidth, th);
        drawBand(g, ctx, row, scale, chartLeft, chartWidth, cy, Math.max(r, th / 2 + 2));

        if (row.change === 0) {
            drawEqual(g, ctx, idx, nowX, cy, r, col.dir);
        } else {
            // Neutral Then tick, then the trail from Then to Now (gradient runs Then -> Now, so it
            // reads the same rising or falling).
            mark(g.append("line") as unknown as AnySel, "nvt-then")
                .attr("x1", thenX).attr("x2", thenX).attr("y1", cy - (ctx.hc.active ? 8 : 6)).attr("y2", cy + (ctx.hc.active ? 8 : 6))
                .attr("stroke", ctx.hc.active ? ctx.hc.color : ctx.thenRing).attr("stroke-width", ctx.hc.active ? 2 : 1.5);
            let fill: string;
            if (ctx.hc.active) {
                fill = ctx.hc.color;
            } else {
                const id = `${ctx.prefix}trail-${idx}`;
                const grad = ctx.defs.append("linearGradient").attr("id", id)
                    .attr("gradientUnits", "userSpaceOnUse")
                    .attr("x1", thenX).attr("y1", 0).attr("x2", nowX).attr("y2", 0);
                grad.append("stop").attr("offset", 0).attr("stop-color", col.dir).attr("stop-opacity", 0);
                grad.append("stop").attr("offset", 1).attr("stop-color", col.dir).attr("stop-opacity", 0.9);
                mark(grad as unknown as AnySel);
                fill = `url(#${id})`;
            }
            mark(g.append("rect") as unknown as AnySel, "nvt-trail")
                .attr("x", Math.min(thenX, nowX)).attr("y", cy - bandH / 2)
                .attr("width", Math.abs(nowX - thenX)).attr("height", bandH)
                .attr("rx", bandH / 2).attr("fill", fill);
            drawHead(g, ctx, idx, nowX, cy, r, col.dir);
        }
        fadeIn(g, ctx, idx);
    });
    axisLabels(computeCometContentHeight("trail", rows.length, ctx));
    return true;
}

/** Dispatch on the resolved style. */
export function renderComet(style: CometStyle, ctx: CometContext, clientHeightFree: number): boolean {
    if (style === "arrow") return renderArrow(ctx, clientHeightFree);
    if (style === "trail") return renderTrail(ctx, clientHeightFree);
    return renderTapered(ctx, clientHeightFree);
}

