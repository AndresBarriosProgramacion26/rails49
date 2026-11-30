import type { Detection } from '@rails49/detector';
import type { Point, ReferencePoint, Sensor, Track } from '@rails49/r49';

/**
 * An alignment's homography from reference pixels to frame pixels: nine
 * numbers, row by row, the last 1 (`LIVE.md` § Drift). Both are taken as
 * `camera.resolution` pixels.
 */
export type Homography = readonly number[];

/** What the live view draws from the layout and L0, all in reference pixels. A calibration point's `world` is not a pixel. */
export interface Overlay {
  readonly sensors: readonly Sensor[];
  readonly tracks: readonly Track[];
  readonly calibrationPoints: readonly ReferencePoint[];
  readonly detections: readonly Detection[] | null;
}

/**
 * The overlay where `h` puts it in the frame. A position goes through `h`, and
 * a direction (a track's heading, a box's angle) through `h`'s local linear
 * part at that position. A box keeps its length and width.
 */
export function alignOverlay(h: Homography, overlay: Overlay): Overlay {
  const move = <T extends Point>(p: T): T => ({ ...p, ...mapPoint(h, p) });
  return {
    sensors: overlay.sensors.map(move),
    tracks: overlay.tracks.map(track => ({
      ...track,
      nodes: track.nodes.map(node => {
        const moved = move(node);
        return { ...moved, heading: mapDirection(h, moved, node.heading) };
      }),
      ...(track.clicks === undefined ? {} : { clicks: track.clicks.map(move) }),
    })),
    calibrationPoints: overlay.calibrationPoints.map(point => ({ ...point, px: mapPoint(h, point.px) })),
    detections:
      overlay.detections?.map(box => {
        const centre = mapPoint(h, box.centre);
        return { ...box, centre, angle: mapDirection(h, centre, box.angle) };
      }) ?? null,
  };
}

function mapPoint(h: Homography, { x, y }: Point): Point {
  const w = h[6] * x + h[7] * y + h[8];
  return { x: (h[0] * x + h[1] * y + h[2]) / w, y: (h[3] * x + h[4] * y + h[5]) / w };
}

/** `angle`, turned by `h`'s derivative at the point `h` takes to `{ x, y }`. */
function mapDirection(h: Homography, { x, y }: Point, angle: number): number {
  const dx = Math.cos(angle);
  const dy = Math.sin(angle);
  return Math.atan2(
    (h[3] - h[6] * y) * dx + (h[4] - h[7] * y) * dy,
    (h[0] - h[6] * x) * dx + (h[1] - h[7] * x) * dy
  );
}
