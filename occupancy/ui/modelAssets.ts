/**
 * Where the browser finds the detector model the bundle ships.
 *
 * Two files have to agree about this and they run in different worlds: the
 * build plugin in `vite.config.ts`, which puts each pinned file in the bundle,
 * and the `loadDetector` call in `src/detectorSession.ts`, which fetches it.
 * Both read the pins and `bundlePath` in `modelCopy.ts`; no other file names
 * the model's files. `modelCopy.ts` holds the build-time half, which
 * `vite.config.ts` can import; this module is the run-time half.
 *
 * The detector is the **only** model in the bundle. The classifier is in
 * rails49/detector and nothing here loads it: L1 is a pure
 * function of L0, so the per-sensor answer is a geometric consequence of the
 * detector's boxes and there is nothing left for a second model to say. One
 * model, one ORT session, one vocabulary — settled in issue #7.
 *
 * `tests/modelAssets.test.ts` holds the chain to these values.
 */

import { DETECTOR_JSON, DETECTOR_ORT, bundlePath } from './modelCopy.js';

/**
 * The URL of a pinned file in the bundle, or null for an empty pin.
 *
 * Absolute under the app's `base: '/'`, like `/ort/` and `/shoelace` —
 * changing `base` means changing all of them (see `docs/UI.md` §
 * Absolute asset paths).
 */
export function bundleUrl(pin: string): string | null {
  return pin ? `/${bundlePath(pin)}` : null;
}

/** The `.ort` the browser fetches, or null when the build pins none. */
export const DETECTOR_MODEL_URL = bundleUrl(DETECTOR_ORT);

/** The JSON file beside it, or null when the build pins none. */
export const DETECTOR_JSON_URL = bundleUrl(DETECTOR_JSON);
