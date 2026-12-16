import fs from 'node:fs/promises';
import path from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';
import { DETECTOR_CANVAS, DETECTOR_DPT } from '@detector/config';
import { R49Archive } from '@rails49/r49';
import { folderFiles } from '@rails49/r49/folder';
import { fetchCorpus, R49_REMOTE } from './r49_corpus.ts';
import { blackOut, decodeResampled } from './yolo_pixels.ts';
import { planArchive, type ImageDecoder, type Span, type TilePlan } from './yolo_rules.ts';

/**
 * Derives the Ultralytics OBB tiles and labels from a directory of `.r49`
 * archives, read through `@rails49/r49`, with no intermediate database.
 *
 *     images/<archive>__<image>__<x>_<y>.jpg
 *     labels/<archive>__<image>__<x>_<y>.txt
 *     tiles.json
 *     r49-commit        the rails49/r49 commit read; absent with --in
 *
 * Each labeled-complete image is resampled to `--dpt` (`detector.dpt` when
 * absent), has its exclusion zones blacked out, and is cut into
 * `detector.canvas` tiles at the positions `inputLayout` gives, the same ones
 * `detect` cuts at run time. No image is assigned to a split: `train.py`
 * splits by the held-out list. `tiles.json` names the
 * archives directory read and, for every image, its archive id and its path in
 * the archive,
 * where each of its tiles sits in its frame, and the frame's cars, so the
 * evaluation can join tile detections without recomputing the tiling. The
 * frame's cars are those the plan keeps: in no exclusion zone, and with a box
 * that overlaps the image.
 *
 * See SPEC.md § YOLO annotations. What goes where, and what is fatal, is
 * decided by `planArchive` in `yolo_rules.ts`, and how an image is decoded and
 * resampled by `decodeResampled` in `yolo_pixels.ts`; this script walks
 * directories, writes what it is handed, and reports.
 */

const USAGE = `Usage: pnpm --filter dataset run export:yolo -- [--r49 <commit> | --in <dir>] [--out <dir>] [--dpt <n>]

  --r49  The rails49/r49 commit whose archives/ to export, fetched from GitHub
         into ./r49/<commit>/ (gitignored) unless already there.
         Default: the tip of r49's main.
  --in   Directory of .r49 archives, scanned recursively, instead of r49.
         The export then records no commit.
  --out  Dataset root to write. Default: ./yolo — gitignored, and replaced
         wholesale on every run.
  --dpt  DPT to resample every image to. Default: detector.dpt (${DETECTOR_DPT}).
         An archive whose native DPT is below it is fatal: training never
         upsamples.
`;

const R49_CACHE = fileURLToPath(new URL('../r49/', import.meta.url));

interface Options {
  readonly inDir: string | undefined;
  readonly r49: string | undefined;
  readonly outDir: string;
  readonly dpt: number;
}

function parseArgs(argv: readonly string[]): Options {
  let inDir: string | undefined;
  let r49: string | undefined;
  let outDir = 'yolo';
  let dpt = DETECTOR_DPT;

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--') {
      // pnpm passes its own `--` separator through to the script.
      continue;
    } else if (arg === '--help' || arg === '-h') {
      process.stdout.write(USAGE);
      process.exit(0);
    } else if (arg === '--in') {
      inDir = argv[++i] ?? fail(`--in needs a directory\n\n${USAGE}`);
    } else if (arg === '--r49') {
      r49 = argv[++i] ?? fail(`--r49 needs a commit\n\n${USAGE}`);
    } else if (arg === '--out') {
      outDir = argv[++i] ?? fail(`--out needs a directory\n\n${USAGE}`);
    } else if (arg === '--dpt') {
      dpt = Number(argv[++i]);
      if (!(dpt > 0)) fail(`--dpt needs a positive number\n\n${USAGE}`);
    } else {
      fail(`unrecognized argument ${JSON.stringify(arg)}\n\n${USAGE}`);
    }
  }

  if (inDir !== undefined && r49 !== undefined) fail(`--in and --r49 exclude each other\n\n${USAGE}`);
  return { inDir: inDir && path.resolve(inDir), r49, outDir: path.resolve(outDir), dpt };
}

