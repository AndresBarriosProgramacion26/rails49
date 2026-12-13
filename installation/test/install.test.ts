/**
 * What `install.sh` does to a box (#69 decisions 5 to 8 and 11).
 *
 * It runs as root in the stock Debian image `box` is built on, with `docker`,
 * `curl`, `ip`, `apt-get` and `systemctl` replaced by scripts that write
 * down what they were asked. `curl` answers from a release list, page by
 * page with GitHub's `link` header, and a release made here, and
 * `docker run` writes the progress file `rails49-update` would. What the
 * script left under `/etc` and `/var/lib/rails49` is read back with each
 * path's owner and mode.
 */

import { spawnSync } from "node:child_process";
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

const root = new URL("../", import.meta.url);
const image = readFileSync(new URL("box/Dockerfile", root), "utf8").match(/^FROM (\S+)/m)![1]!;

const COMMIT = "1".repeat(40);
const BOX_IMAGE = `ghcr.io/rails49/installation-box:${COMMIT}@sha256:${"2".repeat(64)}`;

/** Each stub writes its arguments, one call per line, to `/out/calls`. */
const STUBS: Record<string, string> = {
  curl: `#!/bin/sh
echo "curl $*" >> /out/calls
out= write= dump=
while [ $# -gt 1 ]; do
  case $1 in
    -o) out=$2; shift 2 ;;
    -D) dump=$2; shift 2 ;;
    -w) write=1; shift 2 ;;
    *) shift ;;
  esac
done
case $1 in
  */releases\?per_page=100|*/releases\?per_page=100\\&page=*)
    page=1
    case $1 in *\\&page=*) page=\${1##*\\&page=} ;; esac
    if [ "$dump" = - ]; then
      printf 'HTTP/2 200\\r\\n'
      link=
      [ "$page" -gt 1 ] && link="<https://api.github.com/repositories/1/releases?per_page=100&page=$((page - 1))>; rel=\\"prev\\", "
      [ -e /tmp/fixtures/releases-$((page + 1)).json ] &&
        printf 'link: %s<https://api.github.com/repositories/1/releases?per_page=100&page=%s>; rel="next"\\r\\n' "$link" $((page + 1))
      printf '\\r\\n'
    fi
    cat /tmp/fixtures/releases-$page.json ;;
  */releases/download/2026.11.3/*|*/releases/download/2026.11.4/*) cp "/tmp/fixtures/\${1##*/}" "$out" ;;
  */gpg) echo key > "$out" ;;
  *) echo "curl: (22) The requested URL returned error: 404" >&2; exit 22 ;;
esac
`,
  ip: `#!/bin/sh
echo "1.1.1.1 via 192.168.1.1 dev eth0 src 192.168.1.20 uid 0"
`,
  "apt-get": `#!/bin/sh
echo "apt-get $*" >> /out/calls
case " $* " in *" docker-ce "*) cp /stubs/docker /usr/local/bin/docker ;; esac
case " $* " in *" avahi-daemon "*) mkdir -p /etc/avahi && cp /stubs/avahi-daemon.conf /etc/avahi/ ;; esac
`,
  systemctl: `#!/bin/sh
echo "systemctl $*" >> /out/calls
`,
};

/** \`docker run\` writes down the owner of \`/var/lib/rails49/deploys\` as it
 *  starts, then, as root, the installation's record and the progress file
 *  \`rails49-update\` would leave. */
const DOCKER = `#!/bin/sh
echo "docker $*" >> /out/calls
case $1 in
  run)
    stat -c '%U:%G %a' /var/lib/rails49/deploys > /out/deploys 2>/dev/null || true
    mkdir -p /var/lib/rails49/deploys
    echo "2026-11-12T10:02:00Z  -  ->  2026.11.3  passed" >> /var/lib/rails49/deploys/installation
    cat /fixtures/update.json > /var/lib/rails49/update.json; echo 0123abcd ;;
  wait) echo 0 ;;
esac
`;

/** The settings Debian's avahi-daemon ships, as far as \`install.sh\` changes them. */
const AVAHI = `[server]
use-ipv4=yes
use-ipv6=yes

[publish]
#publish-aaaa-on-ipv4=yes
#publish-a-on-ipv6=no
`;

