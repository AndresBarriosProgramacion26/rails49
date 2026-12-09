import { execFile } from 'node:child_process';
import fs from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';

/** Where the corpus lives. */
export const R49_REMOTE = 'https://github.com/rails49/r49.git';

/** The `archives/` of rails49/r49 at one commit, on disk. */
export interface Corpus {
  /** The full commit hash. */
  readonly commit: string;
  /** The `archives/` directory of that commit. */
  readonly archives: string;
}

const run = promisify(execFile);

async function git(cwd: string, ...args: string[]): Promise<string> {
  return (await run('git', args, { cwd, maxBuffer: 64 * 1024 * 1024 })).stdout.trim();
}

/** The one commit in `cacheDir` whose hash starts with `ref`, if there is one. */
async function heldCommit(cacheDir: string, ref: string): Promise<string | undefined> {
  const names = await fs.readdir(cacheDir).catch(() => []);
  const held = names.filter(name => /^[0-9a-f]{40}$/.test(name) && name.startsWith(ref));
  return held.length === 1 ? held[0] : undefined;
}

/**
 * Checks out `archives/` of `remote` at `ref` (a commit, full or short; the
 * tip of `main` when absent) into `<cacheDir>/<commit>/archives`, and returns
 * it. A commit already in `cacheDir` is reused without the remote.
 *
 * The fetch takes commits and trees, then only the files under `archives/` of
 * the one commit. The checkout's `.git` is dropped, so the cache holds the
 * archives once. A checkout is moved into place only when complete.
 */
export async function fetchCorpus(remote: string, ref: string | undefined, cacheDir: string): Promise<Corpus> {
  const held = ref === undefined ? undefined : await heldCommit(cacheDir, ref);
  if (held !== undefined) return { commit: held, archives: path.join(cacheDir, held, 'archives') };

  await fs.mkdir(cacheDir, { recursive: true });
  const tmp = await fs.mkdtemp(path.join(cacheDir, '.fetch-'));
  try {
    await git(tmp, 'init', '-q');
    await git(tmp, 'remote', 'add', 'origin', remote);
    await git(tmp, 'fetch', '-q', '--filter=blob:none', 'origin');
    const commit = await git(tmp, 'rev-parse', '--verify', '--quiet', `${ref ?? 'origin/main'}^{commit}`).catch(
      () => {
        throw new Error(`${remote} has no commit ${ref ?? 'main'}`);
      }
    );
    const dir = path.join(cacheDir, commit);
    if ((await fs.stat(dir).catch(() => null)) === null) {
      await git(tmp, 'sparse-checkout', 'set', '--no-cone', '/archives/');
      await git(tmp, 'checkout', '-q', '--detach', commit);
      await fs.rm(path.join(tmp, '.git'), { recursive: true, force: true });
      await fs.rename(tmp, dir);
    }
    return { commit, archives: path.join(dir, 'archives') };
  } finally {
    await fs.rm(tmp, { recursive: true, force: true });
  }
}
