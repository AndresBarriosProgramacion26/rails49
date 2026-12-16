// What the status page shows (#65 decision 16), gathered from the docker CLI,
// the Engine API's container stats and container inspect, the box's files under /var/lib/rails49
// and /proc/meminfo, the disk, the door's certificate and DNS. Each of those
// is handed in as `io`, so this reads nothing itself.
// A failure is said in a sentence in `failures`, and a stack on a local build
// in `notes` (decision 13).

/**
 * @typedef {{
 *   docker: (args: string[]) => Promise<string>,
 *   read: (path: string) => Promise<string | null>,
 *   disk: () => Promise<{ free: number, total: number }>,
 *   address: () => Promise<string | null>,
 *   certificate: (name: string) => Promise<{ valid_from: string, valid_to: string, error: string | null }>,
 *   resolve: (name: string) => Promise<string[]>,
 *   stats: (id: string) => Promise<Stats | null>,
 *   size: (id: string) => Promise<{ SizeRootFs: number, SizeRw: number } | null>,
 *   starting: () => boolean,
 *   now: () => Date,
 * }} Io
 *
 * `docker` is the CLI's stdout. `read` is a file's text, or null where there
 * is none. `address` is the box's address on its LAN. `certificate` is what
 * the door presents for a name, with `error` saying why it is not valid.
 * `resolve` is the addresses a name resolves to, and throws where it does not.
 * `stats` is what the Engine API's one-shot stats say of a container, or null
 * where it says nothing. `size` is what the Engine API's container inspect
 * says of a container's size: `SizeRootFs`, its image's unpacked layers and
 * its writable layer, and `SizeRw`, the writable layer alone. Null where it
 * says nothing.
 * `starting` is whether `box` is starting `rails49-download`, as its box
 * image pulls (#132).
 */

/**
 * A container's stats, the fields read here: the memory it uses, of which
 * the inactive file cache, `inactive_file` under cgroup v2 and
 * `total_inactive_file` under v1, can be reclaimed.
 *
 * @typedef {{ memory_stats: { usage?: number, stats?: { inactive_file?: number, total_inactive_file?: number } } }} Stats
 */

/**
 * @typedef {{ BOX_DOMAIN: string, BOX_UIS: string, hostname: string }} Env
 */

/**
 * One container as `docker inspect` writes it, the fields read here and in
 * the update.
 *
 * @typedef {{ Id: string, Name: string, Image: string, State: { Status: string, StartedAt: string }, Config: { Labels: Record<string, string> | null } }} Container
 */

/** Each stack the box can run: the label in `BOX_UIS` that declares it, its
 *  name in a release's manifest, its compose project, its compose files in
 *  the release's box files, the one more it is started with on a box with a
 *  box name, and its settings beside `box.env` (decision 14).
 *  The installation always runs. In the order the stacks are brought up
 *  (decision 8). JMRI is the installation's, and reads control's settings.
 *
 *  `https` holds the routers that need a box name: on `websecure`, with the
 *  `le` resolver, or with `BOX_DOMAIN` in a rule. A box with no certificate
 *  has neither, and the door logs an error for each such router at every
 *  start (#92).
 *
 *  @type {{ label: string | null, stack: string, project: string, files: string[], https: string | null, env: string | null }[]} */
export const STACKS = [
  {
    label: null,
    stack: "installation",
    project: "installation",
    files: ["installation/compose.yaml"],
    https: "installation/compose.https.yaml",
    env: null,
  },
  {
    label: "control",
    stack: "control",
    project: "tc49",
    files: ["control/compose.yaml"],
    https: "control/compose.https.yaml",
    env: "control.env",
  },
  {
    label: "dccex",
    stack: "dccex",
    project: "dccex",
    files: ["dccex/compose.yaml", "dccex/compose.box.yaml"],
    https: "dccex/compose.https.yaml",
    env: "dccex.env",
  },
  {
    label: "jmri",
    stack: "jmri",
    project: "jmri",
    files: ["installation/jmri/compose.yaml"],
    https: "installation/jmri/compose.https.yaml",
    env: "control.env",
  },
  {
    label: "occupancy",
    stack: "occupancy-service",
    project: "occupancy",
    files: ["occupancy-service/compose.yaml"],
    https: "occupancy-service/compose.https.yaml",
    env: "occupancy.env",
  },
];

