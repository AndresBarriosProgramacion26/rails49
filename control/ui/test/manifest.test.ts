/**
 * The page added to a Home Screen opens full screen (#1484).
 *
 * A phone held to the throttle by Guided Access shows only this app when its
 * Home Screen icon opens without the browser's address bar. iOS 18 does that
 * only for a page that links a manifest asking for `standalone`. The manifest
 * names no `start_url`, so the icon opens the URL that was showing when it was
 * added, with the view in its hash.
 */

import { readFileSync } from "node:fs";

import { describe, expect, it } from "vitest";

const UI = new URL("../", import.meta.url);

describe("the web app manifest", () => {
  const page = readFileSync(new URL("index.html", UI), "utf8");
  const href = /<link rel="manifest" href="\/([^"]+)"/.exec(page)?.[1];

  it("is linked from the page", () => {
    expect(href).toBeDefined();
  });

  /** vite copies `public/` to the root of the build as it is. */
  const manifest = JSON.parse(
    readFileSync(new URL(`public/${href}`, UI), "utf8"),
  ) as Record<string, unknown>;

  it("opens the page without the browser's address bar", () => {
    expect(manifest["display"]).toBe("standalone");
  });

  it("names the app", () => {
    expect(manifest["name"]).toBe("tc49");
    expect(manifest["short_name"]).toBe("tc49");
  });

  it("opens the view the icon was added from", () => {
    expect(manifest).not.toHaveProperty("start_url");
  });
});
