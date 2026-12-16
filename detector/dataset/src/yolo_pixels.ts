import sharp from 'sharp';
import type { Frame } from '@rails49/detector';
import { inExclusionZone, type ExclusionZone } from '@rails49/r49';

/** An image's pixels, raw and row-major, `channels` bytes per pixel. */
export interface RawImage {
  readonly data: Buffer;
  readonly width: number;
  readonly height: number;
  /** 3 for colour, 1 for a greyscale image; never alpha. */
  readonly channels: 1 | 3;
}

/**
 * Decode an archive image to raw pixels, then resize it to `size` with sharp's
 * defaults. `resample` in `@rails49/detector` reproduces this resize, and its
 * doc comment describes the filter and why the image is decoded first.
 *
 * @param bytes The encoded image, as the archive holds it.
 * @param size  The resampled size, the plan's `size`.
 */
export async function decodeResampled(bytes: Uint8Array, size: Frame): Promise<RawImage> {
  const decoded = await sharp(Buffer.from(bytes)).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  const { data, info } = await sharp(decoded.data, {
    raw: { width: decoded.info.width, height: decoded.info.height, channels: decoded.info.channels },
  })
    .resize(size.width, size.height)
    .raw()
    .toBuffer({ resolveWithObject: true });
  // `removeAlpha` above leaves 1 or 3 channels; sharp's type does not know.
  return { data, width: info.width, height: info.height, channels: info.channels as 1 | 3 };
}

/**
 * Set to black, in place, every pixel of `image` whose centre is in one of
 * `zones`. Pixel `(x, y)` covers `[x, x + 1) × [y, y + 1)`, so its centre is at
 * `(x + 0.5, y + 0.5)`.
 *
 * @param zones The exclusion zones in the image's own pixels, the plan's `zones`.
 */
export function blackOut(image: RawImage, zones: readonly ExclusionZone[]): void {
  const { data, width, height, channels } = image;
  for (const zone of zones) {
    // Only the pixels in the zone's bounding box can have their centre in it.
    const xs = zone.points.map(p => p.x);
    const ys = zone.points.map(p => p.y);
    const x0 = Math.max(0, Math.floor(Math.min(...xs)));
    const x1 = Math.min(width, Math.ceil(Math.max(...xs)));
    const y0 = Math.max(0, Math.floor(Math.min(...ys)));
    const y1 = Math.min(height, Math.ceil(Math.max(...ys)));
    for (let y = y0; y < y1; y++) {
      for (let x = x0; x < x1; x++) {
        if (inExclusionZone([zone], { x: x + 0.5, y: y + 0.5 })) {
          data.fill(0, (y * width + x) * channels, (y * width + x + 1) * channels);
        }
      }
    }
  }
}
