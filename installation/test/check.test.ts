/**
 * The check for a new release (#65 decision 4), asserted against `check()`
 * with GitHub's answer and the state file handed in: no network, no box.
 */

import { afterAll, beforeAll, describe, expect, it } from "vitest";

import { check, due, RELEASES } from "../box/check.mjs";

const NOW = new Date("2026-11-12T10:00:00Z");
const BEFORE = { checked: "2026-11-11T08:00:00Z", succeeded: "2026-11-11T08:00:00Z", latest: "2026.11.0" };

/** GitHub answering `answer`, or failing to be reached, the state file
 *  holding `saved`, and `box.env` offering pre-releases or not. Collects what
 *  was asked and what was written. */
function io(answer: Response | Error, saved: object | null = BEFORE, now = NOW, prereleases = false) {
  const seen = { asked: [] as string[], written: null as object | null };
  return {
    seen,
    fetch: async (url: string) => {
      seen.asked.push(url);
      if (answer instanceof Error) throw answer;
      return answer;
    },
    read: async () => (saved === null ? null : JSON.stringify(saved)),
    write: async (text: string) => void (seen.written = JSON.parse(text)),
    now: () => now,
    prereleases: async () => prereleases,
  };
}

/** GitHub's list of releases, each as `[tag, prerelease, draft]`. */
const releases = (...list: [string, boolean, boolean?][]) =>
  new Response(
    JSON.stringify(list.map(([tag_name, prerelease, draft = false]) => ({ tag_name, prerelease, draft }))),
    { status: 200 },
  );

/** The second page of the list, as GitHub names it in the `Link` header. */
const PAGE_2 = "https://api.github.com/repositories/1/releases?per_page=100&page=2";

/** GitHub's list in two pages, each as `[tag, prerelease]`; the first names
 *  the second in its `Link` header. */
function paged(first: [string, boolean][], second: [string, boolean][]) {
  const on = io(new Error("unused"));
  const pages: Record<string, Response> = {
    [RELEASES]: releases(...first),
    [PAGE_2]: releases(...second),
  };
  pages[RELEASES].headers.set(
    "link",
    `<${PAGE_2}>; rel="next", <${PAGE_2}>; rel="last"`,
  );
  on.fetch = async (url: string) => {
    on.seen.asked.push(url);
    return pages[url];
  };
  return on;
}

/** The one repository's releases: installation releases and model releases. */
const MIXED = releases(
  ["classifier-model-2026-11-20", false],
  ["2026.11.2", true],
  ["detector-model-2026-11-12a", false],
  ["2026.11.10", false],
  ["2026.11.9", false],
);

describe("a check", () => {
  it("asks GitHub for every release of the one repository", async () => {
    const on = io(releases(["2026.11.1", false]));
    await check(on);
    expect(on.seen.asked).toEqual([RELEASES]);
    expect(RELEASES).toBe("https://api.github.com/repos/rails49/rails49/releases?per_page=100");
  });

  it("follows the list to its next page when the first holds no installation release", async () => {
    const on = paged(
      Array.from({ length: 100 }, (_, n) => [`detector-model-2026-11-${n}`, false] as [string, boolean]),
      [["2026.11.3", false], ["2026.11.2", false]],
    );
    await check(on);
    expect(on.seen.asked).toEqual([RELEASES, PAGE_2]);
    expect(on.seen.written).toMatchObject({ latest: "2026.11.3", prerelease: false });
  });

  it("asks for no next page when the first holds an installation release", async () => {
    const on = paged([["2026.11.3", false]], [["2026.11.9", false]]);
    await check(on);
    expect(on.seen.asked).toEqual([RELEASES]);
    expect(on.seen.written).toMatchObject({ latest: "2026.11.3" });
  });

  it("succeeds with no release when the list ends without one", async () => {
    const on = paged([["detector-model-2026-11-12", false]], [["2026.11.3", true]]);
    await check(on);
    expect(on.seen.asked).toEqual([RELEASES, PAGE_2]);
    expect(on.seen.written).toMatchObject({ succeeded: "2026-11-12T10:00:00.000Z", latest: null });
  });

  it("keeps the latest release and when it succeeded", async () => {
    const on = io(releases(["2026.11.1", false]));
    await check(on);
    expect(on.seen.written).toEqual({
      checked: "2026-11-12T10:00:00.000Z",
      succeeded: "2026-11-12T10:00:00.000Z",
      latest: "2026.11.1",
      prerelease: false,
    });
  });

  it("takes the newest full release by number, never a pre-release or a model release", async () => {
    const on = io(MIXED);
    await check(on);
    expect(on.seen.written).toMatchObject({ latest: "2026.11.10", prerelease: false });
  });

  it("succeeds with no release when none has been marked full yet", async () => {
    const on = io(releases(["2026.11.1", true], ["detector-model-2026-11-12", false]));
    await check(on);
    expect(on.seen.written).toMatchObject({ succeeded: "2026-11-12T10:00:00.000Z", latest: null });
  });

  it("offline, keeps when the last one succeeded and what it found", async () => {
    const on = io(new TypeError("fetch failed"));
    await check(on);
    expect(on.seen.written).toEqual({ ...BEFORE, checked: "2026-11-12T10:00:00.000Z" });
  });

  it("fails on any other answer from GitHub", async () => {
    const on = io(new Response("rate limited", { status: 403 }));
    await check(on);
    expect(on.seen.written).toEqual({ ...BEFORE, checked: "2026-11-12T10:00:00.000Z" });
  });

  it("is the first on a box that has never checked", async () => {
    const on = io(new TypeError("fetch failed"), null);
    await check(on);
    expect(on.seen.written).toEqual({ checked: "2026-11-12T10:00:00.000Z", succeeded: null, latest: null, prerelease: false });
  });
});

