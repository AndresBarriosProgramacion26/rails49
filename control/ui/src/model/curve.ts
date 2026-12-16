/**
 * A locomotive's speed curve as the page reads it, and how far a throttle's
 * lever runs for a train from its addresses' curves (#1480, #1691).
 *
 * `curves` publishes a row on `tc49/curves/state/curve/<addr>` for every
 * addressed locomotive car of the loaded railroad (#1469, #1478). The page
 * reads its `addr`, its `top`, the locomotive's top speed in mm/s on the
 * track, its `measured`, the highest speed in mm/s the curve was measured
 * at (#1534), its `measurements`, how many the curve was fitted from, and
 * its `estimated`, the top speed in mm/s at fraction 1 estimated from the
 * passes made since the decoder's top-speed CV was last written, by which
 * the stock view judges a decoder (rails49/.github#116), and no other
 * field. A train runs at most at the lowest top of its locomotives, which is
 * where `layout` holds it (#1470), so the throttle's lever runs to that in
 * scale km/h, or to the train's throttle maximum where that is lower. The car
 * editor's decoder section says how far the locomotive
 * is measured, and reads its record again when the highest speed measured,
 * the top, the estimate or the count changes (#1481, #1537). A row `curves`
 * cleared, an empty payload, is no row (`curveCleared`).
 *
 * No DOM: `model/decoders.ts` holds the tops and the throttle reads them
 * through here.
 */

import type { Scale } from "./settings.js";
import type { TraceEvent } from "./trace.js";

/** A train's top speed in scale km/h where none of its addresses has a
 *  curve row, its throttle maximum where it has none, and how far the lever
 *  runs where the scale has not been said. */
export const ASSUMED_TOP_KMH = 250;

/** Each scale and the `n` of its ratio 1:n: the page's copy of
 *  `SCALE_RATIOS` in `tc49.lib.settings`, which a Python test holds it to. */
export const SCALE_DENOMINATORS: Record<Scale, number> = {
  Z: 220,
  N: 160,
  TT: 120,
  H0: 87,
  S: 64,
  "0": 45,
  "1": 32,
  G: 22.5,
};

/** The `n` of a model's scale 1:n, `null` where it has none or one with no
 *  ratio. */
export function ratioOf(scale: string | null): number | null {
  return scale !== null && scale in SCALE_DENOMINATORS
    ? SCALE_DENOMINATORS[scale as Scale]
    : null;
}

/** A speed in mm/s on the track at `scale` as scale km/h: in N, 434.03 mm/s
 *  is 250 km/h. */
export function kmhOf(mmPerS: number, scale: Scale): number {
  return (mmPerS * 3600 * SCALE_DENOMINATORS[scale]) / 1_000_000;
}

/** A speed in mm/s on the track at `scale` in whole scale km/h, rounded
 *  down. A hair under a whole km/h, as a mm/s printed in full makes it,
 *  counts as that km/h. */
export function wholeKmh(mmPerS: number, scale: Scale): number {
  return Math.floor(kmhOf(mmPerS, scale) + 1e-6);
}

/** A `curve` event's address, top speed in mm/s, highest speed measured in
 *  mm/s, count of measurements and estimated top speed: `addr` a non-empty
 *  string and `top` a finite number above 0. `measured` is `null` where the
 *  row gives no finite number above 0, and `measurements` where it gives no
 *  whole number from 0. `estimated` is mm/s at fraction 1, estimated from the
 *  passes made since the decoder's top-speed CV was last written, by which
 *  the stock view judges a decoder; `null` where the row gives no finite
 *  number above 0, and checked against no other field, so it can be above
 *  `top`. `null` for any other event, or a row that does not read so. */
export function curveTop(event: TraceEvent): {
  addr: string;
  top: number;
  measured: number | null;
  measurements: number | null;
  estimated: number | null;
} | null {
  if (event.event !== "curve") return null;
  const { addr, top, measured, measurements, estimated } = event;
  if (typeof addr !== "string" || addr === "") return null;
  if (!above0(top)) return null;
  const counted =
    typeof measurements === "number" && Number.isInteger(measurements) && measurements >= 0;
  return {
    addr,
    top,
    measured: above0(measured) ? measured : null,
    measurements: counted ? measurements : null,
    estimated: above0(estimated) ? estimated : null,
  };
}

/** Whether `value` is a finite number above 0. */
function above0(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value > 0;
}

/** The address of a `curve` event that says its row was cleared
 *  (`Live.read`), `null` for any other event. */
export function curveCleared(event: TraceEvent): string | null {
  const { addr } = event;
  if (event.event !== "curve" || event["cleared"] !== true) return null;
  return typeof addr === "string" && addr !== "" ? addr : null;
}

/**
 * How far a throttle's lever runs for a train, in whole scale km/h: the
 * lower of `maximum`, the train's throttle maximum from `state/speeds`, and
 * the lowest `top` in `tops` (address → mm/s) of the train's `addresses`, at
 * `scale`, each rounded down (`wholeKmh`). `ASSUMED_TOP_KMH` stands for the
 * rows where none of the addresses has one, and for the maximum where the
 * train has no entry (`null`). `ASSUMED_TOP_KMH` where `scale` is `null`.
 */
export function topKmh(
  addresses: readonly string[],
  tops: ReadonlyMap<string, number>,
  scale: Scale | null,
  maximum: number | null = null,
): number {
  if (scale === null) return ASSUMED_TOP_KMH;
  const known = addresses.flatMap((addr) => {
    const top = tops.get(addr);
    return top === undefined ? [] : [top];
  });
  const lowest = known.length === 0 ? ASSUMED_TOP_KMH : wholeKmh(Math.min(...known), scale);
  return maximum === null ? lowest : Math.min(lowest, Math.floor(maximum));
}
