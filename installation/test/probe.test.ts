/**
 * The requests `scripts/probe.sh` makes.
 *
 * The probe runs with `curl` on PATH replaced by a script that writes down
 * its arguments and answers 200, so the probe's verdict is red and only the
 * requests are read.
 */

import { spawnSync } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const probe = new URL("../scripts/probe.sh", import.meta.url).pathname;

/** Each curl call the probe makes, as its URL and its other arguments. */
function requests(...args: string[]) {
  const scratch = mkdtempSync(join(tmpdir(), "probe-"));
  const bin = join(scratch, "bin");
  const log = join(scratch, "curl.log");
  mkdirSync(bin);
  writeFileSync(join(bin, "curl"), `#!/bin/sh\necho "$*" >> '${log}'\nprintf 200\n`);
  chmodSync(join(bin, "curl"), 0o755);
  try {
    spawnSync("bash", [probe, ...args], {
      encoding: "utf8",
      env: { ...process.env, PATH: `${bin}:${process.env.PATH}` },
    });
    return readFileSync(log, "utf8")
      .trimEnd()
      .split("\n")
      .map((line) => {
        const words = line.split(" ");
        const url = words.find((word) => /^https?:\/\//.test(word))!;
        return { url, options: words.filter((word) => word !== url) };
      });
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
}

describe("the probe", () => {
  const asked = requests("192.0.2.20", "box", "example.org", "control", "jmri");
  const local = asked.filter(({ url }) => new URL(url).hostname === "box.local");
  const others = asked.filter(({ url }) => new URL(url).hostname !== "box.local");

  it("asks for IPv4 at the .local name, where a Mac otherwise waits 5 s for an AAAA answer", () => {
    expect(local.map(({ url }) => url)).toContain("http://box.local:8081/mqtt");
    for (const { url, options } of local) expect(options, url).toContain("-4");
  });

  it("asks the address and the box name as before", () => {
    expect(others.map(({ url }) => url)).toEqual(
      expect.arrayContaining(["http://192.0.2.20/box", "https://control.example.org/box", "http://example.org:8083/box"]),
    );
    for (const { url, options } of others) expect(options, url).not.toContain("-4");
  });
});
