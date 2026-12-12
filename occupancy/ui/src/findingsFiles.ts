/**
 * Reads the two files a training run writes for label review: the detector's
 * predictions file and the classifier's scored-positions file. Their fields
 * are `docs/SYSTEM.md` § Findings files'. No DOM.
 */

import type { Detection } from '@rails49/detector';
import type { Point } from '@rails49/r49';

/** The `format` of a predictions file that {@link readPredictions} reads. */
export const PREDICTIONS_FORMAT = 'predictions-1';

/** The detector's predictions for the images of one run. */
export interface Predictions {
  /** The r49 commit the run trained on; `null` for a run from a local path. */
  readonly r49Commit: string | null;
  /** The confidence threshold the run's settings name. */
  readonly confidenceThreshold: number;
  /** The file holds no box below this confidence. */
  readonly confidenceFloor: number;
  readonly images: readonly PredictedImage[];
}

/** One image the run predicted, and the boxes the model gave it. */
export interface PredictedImage {
  /** The archive's `id`. */
  readonly archive: string;
  /** The image's path in that archive, such as `images/IMG_2866.jpg`. */
  readonly filename: string;
  /** Whether the main model predicted the image; otherwise a fold model did. */
  readonly mainModel: boolean;
  /** In the archive's image pixels. Empty when the model gave none. */
  readonly boxes: readonly Detection[];
}

/**
 * Read a predictions file.
 *
 * @param text The file's contents.
 * @throws Unless the file states format {@link PREDICTIONS_FORMAT} and holds
 *         every field it defines. A format error names the format found, or
 *         says there is none, and the one this reader reads.
 */
export function readPredictions(text: string): Predictions {
  const file = Fields.of(text, 'predictions', PREDICTIONS_FORMAT);
  return {
    r49Commit: file.commit(),
    confidenceThreshold: file.number('confidence_threshold'),
    confidenceFloor: file.number('confidence_floor'),
    images: file.objects('images').map(image => ({
      archive: image.string('archive'),
      filename: image.string('image'),
      mainModel: image.boolean('main_model'),
      boxes: image.objects('boxes').map(box => ({
        centre: { x: box.number('cx'), y: box.number('cy') },
        length: box.number('length'),
        width: box.number('width'),
        angle: box.number('angle'),
        class: box.string('class'),
        confidence: box.number('confidence'),
      })),
    })),
  };
}

/** The `format` of a scored-positions file that {@link readScoredPositions} reads. */
export const SCORED_POSITIONS_FORMAT = 'scored-positions-2';

/** The classifier's scores for every position of one run's images. */
export interface ScoredPositions {
  /** The r49 commit the run trained on; `null` for a run from a local path. */
  readonly r49Commit: string | null;
  /** A position is called occupied when its score is at or above this. */
  readonly threshold: number;
  /** The classifier's patch, in gauges: across the track and along it. */
  readonly patch: { readonly acrossG: number; readonly alongG: number };
  readonly images: readonly ScoredImage[];
}

/** One image's scored positions, by track. */
export interface ScoredImage {
  /** The archive's `id`. */
  readonly archive: string;
  /** The image's path in that archive, such as `images/IMG_2866.jpg`. */
  readonly filename: string;
  readonly tracks: readonly ScoredTrack[];
}

/** One track's scored positions in one image, in order along the track. */
export interface ScoredTrack {
  /** The track's index in the layout's `tracks`, from 0. */
  readonly track: number;
  readonly positions: readonly ScoredPosition[];
}

/** One position of a track in one image. */
export interface ScoredPosition {
  /**
   * Gauges along the track from its first node, a whole number. Neighbouring
   * positions differ by 1; a larger step is a position the run left out.
   */
  readonly alongG: number;
  /** In the archive's image pixels. */
  readonly point: Point;
  /** The label the run derived from the image's car labels. */
  readonly label: 'occupied' | 'clear';
  /** The classifier's score that the position is occupied, in 0 to 1. */
  readonly score: number;
  /**
   * Gauges along the track from the position to the nearest end of a car on
   * the track, never negative; `null` where the track holds no car.
   */
  readonly endG: number | null;
  /** That car's class, as its label gives it; `null` where {@link endG} is. */
  readonly carClass: string | null;
}

/**
 * Read a scored-positions file.
 *
 * @param text The file's contents.
 * @throws Unless the file states format {@link SCORED_POSITIONS_FORMAT} and
 *         holds every field it defines. A format error names the format found,
 *         or says there is none, and the one this reader reads.
 */
