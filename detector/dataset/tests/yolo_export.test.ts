import { execFile } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import sharp from 'sharp';
import { afterEach, describe, expect, it } from 'vitest';
import { R49Archive, type CarLabel, type ManifestData } from '@rails49/r49';
import { folderFiles } from '@rails49/r49/folder';

/**
 * The export run as a script, over a corpus of version 5 folder archives.
 */

const DATASET = fileURLToPath(new URL('..', import.meta.url));
const FRAME = { width: 64, height: 48 };

const CAR: CarLabel = { id: 'car-1', class: 'stock', p0: { x: 10, y: 24 }, p1: { x: 50, y: 24 }, provenance: 'human' };

/** An image of an archive: its path, and its label file's content, or none for no label file. */
interface ImageSpec {
  readonly path: string;
  readonly labels?: CarLabel[];
}

/**
 * Writes a folder archive whose reference image is `ref.jpg`, through
 * `@rails49/r49`. Every image with labels is labeled complete. `bytes` gives
 * the bytes of an image by its path.
 */
async function writeArchive(
  folder: string,
  id: string,
  images: ImageSpec[],
  bytes: (path: string) => Promise<Buffer>,
  zones?: { points: { x: number; y: number }[] }[]
): Promise<void> {
  // 60 px over 40 mm at HO is a DPT of about 25, above detector.dpt.
  const points = [
    { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
    { px: { x: 60, y: 0 }, world: { x: 40, y: 0, z: 0 } },
  ];
  const manifest: unknown = {
    version: 5,
    id,
    layout: { scale: 'HO', calibration: { points }, ...(zones && { exclusion_zones: zones }) },
    camera: { resolution: FRAME },
    reference: 'ref.jpg',
  };
  const archive = new R49Archive(folderFiles(folder));
  archive.setManifest(manifest as ManifestData);
  for (const spec of images) {
    await archive.addImage(spec.path, await bytes(spec.path));
    if (spec.labels === undefined) continue;
    const image = archive.getImages().find(i => i.filename === spec.path)!;
    image.labeled_complete = true;
    image.labels = spec.labels;
  }
  await archive.save();
}

const jpeg = (red = 90) =>
  sharp({ create: { ...FRAME, channels: 3, background: { r: red, g: 120, b: 60 } } })
    .jpeg()
    .toBuffer();

/** A distinct JPEG for each path. */
const distinct = async (p: string) => jpeg(p.length * 7);

const exportYolo = (...args: string[]) =>
  promisify(execFile)(process.execPath, ['--import', 'tsx', 'src/yolo_export.ts', ...args], { cwd: DATASET });

let tmp: string | undefined;
let cached: string | undefined;
afterEach(async () => {
  for (const dir of [tmp, cached]) if (dir) await fs.rm(dir, { recursive: true, force: true });
  tmp = cached = undefined;
});

describe('export:yolo', () => {
  it('exports an image with a label file with its boxes, and no image without one', async () => {
    tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'yolo-export-'));
    const corpus = path.join(tmp, 'corpus');
    await writeArchive(
      path.join(corpus, 'example', 'west.r49'),
      'west-id',
      [{ path: 'ref.jpg' }, { path: 'images/a.jpg', labels: [CAR] }, { path: 'images/b.jpg' }],
      distinct
    );

    const out = path.join(tmp, 'yolo');
    const { stdout } = await exportYolo('--in', corpus, '--out', out);
    expect(stdout).toContain('Exported 1 images (1 cars) from 1 archives.');

    expect(await fs.readdir(path.join(out, 'images'))).toEqual(['west__images-a__0_0.jpg']);
    expect(await fs.readdir(path.join(out, 'labels'))).toEqual(['west__images-a__0_0.txt']);
    const lines = (await fs.readFile(path.join(out, 'labels', 'west__images-a__0_0.txt'), 'utf8')).trim().split('\n');
    expect(lines).toHaveLength(1);
    expect(lines[0]).toMatch(/^0( \d\.\d{6}){8}$/);

    const written = JSON.parse(await fs.readFile(path.join(out, 'tiles.json'), 'utf8'));
    expect(written.archives).toBe(corpus);
    expect(written.frames.map((f: { archive: string; filename: string }) => `${f.archive}/${f.filename}`)).toEqual([
      'west-id/images/a.jpg',
    ]);
    expect(written.frames[0].tiles).toEqual([{ stem: 'west__images-a__0_0', x: 0, y: 0 }]);
    await expect(fs.access(path.join(out, 'r49-commit'))).rejects.toThrow();
  }, 30_000);

  it('exports a reference image two archives share once, from the archive that labels it', async () => {
    tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'yolo-export-'));
    const corpus = path.join(tmp, 'corpus');
    const reference = await jpeg();
    const same = async () => reference;
    await writeArchive(path.join(corpus, 'example', 'east.r49'), 'east-id', [{ path: 'ref.jpg', labels: [CAR] }], same);
    await writeArchive(path.join(corpus, 'example', 'west.r49'), 'west-id', [{ path: 'ref.jpg' }], same);

    const out = path.join(tmp, 'yolo');
    const { stdout } = await exportYolo('--in', corpus, '--out', out);
    expect(stdout).toContain('Exported 1 images (1 cars) from 2 archives.');
    const written = JSON.parse(await fs.readFile(path.join(out, 'tiles.json'), 'utf8'));
    expect(written.frames.map((f: { archive: string; filename: string }) => `${f.archive}/${f.filename}`)).toEqual([
      'east-id/ref.jpg',
    ]);
  }, 30_000);

  it('blacks out an exclusion zone in the tiles, and counts the cars left out for it', async () => {
    tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'yolo-export-'));
    const corpus = path.join(tmp, 'corpus');
    // The left half of the frame. One car's centre, (16, 24), is in it; CAR's, (30, 24), is not.
    const left = { points: [{ x: -1, y: -1 }, { x: 24, y: -1 }, { x: 24, y: 49 }, { x: -1, y: 49 }] };
    const inZone: CarLabel = { ...CAR, id: 'car-2', p0: { x: 6, y: 24 }, p1: { x: 26, y: 24 } };
    await writeArchive(
      path.join(corpus, 'example', 'west.r49'),
      'west-id',
      [{ path: 'ref.jpg' }, { path: 'images/a.jpg', labels: [CAR, inZone] }],
      () => jpeg(200),
      [left]
    );

    const out = path.join(tmp, 'yolo');
    const { stdout } = await exportYolo('--in', corpus, '--out', out);
    expect(stdout).toContain('Exported 1 images (1 cars) from 1 archives.');
    expect(stdout).toContain('  1 cars left out: their centre is in an exclusion zone');

    const lines = (await fs.readFile(path.join(out, 'labels', 'west__images-a__0_0.txt'), 'utf8')).trim().split('\n');
    expect(lines).toHaveLength(1);

    const { frames } = JSON.parse(await fs.readFile(path.join(out, 'tiles.json'), 'utf8'));
    const { width, height } = frames[0];
    const { data, info } = await sharp(path.join(out, 'images', 'west__images-a__0_0.jpg'))
      .raw()
      .toBuffer({ resolveWithObject: true });
    const red = (x: number, y: number) => data[(Math.round(y) * info.width + Math.round(x)) * info.channels]!;
    // JPEG blurs the edge, so each pixel is read well inside its half.
    expect(red(width * 0.1, height / 2)).toBeLessThan(20);
    expect(red(width * 0.9, height / 2)).toBeGreaterThan(180);
  }, 30_000);

  it('leaves a car wholly outside the image out of tiles.json, and counts it', async () => {
    tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'yolo-export-'));
    const corpus = path.join(tmp, 'corpus');
    // The frame is 64 wide; this car lies past its right edge.
    const outside: CarLabel = { ...CAR, id: 'car-2', p0: { x: 100, y: 24 }, p1: { x: 140, y: 24 } };
    await writeArchive(
      path.join(corpus, 'example', 'west.r49'),
      'west-id',
      [{ path: 'ref.jpg' }, { path: 'images/a.jpg', labels: [outside] }],
      distinct
    );

    const out = path.join(tmp, 'yolo');
    const { stdout } = await exportYolo('--in', corpus, '--out', out);
    expect(stdout).toContain('Exported 1 images (0 cars) from 1 archives.');
    expect(stdout).toContain('  1 cars left out: their box is outside the image');

    const { frames } = JSON.parse(await fs.readFile(path.join(out, 'tiles.json'), 'utf8'));
    expect(frames[0].cars).toEqual([]);
    expect(await fs.readFile(path.join(out, 'labels', 'west__images-a__0_0.txt'), 'utf8')).toBe('');
  }, 30_000);

  it('exports a commit the r49 cache holds, and records the commit', async () => {
    tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'yolo-export-'));
    // A commit no remote has: the export must read it from the cache.
    const commit = 'f'.repeat(40);
    cached = path.join(DATASET, 'r49', commit);
    await writeArchive(
      path.join(cached, 'archives', 'example', 'west.r49'),
      'west-id',
      [{ path: 'ref.jpg', labels: [] }, { path: 'images/c.jpg', labels: [] }],
      distinct
    );

    const out = path.join(tmp, 'yolo');
    const { stdout } = await exportYolo('--r49', 'fffffff', '--out', out);
    expect(stdout).toContain('Exported 2 images (0 cars) from 1 archives.');
    expect(await fs.readFile(path.join(out, 'r49-commit'), 'utf8')).toBe(`${commit}\n`);
  }, 30_000);

  it('names a folder archive it cannot read', async () => {
    tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'yolo-export-'));
    const folder = path.join(tmp, 'corpus', 'empty.r49');
    await fs.mkdir(folder, { recursive: true });

    await expect(exportYolo('--in', path.join(tmp, 'corpus'), '--out', path.join(tmp, 'yolo'))).rejects.toMatchObject({
      stderr: expect.stringContaining(`${folder}: manifest.json not found`),
    });
  }, 30_000);
});
