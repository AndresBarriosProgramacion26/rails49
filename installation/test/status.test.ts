/**
 * What the status page shows, asserted against `status()`, and the box's
 * release state, asserted against `releaseState()`: the docker CLI, the box's
 * files, the door's certificate, DNS and the disk are handed
 * in, so a test needs no daemon and no box. Each fact below is what the real
 * one answers on a box, written out.
 */

import { describe, expect, it, vi } from "vitest";

import { releaseState, status, type Io } from "../box/status.mjs";

const COMMIT = "1c3f69b0e5a3d2c1b4a5968778695a4b3c2d1e0f";
const RELEASED = "8f7e6d5c4b3a29180716253443526170819a0b1c";

/** One container as `docker inspect` writes it, the fields read here. */
function container(name: string, project: string, state = "running", revision = COMMIT, image = `sha256:${name}`) {
  return {
    Id: `${name}-id`,
    Name: `/${name}`,
    Image: image,
    State: { Status: state },
    Config: {
      Labels: {
        "com.docker.compose.project": project,
        "org.opencontainers.image.revision": revision,
      },
    },
  };
}

/** The installation and control, all running a local build of `COMMIT`. */
const CONTAINERS = [
  container("installation-door-1", "installation", "running", ""),
  container("installation-page-1", "installation"),
  container("installation-box-1", "installation"),
  container("tc49-store-1", "tc49"),
  container("tc49-broker-1", "tc49"),
];

const MANIFEST = {
  release: "2026.11.0",
  stacks: {
    installation: { commit: COMMIT, images: {} },
    control: { commit: RELEASED, images: {} },
    dccex: { commit: RELEASED, images: {} },
    "occupancy-service": { commit: RELEASED, images: {} },
  },
  stock: {},
  docker: { "ubuntu-24.04": "29.1.3", "ubuntu-24.04-arm": "29.1.3" },
};

const RECORD = [
  "2026-11-10T09:00:00Z  -  ->  2026.10.2  passed",
  "2026-11-11T09:00:00Z  2026.10.2  ->  2026.11.0  passed",
  "",
].join("\n");

/** A box with a box name that is well, on a release, with `facts` changed. */
function io(facts: Partial<Io> & { files?: Record<string, string>; containers?: object[] } = {}): Io {
  const containers = facts.containers ?? CONTAINERS;
  const files: Record<string, string> = {
    "/var/lib/rails49/deploys/installation": RECORD,
    "/var/lib/rails49/releases/2026.11.0/manifest.json": JSON.stringify(MANIFEST),
    "/var/lib/rails49/check.json": JSON.stringify({
      checked: "2026-11-12T08:00:00Z",
      succeeded: "2026-11-12T08:00:00Z",
      latest: "2026.11.0",
    }),
    ...facts.files,
  };
  return {
    docker: async (args) => {
      if (args[0] === "info") return JSON.stringify({ ServerVersion: "29.1.3", LoggingDriver: "local" });
      if (args[0] === "ps") return containers.map((_, i) => `id${i}\n`).join("");
      if (args[0] === "inspect") return JSON.stringify(containers);
      throw new Error(`docker ${args.join(" ")}`);
    },
    read: async (path) => files[path] ?? null,
    disk: async () => ({ free: 20e9, total: 64e9 }),
    address: async () => "192.168.1.20",
    certificate: async () => ({
      valid_from: "2026-11-01T00:00:00.000Z",
      valid_to: "2027-01-30T00:00:00.000Z",
      error: null,
    }),
    resolve: async () => ["192.168.1.20"],
    stats: async () => null,
    size: async () => null,
    starting: () => false,
    now: () => new Date("2026-11-12T10:00:00Z"),
    ...facts,
  };
}

const NAMED = { BOX_DOMAIN: "example.org", BOX_UIS: "control", hostname: "box" };
const PLAIN = { BOX_DOMAIN: "", BOX_UIS: "control", hostname: "box" };

describe("the stacks", () => {
  it("are the installation and one per declared label, each with its state and commit", async () => {
    const { stacks } = await status(NAMED, io({ files: { "/var/lib/rails49/deploys/installation": "" } }));
    expect(stacks).toEqual([
      { stack: "installation", state: "running", commit: COMMIT, local_build: true, memory: null, disk: null },
      { stack: "control", state: "running", commit: COMMIT, local_build: true, memory: null, disk: null },
    ]);
  });
});

