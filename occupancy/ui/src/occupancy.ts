import type { Detection } from './detection.js';

/**
 * Why this page could not show a sensor's state: the occupancy service's
 * answer could not be read (`no-service`), or it named no state for a sensor
 * in its manifest (`not-reported`) (#331). A cause the service itself reports
 * is its own words, in `serviceReason`.
 */
export type UnknownReason = 'no-service' | 'not-reported';

/**
 * One sensor's L1 state, as the occupancy service gave it.
 *
 * `occupied` carries `confidence`, and the covering `detection` where there
 * is one: geometry over L0 answers with a box, and a classifier answers with
 * P(occupied) and no box at all (ADR 0022). `clear` carries no confidence.
 *
 * `unknown` comes in two shapes. A cause this page found is one of a closed
 * set, so `sensorMarker.ts` words each one in a total `Record` and a new cause
 * is a type error there. A cause the service found is the service's, which
 * this page cannot enumerate and must not reword, so it arrives as
 * `serviceReason` and is shown as sent.
 */
export type SensorState =
  | { readonly state: 'occupied'; readonly confidence: number; readonly detection?: Detection }
  | { readonly state: 'clear' }
  | { readonly state: 'unknown'; readonly reason: UnknownReason }
  | { readonly state: 'unknown'; readonly serviceReason: string };
