import { defineConfig, type Plugin, type UserConfig, type ViteDevServer } from 'vite';
import { viteStaticCopy } from 'vite-plugin-static-copy';
import basicSsl from '@vitejs/plugin-basic-ssl';
import type { InlineConfig } from 'vitest';
import fs from 'fs';
import { createHash } from 'crypto';
import path from 'path';
import { ORT_WASM_BINARY, ortCopyTargets } from './ortAssets.js';
import {
  DETECTOR_JSON,
  DETECTOR_MODEL_DEST,
  DETECTOR_ORT,
  bundlePath,
  modelTagUrl,
  splitPin,
  type DetectorPins,
} from './modelCopy.js';

interface VitestConfig extends UserConfig {
  test?: InlineConfig;
}

/**
 * ORT's bundle build carries `new URL('<binary>', import.meta.url)` for the
 * case where nothing sets `ort.env.wasm.wasmPaths`, and Rollup turns that into
 * a second emitted copy of the 13 MB binary. `rr-live-view` always sets the
 * path, so that copy is 13 MB of bytes nothing can ever fetch — drop it and
 * leave `ort/` as the one place the runtime lives.
 */
const dropUnfetchableOrtWasm = {
  name: 'rr-drop-unfetchable-ort-wasm',
  generateBundle(_options: unknown, bundle: Record<string, unknown>) {
    // `.wasm` only, and matched on the hashed name Rollup gives it. The glue
    // shares this prefix; it is inlined today, but were it ever emitted on its
    // own, deleting it would take out the threading this change exists to buy.
    const stem = path.basename(ORT_WASM_BINARY, '.wasm');
    for (const name of Object.keys(bundle)) {
      const file = path.basename(name);
      if (file.endsWith('.wasm') && file.startsWith(stem)) delete bundle[name];
    }
  },
};

/**
 * Where a corpus checkout may be symlinked for local dev, and the URL it is
 * served at.
 *
 * **Deliberately not under `publicDir`** (#122). It lived in `ui/public/` and
 * that directory means one thing — copied verbatim into `dist/`, and from there
 * uploaded to production by `bin/deploy.sh`. Vite dereferences the symlink on
 * the way, so ~21 MB of `.r49` archives arrived at rails49.org as ordinary
 * files, under every per-file size check and indistinguishable from bundle
 * output. Gitignoring it (#108) stopped git from carrying it and did nothing
 * about the build, which reads the working tree.
 */
const PROTO_FIXTURES_DIR = 'proto-fixtures';
const PROTO_FIXTURES_ROUTE = '/proto-fixtures';

/**
 * Serve those fixtures in `pnpm dev`, and only there.
 *
 * `apply: 'serve'` is the whole guarantee: there is no build hook, so no
 * arrangement of this plugin can put a fixture in `dist/`. The URL is unchanged
 * from when the symlink sat in `publicDir`, so nothing about driving the
 * diagnostics view without the file picker changes.
 */
const serveProtoFixtures = {
  name: 'rr-serve-proto-fixtures',
  apply: 'serve' as const,
  configureServer(server: ViteDevServer) {
    server.middlewares.use(PROTO_FIXTURES_ROUTE, (req, res) => {
      // `basename` flattens any traversal attempt, and the corpus fixtures tree
      // is flat, so nothing legitimate needs a subdirectory.
      const name = path.basename(decodeURIComponent((req.url ?? '').split('?')[0]));
      const file = path.resolve(__dirname, PROTO_FIXTURES_DIR, name);
      if (!name || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
        // Answered here rather than passed on with `next()`. Everything
        // reaching this middleware is a fixture request, and the fallthrough is
        // vite's SPA rewrite — so a typo'd filename would return `index.html`
        // with a 200 and the archive parser would report a corrupt zip.
        res.statusCode = 404;
        res.end(`No fixture ${name} in ui/${PROTO_FIXTURES_DIR}/`);
        return;
      }
      res.setHeader('Content-Type', 'application/zip');
      fs.createReadStream(file).pipe(res);
    });
  },
};

/**
 * Download a pinned file and check it against the pin's sha256.
 *
 * Throws on a failed download or a sha256 that differs, which stops the build.
 */
async function downloadPinned(pin: string): Promise<Buffer> {
  const { url, sha256 } = splitPin(pin);
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: HTTP ${response.status}`);
  const bytes = Buffer.from(await response.arrayBuffer());
  const actual = createHash('sha256').update(bytes).digest('hex');
  if (actual !== sha256) throw new Error(`${url}: sha256 is ${actual}, the pin names ${sha256}`);
  return bytes;
}

/** The detector's license, the AGPL, as the installed `@rails49/detector` ships it. */
const DETECTOR_LICENSE = path.join(__dirname, 'node_modules/@rails49/detector/LICENSE');

/**
 * Put the pinned detector files in the bundle, at `bundlePath`, with the
 * detector's license and the model tag URL beside them (rails49/.github
 * `docs/MODELS.md`). Empty pins add nothing. Build only: `pnpm dev` serves no
 * model.
 */
export function detectorModel(pins: DetectorPins): Plugin {
  const pinned = [pins.ort, pins.json].filter(Boolean);
  let files: { fileName: string; source: Buffer | string }[] = [];
  return {
    name: 'rr-detector-model',
    apply: 'build',
    async buildStart() {
      files = [];
      if (pinned.length === 0) return;
      for (const pin of pinned) files.push({ fileName: bundlePath(pin), source: await downloadPinned(pin) });
      files.push({ fileName: `${DETECTOR_MODEL_DEST}/LICENSE`, source: fs.readFileSync(DETECTOR_LICENSE) });
      const tags = [...new Set(pinned.map(modelTagUrl))];
      files.push({ fileName: `${DETECTOR_MODEL_DEST}/SOURCE`, source: tags.join('\n') + '\n' });
    },
    generateBundle() {
      for (const file of files) this.emitFile({ type: 'asset', ...file });
    },
  };
}

/** The config, with the detector pins it builds with. */
export function viteConfig(pins: DetectorPins = { ort: DETECTOR_ORT, json: DETECTOR_JSON }): VitestConfig {
  return {
    base: '/',
    plugins: [
      viteStaticCopy({
        targets: [
          {
            src: 'node_modules/@shoelace-style/shoelace/dist/assets',
            dest: 'shoelace',
          },
          ...ortCopyTargets,
        ],
      }) as any,
      detectorModel(pins),
      dropUnfetchableOrtWasm,
      serveProtoFixtures,
      ...(process.env.HTTP ? [] : [basicSsl()]),
    ],
    resolve: {
      dedupe: ['lit', 'lit-html', 'lit-element'],
    },
    server: {
      host: true,
      fs: {
        allow: ['..'],
      },
      headers: {
        'Cross-Origin-Opener-Policy': 'same-origin',
        'Cross-Origin-Embedder-Policy': 'require-corp',
      },
    },
    test: {
      environment: 'jsdom',
      include: ['tests/**/*.test.ts'],
      setupFiles: ['tests/setup.ts'],
      // A run holds at most 4 GB of JS heap in all.
      maxWorkers: 4,
      poolOptions: { forks: { execArgv: ['--max-old-space-size=1024'] } },
    },
    build: {
      rollupOptions: {
        output: {
          manualChunks: {
            'onnx-vendor': ['onnxruntime-web/wasm'],
          },
        },
      },
    },
  };
}

export const config = viteConfig();

export default defineConfig(config);
