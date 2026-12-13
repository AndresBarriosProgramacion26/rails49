/**
 * How a locomotive's speed follows the speed asked: the page's copy of
 * `layout`'s rule (docs/layout/README.md, "How soon"), for the speed graph in
 * Stock (#1636).
 *
 * The speed changes towards the speed asked in steps 0.1 s apart. It falls
 * at the deceleration. It rises at the acceleration `A` up to the full-power
 * speed `K`, the full-power percentage of the maximum speed, and at `A` ×
 * `K` ÷ `v` at a speed `v` above it. All speeds are in scale km/h, the rates
 * in scale km/h per second.
 */

import type { Motion } from "./stock.js";

/** The time between two steps, in seconds. */
export const STEP_S = 0.1;

/** How long the throttle's test holds the speed asked once the speed
 *  reaches it, in seconds. */
const HOLD_S = 2;

/** One step of the throttle's test: its time in seconds, the speed then and
 *  the speed asked then. */
export interface Sample {
  at: number;
  speed: number;
  asked: number;
}

/** The throttle's test run on one locomotive: its samples, the time the
 *  speed takes to reach the speed asked, and the time from asking 0 to
 *  standing. */
export interface Trial {
  samples: Sample[];
  up: number;
  stop: number;
}

/** The speed one step after `speed`, asked `asked`. */
function step(motion: Record<Motion, number>, speed: number, asked: number): number {
  if (asked < speed) return Math.max(asked, speed - motion.deceleration * STEP_S);
  if (asked === speed) return speed;
  const full = (motion.full_power / 100) * motion.max_speed;
  const rate = speed <= full ? motion.acceleration : (motion.acceleration * full) / speed;
  return Math.min(asked, speed + rate * STEP_S);
}

/**
 * The throttle's test: `top` asked at 0 s, the maximum speed unless said,
 * and 0 asked `HOLD_S` after the speed reaches it. The samples go on
 * `HOLD_S` past the stop. The full-power speed stays a share of the maximum
 * speed, whatever is asked.
 */
export function trial(motion: Record<Motion, number>, top = motion.max_speed): Trial {
  const samples: Sample[] = [];
  let speed = 0;
  let up: number | null = null;
  let zero: number | null = null;
  let stood: number | null = null;
  for (let at = 0; stood === null || at <= stood + HOLD_S / STEP_S; at++) {
    if (up === null && speed >= top) {
      up = at;
      zero = at + HOLD_S / STEP_S;
    }
    if (zero !== null && stood === null && at > zero && speed === 0) stood = at;
    const asked = zero === null || at < zero ? top : 0;
    samples.push({ at: at * STEP_S, speed, asked });
    speed = step(motion, speed, asked);
  }
  return { samples, up: up! * STEP_S, stop: (stood! - zero!) * STEP_S };
}

/** How far a locomotive running at `values`, one a step, has gone from
 *  standing at each step, in prototype metres: the speed summed over the
 *  steps before it, each step at the mean of its two ends. */
export function travelled(values: readonly number[]): number[] {
  let metres = 0;
  return values.map((speed, at) => {
    if (at > 0) metres += ((values[at - 1]! + speed) / 2 / 3.6) * STEP_S;
    return metres;
  });
}
