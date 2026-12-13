/**
 * The page's copy of `layout`'s speed rule (docs/layout/README.md, "How
 * soon"), run on the throttle's test the speed graph draws (#1636).
 *
 * Each expected time is worked by hand from the rule as a smooth curve:
 * `A` up to the full-power speed `K`, `A` × `K` ÷ `v` above it, so from `K`
 * to `v` takes (`v`² − `K`²) ÷ (2 `A` `K`). The rule goes in 0.1 s steps, so
 * each time is held to within a step.
 */

import { describe, expect, it } from "vitest";

import { STEP_S, travelled, trial, type Sample } from "../src/model/momentum.js";
import { SCALE_DENOMINATORS } from "../src/model/curve.js";
import type { Motion } from "../src/model/stock.js";

const LOCO: Record<Motion, number> = {
  acceleration: 30,
  deceleration: 45,
  max_speed: 60,
  full_power: 33,
};

/** When the speed first reaches `speed`. */
function when(samples: Sample[], speed: number): number {
  return samples.find((one) => one.speed >= speed - 1e-9)!.at;
}

/** How far apart two times are. */
function off(at: number, worked: number): number {
  return Math.abs(at - worked);
}

describe("the throttle's test", () => {
  it("gains at Up to 20 km/h, which takes 20/30 s", () => {
    expect(off(when(trial(LOCO).samples, 20), 20 / 30)).toBeLessThanOrEqual(STEP_S);
  });

  it("reaches 60 km/h in about 3.4 s, as docs/layout/README.md says", () => {
    // K = 19.8: 19.8 / 30 + (60² − 19.8²) / (2 × 30 × 19.8) = 0.66 + 2.70 s.
    expect(off(trial(LOCO).up, 3.36)).toBeLessThanOrEqual(STEP_S);
  });

  it("reaches the maximum in maximum ÷ Up with full power above 100 %", () => {
    expect(off(trial({ ...LOCO, full_power: 101 }).up, 60 / 30)).toBeLessThanOrEqual(STEP_S);
    expect(off(trial({ ...LOCO, full_power: Infinity }).up, 2)).toBeLessThanOrEqual(STEP_S);
  });

  it("stops in maximum ÷ Down", () => {
    expect(off(trial(LOCO).stop, 60 / 45)).toBeLessThanOrEqual(STEP_S);
    expect(off(trial({ ...LOCO, deceleration: 10 }).stop, 6)).toBeLessThanOrEqual(STEP_S);
  });

  it("asks the maximum from 0 s and 0 two seconds after the speed reaches it", () => {
    const { samples, up } = trial(LOCO);
    const asked = samples.filter((one) => one.asked === 60);
    expect(asked[0]!.at).toBe(0);
    expect(off(asked.at(-1)!.at + STEP_S, up + 2)).toBeLessThan(1e-9);
  });
});

describe("the throttle's test asking a speed below the maximum", () => {
  const FAST: Record<Motion, number> = { ...LOCO, max_speed: 120, full_power: 50 };

  it("reaches 40 km/h in 40 ÷ Up, below the full-power speed of 60", () => {
    expect(off(trial(FAST, 40).up, 40 / 30)).toBeLessThanOrEqual(STEP_S);
  });

  it("asks 40 km/h and holds it", () => {
    const { samples } = trial(FAST, 40);
    expect(Math.max(...samples.map((one) => one.asked))).toBe(40);
    expect(Math.max(...samples.map((one) => one.speed))).toBe(40);
  });

  it("asking 120 is slowed above 60, as the full-power speed is of the maximum", () => {
    // 60 / 30 + (120² − 60²) / (2 × 30 × 60) = 2 + 3 s.
    expect(off(trial(FAST, 120).up, 5)).toBeLessThanOrEqual(STEP_S);
    expect(trial(FAST).up).toBe(trial(FAST, 120).up);
  });
});

describe("the distance gone", () => {
  /** The distance from asking 0 to standing, in prototype metres. */
  function stopping(motion: Record<Motion, number>): number {
    const { samples } = trial(motion);
    const gone = travelled(samples.map((one) => one.speed));
    const zero = samples.findIndex((one) => one.asked === 0);
    const stood = samples.findIndex((one, at) => at > zero && one.speed === 0);
    return gone[stood]! - gone[zero]!;
  }

  it("falling from v at Down is v² ÷ (2 × Down) ÷ 3.6 prototype metres", () => {
    // 60² / 90 / 3.6 = 11.1 m; one step at 60 km/h is 1.67 m.
    for (const motion of [LOCO, { ...LOCO, deceleration: 10 }]) {
      const worked = 60 ** 2 / (2 * motion.deceleration) / 3.6;
      expect(Math.abs(stopping(motion) - worked)).toBeLessThanOrEqual((60 / 3.6) * STEP_S);
    }
  });

  it("is that ÷ 87 in an H0 model, times 1000 in mm", () => {
    const mm = (stopping({ ...LOCO, deceleration: 10 }) / SCALE_DENOMINATORS.H0) * 1000;
    // 60² ÷ 20 ÷ 3.6 = 50 m, in H0 575 mm.
    expect(Math.abs(mm - 574.7)).toBeLessThanOrEqual((60 / 3.6) * STEP_S * 1000 / 87);
  });

  it("starts at 0 and never falls", () => {
    const gone = travelled(trial(LOCO).samples.map((one) => one.speed));
    expect(gone[0]).toBe(0);
    expect(gone.every((one, at) => at === 0 || one >= gone[at - 1]!)).toBe(true);
  });
});
