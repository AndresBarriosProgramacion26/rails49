import { execFile } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import sharp from 'sharp';
import { afterEach, describe, expect, it } from 'vitest';
import { R49Archive, type ManifestData } from '@rails49/r49';

/**
 * The export run as a script, over a corpus that holds a folder archive and a
 * zip archive. The folder's id and one of its filenames are an entry of
 * `holdout.json`, so that image must land in `test`.
 */

const DATASET = fileURLToPath(new URL('..', import.meta.url));
const FRAME = { width: 64, height: 48 };

function manifest(id: string, filenames: string[]): ManifestData {
  // 60 px over 40 mm at HO is a DPT of about 25, above detector.dpt.
  const points = [
    { px: { x: 0, y: 0 }, world: { x: 0, y: 0, z: 0 } },
    { px: { x: 60, y: 0 }, world: { x: 40, y: 0, z: 0 } },
  ];
  const data: unknown = {
    version: 4,
    id,
    layout: { scale: 'HO', calibration: { points }, sensors: [] },
    camera: { resolution: FRAME },
    images: filenames.map(filename => ({ filename, labeled_complete: true, labels: [] })),
  };
  return data as ManifestData;
}

const jpeg = () =>
  sharp({ create: { ...FRAME, channels: 3, background: { r: 90, g: 120, b: 60 } } }).jpeg().toBuffer();

let tmp: string | undefined;
let cached: string | undefined;
afterEach(async () => {
  for (const dir of [tmp, cached]) if (dir) await fs.rm(dir, { recursive: true, force: true });
  tmp = cached = undefined;
});

describe('export:yolo', () => {
  it('exports a folder archive and a zip archive, and holds out by archive id and filename', async () => {
    tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'yolo-export-'));
    const handle = path.join(tmp, 'corpus', 'archives', 'example');

    const folder = path.join(handle, 'west.r49');
    await fs.mkdir(folder, { recursive: true });
    const westImages = ['IMG_2866.jpg', 'a.jpg', 'c.jpg'];
    await fs.writeFile(path.join(folder, 'manifest.json'), JSON.stringify(manifest('0Rc97ho9K88', westImages)));
    for (const filename of westImages) await fs.writeFile(path.join(folder, filename), await jpeg());

    const zip = new R49Archive();
    zip.setManifest(manifest('east-id', ['a.jpg', 'b.jpg']));
    for (const filename of ['a.jpg', 'b.jpg']) await zip.addImage(filename, await jpeg());
    await fs.writeFile(path.join(handle, 'east.r49'), await zip.export());

    const out = path.join(tmp, 'yolo');
    const { stdout } = await promisify(execFile)(
      process.execPath,
      ['--import', 'tsx', 'src/yolo_export.ts', '--in', path.join(tmp, 'corpus'), '--out', out],
      { cwd: DATASET }
    );
    expect(stdout).toContain('Exported 5 images (0 cars) from 2 archives.');

    const images = async (split: string) =>
      (await fs.readdir(path.join(out, 'images', split)))
        .map(name => name.split('__').slice(0, 2).join('__'))
        .sort();
    expect(await images('train')).toEqual(['east__b', 'west__a']);
    expect(await images('val')).toEqual(['east__a', 'west__c']);
    expect(await images('test')).toEqual(['west__IMG_2866']);
    await expect(fs.access(path.join(out, 'r49-commit'))).rejects.toThrow();
  }, 30_000);

  it('exports a commit the r49 cache holds, and records the commit', async () => {
    tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'yolo-export-'));
    // A commit no remote has: the export must read it from the cache.
    const commit = 'f'.repeat(40);
    cached = path.join(DATASET, 'r49', commit);
    const folder = path.join(cached, 'archives', 'example', 'west.r49');
    await fs.mkdir(folder, { recursive: true });
    const images = ['a.jpg', 'c.jpg'];
    await fs.writeFile(path.join(folder, 'manifest.json'), JSON.stringify(manifest('0Rc97ho9K88', images)));
    for (const filename of images) await fs.writeFile(path.join(folder, filename), await jpeg());

    const out = path.join(tmp, 'yolo');
    const { stdout } = await promisify(execFile)(
      process.execPath,
      ['--import', 'tsx', 'src/yolo_export.ts', '--r49', 'fffffff', '--out', out],
      { cwd: DATASET }
    );
    expect(stdout).toContain('Exported 2 images (0 cars) from 1 archives.');
    expect(await fs.readFile(path.join(out, 'r49-commit'), 'utf8')).toBe(`${commit}\n`);
  }, 30_000);

  it('names a folder archive it cannot read', async () => {
    tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'yolo-export-'));
    const folder = path.join(tmp, 'corpus', 'empty.r49');
    await fs.mkdir(folder, { recursive: true });

    const run = promisify(execFile)(
      process.execPath,
      ['--import', 'tsx', 'src/yolo_export.ts', '--in', path.join(tmp, 'corpus'), '--out', path.join(tmp, 'yolo')],
      { cwd: DATASET }
    );
    await expect(run).rejects.toMatchObject({
      stderr: expect.stringContaining(`${folder}: manifest.json not found`),
    });
  }, 30_000);
});