function fail(message: string): never {
  throw new Error(message);
}

/**
 * Every `.r49` folder under `dir`, in sorted order so a run is reproducible.
 *
 * `dir` is searched at any depth: r49's `archives/` holds
 * `<handle>/<slug>.r49`.
 *
 * `Dirent.parentPath` carries the containing directory, and was named `path`
 * before Node 20.12. @types/node no longer declares the old name, but the
 * runtime pinned here still only emits it, so both are read: taking the new
 * name alone loses the subdirectory **silently**, exporting nothing and
 * reporting no error, rather than failing.
 */
async function findArchives(dir: string): Promise<string[]> {
  const entries = await fs.readdir(dir, { withFileTypes: true, recursive: true });
  return entries
    .filter(e => e.isDirectory() && e.name.endsWith('.r49'))
    .map(e => path.join(e.parentPath ?? (e as { path?: string }).path ?? dir, e.name))
    .sort();
}

/**
 * Empties the output directory, refusing anything that is not obviously a
 * previous export.
 *
 * Stale files left from an earlier run would be trained on, so the tree has
 * to be replaced rather than merged into. The `tiles.json` check is what keeps
 * a mistyped `--out` from deleting a directory that was never ours.
 */
async function resetOutDir(outDir: string): Promise<void> {
  const existing = await fs.readdir(outDir).catch(() => null);
  if (existing === null) {
    await fs.mkdir(outDir, { recursive: true });
    return;
  }
  if (existing.length > 0 && !existing.includes('tiles.json')) {
    fail(
      `refusing to replace ${outDir}: it is not empty and holds no tiles.json, so it ` +
        `is not a previous export. Point --out somewhere else, or empty it yourself.`
    );
  }
  await fs.rm(outDir, { recursive: true, force: true });
  await fs.mkdir(outDir, { recursive: true });
}

/** An exported frame, as `tiles.json` records it. */
interface Frame {
  /** The manifest's `id`. */
  readonly archive: string;
  /** The image's path in the archive. */
  readonly filename: string;
  readonly stem: string;
  readonly dpt: number;
  readonly width: number;
  readonly height: number;
  readonly cars: readonly Span[];
  readonly tiles: readonly Pick<TilePlan, 'stem' | 'x' | 'y'>[];
}

interface Tally {
  archives: number;
  imagesExported: number;
  tiles: number;
  imagesSkipped: number;
  cars: number;
  carsInZone: number;
  carsOutside: number;
  emptyFrames: number;
  cornersClamped: number;
  readonly warnings: string[];
  readonly frames: Frame[];
}

