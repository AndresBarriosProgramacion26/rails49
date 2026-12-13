import { fileURLToPath } from "node:url";

import { viteStaticCopy } from "vite-plugin-static-copy";
import { defineConfig } from "vitest/config";

// The store's HTTP face runs separately (`uv run tc49 serve`), so the dev
// server proxies to it and the app talks to its own origin.
//
// One entry, `index.html`, and vite finds it without being told: the app is
// one page with a view in its hash (ADR-0038).
const STORE = "http://127.0.0.1:8765";

// The photo route is a photo camera's and the store never answers it: the
// responder is not code of this repository, and on a box its own stack claims
// `/camera` with a door label of its own. Here it is a second port on
// loopback, so the page fetches `/camera/snapshot` on its own origin either
// way (docs/SYSTEM.md, docs/DEPLOY.md, #629).
const CAMERA = "http://127.0.0.1:8766";

// The camera car's picture is the camera app's, `python -m tc49.camera`, on
// its own port as on a box it is its own container (docs/DEPLOY.md, #851).
const PICTURE = "http://127.0.0.1:8767";

export default defineConfig({
  // Shoelace's icons and the rest of its assets, served from the app's own
  // origin at `/shoelace` (`src/main.ts`), so nothing is fetched from a CDN.
  plugins: [
    viteStaticCopy({
      targets: [{ src: "node_modules/@shoelace-style/shoelace/dist/assets", dest: "shoelace" }],
    }),
  ],
  server: {
    // A second `pnpm dev` must fail rather than move to the next free port:
    // the tab already open on 5173 keeps fetching its own origin, and when the
    // first server goes away every call there dies as `Failed to fetch`.
    strictPort: true,
    // Every interface, not just loopback: a browser on the LAN has exactly
    // one way to a UI under development and this is it, and it reaches this
    // host by address (../scripts/dev.sh). An address and `localhost` are
    // what vite allows without being told, and a development machine is
    // reached at one or the other, so there is no host to allow here
    // (https://github.com/rails49/.github/blob/main/docs/adr/0011-a-development-machine-runs-the-installation-or-is-reached-at-localhost.md).
    host: true,
    // `changeOrigin: false` on every store route, which the string shorthand
    // does not give: vite turns `"/x": "http://…"` into `changeOrigin: true`
    // and rewrites `Host` to the target, so the store saw the page's origin
    // against its own address and refused every write (#351). The door in
    // front of a box passes the host header through, so this is what makes
    // development behave the way deployment does.
    proxy: {
      "/backup": { target: STORE, changeOrigin: false },
      "/drawings": { target: STORE, changeOrigin: false },
      "/review": { target: STORE, changeOrigin: false },
      "/layouts": { target: STORE, changeOrigin: false },
      "/rosters": { target: STORE, changeOrigin: false },
      "/catalogue": { target: STORE, changeOrigin: false },
      "/decoders": { target: STORE, changeOrigin: false },
      "/railroads": { target: STORE, changeOrigin: false },
      "/timetables": { target: STORE, changeOrigin: false },
      // Not the store, and `changeOrigin: false` all the same: the door in
      // front of a box passes the host header through for this prefix as for
      // the others, so development behaves the way deployment does.
      "/camera": { target: CAMERA, changeOrigin: false },
      "/picture": { target: PICTURE, changeOrigin: false },
      // The broker's WebSocket listener under a path of the app's own origin,
      // which is what lets the panel build one URL whether TLS is terminated
      // in front of it or not. The door in front of a box strips the same
      // prefix (docs/DEPLOY.md).
      "/mqtt": {
        target: "ws://127.0.0.1:9001",
        ws: true,
        rewrite: (path) => path.replace(/^\/mqtt/, ""),
      },
    },
  },
  test: {
    include: ["test/**/*.test.ts"],
    setupFiles: ["test/setup.ts"],
    // The broker stands where MQTT.js does. The run view is a client of a
    // broker (ADR-0059, decision 4), so what a DOM suite has to drive is the
    // broker's side — a connection that lands, retained rows answering a
    // subscription, and what the page published back — and that is
    // `test/support/broker.ts`. The library itself is not this repo's to
    // test, and the surface the view asks of it is five calls wide.
    alias: {
      mqtt: fileURLToPath(new URL("./test/support/broker.ts", import.meta.url)),
    },
    // Six times vitest's default, and for every suite rather than the three
    // that happened to lose a race (#157). A gate run once took 979s and the
    // suites that timed out were not special — the load was — so pinning a
    // number on those three leaves the next one exposed. A green run is
    // unaffected, the whole suite finishing in seconds, and the only cost is
    // a slower report on a genuine hang. What is bought is that an unattended
    // gate cannot go red for a reason indistinguishable from a regression.
    testTimeout: 30000,
  },
});