const PASSED = { step: "Done.", passed: true, failure: null };

/** A release as GitHub's API lists it, with the fields around the three
 *  that matter, and a body holding quotes and commas. */
const listed = (tag_name: string, prerelease: boolean, draft = false) => ({
  url: "https://api.github.com/repos/rails49/rails49/releases/1",
  author: { login: "someone", type: "Bot", site_admin: false },
  node_id: "RE_x",
  tag_name,
  target_commitish: "main",
  name: tag_name,
  draft,
  immutable: false,
  prerelease,
  created_at: "2026-11-12T10:00:00Z",
  assets: [{ name: "manifest.json", label: "", uploader: { login: "someone" }, state: "uploaded" }],
  body: `- control abc, "prerelease": false, "tag_name": "2099.1.1"`,
});

/** The one repository's releases: model releases newer than the installation
 *  releases, a newer pre-release, and an older month that sorts after as text. */
const RELEASES = [
  listed("classifier-model-2026-11-20", false),
  listed("2026.11.4", true),
  listed("2099.1.1", false, true),
  listed("detector-model-2026-11-12a", false),
  listed("2026.11.3", false),
  listed("2026.11.2", false),
  listed("2026.9.7", false),
];

type Options = {
  args?: string[];
  /** Shell run as root before the script, to shape the box. */
  before?: string;
  /** Docker Engine is installed. */
  docker?: boolean;
  user?: string;
  /** The account that ran the script through \`sudo\`. */
  sudo?: string;
  /** The box's `/sys/fs/cgroup/cgroup.controllers`. */
  controllers?: string;
  update?: { step: string; passed: boolean; failure: string | null };
  /** What GitHub lists as the one repository's releases, its first page. */
  releases?: object[];
  /** The pages GitHub lists after the first. */
  later?: object[][];
};

/** Runs `install.sh` on a fresh box shaped by `before`. Returns its exit
 *  status and output, the stubs' calls, and every path it left under
 *  `/etc/rails49`, `/etc/docker`, `/etc/avahi` and `/var/lib/rails49` as
 *  `{ owner: "user:group mode", text }`, and `/boot/firmware/cmdline.txt`. */