describe("memory", () => {
  const MEMINFO = "MemTotal:        7812500 kB\nMemFree:          512000 kB\nMemAvailable:    5761719 kB\n";

  it("is how much the box uses of how much it has, from /proc/meminfo", async () => {
    const { memory } = await status(NAMED, io({ files: { "/proc/meminfo": MEMINFO } }));
    expect(memory).toEqual({ used: (7812500 - 5761719) * 1024, total: 7812500 * 1024 });
  });

  it("is none where /proc/meminfo cannot be read", async () => {
    expect((await status(NAMED, io())).memory).toBeNull();
  });

  it("is never a failure, however little is left", async () => {
    const low = "MemTotal:        7812500 kB\nMemAvailable:      10000 kB\n";
    expect((await status(NAMED, io({ files: { "/proc/meminfo": low } }))).failures).toEqual([]);
  });

  /** What the Engine API's one-shot stats say of a container's memory, by
   *  id: its usage and the inactive file cache in it, under cgroup v2. */
  const stats: Io["stats"] = async (id) =>
    ({
      "tc49-store-1-id": { memory_stats: { usage: 300e6, stats: { inactive_file: 100e6 } } },
      "tc49-broker-1-id": { memory_stats: { usage: 50e6, stats: { inactive_file: 0 } } },
      "installation-door-1-id": { memory_stats: { usage: 40e6, stats: { inactive_file: 10e6 } } },
      "installation-page-1-id": { memory_stats: { usage: 10e6, stats: { inactive_file: 0 } } },
    })[id] ?? null;

  it("is, for each stack, the sum of what its containers use, less their inactive file cache", async () => {
    const { stacks } = await status(NAMED, io({ stats }));
    expect(stacks.map((s) => [s.stack, s.memory])).toEqual([
      ["installation", 40e6],
      ["control", 250e6],
    ]);
  });

  it("is read under cgroup v1 too", async () => {
    const v1: Io["stats"] = async (id) =>
      id === "tc49-store-1-id" ? { memory_stats: { usage: 300e6, stats: { total_inactive_file: 100e6 } } } : null;
    const { stacks } = await status(NAMED, io({ stats: v1 }));
    expect(stacks[1]!.memory).toBe(200e6);
  });

  it("is none for a stack whose containers report no usage, as where the kernel's memory controller is off", async () => {
    const off: Io["stats"] = async () => ({ memory_stats: { stats: { inactive_file: 0 } } });
    const { stacks } = await status(NAMED, io({ stats: off }));
    expect(stacks.map((s) => s.memory)).toEqual([null, null]);
  });

  it("is asked of running containers only, and is none for a stack with none running", async () => {
    const asked: string[] = [];
    const containers = [...CONTAINERS.slice(0, 3), container("tc49-store-1", "tc49", "exited")];
    const { stacks } = await status(
      NAMED,
      io({ containers, stats: async (id) => (asked.push(id), stats(id)) }),
    );
    expect(asked.sort()).toEqual(["installation-box-1-id", "installation-door-1-id", "installation-page-1-id"]);
    expect(stacks[1]!.memory).toBeNull();
  });
});

describe("each stack's disk", () => {
  /** What the Engine API's container inspect says of each container's size:
   *  its root file system, the image's unpacked layers with the container's
   *  writable layer on top, and that writable layer. */
  const sizes: Record<string, { SizeRootFs: number; SizeRw: number }> = {
    "installation-door-1-id": { SizeRootFs: 180e6 + 1e3, SizeRw: 1e3 },
    "installation-page-1-id": { SizeRootFs: 25e6 + 2e3, SizeRw: 2e3 },
    "installation-box-1-id": { SizeRootFs: 160e6, SizeRw: 0 },
    "tc49-store-1-id": { SizeRootFs: 1.2e9 + 20e3, SizeRw: 20e3 },
    "tc49-broker-1-id": { SizeRootFs: 25e6 + 8e3, SizeRw: 8e3 },
  };
  const size: Io["size"] = async (id) => sizes[id] ?? null;
  const CONTAINERS = [
    container("installation-door-1", "installation", "running", "", "sha256:door"),
    container("installation-page-1", "installation", "running", COMMIT, "sha256:page"),
    container("installation-box-1", "installation", "running", COMMIT, "sha256:box"),
    container("tc49-store-1", "tc49", "running", COMMIT, "sha256:store"),
    container("tc49-broker-1", "tc49", "exited", COMMIT, "sha256:broker"),
  ];

  it("is the sum of the unpacked sizes of the images its containers run, running or not", async () => {
    const { stacks } = await status(NAMED, io({ containers: CONTAINERS, size }));
    expect(stacks.map((s) => [s.stack, s.disk])).toEqual([
      ["installation", 365e6],
      ["control", 1.225e9],
    ]);
  });

  it("counts an image two containers of a stack run once, and in each stack that runs it", async () => {
    const containers = [
      container("installation-door-1", "installation", "running", "", "sha256:page"),
      container("installation-page-1", "installation", "running", COMMIT, "sha256:page"),
      container("tc49-store-1", "tc49", "running", COMMIT, "sha256:page"),
    ];
    const page = { SizeRootFs: 25e6 + 2e3, SizeRw: 2e3 };
    const { stacks } = await status(NAMED, io({ containers, size: async () => page }));
    expect(stacks.map((s) => s.disk)).toEqual([25e6, 25e6]);
  });

  it("is none for a stack with no containers", async () => {
    const { stacks } = await status(NAMED, io({ containers: CONTAINERS.slice(0, 3), size }));
    expect(stacks[1]!.disk).toBeNull();
  });

  it("is none for a stack whose containers' sizes the Engine does not say", async () => {
    const { stacks } = await status(NAMED, io({ containers: CONTAINERS, size: async () => null }));
    expect(stacks.map((s) => s.disk)).toEqual([null, null]);
  });

  // #138: JMRI showed 0 MB. Its container ran an image Docker no longer had,
  // and image inspect said nothing of it.
  it("counts an image Docker no longer has, from the container that runs it", async () => {
    const containers = [...CONTAINERS.slice(0, 4), container("tc49-broker-1", "tc49", "running", COMMIT, "sha256:gone")];
    const { stacks } = await status(NAMED, io({ containers, size }));
    expect(stacks[1]!.disk).toBe(1.225e9);
  });
});