async function exportArchive(
  file: string,
  archive: R49Archive,
  outDir: string,
  dpt: number,
  tally: Tally
): Promise<void> {
  const archiveName = path.basename(file, '.r49');

  const decode: ImageDecoder = async filename => {
    const bytes = (await archive.getImage(filename))!;
    const { width, height } = await sharp(Buffer.from(bytes)).metadata();
    return { width: width ?? 0, height: height ?? 0 };
  };

  const manifest = archive.getManifest();
  const plan = await planArchive(archiveName, manifest, archive.getImages(), decode, { dpt });
  if (plan.kind === 'fatal') fail(plan.reason);

  // Every fatal image is named before anything of this archive is written.
  const fatal = plan.images.flatMap(image => (image.kind === 'fatal' ? image.reasons : []));
  if (fatal.length > 0) fail(fatal.join('\n'));

  for (const image of plan.images) {
    if (image.kind !== 'exported') {
      tally.imagesSkipped++;
      continue;
    }

    // Decoded once to raw pixels at the target size; each tile is cut from that.
    const bytes = (await archive.getImage(image.filename))!;
    const resampled = await decodeResampled(bytes, image.size);
    blackOut(resampled, image.zones);
    const { data, ...raw } = resampled;

    for (const tile of image.tiles) {
      const { width, height } = tile;
      // Padded on the right and bottom, never resized (ADR 0014), in
      // Ultralytics' own fill.
      await sharp(data, { raw })
        .extract({ left: tile.x, top: tile.y, width, height })
        .extend({
          right: DETECTOR_CANVAS - width,
          bottom: DETECTOR_CANVAS - height,
          background: { r: 114, g: 114, b: 114 },
        })
        .jpeg({ quality: 95 })
        .toFile(path.join(outDir, 'images', `${tile.stem}.jpg`));
      await fs.writeFile(
        path.join(outDir, 'labels', `${tile.stem}.txt`),
        tile.lines.length > 0 ? `${tile.lines.join('\n')}\n` : ''
      );
      tally.cornersClamped += tile.cornersClamped;
      tally.tiles++;
    }

    tally.frames.push({
      archive: manifest.id,
      filename: image.filename,
      stem: image.stem,
      dpt: image.dpt,
      ...image.size,
      cars: image.cars,
      tiles: image.tiles.map(({ stem, x, y }) => ({ stem, x, y })),
    });

    tally.warnings.push(...image.warnings);
    tally.cars += image.cars.length;
    tally.carsInZone += image.carsInZone;
    tally.carsOutside += image.carsOutside;
    if (image.cars.length === 0) tally.emptyFrames++;
    tally.imagesExported++;
  }

  tally.archives++;
}

async function main(): Promise<void> {
  const options = parseArgs(process.argv.slice(2));
  const { outDir, dpt } = options;
  const corpus = options.inDir === undefined ? await fetchCorpus(R49_REMOTE, options.r49, R49_CACHE) : undefined;
  const inDir = corpus?.archives ?? options.inDir!;

  const archives = await findArchives(inDir).catch(() => {
    fail(`cannot read ${inDir}. Pass --in <dir> pointing at a directory of .r49 archives.`);
  });
  if (archives.length === 0) {
    fail(`no .r49 archives under ${inDir}`);
  }

  await resetOutDir(outDir);
  await fs.mkdir(path.join(outDir, 'images'));
  await fs.mkdir(path.join(outDir, 'labels'));

  const tally: Tally = {
    archives: 0,
    imagesExported: 0,
    tiles: 0,
    imagesSkipped: 0,
    cars: 0,
    carsInZone: 0,
    carsOutside: 0,
    emptyFrames: 0,
    cornersClamped: 0,
    warnings: [],
    frames: [],
  };

  for (const file of archives) {
    const archive = await R49Archive.load(folderFiles(file)).catch(err => fail(`${file}: ${err.message}`));
    await exportArchive(file, archive, outDir, dpt, tally);
  }

  await fs.writeFile(
    path.join(outDir, 'tiles.json'),
    `${JSON.stringify({ canvas: DETECTOR_CANVAS, archives: inDir, frames: tally.frames }, null, 2)}\n`
  );
  if (corpus) await fs.writeFile(path.join(outDir, 'r49-commit'), `${corpus.commit}\n`);

  for (const warning of tally.warnings) {
    console.warn(`⚠️  ${warning}`);
  }

  console.log(
    [
      `Exported ${tally.imagesExported} images (${tally.cars} cars) from ${tally.archives} archives.`,
      `  ${tally.tiles} tiles`,
      `  ${tally.imagesSkipped} images skipped: not labeled complete, or no label file`,
      `  ${tally.carsInZone} cars left out: their centre is in an exclusion zone`,
      `  ${tally.carsOutside} cars left out: their box is outside the image`,
      `  ${tally.emptyFrames} exported frames carry no cars (all-background samples)`,
      `  ${tally.cornersClamped} corners clamped to a tile edge`,
      corpus ? `  from rails49/r49 at ${corpus.commit}` : `  from ${inDir}, at no r49 commit`,
      `  → ${path.join(outDir, 'tiles.json')}`,
    ].join('\n')
  );
}

try {
  await main();
} catch (err) {
  console.error(`❌ ${err instanceof Error ? err.message : String(err)}`);
  process.exit(1);
}
