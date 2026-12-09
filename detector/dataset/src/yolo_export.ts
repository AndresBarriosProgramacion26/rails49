import fs from 'node:fs/promises';
import http from 'node:http';
import type { AddressInfo } from 'node:net';
import path from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';
import { DETECTOR_CANVAS, DETECTOR_CLASSES, DETECTOR_DPT, DETECTOR_VAL_SPLIT } from '@detector/config';
import { R49Archive } from '@rails49/r49';
import { fetchCorpus, R49_REMOTE } from './r49_corpus.ts';
import { decodeResampled } from './yolo_pixels.ts';
import { planArchive, type ImageDecoder, type Span, type Split, type TilePlan } from './yolo_rules.ts';

/**
 * Derives the Ultralytics OBB dataset layout from a directory of `.r49`
 * archives — directly, with no intermediate database.
 *
 *     images/{train,val,test}/<archive>__<image>__<x>_<y>.jpg
 *     labels/{train,val,test}/<archive>__<image>__<x>_<y>.txt
 *     test/tiles.json
 *     data.yaml
 *     r49-commit        the rails49/r49 commit read; absent with --in
 *
 * Each image is resampled to `--dpt` (`detector.dpt` when absent) and cut into
 * `detector.canvas` tiles at the positions `inputLayout` gives, the same ones
 * `detect` cuts at run time. The held-out images named in `holdout.json` go to
 * `test`, and `test/tiles.json` records where each of their tiles sits in its
 * frame, with the frame's cars, so the evaluation can join tile detections
 * without recomputing the tiling.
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
  --in   Directory of .r49 archives, zips or folders, scanned recursively,
         instead of r49. The export then records no commit.
  --out  Dataset root to write. Default: ./yolo — gitignored, and replaced
         wholesale on every run.
  --dpt  DPT to resample every image to. Default: detector.dpt (${DETECTOR_DPT}).
         An archive whose native DPT is below it is fatal: training never
         upsamples.
`;

const HOLDOUT = new URL('../holdout.json', import.meta.url);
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
 * Every `.r49` under `dir`, a zip file or a folder, in sorted order so a run is
 * reproducible.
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
    .filter(e => (e.isFile() || e.isDirectory()) && e.name.endsWith('.r49'))
    .map(e => path.join(e.parentPath ?? (e as { path?: string }).path ?? dir, e.name))
    .sort();
}

/**
 * Serves the files under `root` on the loopback interface, and returns the
 * base URL. `@rails49/r49` reads a folder archive through a base URL, one file
 * at a time. A path outside `root` or a file that is not there is a 404, and
 * any other failure a 500, which r49 throws as an HTTP failure.
 */
async function serveDir(root: string): Promise<{ base: string; server: http.Server }> {
  const server = http.createServer(async (req, res) => {
    try {
      const file = path.join(root, decodeURIComponent(new URL(req.url ?? '/', 'http://x').pathname));
      if (path.relative(root, file).split(path.sep)[0] === '..') return void res.writeHead(404).end();
      const bytes = await fs.readFile(file);
      res.writeHead(200).end(bytes);
    } catch (err) {
      res.writeHead((err as NodeJS.ErrnoException).code === 'ENOENT' ? 404 : 500).end();
    }
  });
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve));
  return { base: `http://127.0.0.1:${(server.address() as AddressInfo).port}`, server };
}

/** Loads a zip archive from its bytes, or a folder archive through `base`, which serves `inDir`. */
async function loadArchive(file: string, inDir: string, base: string): Promise<R49Archive> {
  if (!(await fs.stat(file)).isDirectory()) return await R49Archive.load(await fs.readFile(file));
  const segments = path.relative(inDir, file).split(path.sep).map(encodeURIComponent);
  return await R49Archive.load(`${base}/${segments.join('/')}`);
}

/**
 * Empties the output directory, refusing anything that is not obviously a
 * previous export.
 *
 * Stale files left from an earlier run would be trained on — Ultralytics reads
 * whatever is in `images/`, not whatever this run wrote — so the tree has to be
 * replaced rather than merged into. The `data.yaml` check is what keeps a
 * mistyped `--out` from deleting a directory that was never ours.
 */
async function resetOutDir(outDir: string): Promise<void> {
  const existing = await fs.readdir(outDir).catch(() => null);
  if (existing === null) {
    await fs.mkdir(outDir, { recursive: true });
    return;
  }
  if (existing.length > 0 && !existing.includes('data.yaml')) {
    fail(
      `refusing to replace ${outDir}: it is not empty and holds no data.yaml, so it ` +
        `is not a previous export. Point --out somewhere else, or empty it yourself.`
    );
  }
  await fs.rm(outDir, { recursive: true, force: true });
  await fs.mkdir(outDir, { recursive: true });
}

/** A held-out frame, as `test/tiles.json` records it. */
interface HeldOutFrame {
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
  emptyFrames: number;
  cornersClamped: number;
  readonly perSplit: Record<Split, number>;
  readonly warnings: string[];
  readonly heldOutFrames: HeldOutFrame[];
  /** The `holdout.json` entries this export found. */
  readonly heldOutFound: Set<string>;
}