function installed({
  args = [],
  before = "",
  docker = true,
  user,
  sudo,
  controllers = "cpuset cpu io memory pids\n",
  update = PASSED,
  releases = RELEASES,
  later = [],
}: Options = {}) {
  const scratch = mkdtempSync(join(tmpdir(), "install-"));
  const stubs = join(scratch, "stubs");
  const fixtures = join(scratch, "fixtures");
  const out = join(scratch, "out");
  mkdirSync(join(stubs, "bin"), { recursive: true });
  mkdirSync(join(fixtures, "files", "installation"), { recursive: true });
  mkdirSync(out);
  chmodSync(out, 0o777);

  for (const [name, text] of Object.entries(STUBS)) writeFileSync(join(stubs, "bin", name), text, { mode: 0o755 });
  writeFileSync(join(stubs, "docker"), DOCKER, { mode: 0o755 });
  writeFileSync(join(stubs, "avahi-daemon.conf"), AVAHI);
  writeFileSync(join(scratch, "controllers"), controllers);

  [releases, ...later].forEach((page, i) =>
    writeFileSync(join(fixtures, `releases-${i + 1}.json`), JSON.stringify(page, null, 2)),
  );
  writeFileSync(join(fixtures, "manifest.json"), `${JSON.stringify({ release: "2026.11.3" }, null, 2)}\n`);
  writeFileSync(
    join(fixtures, "files", "installation", "compose.yaml"),
    `services:\n  page:\n    image: ghcr.io/rails49/installation-page:${COMMIT}@sha256:${"3".repeat(64)}\n  box:\n    image: ${BOX_IMAGE}\n`,
  );
  writeFileSync(
    join(fixtures, "update.json"),
    `${JSON.stringify({ action: "update", from: "-", to: "2026.11.3", started: "2026-11-12T10:00:00.000Z", finished: "2026-11-12T10:02:00.000Z", ...update })}\n`,
  );

  const setup = [
    "groupadd -g 993 render",
    "cp /stubs/bin/* /usr/local/bin/",
    // GNU tar, as GitHub's runner makes the release's archive.
    "cp -r /fixtures /tmp/fixtures && tar -czf /tmp/fixtures/box-files.tar.gz -C /fixtures/files .",
    docker ? "cp /stubs/docker /usr/local/bin/docker" : "",
    sudo ? `useradd --user-group ${sudo}` : "",
    before,
    "touch /out/calls && chmod 666 /out/calls",
  ].join("\n");
  const run = [
    `${user ? `su -s /bin/sh ${user} -c 'sh /install.sh "$@"' -- install.sh` : sudo ? `SUDO_USER=${sudo} SUDO_UID=$(id -u ${sudo}) SUDO_GID=$(id -g ${sudo}) sh /install.sh` : "sh /install.sh"} "$@" >/out/stdout 2>/out/stderr`,
    "echo $? > /out/status",
    "cp /boot/firmware/cmdline.txt /out/ 2>/dev/null || true",
    `find /etc/rails49 /etc/docker /etc/avahi /var/lib/rails49 2>/dev/null | sort | while read -r path; do
       printf '== %s %s\\n' "$path" "$(stat -c '%U:%G %a' "$path")"
       [ -d "$path" ] || cat "$path"
     done > /out/report`,
  ].join("\n");

  try {
    const docker = spawnSync(
      "docker",
      [
        "run",
        "--rm",
        "--hostname",
        "shed",
        "-v",
        `${fileURLToPath(new URL("install.sh", root))}:/install.sh:ro`,
        "-v",
        `${stubs}:/stubs:ro`,
        "-v",
        `${fixtures}:/fixtures:ro`,
        "-v",
        `${out}:/out`,
        "-v",
        `${join(scratch, "controllers")}:/sys/fs/cgroup/cgroup.controllers:ro`,
        image,
        "sh",
        "-c",
        `${setup}\n${run}`,
        "sh",
        ...args,
      ],
      { encoding: "utf8" },
    );
    if (docker.status !== 0) throw new Error(`docker run failed: ${docker.stderr}`);
    const read = (name: string) => readFileSync(join(out, name), "utf8");
    const files: Record<string, { owner: string; text: string }> = {};
    for (const entry of read("report").split(/^== /m).filter(Boolean)) {
      const [head, ...rest] = entry.split("\n");
      const [path, ...owner] = head!.split(" ");
      files[path!] = { owner: owner.join(" "), text: rest.join("\n") };
    }
    return {
      status: Number(read("status")),
      stdout: read("stdout"),
      stderr: read("stderr"),
      calls: read("calls").trimEnd().split("\n").filter(Boolean),
      files,
      cmdline: existsSync(join(out, "cmdline.txt")) ? read("cmdline.txt") : undefined,
      /** The owner of `/var/lib/rails49/deploys` as `rails49-update` started. */
      deploys: existsSync(join(out, "deploys")) ? read("deploys").trim() : undefined,
    };
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
}

const ADDRESSES = ["http://shed.local/box/", "http://192.168.1.20/box/"];

describe("installing a fresh box", () => {
  const run = installed();

  it("passes and prints the status page's two addresses", () => {
    expect(run.stderr).toBe("");
    expect(run.status).toBe(0);
    for (const address of ADDRESSES) expect(run.stdout).toContain(address);
  });

  it("declares a box with no certificate that serves nothing", () => {
    expect(run.files["/etc/rails49/box.env"]).toEqual({ owner: "root:root 644", text: "BOX_DOMAIN=\nBOX_UIS=\n" });
  });

  it("writes control.env and occupancy.env, with the rails49 user's ids", () => {
    const control = run.files["/etc/rails49/control.env"]!;
    const uid = control.text.match(/^TC49_UID=(\d+)$/m)![1];
    const gid = control.text.match(/^TC49_GID=(\d+)$/m)![1];
    expect(control).toEqual({
      owner: "root:root 644",
      text: `TC49_UID=${uid}\nTC49_GID=${gid}\nTC49_STORE=/var/lib/rails49/tc49\nCOMPOSE_PROFILES=layout,sim\n`,
    });
    expect(run.files["/etc/rails49/occupancy.env"]).toEqual({
      owner: "root:root 644",
      text:
        `TC49_UID=${uid}\nTC49_GID=${gid}\nTC49_STORE=/var/lib/rails49/tc49\n` +
        "VIDEO_GID=44\nRENDER_GID=993\nOCCUPANCY_ARCHIVES=/var/lib/rails49/tc49/occupancy\n",
    });
    expect(Number(uid)).toBeLessThan(1000);
  });

  it("makes the store, its archives and JMRI's profile, owned by rails49", () => {
    for (const dir of ["", "/occupancy", "/jmri"]) {
      expect(run.files[`/var/lib/rails49/tc49${dir}`]?.owner).toBe("rails49:rails49 755");
    }
  });

  it("asks for Docker's local log driver and restarts Docker", () => {
    expect(run.files["/etc/docker/daemon.json"]).toEqual({ owner: "root:root 644", text: '{"log-driver": "local"}\n' });
    expect(run.calls).toContain("systemctl restart docker");
  });

  it("installs avahi-daemon, and not Docker, which is there", () => {
    expect(run.calls).toContain("apt-get install -y -q avahi-daemon");
    expect(run.calls.filter((call) => call.includes("docker-ce"))).toEqual([]);
  });

  it("has avahi-daemon answer with the box's IPv4 address only, and restarts it", () => {
    expect(run.files["/etc/avahi/avahi-daemon.conf"]?.text).toBe(
      "[server]\nuse-ipv4=yes\nuse-ipv6=no\n\n[publish]\npublish-aaaa-on-ipv4=no\n#publish-a-on-ipv6=no\n",
    );
    expect(run.calls).toContain("systemctl restart avahi-daemon");
  });

  it("downloads the newest full release by number, not a model release, and unpacks its box files", () => {
    expect(run.calls.filter((call) => call.startsWith("curl "))).toEqual([
      "curl -fsSL -D - https://api.github.com/repos/rails49/rails49/releases?per_page=100",
      "curl -fsSL -o /var/lib/rails49/releases/2026.11.3.part/manifest.json https://github.com/rails49/rails49/releases/download/2026.11.3/manifest.json",
      "curl -fsSL -o /var/lib/rails49/releases/2026.11.3.part/box-files.tar.gz https://github.com/rails49/rails49/releases/download/2026.11.3/box-files.tar.gz",
    ]);
    expect(Object.keys(run.files).filter((path) => path.startsWith("/var/lib/rails49/releases/"))).toEqual([
      "/var/lib/rails49/releases/2026.11.3",
      "/var/lib/rails49/releases/2026.11.3/installation",
      "/var/lib/rails49/releases/2026.11.3/installation/compose.yaml",
      "/var/lib/rails49/releases/2026.11.3/manifest.json",
    ]);
  });

  it("brings the installation up with the release's rails49-update, as an update from no release", () => {
    const docker = run.calls.filter((call) => call.startsWith("docker "));
    expect(docker).toEqual([
      "docker rm -f rails49-update",
      "docker run -d --name rails49-update -v /var/run/docker.sock:/var/run/docker.sock " +
        "-v /etc/rails49:/etc/rails49:ro -v /var/lib/rails49:/var/lib/rails49 " +
        "-e BOX_DOMAIN= -e BOX_UIS= -e BOX_HOSTNAME=shed -e BOX_ADDRESS=192.168.1.20 " +
        `--add-host shed.local:192.168.1.20 ${BOX_IMAGE} node /box/update.mjs update - 2026.11.3`,
      "docker wait rails49-update",
    ]);
  });
});

describe("installing", () => {
  it("installs the release --release names", () => {
    const run = installed({ args: ["--release", "2026.11.4"] });
    expect(run.status).toBe(0);
    expect(run.calls.filter((call) => call.includes("per_page"))).toEqual([]);
    expect(run.files["/var/lib/rails49/releases/2026.11.4/manifest.json"]).toBeDefined();
    expect(run.calls).toContain("docker wait rails49-update");
    expect(run.calls.find((call) => call.startsWith("docker run"))).toMatch(/ update - 2026\.11\.4$/);
  });

  it("compares releases by number, so 2026.11.10 is newer than 2026.11.9", () => {
    // GitHub has no files for either here: the download names the one picked.
    const run = installed({ releases: [listed("2026.11.9", false), listed("2026.11.10", false)] });
    expect(run.status).toBe(1);
    expect(run.stderr).toContain("Could not download release 2026.11.10 from GitHub.");
  });

  it("follows the list's pages to the first that holds a full release", () => {
    const models = Array.from({ length: 100 }, (_, i) => listed(`detector-model-2026-12-${i}`, false));
    const run = installed({ releases: models, later: [[listed("2026.11.4", true), listed("2026.11.3", false)]] });
    expect(run.status).toBe(0);
    expect(run.calls.filter((call) => call.includes("per_page"))).toEqual([
      "curl -fsSL -D - https://api.github.com/repos/rails49/rails49/releases?per_page=100",
      "curl -fsSL -D - https://api.github.com/repositories/1/releases?per_page=100&page=2",
    ]);
    expect(run.files["/var/lib/rails49/releases/2026.11.3/manifest.json"]).toBeDefined();
  });

  it("refuses where no page of the list holds a full release", () => {
    const run = installed({
      releases: [listed("detector-model-2026-12-1", false)],
      later: [[listed("2026.11.4", true)], [listed("classifier-model-2026-11-20", false)]],
    });
    expect(run.status).toBe(1);
    expect(run.calls.filter((call) => call.includes("per_page"))).toHaveLength(3);
    expect(run.stderr).toContain("GitHub has no full release yet. Name one with --release <number>.");
  });

  it("refuses where the one repository has no full release, and starts nothing", () => {
    const run = installed({ releases: [listed("2026.11.4", true), listed("detector-model-2026-11-12", false)] });
    expect(run.status).toBe(1);
    expect(run.stderr).toContain("GitHub has no full release yet. Name one with --release <number>.");
    expect(run.calls.filter((call) => call.startsWith("docker "))).toEqual([]);
  });

  it("refuses a release GitHub does not have, and starts nothing", () => {
    const run = installed({ args: ["--release", "2026.11.9"] });
    expect(run.status).toBe(1);
    expect(run.stderr).toContain("Could not download release 2026.11.9 from GitHub.");
    expect(run.calls.filter((call) => call.startsWith("docker "))).toEqual([]);
    expect(run.files["/etc/rails49/box.env"]).toBeUndefined();
  });

  it("downloads nothing when the release's files are there already", () => {
    // The release workflow puts them there before the release is published.
    const run = installed({
      args: ["--release", "2026.11.4"],
      before: "mkdir -p /var/lib/rails49/releases/2026.11.4 && cp -r /fixtures/files/. /fixtures/manifest.json /var/lib/rails49/releases/2026.11.4/",
    });
    expect(run.status).toBe(0);
    expect(run.calls.filter((call) => call.startsWith("curl "))).toEqual([]);
  });

  it("refuses on an installed box, prints the status page's addresses, and changes nothing", () => {
    const run = installed({ before: "mkdir -p /etc/rails49 && echo BOX_DOMAIN=example.org > /etc/rails49/box.env" });
    expect(run.status).toBe(1);
    expect(run.stdout).toContain("installed already");
    for (const address of ADDRESSES) expect(run.stdout).toContain(address);
    expect(run.calls).toEqual([]);
    expect(Object.keys(run.files)).toEqual(["/etc/rails49", "/etc/rails49/box.env"]);
  });

  it("keeps an existing daemon.json as it is, and leaves Docker running", () => {
    const daemon = '{\n  "data-root": "/srv/docker"\n}\n';
    const run = installed({ before: `mkdir -p /etc/docker && printf '${daemon.replace(/\n/g, "\\n")}' > /etc/docker/daemon.json` });
    expect(run.status).toBe(0);
    expect(run.files["/etc/docker/daemon.json"]!.text).toBe(daemon);
    expect(run.stdout).toContain("/etc/docker/daemon.json is there already");
    expect(run.calls).not.toContain("systemctl restart docker");
  });

  it("installs Docker Engine from Docker's apt repository where there is none", () => {
    const run = installed({ docker: false });
    expect(run.status).toBe(0);
    expect(run.calls).toContain("curl -fsSL -o /etc/apt/keyrings/docker.asc https://download.docker.com/linux/debian/gpg");
    expect(run.calls).toContain(
      "apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin",
    );
    expect(run.calls).toContain("docker wait rails49-update");
  });

  it("refuses without root, and changes nothing", () => {
    const run = installed({ user: "nobody" });
    expect(run.status).toBe(1);
    expect(run.stderr).toContain("Run this as root");
    expect(run.calls).toEqual([]);
    expect(run.files).toEqual({});
  });

  it("refuses without apt, and changes nothing", () => {
    const run = installed({ before: "rm /usr/bin/apt-get /usr/local/bin/apt-get" });
    expect(run.status).toBe(1);
    expect(run.stderr).toContain("no apt");
    expect(run.calls).toEqual([]);
    expect(run.files).toEqual({});
  });

  it("fails with the update's sentence when the installation does not come up, and can be run again", () => {
    const failure = "installation is not running 60 seconds after updating to release 2026.11.3: installation-door-1 restarted.";
    const run = installed({ update: { step: "Failed.", passed: false, failure } });
    expect(run.status).toBe(1);
    expect(run.stderr).toContain(`Release 2026.11.3 did not come up: ${failure}`);
    expect(run.stderr).toContain("Run the install script again");
    expect(run.files["/etc/rails49/box.env"]).toBeUndefined();
  });

  it("removes the last run's rails49-update before it starts its own", () => {
    // A run that failed leaves its container, under the same name.
    const run = installed();
    const docker = run.calls.filter((call) => call.startsWith("docker "));
    expect(docker[0]).toBe("docker rm -f rails49-update");
    expect(docker[1]).toMatch(/^docker run -d --name rails49-update /);
  });
});

describe("the folder of deploy records", () => {
  it("belongs to the account that ran the script through sudo before the installation starts", () => {
    const run = installed({ sudo: "someone" });
    expect(run.status).toBe(0);
    expect(run.deploys).toBe("someone:someone 755");
    expect(run.files["/var/lib/rails49/deploys"]?.owner).toBe("someone:someone 755");
  });

  it("holds the installation's own record, written as root", () => {
    const run = installed({ sudo: "someone" });
    expect(run.files["/var/lib/rails49/deploys/installation"]).toEqual({
      owner: "root:root 644",
      text: "2026-11-12T10:02:00Z  -  ->  2026.11.3  passed\n",
    });
  });

  it("belongs to root where root ran the script without sudo", () => {
    const run = installed();
    expect(run.deploys).toBe("root:root 755");
  });
});

describe("installing on Raspberry Pi OS", () => {
  const CMDLINE = "console=serial0,115200 console=tty1 root=PARTUUID=0123abcd-02 rootfstype=ext4 fsck.repair=yes rootwait";
  const PI_OS = `mkdir -p /boot/firmware && printf '${CMDLINE}' > /boot/firmware/cmdline.txt`;
  const NO_MEMORY = "cpuset cpu io pids\n";
  const REBOOT = "Memory figures appear on the status page after the next reboot.";

  it("turns on the memory cgroup at the next boot where the firmware turned it off, and says so", () => {
    const run = installed({ before: PI_OS, controllers: NO_MEMORY });
    expect(run.status).toBe(0);
    expect(run.cmdline).toBe(`${CMDLINE} cgroup_enable=memory`);
    expect(run.stdout).toContain(REBOOT);
  });

  it("leaves cmdline.txt as it is where the memory cgroup is on", () => {
    const run = installed({ before: PI_OS });
    expect(run.status).toBe(0);
    expect(run.cmdline).toBe(CMDLINE);
    expect(run.stdout).not.toContain(REBOOT);
  });

  it("changes nothing where the memory cgroup is off and there is no cmdline.txt", () => {
    const run = installed({ controllers: NO_MEMORY });
    expect(run.status).toBe(0);
    expect(run.cmdline).toBeUndefined();
    expect(run.stdout).not.toContain(REBOOT);
  });

  it("adds the flag once when run again before the reboot", () => {
    const run = installed({ before: `${PI_OS} && printf ' cgroup_enable=memory' >> /boot/firmware/cmdline.txt`, controllers: NO_MEMORY });
    expect(run.status).toBe(0);
    expect(run.cmdline).toBe(`${CMDLINE} cgroup_enable=memory`);
    expect(run.stdout).toContain(REBOOT);
  });
});