export const BOX = "/etc/rails49/box.env";
export const DEPLOYS = "/var/lib/rails49/deploys";
export const RECORD = `${DEPLOYS}/installation`;
export const CHECK = "/var/lib/rails49/check.json";
export const RELEASES = "/var/lib/rails49/releases";
/** What the update or going back that ran last is doing, or did. */
export const PROGRESS = "/var/lib/rails49/update.json";
/** What downloading the newest release is doing, or did (#121). */
export const DOWNLOADING = "/var/lib/rails49/download.json";

/** @param {string} release */
export const manifestPath = (release) => `${RELEASES}/${release}/manifest.json`;

/** The stacks `BOX_UIS` declares, the installation first.
 *  @param {string} uis */
export function declared(uis) {
  const labels = uis.split(/\s+/);
  return STACKS.filter(({ label }) => label === null || labels.includes(label));
}

/**
 * The release the box runs: the one the last update or going back that
 * passed moved it to, from the record (decision 11). Null on a box never
 * updated.
 *
 * @param {(path: string) => Promise<string | null>} read
 */
export async function currentRelease(read) {
  const record = (await read(RECORD)) ?? "";
  const passed = [...record.matchAll(/->\s+(\S+)\s+passed\s*$/gm)];
  return passed.at(-1)?.[1] ?? null;
}

/**
 * The release going back returns to: the one the box ran before the last
 * line of the record. Null on a box never updated, and after a line that
 * passed and moved the box to the same release or an older one, which was
 * going back: there is one step back.
 *
 * @param {(path: string) => Promise<string | null>} read
 */
export async function backTo(read) {
  const record = (await read(RECORD)) ?? "";
  const last = [...record.matchAll(/^\S+\s+(\S+)\s+->\s+(\S+)\s+(passed|failed)\s*$/gm)].at(-1);
  if (!last) return null;
  const [, from = "-", to = "-", result] = last;
  if (from === "-" || (result === "passed" && !older(from, to))) return null;
  return from;
}

/**
 * Whether `box.env` sets `BOX_PRERELEASES=yes`, with which the check takes
 * the newest release, pre-releases included (#105).
 *
 * @param {(path: string) => Promise<string | null>} read
 */
export async function prereleases(read) {
  return setting((await read(BOX)) ?? "", "BOX_PRERELEASES") === "yes";
}

/**
 * Whether the box downloads a newer release after every check, not only after
 * a press of "Check for update": unless `box.env` sets `BOX_DOWNLOAD=no`
 * (#141).
 *
 * @param {(path: string) => Promise<string | null>} read
 */
export async function downloads(read) {
  return setting((await read(BOX)) ?? "", "BOX_DOWNLOAD") !== "no";
}

/**
 * The value the env file's text sets `key` to, without its quotes, or null
 * where it sets none.
 *
 * @param {string} text @param {string} key
 */
