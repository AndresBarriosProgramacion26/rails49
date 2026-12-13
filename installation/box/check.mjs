// The check for a new release (#65 decision 4): the newest full release by
// number among the one repository's `YYYY.M.N` releases. Its model releases
// are never taken. On a box whose `box.env` sets `BOX_PRERELEASES=yes`,
// pre-releases count too (#105). What a check found is kept in `CHECK`, which the status
// page reads; a check that fails keeps when the last one succeeded.

import { message, older } from "./status.mjs";

/** The first page of every release, pre-releases and model releases
 *  included. Each page names the next in its `Link` header. */
export const RELEASES = "https://api.github.com/repos/rails49/rails49/releases?per_page=100";
/** An installation release's tag. */
const RELEASE = /^\d{4}\.\d{1,2}\.\d+$/;

/**
 * @typedef {{ checked: string | null, succeeded: string | null, latest: string | null, prerelease: boolean }} State
 *
 * @typedef {{
 *   fetch: (url: string, init?: RequestInit) => Promise<Response>,
 *   read: () => Promise<string | null>,
 *   write: (text: string) => Promise<void>,
 *   now: () => Date,
 *   prereleases: () => Promise<boolean>,
 * }} Io
 *
 * `read` and `write` are the state file's text. `prereleases` is whether
 * `box.env` sets `BOX_PRERELEASES=yes` now.
 */

/** @typedef {{ tag_name: string, prerelease: boolean, draft: boolean }} Release */

/** @param {Io} io */
export async function check(io) {
  const before = await saved(io);
  const now = io.now().toISOString();
  const prereleases = await io.prereleases();
  /** @type {State} */
  let after;
  try {
    /** @type {string | undefined} */
    let url = RELEASES;
    /** @type {Release | undefined} */
    let found;
    while (url && !found) {
      const answer = await io.fetch(url, {
        headers: { accept: "application/vnd.github+json" },
        signal: AbortSignal.timeout(15_000),
      });
      if (!answer.ok) throw new Error(`GitHub answered ${answer.status}`);
      found = newest(/** @type {Release[]} */ (await answer.json()), prereleases);
      url = answer.headers.get("link")?.match(/<([^>]+)>;\s*rel="next"/)?.[1];
    }
    after = { checked: now, succeeded: now, latest: found?.tag_name ?? null, prerelease: found?.prerelease ?? false };
  } catch (error) {
    console.error(`checking for a new release: ${message(error)}`);
    after = { ...before, checked: now };
  }
  await io.write(`${JSON.stringify(after)}\n`);
}

/** The newest `YYYY.M.N` release by number, drafts and model releases left
 *  out, and pre-releases unless `prereleases`.
 *  @param {Release[]} releases
 *  @param {boolean} prereleases */
function newest(releases, prereleases) {
  return releases
    .filter((release) => !release.draft && (prereleases || !release.prerelease) && RELEASE.test(release.tag_name))
    .sort((a, b) => (older(a.tag_name, b.tag_name) ? 1 : -1))[0];
}

/** Whether no check has succeeded since the last 2:00 on the box's clock
 *  (#144). A box that missed 2:00, off or offline, is due at once.
 *  @param {Io} io */
export async function due(io) {
  const { succeeded } = await saved(io);
  const now = io.now();
  const two = new Date(now);
  two.setHours(2, 0, 0, 0);
  if (two > now) two.setDate(two.getDate() - 1);
  return succeeded === null || Date.parse(succeeded) < two.getTime();
}

/** @param {Io} io
 *  @returns {Promise<State>} */
async function saved(io) {
  const text = await io.read();
  return text ? JSON.parse(text) : { checked: null, succeeded: null, latest: null, prerelease: false };
}