describe("a container gone between listing and inspecting it", () => {
  /** `docker ps` lists `id0` to `id5`; `docker inspect` answers as the CLI
   *  does, failing with a line for each id in `gone`. */
  const listing = (gone: string[]): Io["docker"] => async (args) => {
    const containers = [...CONTAINERS, container("dccex-dccex-1", "dccex")];
    if (args[0] === "info") return JSON.stringify({ ServerVersion: "29.1.3", LoggingDriver: "local" });
    if (args[0] === "ps") return containers.map((_, i) => `id${i}\n`).join("");
    if (args[0] !== "inspect") throw new Error(`docker ${args.join(" ")}`);
    const missing = args.slice(1).filter((id) => gone.includes(id));
    if (missing.length) throw new Error(missing.map((id) => `error: no such object: ${id}`).join("\n"));
    return JSON.stringify(containers.filter((_, i) => args.includes(`id${i}`)));
  };

  it("is left out, and the page shows the others", async () => {
    const env = { ...NAMED, BOX_UIS: "control dccex" };
    const { stacks, failures } = await status(env, io({ docker: listing(["id5"]) }));
    expect(stacks.map((s) => [s.stack, s.state])).toEqual([
      ["installation", "running"],
      ["control", "running"],
      ["dccex", "stopped"],
    ]);
    expect(failures).toEqual(["dccex is stopped."]);
  });

  it("is left out when several are gone", async () => {
    const env = { ...NAMED, BOX_UIS: "control dccex" };
    const { stacks, failures } = await status(env, io({ docker: listing(["id1", "id4"]) }));
    expect(stacks.map((s) => s.state)).toEqual(["running", "running", "running"]);
    expect(failures).toEqual([]);
  });

  it("does not hide another failure of docker inspect", async () => {
    const docker: Io["docker"] = async (args) => {
      if (args[0] === "ps") return "id0\n";
      throw new Error("Cannot connect to the Docker daemon at unix:///var/run/docker.sock.");
    };
    await expect(status(NAMED, io({ docker }))).rejects.toThrow("Cannot connect to the Docker daemon");
  });
});

describe("the release", () => {
  it("is the one the last update that passed moved the box to", async () => {
    expect((await status(NAMED, io())).release).toBe("2026.11.0");
    const failed = `${RECORD}2026-11-12T09:00:00Z  2026.11.0  ->  2026.11.1  failed\n`;
    const after = await status(NAMED, io({ files: { "/var/lib/rails49/deploys/installation": failed } }));
    expect(after.release).toBe("2026.11.0");
  });

  it("is none on a box never updated", async () => {
    const never = await status(NAMED, io({ files: { "/var/lib/rails49/deploys/installation": "" } }));
    expect(never.release).toBeNull();
  });
});

describe("a stack on a local build", () => {
  it("is one whose commit differs from the release's, named in a sentence", async () => {
    const { stacks, notes } = await status(NAMED, io());
    expect(stacks.map((s) => [s.stack, s.local_build])).toEqual([
      ["installation", false],
      ["control", true],
    ]);
    expect(notes).toEqual(["control runs a local build of `1c3f69b`, not release 2026.11.0."]);
  });

  it("is every stack on a box never updated", async () => {
    const { notes } = await status(NAMED, io({ files: { "/var/lib/rails49/deploys/installation": "" } }));
    expect(notes).toEqual([
      "installation runs a local build of `1c3f69b`.",
      "control runs a local build of `1c3f69b`.",
    ]);
  });

  it("says so when its image names no commit", async () => {
    const containers = [...CONTAINERS.slice(0, 3), container("tc49-store-1", "tc49", "running", "")];
    const { notes } = await status(NAMED, io({ containers }));
    expect(notes).toEqual(["control runs a local build with no commit named, not release 2026.11.0."]);
  });

  it("is never JMRI, which is built on the box and in no release", async () => {
    const containers = [...CONTAINERS, container("jmri-jmri-1", "jmri", "running", "")];
    const { stacks, notes } = await status({ ...NAMED, BOX_UIS: "control jmri" }, io({ containers }));
    expect(stacks.at(-1)).toEqual({ stack: "jmri", state: "running", commit: null, local_build: false, memory: null, disk: null });
    expect(notes).toHaveLength(1);
  });
});