export function setting(text, key) {
  const value = text.match(new RegExp(`^${key}=(.*)$`, "m"))?.[1]?.trim();
  return value === undefined ? null : value.replace(/^(["'])(.*)\1$/, "$2");
}

/** Whether release `a` is older than release `b`, by year, month and count.
 *  @param {string} a @param {string} b */
export function older(a, b) {
  const [x, y] = [a, b].map((release) => release.split(".").map(Number));
  const i = x.findIndex((part, j) => part !== y[j]);
  return i !== -1 && x[i] < y[i];
}

/**
 * Whether the check's latest release is downloaded: `download`, what
 * `DOWNLOADING` holds, names it and has downloaded it (#126).
 *
 * @param {string | null | undefined} latest
 * @param {{ release?: string, downloaded?: boolean } | null | undefined} download
 * @returns {boolean}
 */
function isDownloaded(latest, download) {
  return Boolean(latest) && download?.release === latest && download?.downloaded === true;
}

/**
 * What the box's files say of its release: `runs`, the release the box runs,
 * or null; `latest`, the latest release the last check found, or null;
 * `available`, there is a latest and the box runs none or an older one;
 * `newer`, the box runs a release newer than the latest; and `check`, what
 * `CHECK` holds, `{}` where there is none. These are read from `RECORD` and
 * `CHECK` when it is called.
 *
 * `download`, what `DOWNLOADING` holds or null, and `downloaded`, whether
 * the latest is downloaded, are promises. `DOWNLOADING` is read once, when
 * the first of the two is asked for, and they reject where it does not parse.
 *
 * @param {(path: string) => Promise<string | null>} read
 */
export async function releaseState(read) {
  const runs = await currentRelease(read);
  /** @type {{ checked?: string | null, succeeded?: string | null, latest?: string | null, prerelease?: boolean }} */
  const check = parse(await read(CHECK)) ?? {};
  const latest = check.latest ?? null;
  /** @type {Promise<import("./download.mjs").Download | null> | undefined} */
  let file;
  /** @returns {Promise<import("./download.mjs").Download | null>} */
  const downloading = () => (file ??= read(DOWNLOADING).then(parse));
  return {
    runs,
    latest,
    available: latest !== null && (runs === null || older(runs, latest)),
    newer: latest !== null && runs !== null && older(latest, runs),
    check,
    get download() {
      return downloading();
    },
    get downloaded() {
      return downloading().then((download) => isDownloaded(latest, download));
    },
  };
}

/**
 * Every container on the box, as `docker inspect` writes it. One that goes
 * between `docker ps` and `docker inspect`, as when an update recreates the
 * stacks, is left out: the CLI then says "no such object" for it, writes
 * nothing for the rest and exits 1, so the ones still there are inspected
 * again. Any other failure throws (#97).
 *
 * @param {(args: string[]) => Promise<string>} docker
 * @returns {Promise<Container[]>}
 */
export async function inspected(docker) {
  let ids = (await docker(["ps", "-aq"])).split("\n").filter(Boolean);
  while (ids.length) {
    try {
      return JSON.parse(await docker(["inspect", ...ids]));
    } catch (error) {
      const lines = message(error).split("\n").filter((line) => line.trim());
      const gone = lines.map((line) => line.match(/no such object:\s*(\S+)/i)?.[1]);
      const left = ids.filter((id) => !gone.includes(id));
      if (!lines.length || gone.some((id) => id === undefined) || left.length === ids.length) throw error;
      ids = left;
    }
  }
  return [];
}

/**
 * What `GET /box/status` answers, but for the setup form.
 *
 * @param {Env} env
 * @param {Io} io
 * @returns {Promise<Omit<import("../status-page/src/status.ts").Status, "setup">>}
 */
export async function status(env, io) {
  /** @type {string[]} */
  const failures = [];
  /** @type {string[]} */
  const notes = [];

  const found = await releaseState(io.read);
  const { runs: release, latest, available, newer, check } = found;
  const manifest = release === null ? null : parse(await io.read(manifestPath(release)));

  // Before the containers, so a start that ends between the two still reads
  // as running (#132).
  const starting = io.starting();
  const containers = await inspected(io.docker);
  containers.sort((a, b) => a.Name.localeCompare(b.Name));
  // Each image's unpacked size, from one container that runs it, so it holds
  // when Docker no longer has the image (#138). Asked once however many
  // stacks run it. None where the Engine does not say.
  /** @type {Map<string, Promise<number | null>>} */
  const sizes = new Map();
  const size = (/** @type {Container} */ c) => {
    if (!sizes.has(c.Image)) sizes.set(c.Image, io.size(c.Id).then((s) => (s ? s.SizeRootFs - s.SizeRw : null)));
    return /** @type {Promise<number | null>} */ (sizes.get(c.Image));
  };

  const stacks = await Promise.all(declared(env.BOX_UIS).map(async ({ stack, project }) => {
    const own = containers.filter((c) => c.Config.Labels?.["com.docker.compose.project"] === project);
    const states = own.map((c) => c.State.Status);
    /** @type {import("../status-page/src/status.ts").Stack["state"]} */
    const state = states.includes("restarting")
      ? "restarting"
      : states.length && states.every((s) => s === "running")
        ? "running"
        : "stopped";
    if (state !== "running") failures.push(`${stack} is ${state}.`);
    const commit =
      own.map((c) => c.Config.Labels?.["org.opencontainers.image.revision"]).find(Boolean) ?? null;
    // JMRI is built on the box from a stock image and is in no release.
    const local_build = stack !== "jmri" && own.length > 0 && commit !== manifest?.stacks?.[stack]?.commit;
    if (local_build) {
      const of = commit ? `of \`${commit.slice(0, 7)}\`` : "with no commit named";
      notes.push(`${stack} runs a local build ${of}${release ? `, not release ${release}` : ""}.`);
    }
    // What the running containers use, as `docker stats` says it. None where
    // no container reports a usage, as where the kernel's memory controller is off.
    const running = own.filter((c) => c.State.Status === "running");
    const used = (await Promise.all(running.map((c) => io.stats(c.Id)))).flatMap((stats) => {
      const { usage, stats: more = {} } = stats?.memory_stats ?? {};
      return usage === undefined ? [] : [usage - (more.inactive_file ?? more.total_inactive_file ?? 0)];
    });
    const memory = used.length ? used.reduce((a, b) => a + b, 0) : null;
    // What the distinct images its containers run take unpacked. A layer
    // shared with another stack counts in each (#119). None where the Engine
    // says the size of none of them.
    const images = [...new Map(own.map((c) => [c.Image, c])).values()];
    const known = (await Promise.all(images.map(size))).filter((n) => n !== null);
    const disk = known.length ? known.reduce((a, b) => a + b, 0) : null;
    return { stack, state, commit, local_build, memory, disk };
  }));

  // After the containers, so a download that ends between the two reads as
  // downloaded.
  const downloading = await found.download;
  const succeeded = check.succeeded ?? null;
  const could_not_check = Boolean(check.checked) && check.checked !== succeeded;
  const update = {
    latest,
    prerelease: check.prerelease ?? false,
    prereleases: await prereleases(io.read),
    download: await downloads(io.read),
    available,
    newer,
    checked: check.checked ?? null,
    succeeded,
    could_not_check,
    downloaded: await found.downloaded,
  };
  if (could_not_check) {
    failures.push(
      `Could not check for a new release. ${succeeded ? `The last check that succeeded was at ${when(succeeded)}.` : "No check has succeeded yet."}`,
    );
  }

  // The update, going back or applying that ran last, from its progress
  // file, and whether its container runs.
  // `pull` is null outside a pull. It, and the steps, the one it is at, when
  // that began and whether JMRI is built, are missing from a file an older
  // release's `rails49-update` wrote, and from the one `box` writes as it
  // starts it.
  /** @type {{ action: "update" | "back" | "apply", from: string, to: string, started: string, steps?: import("./update.mjs").Step[], at?: import("./update.mjs").Step | null, since?: string, step: string, pull?: import("./update.mjs").Pull | null, building?: boolean, finished: string | null, passed: boolean | null, failure: string | null } | null} */
  const progress = parse(await io.read(PROGRESS));
  const updater = containers.find((c) => c.Name === "/rails49-update");
  const updating = progress && { ...progress, running: updater?.State.Status === "running" };
  if (updating && !updating.running) {
    if (updating.finished === null) {
      failures.push(
        `${named(updating.action, updating.to).stopped} stopped before it finished, at: ${updating.step} Its log is in the log bundle.`,
      );
    } else if (updating.failure) {
      failures.push(updating.failure);
    }
  }
  const back = await backTo(io.read);

  // Downloading the newest release, from its file, and whether it runs: while
  // `box` starts its container or the container runs (#121, #132). What it
  // did is said on the page beside the release, and is no failure of the
  // box's.
  const downloader = containers.find((c) => c.Name === "/rails49-download");
  const download = downloading && { ...downloading, running: starting || downloader?.State.Status === "running" };

  const disk = await io.disk();
  if (disk.free < disk.total / 10) failures.push(`The disk has ${gb(disk.free)} free of ${gb(disk.total)}.`);

  // The box's memory: a container reads the host's /proc/meminfo. Low memory
  // is no failure.
  const meminfo = (await io.read("/proc/meminfo")) ?? "";
  const kb = (/** @type {string} */ key) => Number(meminfo.match(new RegExp(`^${key}:\\s+(\\d+) kB`, "m"))?.[1] ?? NaN) * 1024;
  const total = kb("MemTotal");
  const memory = Number.isNaN(total) ? null : { used: total - kb("MemAvailable"), total };

  const address = await io.address();
  if (address === null) failures.push("This box has no address on a network.");

  const info = JSON.parse(await io.docker(["info", "--format", "{{json .}}"]));
  /** @type {string[]} */
  const tested = [...new Set(Object.values(manifest?.docker ?? {}).map(String))];
  const major = (/** @type {string} */ version) => version.split(".")[0];
  if (tested.length && !tested.some((t) => major(t) === major(info.ServerVersion))) {
    failures.push(
      `Docker Engine ${info.ServerVersion} is not the major version release ${release} was tested on, ${tested.join(", ")}.`,
    );
  }
  if (info.LoggingDriver !== "local") {
    failures.push(
      `Docker's log driver is ${info.LoggingDriver}, not local. Set "log-driver": "local" in /etc/docker/daemon.json and restart Docker.`,
    );
  }
  const docker = { version: info.ServerVersion, tested, log_driver: info.LoggingDriver };

  const name = env.BOX_DOMAIN;
  /** @type {{ expires: string, valid: boolean } | null} */
  let certificate = null;
  /** @type {{ addresses: string[], to_this_box: boolean } | null} */
  let resolves = null;
  if (name) {
    try {
      const presented = await io.certificate(name);
      certificate = { expires: presented.valid_to, valid: presented.error === null };
      const end = Date.parse(presented.valid_to);
      // The door renews with a third of the certificate's life left. Under a
      // quarter left, it has not.
      const life = end - Date.parse(presented.valid_from);
      if (presented.error !== null) {
        failures.push(`The certificate the door presents for ${name} is not valid: ${presented.error}.`);
      } else if (end - io.now().getTime() < life / 4) {
        failures.push(`The certificate for ${name} expires on ${presented.valid_to.slice(0, 10)} and has not been renewed.`);
      }
    } catch (error) {
      failures.push(`Could not read the certificate the door presents for ${name}: ${message(error)}.`);
    }

    try {
      const addresses = await io.resolve(name);
      resolves = { addresses, to_this_box: address !== null && addresses.includes(address) };
      if (address !== null && !resolves.to_this_box) {
        failures.push(`${name} resolves to ${addresses.join(", ")}, not to this box at ${address}.`);
      }
    } catch (error) {
      resolves = { addresses: [], to_this_box: false };
      failures.push(`${name} does not resolve: ${message(error)}.`);
    }
  }

  return {
    name: env.BOX_DOMAIN || env.hostname,
    address,
    release,
    stacks,
    update,
    updating,
    download,
    back,
    disk,
    memory,
    docker,
    certificate,
    resolves,
    failures,
    notes,
  };
}

/** How a sentence names each action, and its end.
 *  @param {"update" | "back" | "apply"} action @param {string} to */
export function named(action, to) {
  return {
    update: { stopped: `The update to ${to}`, after: "the update" },
    back: { stopped: `The going back to ${to}`, after: "going back" },
    apply: { stopped: `Applying the setup at ${to}`, after: "applying the setup" },
  }[action];
}

/** @param {unknown} error */
export function message(error) {
  return error instanceof Error ? error.message : String(error);
}

/** A time as a sentence says it. @param {string} iso */
function when(iso) {
  return `${iso.slice(0, 10)} ${iso.slice(11, 16)} UTC`;
}

/** @param {number} bytes */
export function gb(bytes) {
  return `${(bytes / 1e9).toFixed(1)} GB`;
}

/** A JSON file's content, or null where there is none or it is empty.
 *  @param {string | null} text */
function parse(text) {
  return text ? JSON.parse(text) : null;
}
