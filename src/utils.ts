import { formatModelNumberInUnits } from "./shared/numberFormat";

/**
 * Shared utilities for Codex PBI Custom Visuals
 * Codex Brand tokens + formatting helpers
 */

export const CODEX_TOKENS = {
    primary:    "#130064",
    accent:     "#ffe600",
    black:      "#000000",
    white:      "#ffffff",
    warmGrey:   "#e8e2d3",
    success:    "#007064",
    successBg:  "#e0f5ef",
    warning:    "#d4920a",
    warningBg:  "#fef3d6",
    danger:     "#e60e22",
    dangerBg:   "#fde8ea",
    info:       "#73afd5",
    infoBg:     "#e3f0fa",
    neutral:    "#5e5d5a",
    neutralBg:  "#f0eee6",
    fontFamily: "Segoe UI, Tahoma, Geneva, Verdana, sans-serif"
};

/** Clamp a number between min and max */
export function clamp(value: number, min: number, max: number): number {
    return Math.min(Math.max(value, min), max);
}

/** Safely convert to number, returning null for NaN/undefined/null */
export function safeNumber(v: any): number | null {
    if (v === null || v === undefined) return null;
    const n = Number(v);
    return isNaN(n) ? null : n;
}

/** Whether formatted number text shows a non-zero digit ("0.0", "$0K", "\u2014" do not). A change that
 *  prints as zero carries no sign and no up/down arrow (coordinator ruling 2026-11-23). */
export function printsNonZero(text: string): boolean {
    return /[1-9]/.test(text);
}

/** A fixed-decimals number pattern for the shared formatter: "0", "0.0", "0.00" ... (no grouping, as before).
 *  From 1e21 on (the printed magnitude, after any display unit) the exponent form "0.0E+0": where toFixed
 *  switched to "1e+21", so a 1e308 row keeps a label short enough to draw instead of 309 digits. */
export function fixedPattern(decimals: number, printed: number = 0): string {
    const fixed = decimals > 0 ? "0." + "0".repeat(decimals) : "0";
    return Math.abs(printed) >= 1e21 ? fixed + "E+0" : fixed;
}

/** Format a number with display units (auto/none/thousands/millions/billions) through the shared
 *  formatter (owner ruling 2026-11-21): the same digits as the old toFixed text, the locale's marks,
 *  and never a signed zero ("-0.0"). */
export function formatValue(value: number, units: string = "auto", decimals: number = 1, locale?: string): string {
    if (value === null || value === undefined || isNaN(value)) return "—";
    const { divisor, suffix } = unitScale(Math.abs(value), units);
    return formatModelNumberInUnits(value, fixedPattern(decimals, value / divisor), divisor, suffix, locale);
}

/** The display unit formatValue applies to a magnitude: divisor and suffix ("K", "M", "B", or 1 and ""). */
export function unitScale(abs: number, units: string = "auto"): { divisor: number; suffix: string } {
    if (units === "auto") {
        if (abs >= 1e9) return { divisor: 1e9, suffix: "B" };
        if (abs >= 1e6) return { divisor: 1e6, suffix: "M" };
        if (abs >= 1e3) return { divisor: 1e3, suffix: "K" };
    } else if (units === "thousands") return { divisor: 1e3, suffix: "K" };
    else if (units === "millions") return { divisor: 1e6, suffix: "M" };
    else if (units === "billions") return { divisor: 1e9, suffix: "B" };
    return { divisor: 1, suffix: "" };
}

/** Interpolate a colour between two hex colours at position t (0-1) */
export function interpolateColor(color1: string, color2: string, t: number): string {
    const c1 = hexToRgb(color1);
    const c2 = hexToRgb(color2);
    if (!c1 || !c2) return color1;

    const r = Math.round(c1.r + (c2.r - c1.r) * t);
    const g = Math.round(c1.g + (c2.g - c1.g) * t);
    const b = Math.round(c1.b + (c2.b - c1.b) * t);
    return rgbToHex(r, g, b);
}

/** Three-stop colour interpolation: low -> mid -> high based on normalised position */
export function interpolateThreeColor(lowColor: string, midColor: string, highColor: string, t: number): string {
    t = clamp(t, 0, 1);
    if (t <= 0.5) {
        return interpolateColor(lowColor, midColor, t * 2);
    }
    return interpolateColor(midColor, highColor, (t - 0.5) * 2);
}

/** Determine zone colour from thresholds */
export function zoneColor(
    percentage: number,
    zones: { max: number; color: string }[]
): string {
    for (const zone of zones) {
        if (percentage <= zone.max) return zone.color;
    }
    return zones[zones.length - 1]?.color || CODEX_TOKENS.neutral;
}

/** Choose readable text colour (dark or light) based on background luminance */
export function contrastText(bgHex: string): string {
    const rgb = hexToRgb(bgHex);
    if (!rgb) return CODEX_TOKENS.black;
    const luminance = (0.299 * rgb.r + 0.587 * rgb.g + 0.114 * rgb.b) / 255;
    return luminance > 0.55 ? CODEX_TOKENS.black : CODEX_TOKENS.white;
}

function hexToRgb(hex: string): { r: number; g: number; b: number } | null {
    const m = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(hex);
    return m ? { r: parseInt(m[1], 16), g: parseInt(m[2], 16), b: parseInt(m[3], 16) } : null;
}

function rgbToHex(r: number, g: number, b: number): string {
    return "#" + [r, g, b].map(c => clamp(c, 0, 255).toString(16).padStart(2, "0")).join("");
}