describe("a stack that is not running", () => {
  it("is restarting when any of its containers is, and says so", async () => {
    const containers = [...CONTAINERS.slice(0, 4), container("tc49-broker-1", "tc49", "restarting")];
    const { stacks, failures } = await status(NAMED, io({ containers }));
    expect(stacks[1]!.state).toBe("restarting");
    expect(failures).toEqual(["control is restarting."]);
  });

  it("is stopped when a container has exited, or none is there", async () => {
    const exited = [...CONTAINERS.slice(0, 4), container("tc49-broker-1", "tc49", "exited")];
    expect((await status(NAMED, io({ containers: exited }))).failures).toEqual(["control is stopped."]);
    const missing = await status({ ...NAMED, BOX_UIS: "control dccex" }, io());
    expect(missing.stacks[2]).toEqual({ stack: "dccex", state: "stopped", commit: null, local_build: false, memory: null, disk: null });
    expect(missing.failures).toEqual(["dccex is stopped."]);
  });

  it("is never one the box does not declare", async () => {
    const { stacks } = await status({ ...NAMED, BOX_UIS: "" }, io());
    expect(stacks.map((s) => s.stack)).toEqual(["installation"]);
  });
});

describe("the box's release state", () => {
  /** What the files under /var/lib/rails49 are, read as `releaseState` reads them. */
  const reader = (files: Record<string, unknown>) => async (path: string) => {
    const file = files[path.replace("/var/lib/rails49/", "")];
    return file === undefined ? null : typeof file === "string" ? file : JSON.stringify(file);
  };

  /** The release state of a box whose files are these, `download` and
   *  `downloaded` read. */
  const state = async (files: Record<string, unknown>) => {
    const { runs, latest, available, newer, check, download, downloaded } = await releaseState(reader(files));
    return { runs, latest, available, newer, downloaded: await downloaded, check, download: await download };
  };

  it("is nothing on a box that runs no release and has not checked", async () => {
    expect(await state({})).toEqual({
      runs: null,
      latest: null,
      available: false,
      newer: false,
      downloaded: false,
      check: {},
      download: null,
    });
  });

  /** A box on release `runs`, or none, whose last check found `latest`, and
   *  whose `download.json` holds `download`, or none. */
  const on = (runs: string | null, latest: string | null, download?: object) =>
    state({
      "deploys/installation": runs ? `2026-11-11T09:00:00Z  -  ->  ${runs}  passed\n` : "",
      "check.json": { checked: "2026-11-12T08:00:00Z", succeeded: "2026-11-12T08:00:00Z", latest },
      ...(download && { "download.json": download }),
    });
  const DONE = { started: "2026-11-12T09:00:00.000Z", finished: "2026-11-12T09:30:00.000Z", downloaded: true, failure: null };

  it("has no newer release where the check found none", async () => {
    expect(await on("2026.11.0", null)).toMatchObject({ runs: "2026.11.0", latest: null, available: false, newer: false });
    expect(await on(null, null)).toMatchObject({ runs: null, latest: null, available: false, newer: false });
  });

  it("has none where the box runs the latest", async () => {
    expect(await on("2026.11.0", "2026.11.0")).toMatchObject({ available: false, newer: false });
  });

  it("has the latest available where the box runs an older release, or none", async () => {
    expect(await on("2026.11.0", "2026.11.1")).toMatchObject({ latest: "2026.11.1", available: true, newer: false });
    expect(await on(null, "2026.11.1")).toMatchObject({ runs: null, latest: "2026.11.1", available: true, newer: false });
  });

  it("says the box runs a newer release than the latest, as a pre-release once pre-releases go off (#88)", async () => {
    expect(await on("2026.11.6", "2026.11.5")).toMatchObject({ available: false, newer: true });
  });

  it("compares counts as numbers, not strings", async () => {
    expect(await on("2026.11.10", "2026.11.9")).toMatchObject({ available: false, newer: true });
    expect(await on("2026.11.9", "2026.11.10")).toMatchObject({ available: true, newer: false });
    expect(await on("2026.12.0", "2026.11.9")).toMatchObject({ available: false, newer: true });
  });

  it("has the latest downloaded only once download.json names it and has downloaded it", async () => {
    expect(await on("2026.11.0", "2026.11.1", { ...DONE, release: "2026.11.1" })).toMatchObject({ downloaded: true });
    expect(await on(null, "2026.11.1", { ...DONE, release: "2026.11.1" })).toMatchObject({ downloaded: true });
    const going = { ...DONE, release: "2026.11.1", finished: null, downloaded: false };
    expect(await on("2026.11.0", "2026.11.1", going)).toMatchObject({ downloaded: false });
    expect(await on("2026.11.0", "2026.11.1")).toMatchObject({ downloaded: false });
    expect(await on("2026.11.0", null, { ...DONE, release: "2026.11.1" })).toMatchObject({ downloaded: false });
  });

  it("has the latest not downloaded where its download failed", async () => {
    const failed = { ...DONE, release: "2026.11.1", downloaded: false, failure: "GitHub answered 502." };
    expect(await on("2026.11.0", "2026.11.1", failed)).toMatchObject({ available: true, downloaded: false });
  });

  it("reads download.json once, when download or downloaded is first asked for", async () => {
    const read = vi.fn(reader({ "check.json": { latest: "2026.11.1" }, "download.json": { ...DONE, release: "2026.11.1" } }));
    const asked = () => read.mock.calls.filter(([path]) => path.endsWith("download.json")).length;
    const answer = await releaseState(read);
    expect(answer.available).toBe(true);
    expect(asked()).toBe(0);
    expect(await answer.downloaded).toBe(true);
    expect(await answer.download).toMatchObject({ release: "2026.11.1" });
    expect(asked()).toBe(1);
  });

  it("throws only where download or downloaded is asked for, where download.json is half written", async () => {
    const answer = await releaseState(reader({ "check.json": { latest: "2026.11.1" }, "download.json": '{"release": "2026' }));
    expect(answer.available).toBe(true);
    await expect(answer.downloaded).rejects.toThrow(SyntaxError);
  });

  it("has it not downloaded where another release is, older or a newer pre-release (#126)", async () => {
    for (const release of ["2026.11.0", "2026.11.3"]) {
      expect(await on("2026.11.1", "2026.11.2", { ...DONE, release }), release).toMatchObject({
        available: true,
        downloaded: false,
      });
    }
  });

  it("carries check.json and download.json as they are", async () => {
    const download = { ...DONE, release: "2026.11.1", disk: null, bytes: null };
    expect(await on("2026.11.0", "2026.11.1", download)).toMatchObject({
      check: { checked: "2026-11-12T08:00:00Z", succeeded: "2026-11-12T08:00:00Z", latest: "2026.11.1" },
      download,
    });
  });
});

