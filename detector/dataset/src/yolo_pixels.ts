import sharp from 'sharp';
import type { Frame } from '@rails49/detector';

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
