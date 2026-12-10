/**
 * The detector model the bundle ships: its pins, and where in the bundle each
 * file goes.
 *
 * A pin is one file of a model tag and its sha256, in the shape rails49/.github
 * `docs/MODELS.md` gives, and Renovate moves it. The build (`vite.config.ts`)
 * downloads each pinned file, checks its sha256, and puts it at `bundlePath`,
 * with the detector's license and the model tag URL beside it. The browser
 * (`modelAssets.ts`) fetches it from the same path. An empty pin builds with no
 * model, and the live view reports every sensor `unknown` / `no-model`.
 *
 * `vite.config.ts` and the browser both import this module, so it imports
 * nothing.
 */

/** The detector's browser model, `DETECTOR_ORT_FILE`. */
export const DETECTOR_ORT: string =
  'https://github.com/rails49/detector/releases/download/model-2026-12-10b/detector_int8.ort#sha256=b6320221bc670f6d9ba4338a7c840d01b8d2f66129449809b68e37fc4af7cc25';

/** The JSON file beside it, `DETECTOR_JSON_FILE`. */
export const DETECTOR_JSON: string =
  'https://github.com/rails49/detector/releases/download/model-2026-12-10b/detector.json#sha256=899d7d152843ab6777d241c5ee3d9de883862826b1fcaa3aca2f3b55baef7a32';

/** The detector's two pins, as the build takes them. */
export type DetectorPins = { ort: string; json: string };

/** The names a detector model tag gives its two files (rails49/.github `docs/MODELS.md`). */
export const DETECTOR_ORT_FILE = 'detector_int8.ort';
export const DETECTOR_JSON_FILE = 'detector.json';

/** The bundle directory the model's files go into. */
export const DETECTOR_MODEL_DEST = 'models';

/** The URL a pin downloads, and the sha256 it names. */
export function splitPin(pin: string): { url: string; sha256: string } {
  const [url, sha256] = pin.split('#sha256=');
  return { url, sha256 };
}

/** Where in the bundle a pinned file goes: the model directory, under the file's own name. */
export function bundlePath(pin: string): string {
  const { url } = splitPin(pin);
  return `${DETECTOR_MODEL_DEST}/${url.slice(url.lastIndexOf('/') + 1)}`;
}

/** The model tag's page, which the bundle names beside the model. */
export function modelTagUrl(pin: string): string {
  return splitPin(pin).url.replace(/\/releases\/download\/([^/]+)\/[^/]+$/, '/releases/tag/$1');
}