describe("the check for a new release", () => {
  const checked = (state: object) => io({ files: { "/var/lib/rails49/check.json": JSON.stringify(state) } });

  it("offers a release newer than the one the box runs, and says it is downloaded, with when it last checked", async () => {
    const { update, failures } = await status(
      NAMED,
      io({
        files: {
          "/var/lib/rails49/check.json": JSON.stringify({ checked: "2026-11-12T08:00:00Z", succeeded: "2026-11-12T08:00:00Z", latest: "2026.11.1" }),
          "/var/lib/rails49/download.json": JSON.stringify({ release: "2026.11.1", finished: "2026-11-12T09:00:00Z", downloaded: true }),
        },
      }),
    );
    expect(update).toEqual({
      latest: "2026.11.1",
      prerelease: false,
      prereleases: false,
      download: true,
      available: true,
      newer: false,
      checked: "2026-11-12T08:00:00Z",
      succeeded: "2026-11-12T08:00:00Z",
      could_not_check: false,
      downloaded: true,
    });
    expect(failures).toEqual([]);
  });

  it("says whether box.env offers pre-releases, and whether the latest is one", async () => {
    const offered = (text: string, prerelease: boolean) =>
      io({
        files: {
          "/etc/rails49/box.env": text,
          "/var/lib/rails49/check.json": JSON.stringify({
            checked: "2026-11-12T08:00:00Z",
            succeeded: "2026-11-12T08:00:00Z",
            latest: "2026.11.1",
            prerelease,
          }),
        },
      });
    expect((await status(NAMED, offered("BOX_DOMAIN=\nBOX_PRERELEASES=yes\n", true))).update).toMatchObject({
      latest: "2026.11.1",
      prerelease: true,
      prereleases: true,
      available: true,
    });
    for (const text of ["BOX_DOMAIN=\n", "BOX_PRERELEASES=no\n", 'BOX_PRERELEASES=""\n']) {
      expect((await status(NAMED, offered(text, false))).update, text).toMatchObject({ prerelease: false, prereleases: false });
    }
  });

  it("says whether box.env has the box download a release by itself, which a missing line does (#141)", async () => {
    const declared = (text: string) => io({ files: { "/etc/rails49/box.env": text } });
    for (const text of ["BOX_DOMAIN=\n", "BOX_DOWNLOAD=yes\n"]) {
      expect((await status(NAMED, declared(text))).update.download, text).toBe(true);
    }
    expect((await status(NAMED, declared("BOX_DOMAIN=\nBOX_DOWNLOAD=no\n"))).update.download).toBe(false);
  });

  it("says it could not check, and when the last check succeeded", async () => {
    const { update, failures } = await status(
      NAMED,
      checked({ checked: "2026-11-12T09:00:00Z", succeeded: "2026-11-11T08:00:00Z", latest: "2026.11.0" }),
    );
    expect(update.could_not_check).toBe(true);
    expect(failures).toEqual([
      "Could not check for a new release. The last check that succeeded was at 2026-11-11 08:00 UTC.",
    ]);
  });

  it("says it could not check when none has ever succeeded", async () => {
    const { update, failures } = await status(NAMED, checked({ checked: "2026-11-12T09:00:00Z", succeeded: null, latest: null }));
    expect(update).toMatchObject({ could_not_check: true, available: false, newer: false });
    expect(failures).toEqual(["Could not check for a new release. No check has succeeded yet."]);
  });

  it("says nothing before the first check", async () => {
    const { update, failures } = await status(NAMED, io({ files: { "/var/lib/rails49/check.json": "" } }));
    expect(update).toEqual({
      latest: null,
      prerelease: false,
      prereleases: false,
      download: true,
      available: false,
      newer: false,
      checked: null,
      succeeded: null,
      could_not_check: false,
      downloaded: false,
    });
    expect(failures).toEqual([]);
  });
});

