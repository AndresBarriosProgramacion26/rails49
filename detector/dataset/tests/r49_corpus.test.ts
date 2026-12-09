import { execFile } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { promisify } from 'node:util';
import { afterEach, describe, expect, it } from 'vitest';
import { fetchCorpus } from '../src/r49_corpus.ts';

/**
 * A local git repository stands in for rails49/r49: two commits, each with a
 * file under `archives/` and one outside it.
 */

const git = (cwd: string, ...args: string[]) => promisify(execFile)('git', args, { cwd });

async function commit(repo: string, archive: string, message: string): Promise<string> {
  await fs.mkdir(path.join(repo, 'archives', 'example'), { recursive: true });
  await fs.writeFile(path.join(repo, 'archives', 'example', archive), archive);
  await fs.mkdir(path.join(repo, 'conformance'), { recursive: true });
  await fs.writeFile(path.join(repo, 'conformance', `${archive}.txt`), 'not a corpus file');
  await git(repo, 'add', '.');
  await git(repo, '-c', 'user.name=t', '-c', 'user.email=t@example.org', 'commit', '-q', '-m', message);
  return (await git(repo, 'rev-parse', 'HEAD')).stdout.trim();
}

let tmp: string | undefined;
afterEach(async () => {
  if (tmp) await fs.rm(tmp, { recursive: true, force: true });
  tmp = undefined;
});

async function setup() {
  tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'r49-corpus-'));
  const repo = path.join(tmp, 'r49');
  await fs.mkdir(repo);
  await git(repo, 'init', '-q', '-b', 'main');
  const first = await commit(repo, 'west.r49', 'first');
  const second = await commit(repo, 'east.r49', 'second');
  return { remote: `file://${repo}`, cache: path.join(tmp, 'cache'), first, second };
}

const listing = async (dir: string) =>
  (await fs.readdir(dir, { recursive: true })).map(name => name.split(path.sep).join('/')).sort();

describe('fetchCorpus', () => {
  it('checks out only archives/ at the tip of main by default', async () => {
    const { remote, cache, second } = await setup();
    const corpus = await fetchCorpus(remote, undefined, cache);
    expect(corpus.commit).toBe(second);
    expect(corpus.archives).toBe(path.join(cache, second, 'archives'));
    expect(await listing(corpus.archives)).toEqual(['example', 'example/east.r49', 'example/west.r49']);
    expect(await listing(path.join(cache, second))).not.toContain('conformance');
  }, 30_000);

  it('checks out a commit named by its short hash', async () => {
    const { remote, cache, first } = await setup();
    const corpus = await fetchCorpus(remote, first.slice(0, 7), cache);
    expect(corpus.commit).toBe(first);
    expect(await listing(corpus.archives)).toEqual(['example', 'example/west.r49']);
  }, 30_000);

  it('reuses a commit it already holds, without the remote', async () => {
    const { remote, cache, first } = await setup();
    await fetchCorpus(remote, first, cache);
    const corpus = await fetchCorpus('file:///nonexistent', first.slice(0, 7), cache);
    expect(corpus.commit).toBe(first);
  }, 30_000);
});