export function readScoredPositions(text: string): ScoredPositions {
  const file = Fields.of(text, 'scored-positions', SCORED_POSITIONS_FORMAT);
  const patch = file.object('patch');
  return {
    r49Commit: file.commit(),
    threshold: file.number('threshold'),
    patch: { acrossG: patch.number('across_g'), alongG: patch.number('along_g') },
    images: file.objects('images').map(image => ({
      archive: image.string('archive'),
      filename: image.string('image'),
      tracks: image.objects('tracks').map(track => {
        const along = track.integers('along_g');
        const x = track.numbers('x', along.length);
        const y = track.numbers('y', along.length);
        const occupied = track.flags('occupied', along.length);
        const score = track.numbers('score', along.length);
        const endG = track.nullableNumbers('end_g', along.length);
        const carClass = track.nullableStrings('car_class', along.length);
        return {
          track: track.integer('track'),
          positions: along.map((alongG, i) => ({
            alongG,
            point: { x: x[i], y: y[i] },
            label: occupied[i] ? 'occupied' : 'clear',
            score: score[i],
            endG: endG[i],
            carClass: carClass[i],
          })),
        };
      }),
    })),
  };
}

/** One JSON object of a file, read field by field. An error names the field's path. */
class Fields {
  private readonly file: string;
  private readonly path: string;
  private readonly json: Record<string, unknown>;

  private constructor(file: string, path: string, json: Record<string, unknown>) {
    this.file = file;
    this.path = path;
    this.json = json;
  }

  /** The file's top object, once its `format` is the one expected. */
  static of(text: string, file: string, format: string): Fields {
    const top = Fields.wrap(file, '', JSON.parse(text));
    const found = top.json.format;
    if (found !== format) {
      const stated = found === undefined ? 'no format' : `format ${JSON.stringify(found)}`;
      throw new Error(
        `the ${file} file states ${stated}, but the editor reads format ${JSON.stringify(format)}`
      );
    }
    return top;
  }

  private static wrap(file: string, path: string, value: unknown): Fields {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) {
      throw new Error(`the ${file} file has no object at ${path || 'its top'}`);
    }
    return new Fields(file, path, value as Record<string, unknown>);
  }

  number(key: string): number {
    const value = this.json[key];
    if (typeof value !== 'number') this.refuse(key, 'no number');
    return value;
  }

  integer(key: string): number {
    const value = this.json[key];
    if (!Number.isInteger(value)) this.refuse(key, 'no integer');
    return value as number;
  }

  string(key: string): string {
    const value = this.json[key];
    if (typeof value !== 'string') this.refuse(key, 'no string');
    return value;
  }

  boolean(key: string): boolean {
    const value = this.json[key];
    if (typeof value !== 'boolean') this.refuse(key, 'no boolean');
    return value;
  }

  /** `r49_commit`: a string, or `null` for a run from a local path. */
  commit(): string | null {
    const value = this.json.r49_commit;
    if (value !== null && typeof value !== 'string') this.refuse('r49_commit', 'no string or null');
    return value;
  }

  object(key: string): Fields {
    return Fields.wrap(this.file, this.at(key), this.json[key]);
  }

  objects(key: string): Fields[] {
    return this.list(key).map((value, i) => Fields.wrap(this.file, `${this.at(key)}[${i}]`, value));
  }

  /** A list of numbers, of `length` entries when given. */
  numbers(key: string, length?: number): number[] {
    const list = this.list(key, length);
    if (!list.every(value => typeof value === 'number')) {
      this.refuse(key, 'a value that is not a number');
    }
    return list as number[];
  }

  /** A list of numbers and `null`s, of `length` entries. */
  nullableNumbers(key: string, length: number): (number | null)[] {
    const list = this.list(key, length);
    if (!list.every(value => value === null || typeof value === 'number')) {
      this.refuse(key, 'a value that is not a number or null');
    }
    return list as (number | null)[];
  }

  /** A list of strings and `null`s, of `length` entries. */
  nullableStrings(key: string, length: number): (string | null)[] {
    const list = this.list(key, length);
    if (!list.every(value => value === null || typeof value === 'string')) {
      this.refuse(key, 'a value that is not a string or null');
    }
    return list as (string | null)[];
  }

  /** A list of integers. */
  integers(key: string): number[] {
    const list = this.list(key);
    if (!list.every(value => Number.isInteger(value))) {
      this.refuse(key, 'a value that is not an integer');
    }
    return list as number[];
  }

  /** A list of 0 and 1, of `length` entries. */
  flags(key: string, length: number): boolean[] {
    const list = this.list(key, length);
    if (!list.every(value => value === 0 || value === 1)) {
      this.refuse(key, 'a value that is not 0 or 1');
    }
    return list.map(value => value === 1);
  }

  private list(key: string, length?: number): unknown[] {
    const value = this.json[key];
    if (!Array.isArray(value)) this.refuse(key, 'no list');
    if (length !== undefined && value.length !== length) {
      this.refuse(key, `${value.length} entries`, `, not ${length}`);
    }
    return value;
  }

  private at(key: string): string {
    return this.path ? `${this.path}.${key}` : key;
  }

  private refuse(key: string, what: string, after = ''): never {
    throw new Error(`the ${this.file} file has ${what} at ${this.at(key)}${after}`);
  }
}