describe("the disk", () => {
  it("is how much is free of how much", async () => {
    expect((await status(NAMED, io())).disk).toEqual({ free: 20e9, total: 64e9 });
  });

  it("is a failure under a tenth free", async () => {
    const { failures } = await status(NAMED, io({ disk: async () => ({ free: 3.2e9, total: 64e9 }) }));
    expect(failures).toEqual(["The disk has 3.2 GB free of 64.0 GB."]);
  });
});

describe("the box's address", () => {
  it("is the one it has on its LAN", async () => {
    expect((await status(PLAIN, io())).address).toBe("192.168.1.20");
  });

  it("is a failure when the box has none", async () => {
    const { address, failures } = await status(PLAIN, io({ address: async () => null }));
    expect(address).toBeNull();
    expect(failures).toEqual(["This box has no address on a network."]);
  });
});

describe("Docker", () => {
  it("is its Engine version against the ones the release was tested on, and its log driver", async () => {
    expect((await status(NAMED, io())).docker).toEqual({
      version: "29.1.3",
      tested: ["29.1.3"],
      log_driver: "local",
    });
  });

  it("is a failure on a major version the release was not tested on", async () => {
    const docker = async (args: string[]) =>
      args[0] === "info"
        ? JSON.stringify({ ServerVersion: "27.5.1", LoggingDriver: "local" })
        : io().docker(args);
    const { failures } = await status(NAMED, io({ docker }));
    expect(failures).toEqual(["Docker Engine 27.5.1 is not the major version release 2026.11.0 was tested on, 29.1.3."]);
  });

  it("is compared with nothing on a box never updated", async () => {
    const { docker } = await status(NAMED, io({ files: { "/var/lib/rails49/deploys/installation": "" } }));
    expect(docker.tested).toEqual([]);
  });

  it("says when the log driver is not local", async () => {
    const docker = async (args: string[]) =>
      args[0] === "info"
        ? JSON.stringify({ ServerVersion: "29.1.3", LoggingDriver: "json-file" })
        : io().docker(args);
    const { failures } = await status(NAMED, io({ docker }));
    expect(failures).toEqual([
      'Docker\'s log driver is json-file, not local. Set "log-driver": "local" in /etc/docker/daemon.json and restart Docker.',
    ]);
  });
});

