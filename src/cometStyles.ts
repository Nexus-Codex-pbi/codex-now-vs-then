"use strict";

// Comet mode: types and resolvers (renderers are added below in a later commit).
// String-literal unions and plain arrays only: no `enum` / `const enum` (TS2475 history).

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
