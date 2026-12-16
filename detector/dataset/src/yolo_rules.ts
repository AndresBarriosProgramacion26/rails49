import { DETECTOR_CANVAS, DETECTOR_CLASSES } from '@detector/config';
import {
  carWidthPx,
  convexIntersectionArea,
  detectorClassIndex,
  spanCorners,
  spanToPolygon,
  inputLayout,
} from '@rails49/detector';
import { getDPT, inExclusionZone, type ExclusionZone, type Image, type ManifestData, type Point } from '@rails49/r49';

/**
 * The rules of the YOLO OBB export, with no filesystem in it.
 *
 * `planArchive` decides everything about one archive — which images go, under
 * which stem, with which label lines, what to warn about,
 * and what is fatal — and `yolo_export.ts` only walks directories and writes
 * what it is handed. The image decoder is a parameter, so a test can state a
 * decoded size without `sharp` and the rules are pinned by assertions rather
 * than by a run over a corpus.
 *
 * Each image is resampled to the target DPT and cut into canvas-sized tiles
 * (ADR 0014); every tile carries the cars whose box reaches into it, clamped
 * to the tile. A car whose centre is in an exclusion zone is left out, and the
 * plan carries the zones for the export to black out. A car whose box does not
 * overlap the image is left out of the image's cars and of every tile. The plan
 * counts the cars left out for each reason.
 *
 * The one hard gate is `labeled_complete`: an image whose labeling a human has
 * not vouched for is skipped whole, because a single unlabeled car in an
 * exported frame teaches the detector that cars are background, and that loss
 * is shared across the image so it cannot be scoped away per class. Everything
 * else that could drop a car is fatal instead.
 *
 * The car box itself is **not** here. `carWidthPx` and `spanToPolygon` are
 * `@rails49/detector`'s, so that the width constant that biases boxes toward
 * `occupied` has one home, which `rails49-detector` follows through
 * `conformance/`.
 */

/** The size an image decodes to, in pixels. */
export interface ImageSize {
  readonly width: number;
  readonly height: number;
}

/** Decodes the image at a path of the archive far enough to know its size. */
export type ImageDecoder = (filename: string) => Promise<ImageSize>;

/** A car span in the resampled frame's pixels. */
export interface Span {
  readonly id: string;
  readonly p0: Point;
  readonly p1: Point;
}

/** One canvas-sized piece of an exported image. */
export interface TilePlan {
  /** Shared by the tile's image file and its label file; Ultralytics pairs them by it. */
  readonly stem: string;
  /** The tile's top-left corner in the resampled frame. */
  readonly x: number;
  readonly y: number;
  /** The frame pixels the tile holds; less than the canvas where it is padded. */
  readonly width: number;
  readonly height: number;
  /** One per car whose box reaches into the tile. Empty is an all-background sample. */
  readonly lines: readonly string[];
  /** Corners `spanToPolygon` moved onto the edge of the tile's pixels. */
  readonly cornersClamped: number;
}

/** What the export does with one image of an archive. */
export type ImagePlan =
  | {
      /** Not labeled complete, such as an image with no label file: left out whole. */
      readonly kind: 'skipped';
      readonly filename: string;
    }
  | {
      readonly kind: 'exported';
      readonly filename: string;
      /** The image's own stem, which each tile stem extends. */
      readonly stem: string;
      /** The DPT the image is resampled to. */
      readonly dpt: number;
      /** The resampled frame, `camera.resolution` scaled from native to `dpt`. */
      readonly size: ImageSize;
      /** Every car whose centre is in no exclusion zone and whose box overlaps the image, in the resampled frame. */
      readonly cars: readonly Span[];
      /** The cars left out because the centre of their span is in an exclusion zone. */
      readonly carsInZone: number;
      /** The cars left out because their box does not overlap the image. A box that only touches its edge does not. */
      readonly carsOutside: number;
      /** The archive's exclusion zones in the resampled frame, blacked out before the image is cut into tiles. */
      readonly zones: readonly ExclusionZone[];
      readonly tiles: readonly TilePlan[];
      readonly warnings: readonly string[];
    }
  | {
      /** Exporting it would drop a car, or it cannot be exported at all. */
      readonly kind: 'fatal';
      readonly filename: string;
      readonly reasons: readonly string[];
    };