describe("the certificate", () => {
  it("is its expiry, read from the door, on a box with a box name", async () => {
    const { certificate, failures } = await status(NAMED, io());
    expect(certificate).toEqual({ expires: "2027-01-30T00:00:00.000Z", valid: true });
    expect(failures).toEqual([]);
  });

  it("is none on a box with no certificate, which asks the door nothing", async () => {
    const certificate = async () => {
      throw new Error("asked");
    };
    expect((await status(PLAIN, io({ certificate }))).certificate).toBeNull();
  });

  it("is a failure when the door presents one that is not valid for the name", async () => {
    const certificate = async () => ({
      valid_from: "2026-11-01T00:00:00.000Z",
      valid_to: "2027-11-01T00:00:00.000Z",
      error: "Hostname/IP does not match certificate's altnames",
    });
    const status_ = await status(NAMED, io({ certificate }));
    expect(status_.certificate).toEqual({ expires: "2027-11-01T00:00:00.000Z", valid: false });
    expect(status_.failures).toEqual([
      "The certificate the door presents for example.org is not valid: Hostname/IP does not match certificate's altnames.",
    ]);
  });

  it("is a failure under a quarter of its life left, when it was not renewed at a third", async () => {
    // A 90-day certificate is renewed with 30 days left; with 20 left it was not.
    const certificate = async () => ({
      valid_from: "2026-09-03T00:00:00.000Z",
      valid_to: "2026-12-02T00:00:00.000Z",
      error: null,
    });
    const { failures } = await status(NAMED, io({ certificate }));
    expect(failures).toEqual(["The certificate for example.org expires on 2026-12-02 and has not been renewed."]);
  });

  it("is a failure when the door cannot be reached", async () => {
    const certificate = async () => {
      throw new Error("connect ECONNREFUSED 172.18.0.2:443");
    };
    const status_ = await status(NAMED, io({ certificate }));
    expect(status_.certificate).toBeNull();
    expect(status_.failures).toEqual([
      "Could not read the certificate the door presents for example.org: connect ECONNREFUSED 172.18.0.2:443.",
    ]);
  });
});

describe("the box name", () => {
  it("resolves to this box", async () => {
    expect((await status(NAMED, io())).resolves).toEqual({ addresses: ["192.168.1.20"], to_this_box: true });
  });

  it("is not asked about on a box with no certificate", async () => {
    expect((await status(PLAIN, io())).resolves).toBeNull();
  });

  it("is a failure when it resolves to another address", async () => {
    const { resolves, failures } = await status(NAMED, io({ resolve: async () => ["192.168.1.30"] }));
    expect(resolves).toEqual({ addresses: ["192.168.1.30"], to_this_box: false });
    expect(failures).toEqual(["example.org resolves to 192.168.1.30, not to this box at 192.168.1.20."]);
  });

  it("is a failure when it does not resolve", async () => {
    const resolve = async () => {
      throw Object.assign(new Error("getaddrinfo ENOTFOUND example.org"), { code: "ENOTFOUND" });
    };
    const { resolves, failures } = await status(NAMED, io({ resolve }));
    expect(resolves).toEqual({ addresses: [], to_this_box: false });
    expect(failures).toEqual(["example.org does not resolve: getaddrinfo ENOTFOUND example.org."]);
  });
});

describe("the box", () => {
  it("is named by its box name, or its hostname on a box with no certificate", async () => {
    expect((await status(NAMED, io())).name).toBe("example.org");
    expect((await status(PLAIN, io())).name).toBe("box");
  });
});

describe("updating and going back", () => {
  const PROGRESS = "/var/lib/rails49/update.json";
  const progress = (fields: object) =>
    JSON.stringify({
      action: "update",
      from: "2026.11.0",
      to: "2026.11.1",
      started: "2026-11-12T09:58:00.000Z",
      step: "Starting control.",
      finished: null,
      passed: null,
      failure: null,
      ...fields,
    });
  const UPDATER = { ...container("rails49-update", ""), Config: { Labels: {} } };

  it("is nothing on a box never updated", async () => {
    const box = await status(NAMED, io({ files: { "/var/lib/rails49/deploys/installation": "" } }));
    expect(box.updating).toBeNull();
    expect(box.back).toBeNull();
  });

  it("offers going back to the release the box ran before the last update", async () => {
    expect((await status(NAMED, io())).back).toBe("2026.10.2");
  });

  it("offers going back after an update that failed, to the release it left", async () => {
    const failed = `${RECORD}2026-11-12T09:00:00Z  2026.11.0  ->  2026.11.1  failed\n`;
    const box = await status(NAMED, io({ files: { "/var/lib/rails49/deploys/installation": failed } }));
    expect(box.back).toBe("2026.11.0");
  });

  it("offers no going back after going back, which would move the box forward", async () => {
    const back = `${RECORD}2026-11-12T09:00:00Z  2026.11.0  ->  2026.10.2  passed\n`;
    const box = await status(NAMED, io({ files: { "/var/lib/rails49/deploys/installation": back } }));
    expect(box.back).toBeNull();
  });

  it("is the step one that runs is at, while its container runs", async () => {
    const box = await status(
      NAMED,
      io({ files: { [PROGRESS]: progress({}) }, containers: [...CONTAINERS, UPDATER] }),
    );
    expect(box.updating).toMatchObject({ action: "update", to: "2026.11.1", step: "Starting control.", running: true });
    expect(box.failures).toEqual([]);
  });

  it("carries the image it pulls, and how far it has got", async () => {
    const pull = { image: "ghcr.io/rails49/control:x@sha256:1", index: 4, count: 10, current: 1.2e9, total: 2.3e9 };
    const pulling = progress({ step: "Pulling control's images.", pull });
    const box = await status(NAMED, io({ files: { [PROGRESS]: pulling }, containers: [...CONTAINERS, UPDATER] }));
    expect(box.updating).toMatchObject({ step: "Pulling control's images.", pull, running: true });
  });

  it("says in a sentence why the last one failed", async () => {
    const failure = "Could not pull control's images for release 2026.11.1: manifest unknown.";
    const finished = progress({ finished: "2026-11-12T09:59:00.000Z", passed: false, failure, step: "Failed." });
    const box = await status(NAMED, io({ files: { [PROGRESS]: finished } }));
    expect(box.updating).toMatchObject({ passed: false, running: false });
    expect(box.failures).toEqual([failure]);
  });

  it("says when one stopped before it finished", async () => {
    const stopped = { ...UPDATER, State: { Status: "exited" } };
    const box = await status(NAMED, io({ files: { [PROGRESS]: progress({}) }, containers: [...CONTAINERS, stopped] }));
    expect(box.failures).toEqual([
      "The update to 2026.11.1 stopped before it finished, at: Starting control. Its log is in the log bundle.",
    ]);
    const applying = progress({ action: "apply", from: "2026.11.0", to: "2026.11.0", step: "Stopping dccex." });
    const applied = await status(NAMED, io({ files: { [PROGRESS]: applying }, containers: [...CONTAINERS, stopped] }));
    expect(applied.failures).toEqual([
      "Applying the setup at 2026.11.0 stopped before it finished, at: Stopping dccex. Its log is in the log bundle.",
    ]);
  });
});

