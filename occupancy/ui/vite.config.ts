import { defineConfig, type UserConfig, type ViteDevServer } from 'vite';
import { viteStaticCopy } from 'vite-plugin-static-copy';
import basicSsl from '@vitejs/plugin-basic-ssl';
import type { InlineConfig } from 'vitest';
import fs from 'fs';
import path from 'path';

interface VitestConfig extends UserConfig {
  test?: InlineConfig;
}

/**
 * Where a corpus checkout may be symlinked for local dev, and the URL it is
 * served at.
 *
 * **Deliberately not under `publicDir`** (#122). It lived in `ui/public/` and
 * that directory means one thing — copied verbatim into `dist/`. Vite
 * dereferences the symlink on the way, so ~21 MB of `.r49` archives arrived in
 * the published page as ordinary files, under every per-file size check and
 * indistinguishable from bundle output. Gitignoring it (#108) stopped git from carrying it and did nothing
 * about the build, which reads the working tree.
 */
const PROTO_FIXTURES_DIR = 'proto-fixtures';
const PROTO_FIXTURES_ROUTE = '/proto-fixtures';

/**
 * Serve those fixtures in `pnpm dev`, and only there.
 *
 * `apply: 'serve'` is the whole guarantee: there is no build hook, so no
 * arrangement of this plugin can put a fixture in `dist/`. The URL is unchanged
 * from when the symlink sat in `publicDir`.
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

export const config: VitestConfig = {
  base: '/',
  plugins: [
    viteStaticCopy({
      targets: [
        {
          src: 'node_modules/@shoelace-style/shoelace/dist/assets',
          dest: 'shoelace',
        },
      ],
    }) as any,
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
  },
  test: {
    environment: 'jsdom',
    include: ['tests/**/*.test.ts'],
    setupFiles: ['tests/setup.ts'],
    // A run holds at most 4 GB of JS heap in all.
    maxWorkers: 4,
    poolOptions: { forks: { execArgv: ['--max-old-space-size=1024'] } },
  },
};

export default defineConfig(config);
