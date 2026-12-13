/**
 * A CV request as the page makes it, and the answer as the page reads it
 * (rails49/.github#116, BUS.md `cv_wanted` and `cv_answered`): the fields
 * checked, the request's id, the answer read and the words shown for each.
 */

import type { TraceEvent } from "./trace.js";

/** Where a request goes: the main, to a decoder by its address, or the
 *  programming track, to whichever decoder stands there (GLOSSARY.md,
 *  **Programming track**). */
export type CvTrack = "main" | "programming";

/** One request as `cv_wanted` carries it. `value` absent is a read. `addr`
 *  is given with `main` and never with `programming`. */
export interface CvRequest {
  id: string;
  track: CvTrack;
  addr?: string;
  cv: number;
  value?: number;
}

/** One answer as `cv_answered` carries it, read. `cv` is `null` on a failed
 *  answer to a request that could not be read; exactly one of `value` and
 *  `failed` is not `null`. */
export interface CvAnswer {
  id: string;
  cv: number | null;
  value: number | null;
  failed: string | null;
}

/** The highest CV number: the page's copy of `CV_MAX` in
 *  `tc49.lib.cv_request`. */
export const CV_MAX = 1024;

/** The highest value of a CV: the page's copy of `VALUE_MAX` in
 *  `tc49.lib.cv_request`. */
export const VALUE_MAX = 255;

/** How long the page waits for an answer before it counts a request failed:
 *  the page's copy of `ANSWER_LIMIT_S` in `tc49.lib.cv_request`. */
export const ANSWER_LIMIT_MS = 15_000;

/** What the CV section says of a CV number it does not send, and of a
 *  value. */
export const CV_REFUSED = `A CV number is a whole number from 1 to ${CV_MAX}.`;
export const VALUE_REFUSED = `A value is a whole number from 0 to ${VALUE_MAX}.`;

/** This page's part of every id it makes, minted once when the module loads.
 *  From `getRandomValues` and not `randomUUID`, which a page served over
 *  plain HTTP on the layout's own network does not have. */
const PREFIX = [...crypto.getRandomValues(new Uint8Array(4))]
  .map((byte) => byte.toString(16).padStart(2, "0"))
  .join("");

let count = 0;

/** A new request's id, such as `9f3a0c7e-1`: the random prefix keeps two
 *  askers apart, and the counter keeps this page's own requests apart. */
export function cvId(): string {
  count += 1;
  return `${PREFIX}-${count}`;
}

/** The trimmed text read as a whole number, where it is only digits and lies
 *  from `low` to `high`; otherwise `null`. */
export function wholeIn(text: string, low: number, high: number): number | null {
  const trimmed = text.trim();
  if (!/^[0-9]+$/.test(trimmed)) return null;
  const number = Number(trimmed);
  return number >= low && number <= high ? number : null;
}

/** Whether `value` is a whole number from `low` to `high`. */
export function whole(value: unknown, low: number, high: number): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= low && value <= high;
}

/**
 * A `cv_answered` event read, `null` where it is not an answer as BUS.md
 * states it. `id` is a non-empty string. `cv` absent reads as `null`, and
 * present is a whole number from 1 to 1024. `value` present is a whole number
 * from 0 to 255, and `failed` present a non-empty string; an answer has
 * exactly one of them, and `value` with no `cv` is refused. A field that is
 * present and `null` is refused, and other fields are ignored.
 *
 * `JSON.parse` reads `5.0` as `5`, so the page takes a whole number written
 * with a fraction where `tc49.lib.cv_request` does not.
 */
export function cvAnswer(event: TraceEvent): CvAnswer | null {
  const { id, cv, value, failed } = event;
  if (typeof id !== "string" || id === "") return null;
  if (cv !== undefined && !whole(cv, 1, CV_MAX)) return null;
  if (value !== undefined && !whole(value, 0, VALUE_MAX)) return null;
  if (failed !== undefined && (typeof failed !== "string" || failed === "")) return null;
  if ((value === undefined) === (failed === undefined)) return null;
  if (value !== undefined && cv === undefined) return null;
  return { id, cv: cv ?? null, value: value ?? null, failed: failed ?? null };
}

/** The words while a request waits. */
export function asking(request: CvRequest): string {
  const { cv, value } = request;
  if (value === undefined) return `Reading CV ${cv} on the programming track…`;
  if (request.track === "main") return `Sending ${value} to CV ${cv} at address ${request.addr}…`;
  return `Writing ${value} to CV ${cv} on the programming track…`;
}

/** The words for what came of a request: its answer, or `null` for no answer
 *  within `ANSWER_LIMIT_MS`. */
export function answered(request: CvRequest, answer: CvAnswer | null): string {
  const { cv, value } = request;
  const failed = answer === null ? `no answer within ${ANSWER_LIMIT_MS / 1000} s` : answer.failed;
  if (failed !== null) {
    const doing = value === undefined ? `Reading CV ${cv}` : `Writing ${value} to CV ${cv}`;
    return `${doing} failed: ${failed}`;
  }
  const got = answer!.value;
  if (value === undefined) return `CV ${cv} is ${got}.`;
  if (request.track === "main") {
    return `Sent ${got} to CV ${cv} at address ${request.addr}. A decoder on the main does not confirm a write.`;
  }
  return `CV ${cv} is ${got}. The decoder confirmed the write.`;
}
