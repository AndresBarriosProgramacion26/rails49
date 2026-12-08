// @vitest-environment node
// Node, not jsdom: these tests run a real `vite build`, and esbuild refuses
// jsdom's `TextEncoder`.
import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import type { AddressInfo } from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { bundleUrl } from '../modelAssets.js';
import {
  DETECTOR_JSON,
  DETECTOR_JSON_FILE,
  DETECTOR_ORT,
  DETECTOR_ORT_FILE,
  type DetectorPins,
} from '../modelCopy.js';

// The build downloads the detector's files by the pins in `ui/modelCopy.ts`
// (rails49/.github `docs/MODELS.md`). These tests build the UI with pins that
// point at a local HTTP server, so nothing reaches GitHub.

const repoRoot = path.resolve(__dirname, '../..');
const uiRoot = path.join(repoRoot, 'ui');

const ORT_BYTES = Buffer.from('a stand-in for the detector .ort');
const JSON_BYTES = Buffer.from('{"format": "detector-1"}\n');
const sha256 = (bytes: Buffer) => createHash('sha256').update(bytes).digest('hex');

let server: http.Server;
let base: string;

beforeAll(async () => {
  const files: Record<string, Buffer> = {
    '/rails49/detector/releases/download/model-2026-12-08/detector_int8.ort': ORT_BYTES,
    '/rails49/detector/releases/download/model-2026-12-08/detector.json': JSON_BYTES,
  };
  server = http.createServer((req, res) => {
    const body = files[req.url ?? ''];
    res.statusCode = body ? 200 : 404;
    res.end(body);
  });
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve));
  base = `http://127.0.0.1:${(server.address() as AddressInfo).port}/rails49/detector/releases/download/model-2026-12-08`;
});

afterAll(() => server.close());

/** Build the UI as `pnpm build` does, with these pins, into a directory of its own. */
async function buildWith(pins: DetectorPins, outDir: string) {
  const { build } = await import('vite');
  const { viteConfig } = await import('../vite.config.js');
  const config = viteConfig(pins);
  await build({
    ...config,
    configFile: false,
    root: uiRoot,
    logLevel: 'silent',
    build: { ...config.build, outDir, emptyOutDir: true },
  });
}

/** Run `fn` with a fresh output directory, removed afterwards. */
async function inOutDir(fn: (outDir: string) => Promise<void>) {
  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'r49-build-'));
  try {
    await fn(outDir);
  } finally {
    fs.rmSync(outDir, { recursive: true, force: true });
  }
}

describe('the build', () => {
  it('fails when a pinned file does not match its sha256', async () => {
    const pins = {
      ort: `${base}/detector_int8.ort#sha256=${'0'.repeat(64)}`,
      json: `${base}/detector.json#sha256=${sha256(JSON_BYTES)}`,
    };
    await inOutDir(async outDir => {
      await expect(buildWith(pins, outDir)).rejects.toThrow(/detector_int8\.ort.*sha256/);
    });
  }, 120_000);

  it('succeeds with empty pins, and the bundle has no models directory', async () => {
    await inOutDir(async outDir => {
      await buildWith({ ort: '', json: '' }, outDir);
      expect(fs.existsSync(path.join(outDir, 'index.html'))).toBe(true);
      expect(fs.existsSync(path.join(outDir, 'models'))).toBe(false);
    });
  }, 120_000);

  it('ships the pinned files, with the AGPL and the model tag URL beside them', async () => {
    const pins = {
      ort: `${base}/detector_int8.ort#sha256=${sha256(ORT_BYTES)}`,
      json: `${base}/detector.json#sha256=${sha256(JSON_BYTES)}`,
    };
    await inOutDir(async outDir => {
      await buildWith(pins, outDir);
      expect(fs.readFileSync(path.join(outDir, 'models/detector_int8.ort'))).toEqual(ORT_BYTES);
      expect(fs.readFileSync(path.join(outDir, 'models/detector.json'))).toEqual(JSON_BYTES);
      expect(fs.readFileSync(path.join(outDir, 'models/LICENSE'), 'utf8')).toMatch(/^\s*GNU AFFERO GENERAL PUBLIC LICENSE/);
      expect(fs.readFileSync(path.join(outDir, 'models/SOURCE'), 'utf8')).toBe(
        `${base.replace('/releases/download/', '/releases/tag/')}\n`,
      );
    });
  }, 120_000);
});

describe('the pins', () => {
  it('are empty or one file of a detector model tag with its sha256', () => {
    // The shape rails49/.github `docs/MODELS.md` gives, which its Renovate
    // manager matches. A pin in another shape is one Renovate never moves.
    const shape =
      /^https:\/\/github\.com\/rails49\/detector\/releases\/download\/model-\d{4}-\d{2}-\d{2}[a-z]?\/[^#\s'"]+#sha256=[0-9a-f]{64}$/;
    expect(DETECTOR_ORT === '' || shape.test(DETECTOR_ORT), DETECTOR_ORT).toBe(true);
    expect(DETECTOR_JSON === '' || shape.test(DETECTOR_JSON), DETECTOR_JSON).toBe(true);
    if (DETECTOR_ORT) expect(DETECTOR_ORT).toContain(`/${DETECTOR_ORT_FILE}#`);
    if (DETECTOR_JSON) expect(DETECTOR_JSON).toContain(`/${DETECTOR_JSON_FILE}#`);
  });

  it('give the browser the path the build puts each file at, or none', () => {
    const pin = `https://github.com/rails49/detector/releases/download/model-2026-12-08/detector_int8.ort#sha256=${'a'.repeat(64)}`;
    expect(bundleUrl(pin)).toBe('/models/detector_int8.ort');
    expect(bundleUrl('')).toBeNull();
  });

  it('are the only place the UI learns of the model', () => {
    // `@rails49/detector` 0.0.3 has no `./model` entry and no
    // `DETECTOR_MODEL_FILE`; the pins replaced both.
    // A filename written anywhere else would 404 the day a pin named another.
    const views = fs
      .readdirSync(path.join(uiRoot, 'src'))
      .filter(f => f.startsWith('rr-') && f.endsWith('.ts'))
      .map(f => `ui/src/${f}`);
    const files = ['ui/vite.config.ts', 'ui/modelAssets.ts', 'ui/src/detectorSession.ts', ...views];
    for (const file of [...files, 'ui/modelCopy.ts']) {
      const source = fs.readFileSync(path.join(repoRoot, file), 'utf8');
      expect(source, file).not.toContain('@rails49/detector/model');
      expect(source, file).not.toContain('DETECTOR_MODEL_FILE');
    }
    for (const file of files) {
      const source = fs.readFileSync(path.join(repoRoot, file), 'utf8');
      expect(source, file).not.toMatch(/detector_int8\.ort|detector\.json/);
    }
    expect(fs.readFileSync(path.join(repoRoot, 'ui/src/detectorSession.ts'), 'utf8')).toMatch(
      /from '\.\.\/modelAssets\.js'/,
    );
  });

  it('name the only model the bundle carries', () => {
    // The CNN is retained and retrainable but no longer loaded (#7, #85), so
    // shipping it would be 11 MB nothing fetches.
    const read = (file: string) => fs.readFileSync(path.join(repoRoot, file), 'utf8');
    expect(read('ui/vite.config.ts')).not.toContain('classifier/resnet/models');
    expect(read('ui/src/rr-live-view.ts')).not.toContain('@occupancy/classifier');
  });
});
