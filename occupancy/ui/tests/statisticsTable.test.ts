import { describe, it, expect } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { readScoredPositions } from '../src/findingsFiles.js';
import { corpusStatistics, type CorpusArchive } from '../src/liveContract.js';
import { statisticsTable } from '../src/statisticsTable.js';

/**
 * The statistics table (#464) on the example files in `tests/statistics/`:
 * a scored-positions file, the corpus list and the statistics answer. The
 * counts below are worked out by hand from those files.
 *
 * `alice/yard.r49` and `alice/yard-b.r49` share a reference image, so they are
 * one pose; `bob/shed.r49` is another. The file's image of archive `gone` is
 * of no archive in the corpus.
 */

const examples = path.resolve(__dirname, 'statistics');
const read = (name: string) => fs.readFileSync(path.join(examples, name), 'utf8');

const scored = readScoredPositions(read('scored-positions.json'));
const corpus = (JSON.parse(read('corpus.json')) as { archives: CorpusArchive[] }).archives;
const archives = corpusStatistics(JSON.parse(read('statistics.json')));
const table = statisticsTable(scored, corpus, archives);

const YARD = 'alice/yard-b.r49, alice/yard.r49';
const SHED = 'bob/shed.r49';

describe('statisticsTable', () => {
  it('counts per pose, where archives that share a reference image are one pose', () => {
    expect(table.pose).toMatchObject([
      { label: YARD, occupied: 3, clear: 3, falseClear: 2, falseOccupied: 2 },
      { label: SHED, occupied: 1, clear: 1, falseClear: 1, falseOccupied: 0 },
    ]);
  });

  it('counts per track of a pose', () => {
    expect(table.track).toMatchObject([
      { label: `${YARD} track 0`, occupied: 2, clear: 2, falseClear: 1, falseOccupied: 1 },
      { label: `${YARD} track 1`, occupied: 1, clear: 1, falseClear: 1, falseOccupied: 1 },
      { label: `${SHED} track 0`, occupied: 1, clear: 1, falseClear: 1, falseOccupied: 0 },
    ]);
  });

  it('counts by DPT, in steps of one pixel', () => {
    expect(table.dpt).toMatchObject([
      { label: '16–17 px', occupied: 3, clear: 3, falseClear: 2, falseOccupied: 2 },
      { label: '22–23 px', occupied: 1, clear: 1, falseClear: 1, falseOccupied: 0 },
    ]);
  });

  it('counts by car class', () => {
    expect(table.carClass).toMatchObject([
      { label: 'stock.freight', occupied: 2, clear: 2, falseClear: 1, falseOccupied: 1 },
      { label: 'stock.loco', occupied: 2, clear: 0, falseClear: 2, falseOccupied: 0 },
    ]);
  });

  it("counts by distance from the car's end in half-gauge steps, and leaves out a track with no car", () => {
    expect(table.distance).toMatchObject([
      { label: '0.0–0.5 g', occupied: 1, clear: 1, falseClear: 1, falseOccupied: 1 },
      { label: '0.5–1.0 g', occupied: 1, clear: 0, falseClear: 1, falseOccupied: 0 },
      { label: '1.0–1.5 g', occupied: 1, clear: 1, falseClear: 0, falseOccupied: 0 },
      { label: '3.0–3.5 g', occupied: 1, clear: 0, falseClear: 1, falseOccupied: 0 },
    ]);
  });

  it("counts checked points by reason, in r49's order, with those of no reason last", () => {
    expect(table.reasons).toEqual([
      { label: 'shadow or light', checked: 2 },
      { label: 'car end', checked: 1 },
      { label: 'No reason', checked: 3 },
    ]);
  });

  it('names the findings each row counts, by archive id, track, car class and step of distance', () => {
    const filters = (rows: readonly { filter: unknown }[]) => rows.map(row => row.filter);
    expect(filters(table.pose)).toEqual([{ archives: ['yard-b', 'yard'] }, { archives: ['shed'] }]);
    expect(filters(table.track)).toEqual([
      { archives: ['yard-b', 'yard'], track: 0 },
      { archives: ['yard-b', 'yard'], track: 1 },
      { archives: ['shed'], track: 0 },
    ]);
    expect(filters(table.dpt)).toEqual([{ archives: ['yard-b', 'yard'] }, { archives: ['shed'] }]);
    expect(filters(table.carClass)).toEqual([{ carClass: 'stock.freight' }, { carClass: 'stock.loco' }]);
    expect(filters(table.distance)).toEqual([{ endStep: 0 }, { endStep: 1 }, { endStep: 2 }, { endStep: 6 }]);
  });

  it('gives each row a key no other row has', () => {
    const keys = [table.pose, table.track, table.dpt, table.carClass, table.distance].flat().map(row => row.key);
    expect(new Set(keys).size).toBe(keys.length);
  });

  it('makes a pose of an archive with no reference image by itself', () => {
    const lone = archives.map(archive =>
      archive.path === 'alice/yard-b.r49' ? { ...archive, referenceSha256: null } : archive
    );
    expect(statisticsTable(scored, corpus, lone).pose.map(row => row.label)).toEqual([
      'alice/yard-b.r49',
      'alice/yard.r49',
      SHED,
    ]);
  });

  it('counts only checked points with no scored-positions file', () => {
    const none = statisticsTable(null, corpus, archives);
    expect([none.pose, none.track, none.dpt, none.carClass, none.distance]).toEqual([[], [], [], [], []]);
    expect(none.reasons).toEqual(table.reasons);
  });
});
