import { vi } from 'vitest';

// For suites that run the live view on a model: the bundle paths of a build
// that pins one, since this checkout's pins may be empty. Use as
// `vi.mock('../modelAssets.js', () => import('./pinnedModel.js'))`, and call
// `answerModelJson()` in a `beforeEach`.

export const DETECTOR_MODEL_URL = '/models/detector_int8.ort';
export const DETECTOR_JSON_URL = '/models/detector.json';

/** The parsed JSON file the session hands to `loadDetector`. */
export const MODEL_JSON = { format: 'detector-1' };

/** Answer every `fetch` with the JSON file beside the model. */
export function answerModelJson(): void {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(MODEL_JSON))));
}
