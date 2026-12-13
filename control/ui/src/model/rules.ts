/**
 * The rules the store enforces over a document, said once for the browser.
 *
 * Each is a transcription of the Python the store checks with, cited in the
 * doc comment above it. They are transcribed rather than generated: the
 * reasoning is in #490, and what matters here is that the transcription
 * happens once. A rule restated per screen drifts one screen at a time, and a
 * screen that forgot to restate it lets a value through that the store then
 * answers with a 400 — which is a refusal read across the network rather than
 * beside the field it was typed in (ADR-0023).
 */

/** What the drawing schema takes as a name: not empty, and without the `.`
 *  that separates a symbol from its pin or the `/` that separates a path
 *  (`tc49.lib.layout.check_name`). */
export function isName(name: string): boolean {
  return name !== "" && !name.includes(".") && !name.includes("/");
}

/** What the drawing schema takes as a widget's name: one topic level, so
 *  letters, digits, `_` and `-` and nothing else, the name ending the widget's
 *  topic (`tc49.store.drawing._WIDGET_NAME`). */
export function isWidgetName(name: string): boolean {
  return /^[A-Za-z0-9_-]+$/.test(name);
}

/** Why a length will not do, or `null` for one that will: the store takes a
 *  positive whole number of millimetres and nothing else
 *  (`tc49.lib.layout.check_length`). Named after `symbolTrouble` in
 *  `drawing.ts` — a rule that answers with the words to show reads as the
 *  refusal it is. */
export function lengthTrouble(mm: number): string | null {
  return Number.isInteger(mm) && mm > 0
    ? null
    : "a length is a positive whole number of millimetres";
}

/** The highest passing or stopping speed a block takes, in scale km/h
 *  (`BLOCK_SPEED_MAX_KMH`, `tc49.lib.layout`). */
export const BLOCK_SPEED_MAX_KMH = 500;

/** The stopping speed of a block that gives none, in scale km/h
 *  (`STOPPING_SPEED_KMH`, `tc49.lib.layout`). */
export const STOPPING_SPEED_KMH = 30;

/** Why a block's passing or stopping speed will not do, or `null` for one that
 *  will: the store takes a number of scale km/h above 0 and at most
 *  `BLOCK_SPEED_MAX_KMH` (`tc49.lib.layout.check_block_speed`). */
export function speedTrouble(kmh: number): string | null {
  return kmh > 0 && kmh <= BLOCK_SPEED_MAX_KMH
    ? null
    : `a speed is a number of km/h above 0 and at most ${BLOCK_SPEED_MAX_KMH}`;
}
