import { vi } from 'vitest';
import type { Detection } from '@rails49/detector';
import { DETECTOR_JSON_FILE, DETECTOR_MODEL_DEST, DETECTOR_ORT_FILE } from '../modelCopy.js';

// For suites that run the live view on a model: the bundle paths of a build
// that pins one, since this checkout's pins may be empty, and a `loadDetector`
// that loads no model. Use as
// `vi.mock('../modelAssets.js', () => import('./pinnedModel.js'))` and
// `vi.mock('@rails49/detector/browser', () => import('./pinnedModel.js'))`, and
// call `answerModelJson()` in a `beforeEach`.

export const DETECTOR_MODEL_URL = `/${DETECTOR_MODEL_DEST}/${DETECTOR_ORT_FILE}`;
export const DETECTOR_JSON_URL = `/${DETECTOR_MODEL_DEST}/${DETECTOR_JSON_FILE}`;

/** The parsed JSON file the session hands to `loadDetector`. */
export const MODEL_JSON = { format: 'detector-1' };

/** Answer every `fetch` with the JSON file beside the model. */
export function answerModelJson(): void {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(MODEL_JSON))));
}

/** A detector that finds `detections` in every frame. */
export function detectorFinding(detections: Detection[]) {
  return { detect: vi.fn(async () => detections), dispose: vi.fn(async () => {}) };
}

/** `@rails49/detector/browser`'s `loadDetector`: a detector that finds nothing, until a test sets another. */
export const loadDetector = vi.fn(async (_source: string, _modelJson: unknown) => detectorFinding([]));
