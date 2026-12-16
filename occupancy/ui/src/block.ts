import type { BlockLengthReason, Point } from '@rails49/r49';
import { sensorId, sensorIdRefusal } from './sensorId.js';

/**
 * Blocks in Setup (#1897): a block is a name in the archive's list, and its
 * two sensors are `<name>.A` and `<name>.B` on one track (r49 FORMAT § Block).
 * The block tool makes one from two clicks and a name.
 */

/**
 * One end of a block the block tool was clicked for: where it is, and the
 * sensor it is, or null for a place on a track where a sensor is made.
 */
export interface BlockEnd {
  readonly at: Point;
  readonly sensor: string | null;
}

/** The ids of the sensors of block `name`: end `A` and end `B`. */
export function blockSensorIds(name: string): readonly [string, string] {
  return [`${name}.A`, `${name}.B`];
}

/** Why the block tool refuses a block, by `blockLength`'s reason. */
export const BLOCK_REFUSALS: Readonly<Record<BlockLengthReason, string>> = {
  'not-calibrated': 'No block without a calibration: a block’s length is measured in mm.',
  'not-on-one-track': 'The two ends are not on one track: a block’s length is measured along one track.',
};

/** The name a typed string means: the string with its ends trimmed, as a sensor id is (`sensorId.ts`). */
export function blockName(text: string): string {
  return sensorId(text);
}

/** `x` for two sensors `x.A` and `x.B`, in that order, or null. */
export function pairName(a: string | null, b: string | null): string | null {
  if (!a?.endsWith('.A')) return null;
  const name = a.slice(0, -2);
  return b === blockSensorIds(name)[1] ? name : null;
}

/**
 * Why `text` cannot name a block, as one sentence, or null when it can. A
 * character a sensor id refuses is refused (`sensorIdRefusal`), and so is a
 * name whose sensor ids are in `taken`, every sensor id in the layout but
 * the block's own ends.
 */
export function blockNameRefusal(text: string, taken: readonly string[]): string | null {
  const name = blockName(text);
  if (name === '') return 'A name is required — the block’s sensors are named after it.';
  const refusal = sensorIdRefusal(name, { current: null, taken: [] });
  if (refusal !== null) return refusal;
  const id = blockSensorIds(name).find(id => taken.includes(id));
  return id === undefined ? null : `Another sensor in this layout already has the id ${id}.`;
}
