/** The value of `format` in the JSON file beside a model that this runtime reads. */
export const DETECTOR_MODEL_FORMAT = 'detector-1';

/**
 * Check the format that the JSON file beside a model states.
 *
 * @param json The JSON file, parsed.
 * @throws Unless its `format` is `DETECTOR_MODEL_FORMAT`. The message names the
 *         format found, or says there is none, and the one this runtime reads.
 */
export function assertModelFormat(json: unknown): void {
  const found = typeof json === 'object' && json !== null ? (json as { format?: unknown }).format : undefined;
  if (found === DETECTOR_MODEL_FORMAT) return;
  const stated = found === undefined ? 'no format' : `format ${JSON.stringify(found)}`;
  throw new Error(
    `the model's JSON file states ${stated}, but @rails49/detector reads format ` +
      JSON.stringify(DETECTOR_MODEL_FORMAT)
  );
}