async function exportArchive(
  file: string,
  archive: R49Archive,
  outDir: string,
  dpt: number,
  holdout: ReadonlySet<string>,
  tally: Tally
): Promise<void> {
  const archiveName = path.basename(file, '.r49');

  const decode: ImageDecoder = async filename => {
    const bytes = await archive.getImage(filename);
    if (bytes === null) return null;
    const { width, height } = await sharp(Buffer.from(bytes)).metadata();
    return { width: width ?? 0, height: height ?? 0 };
  };

  const manifest = archive.getManifest();
  const plan = await planArchive(archiveName, manifest, decode, { dpt, holdout });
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
    const { data, ...raw } = await decodeResampled(bytes, image.size);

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
        .toFile(path.join(outDir, 'images', image.split, `${tile.stem}.jpg`));
      await fs.writeFile(
        path.join(outDir, 'labels', image.split, `${tile.stem}.txt`),
        tile.lines.length > 0 ? `${tile.lines.join('\n')}\n` : ''
      );
      tally.cornersClamped += tile.cornersClamped;
      tally.tiles++;
    }

    if (image.split === 'test') {
      tally.heldOutFound.add(`${manifest.id}/${image.filename}`);
      tally.heldOutFrames.push({
        stem: image.stem,
        dpt: image.dpt,
        ...image.size,
        cars: image.cars,
        tiles: image.tiles.map(({ stem, x, y }) => ({ stem, x, y })),
      });
    }

    tally.warnings.push(...image.warnings);
    tally.cars += image.cars.length;
    if (image.cars.length === 0) tally.emptyFrames++;
    tally.perSplit[image.split]++;
    tally.imagesExported++;
  }

  tally.archives++;
}

/** `data.yaml`, the file Ultralytics is actually pointed at. */
function renderDataYaml(outDir: string): string {
  const names = DETECTOR_CLASSES.map((name, i) => `  ${i}: ${name}`).join('\n');
  return [
    '# GENERATED by dataset/src/yolo_export.ts — do not edit.',
    '#',
    '# Derived from .r49 archives; regenerate rather than patching. `path` is',
    '# absolute because Ultralytics resolves a relative one against its own',
    '# settings directory, not against this file.',
    '#',
    '# ⚠️  The class list is APPEND-ONLY (config.yaml § detector.classes): an',
    '# index here is a position in trained weights.',
    '',
    `path: ${outDir}`,
    'train: images/train',
    'val: images/val',
    'test: images/test',
    '',
    'names:',
    names,
    '',
  ].join('\n');
}

async function main(): Promise<void> {
  const options = parseArgs(process.argv.slice(2));
  const { outDir, dpt } = options;
  const corpus = options.inDir === undefined ? await fetchCorpus(R49_REMOTE, options.r49, R49_CACHE) : undefined;
  const inDir = corpus?.archives ?? options.inDir!;
  const holdout = new Set<string>(JSON.parse(await fs.readFile(HOLDOUT, 'utf8')));

  const archives = await findArchives(inDir).catch(() => {
    fail(`cannot read ${inDir}. Pass --in <dir> pointing at a directory of .r49 archives.`);
  });
  if (archives.length === 0) {
    fail(`no .r49 archives under ${inDir}`);
  }

  await resetOutDir(outDir);
  await fs.mkdir(path.join(outDir, 'test'));
  for (const split of ['train', 'val', 'test'] as const) {
    await fs.mkdir(path.join(outDir, 'images', split), { recursive: true });
    await fs.mkdir(path.join(outDir, 'labels', split), { recursive: true });
  }

  const tally: Tally = {
    archives: 0,
    imagesExported: 0,
    tiles: 0,
    imagesSkipped: 0,
    cars: 0,
    emptyFrames: 0,
    cornersClamped: 0,
    perSplit: { train: 0, val: 0, test: 0 },
    warnings: [],
    heldOutFrames: [],
    heldOutFound: new Set(),
  };

  const { base, server } = await serveDir(inDir);
  try {
    for (const file of archives) {
      const archive = await loadArchive(file, inDir, base).catch(err => fail(`${file}: ${err.message}`));
      await exportArchive(file, archive, outDir, dpt, holdout, tally);
    }
  } finally {
    server.close();
  }

  await fs.writeFile(
    path.join(outDir, 'test', 'tiles.json'),
    `${JSON.stringify({ canvas: DETECTOR_CANVAS, frames: tally.heldOutFrames }, null, 2)}\n`
  );
  for (const entry of holdout) {
    if (!tally.heldOutFound.has(entry)) {
      tally.warnings.push(`holdout.json names ${entry}, which this export did not find`);
    }
  }

  await fs.writeFile(path.join(outDir, 'data.yaml'), renderDataYaml(outDir));
  if (corpus) await fs.writeFile(path.join(outDir, 'r49-commit'), `${corpus.commit}\n`);

  for (const warning of tally.warnings) {
    console.warn(`⚠️  ${warning}`);
  }

  console.log(
    [
      `Exported ${tally.imagesExported} images (${tally.cars} cars) from ${tally.archives} archives.`,
      `  train ${tally.perSplit.train} / val ${tally.perSplit.val} / test ${tally.perSplit.test} images`,
      `  ${tally.tiles} tiles`,
      `  ${tally.imagesSkipped} images skipped: not labeled_complete`,
      `  ${tally.emptyFrames} exported frames carry no cars (all-background samples)`,
      `  ${tally.cornersClamped} corners clamped to a tile edge`,
      corpus ? `  from rails49/r49 at ${corpus.commit}` : `  from ${inDir}, at no r49 commit`,
      `  → ${path.join(outDir, 'data.yaml')}`,
    ].join('\n')
  );

  // A run that produced no validation images is not a smaller dataset, it is a
  // broken one — Ultralytics has nothing to score epochs against. Louder here
  // than a stack trace three minutes into training.
  for (const split of ['train', 'val'] as const) {
    if (tally.perSplit[split] === 0) {
      fail(
        `the ${split} split is empty. With ${tally.imagesExported} images and a ` +
          `val_split of ${DETECTOR_VAL_SPLIT}, every image hashed to the other side — ` +
          `export more archives, or change detector.val_split in config.yaml.`
      );
    }
  }
}

try {
  await main();
} catch (err) {
  console.error(`❌ ${err instanceof Error ? err.message : String(err)}`);
  process.exit(1);
}