describe("a check on a box offered pre-releases", () => {
  it("takes a pre-release newer than the latest full one", async () => {
    const on = io(releases(["2026.11.2", true], ["2026.11.1", false]), BEFORE, NOW, true);
    await check(on);
    expect(on.seen.asked).toEqual([RELEASES]);
    expect(on.seen.written).toEqual({
      checked: "2026-11-12T10:00:00.000Z",
      succeeded: "2026-11-12T10:00:00.000Z",
      latest: "2026.11.2",
      prerelease: true,
    });
  });

  it("takes the newest by release number, not by the list's order, and skips a draft", async () => {
    const on = io(
      releases(["2026.12.0", false, true], ["2026.11.9", true], ["2026.11.10", false], ["2026.10.12", true]),
      BEFORE,
      NOW,
      true,
    );
    await check(on);
    expect(on.seen.written).toMatchObject({ latest: "2026.11.10", prerelease: false });
  });

  it("never takes a model release", async () => {
    const on = io(
      releases(["classifier-model-2026-11-20", true], ["detector-model-2026-11-12", false], ["2026.11.1", true]),
      BEFORE,
      NOW,
      true,
    );
    await check(on);
    expect(on.seen.written).toMatchObject({ latest: "2026.11.1", prerelease: true });
  });

  it("succeeds with no release when there is none", async () => {
    const on = io(releases(), BEFORE, NOW, true);
    await check(on);
    expect(on.seen.written).toMatchObject({ succeeded: "2026-11-12T10:00:00.000Z", latest: null, prerelease: false });
  });

  it("offline, keeps when the last one succeeded and what it found", async () => {
    const before = { ...BEFORE, latest: "2026.11.2", prerelease: true };
    for (const answer of [new TypeError("fetch failed"), new Response("rate limited", { status: 403 })]) {
      const on = io(answer, before, NOW, true);
      await check(on);
      expect(on.seen.written).toEqual({ ...before, checked: "2026-11-12T10:00:00.000Z" });
    }
  });
});

describe("a check is due (#144)", () => {
  // On the box's clock, here eight hours behind UTC in November.
  const zone = process.env.TZ;
  beforeAll(() => void (process.env.TZ = "America/Los_Angeles"));
  afterAll(() => void (zone === undefined ? delete process.env.TZ : (process.env.TZ = zone)));
  const succeeded = (at: string) => ({ checked: at, succeeded: at, latest: "2026.11.0" });
  const at = async (last: string, now: string) => await due(io(releases(), succeeded(last), new Date(now)));

  it("at 2:00 on the box's clock, after one that succeeded before it", async () => {
    // 1:00 and 1:59, then 2:00, Pacific time.
    expect(await at("2026-11-12T09:00:00Z", "2026-11-12T09:59:00Z")).toBe(false);
    expect(await at("2026-11-12T09:00:00Z", "2026-11-12T10:00:00Z")).toBe(true);
  });

  it("not again until 2:00 the next day", async () => {
    // 2:30, then 1:59 and 2:00 the next day.
    expect(await at("2026-11-12T10:30:00Z", "2026-11-12T20:00:00Z")).toBe(false);
    expect(await at("2026-11-12T10:30:00Z", "2026-11-13T09:59:00Z")).toBe(false);
    expect(await at("2026-11-12T10:30:00Z", "2026-11-13T10:00:00Z")).toBe(true);
  });

  it("at once on a box that missed 2:00, off or offline", async () => {
    // Last at 2:30 the day before yesterday; now noon.
    expect(await at("2026-11-10T10:30:00Z", "2026-11-12T20:00:00Z")).toBe(true);
  });

  it("when none has ever succeeded", async () => {
    expect(await due(io(releases(), null))).toBe(true);
    expect(await due(io(releases(), { checked: BEFORE.checked, succeeded: null, latest: null }))).toBe(true);
  });
});