describe("downloading a release", () => {
  const DOWNLOADING = "/var/lib/rails49/download.json";
  const download = {
    release: "2026.11.1",
    started: "2026-11-12T09:58:00.000Z",
    finished: null,
    downloaded: false,
    failure: null,
    disk: null,
    bytes: { current: 300e6, total: 1.6e9 },
  };
  const DOWNLOADER = { ...container("rails49-download", ""), Config: { Labels: {} } };

  it("is nothing on a box that has downloaded none", async () => {
    expect((await status(NAMED, io())).download).toBeNull();
  });

  it("is what download.json says, and whether its container runs", async () => {
    const files = { [DOWNLOADING]: JSON.stringify(download) };
    expect((await status(NAMED, io({ files, containers: [...CONTAINERS, DOWNLOADER] }))).download).toEqual({
      ...download,
      running: true,
    });
    expect((await status(NAMED, io({ files }))).download).toMatchObject({ running: false });
  });

  // #132: from the moment box starts it, through the pull of its box image.
  it("runs while box starts it, before its container does", async () => {
    const files = { [DOWNLOADING]: JSON.stringify({ ...download, bytes: null }) };
    expect((await status(NAMED, io({ files, starting: () => true }))).download).toMatchObject({ running: true });
  });

  it("does not run where box is not starting it and its container does not run, though it has not finished", async () => {
    const files = { [DOWNLOADING]: JSON.stringify(download) };
    expect((await status(NAMED, io({ files, starting: () => false }))).download).toMatchObject({ running: false });
  });

  it("is what download.json says once the containers are inspected, so a download that ends meanwhile is downloaded", async () => {
    const files: Record<string, string> = {
      "/var/lib/rails49/check.json": JSON.stringify({ checked: "2026-11-12T08:00:00Z", succeeded: "2026-11-12T08:00:00Z", latest: "2026.11.1" }),
      [DOWNLOADING]: JSON.stringify(download),
    };
    const box = io();
    const inspect = box.docker;
    box.docker = async (args) => {
      if (args[0] === "inspect") files[DOWNLOADING] = JSON.stringify({ ...download, finished: "2026-11-12T09:59:00.000Z", downloaded: true });
      return inspect(args);
    };
    const read = box.read;
    box.read = async (path) => files[path] ?? read(path);
    const { update, download: downloading } = await status(NAMED, box);
    expect(update.downloaded).toBe(true);
    expect(downloading).toMatchObject({ finished: "2026-11-12T09:59:00.000Z", downloaded: true, running: false });
  });

  it("is no failure of the box's, nor is a download that failed", async () => {
    const failed = { ...download, finished: "2026-11-12T09:59:00.000Z", failure: "GitHub answered 502." };
    const box = await status(NAMED, io({ files: { [DOWNLOADING]: JSON.stringify(failed) } }));
    expect(box.failures).toEqual([]);
    expect(box.updating).toBeNull();
  });
});
