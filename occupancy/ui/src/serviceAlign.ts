/**
 * A frame from the occupancy service, put into the reference image's pose by
 * the service's `POST <base>/align` before Freeze or the camera button adds it
 * (#410). With nothing to measure against, as in an archive with no reference
 * image, the service answers the frame unchanged. Paths and fields are
 * `liveContract.ts`'s.
 */

import { ALIGN_DRIFT, LIVE_BASE, alignRefusal, postAlign } from './liveContract.js';

/** The frame in the reference image's pose, or the notice that refuses it. */
export type AlignAnswer =
  | { readonly kind: 'aligned'; readonly bytes: Uint8Array }
  | { readonly kind: 'refused'; readonly message: string };

/** `frame` as the service at `base` aligns it. */
export async function alignFrame(frame: Blob, base: string = LIVE_BASE): Promise<AlignAnswer> {
  const response = await postAlign(base, frame);
  if (response.ok) {
    return { kind: 'aligned', bytes: new Uint8Array(await response.arrayBuffer()) };
  }
  return { kind: 'refused', message: await refusalMessage(response) };
}

/** Why the service's answer adds nothing, in the words the toast shows. */
async function refusalMessage(response: Response): Promise<string> {
  const { error, reason } = await alignRefusal(response);
  if (error === ALIGN_DRIFT && reason !== null) {
    return (
      'The occupancy service could not line the frame up with the reference image ' +
      `(${reason}), so it was not added.`
    );
  }
  if (error !== null) return `The occupancy service refused the frame (${error}), so it was not added.`;
  return `The occupancy service answered ${response.status} to the frame, so it was not added.`;
}