/** What the export does with one archive. */
export type ArchivePlan =
  | { readonly kind: 'planned'; readonly images: readonly ImagePlan[] }
  | {
      /** Nothing in the archive can be exported, whatever its images hold. */
      readonly kind: 'fatal';
      readonly reason: string;
    };

/** How `planArchive` exports. */
export interface PlanOptions {
  /** The DPT to resample to. */
  readonly dpt: number;
}

/**
 * The export of one archive, decided without writing anything.
 *
 * Images are planned in the order given, and every fatal image is reported
 * rather than only the first, so one run names every fix an archive needs.
 * Skipped images are not decoded.
 *
 * @param archiveName The archive's basename without `.r49`; it qualifies every
 *        stem.
 */
export async function planArchive(
  archiveName: string,
  manifest: ManifestData,
  archiveImages: readonly Image[],
  decode: ImageDecoder,
  { dpt: outDpt }: PlanOptions
): Promise<ArchivePlan> {
  // Width comes from DPT, so an uncalibrated archive has no derivable box at
  // all. Fatal rather than skipped: silently exporting five of six archives is
  // how a training run ends up quietly smaller than the corpus it named.
  const dpt = getDPT(manifest);
  if (dpt === null) {
    return {
      kind: 'fatal',
      reason:
        `${archiveName}: no DPT — its calibration has no pair of points at equal height, ` +
        `so car width cannot be derived. Calibrate it in the editor, or move it out of --in.`,
    };
  }
  if (outDpt > dpt) {
    return {
      kind: 'fatal',
      reason: `${archiveName}: native DPT ${dpt.toFixed(1)} is below the target DPT ${outDpt}.`,
    };
  }
  const widthPx = carWidthPx(outDpt);
  const frame = manifest.camera.resolution;
  const layout = inputLayout(frame, dpt, outDpt);
  const { scale, size } = layout;
  const zones = manifest.layout.exclusion_zones ?? [];
  const resampledZones = zones.map(zone => ({
    points: zone.points.map(p => ({ x: p.x * scale, y: p.y * scale })),
  }));

  const images: ImagePlan[] = [];
  for (const image of archiveImages) {
    const { filename } = image;
    if (!image.labeled_complete) {
      images.push({ kind: 'skipped', filename });
      continue;
    }

    const where = `${archiveName}/${filename}`;
    const reasons: string[] = [];
    const warnings: string[] = [];

    const decoded = await decode(filename);
    if (decoded.width !== frame.width || decoded.height !== frame.height) {
      // Labels are authored in the camera frame, so that is what normalizes
      // them. A decoded size that disagrees means the two have come apart and
      // every box in this image is scaled wrong — worth saying loudly, but not
      // worth failing on: a test fixture may pair a real declared resolution
      // with a 1x1 placeholder image on purpose.
      warnings.push(
        `${where}: camera.resolution is ${frame.width}x${frame.height} ` +
          `but the image decodes as ${decoded.width}x${decoded.height}; labels were normalized ` +
          `against camera.resolution`
      );
    }

    const cars: { span: Span; classIndex: number; corners: readonly Point[] }[] = [];
    const frameRect = rectangle(0, 0, size.width, size.height);
    let carsInZone = 0;
    let carsOutside = 0;
    for (const label of image.labels) {
      // Zones are positions in the reference image, which every image shares.
      const centre = { x: (label.p0.x + label.p1.x) / 2, y: (label.p0.y + label.p1.y) / 2 };
      if (inExclusionZone(zones, centre)) {
        carsInZone++;
        continue;
      }
      const classIndex = detectorClassIndex(label.class);
      if (classIndex === null) {
        reasons.push(
          `${where}: label ${label.id} has class ` +
            `${JSON.stringify(label.class)}, which no entry of detector.classes ` +
            `[${DETECTOR_CLASSES.join(', ')}] is a segment-prefix of. Dropping it would ` +
            `train this car as background — fix the class, or append its root to ` +
            `detector.classes in config.yaml and regenerate.`
        );
        continue;
      }

      const span = {
        id: label.id,
        p0: { x: label.p0.x * scale, y: label.p0.y * scale },
        p1: { x: label.p1.x * scale, y: label.p1.y * scale },
      };
      let corners: readonly Point[];
      try {
        corners = spanCorners(span, widthPx);
      } catch (err) {
        reasons.push(`${where}: ${err instanceof Error ? err.message : String(err)}`);
        continue;
      }
      if (convexIntersectionArea(corners, frameRect) === 0) {
        carsOutside++;
        continue;
      }
      cars.push({ span, classIndex, corners });
    }

    if (reasons.length > 0) {
      images.push({ kind: 'fatal', filename, reasons });
      continue;
    }

    const stem = outputStem(archiveName, filename);
    const tiles: TilePlan[] = [];
    for (const { x, y, width, height } of layout.tiles) {
      const tile = rectangle(x, y, width, height);
      const lines: string[] = [];
      let cornersClamped = 0;
      for (const car of cars) {
        if (convexIntersectionArea(car.corners, tile) === 0) continue;
        const shifted = {
          id: car.span.id,
          p0: { x: car.span.p0.x - x, y: car.span.p0.y - y },
          p1: { x: car.span.p1.x - x, y: car.span.p1.y - y },
        };
        // Clamped to the tile's pixels, then normalized against the canvas
        // they are padded onto.
        const box = spanToPolygon(shifted, widthPx, { width, height });
        const corners = box.corners.map((c, i) => (c * (i % 2 === 0 ? width : height)) / DETECTOR_CANVAS);
        cornersClamped += box.clamped;
        lines.push(labelLine(car.classIndex, corners));
      }
      tiles.push({ stem: `${stem}__${x}_${y}`, x, y, width, height, lines, cornersClamped });
    }

    images.push({
      kind: 'exported',
      filename,
      stem,
      dpt: outDpt,
      size,
      cars: cars.map(car => car.span),
      carsInZone,
      carsOutside,
      zones: resampledZones,
      tiles,
      warnings,
    });
  }

  return { kind: 'planned', images };
}

/** An axis-aligned rectangle as a polygon. */
function rectangle(x: number, y: number, width: number, height: number): Point[] {
  return [
    { x, y },
    { x: x + width, y },
    { x: x + width, y: y + height },
    { x, y: y + height },
  ];
}

/** One label file line: the class index, then the eight normalized corners. */
function labelLine(classIndex: number, corners: readonly number[]): string {
  // Six decimals is ~0.01 px at 1920 wide — below what anyone can click, and
  // short enough that the label files stay readable.
  return [classIndex, ...corners.map(c => c.toFixed(6))].join(' ');
}

/**
 * The output stem for an image, from its archive and its path in the archive.
 *
 * Archives share image names such as `image-0.jpeg`, so the archive has to be
 * in the name or one archive's `image-0` overwrites another's. The path's `/`
 * becomes `-`. Ultralytics pairs a label to its image by stem, so both files take this
 * one.
 */
function outputStem(archive: string, filename: string): string {
  const imageStem = filename.replace(/\.[^./\\]+$/, '');
  return `${sanitize(archive)}__${sanitize(imageStem)}`;
}

/** Anything that is not a filename character, collapsed to `-`. */
function sanitize(name: string): string {
  return name.replace(/[^A-Za-z0-9._-]+/g, '-');
}
