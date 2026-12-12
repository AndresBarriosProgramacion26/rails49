import { describe, it, expect, vi, afterEach } from 'vitest';
import { saveToService } from '../src/serviceArchive.js';
import {
  bringToMain,
  countFindings,
  loadFindings,
  openCorpusArchive,
  readCorpus,
  readCorpusStatistics,
} from '../src/serviceCorpus.js';
import { jsonBytes, serveArchive, textOf } from './serviceStandIn.js';
import {
  CLASSIFIER_TAG,
  COMMIT,
  DETECTOR_TAG,
  MAIN_COMMIT,
  corpusOptions,
} from './corpusFixture.js';

/**
 * The box's copy of the corpus, read through an occupancy service's
 * `<base>/corpus/` routes (#463), against the stand-in that answers as
 * occupancy-service's `LIVE.md` says.
 */

const BASE = '/live';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('readCorpus', () => {
  it('gives the commit the copy is at and its archives', async () => {
    serveArchive(undefined, { corpus: corpusOptions() });

    const corpus = await readCorpus(BASE);

    expect(corpus!.commit).toBe(COMMIT);
    expect(corpus!.archives).toEqual([
      { path: 'alice/yard.r49', id: 'yard', name: "Alice's Yard" },
      { path: 'bob/shed.r49', id: 'shed', name: "Bob's Shed" },
      { path: 'carol/loop.r49', id: 'loop', name: "Carol's Loop" },
    ]);
  });

  it('gives null where the service has no copy', async () => {
    serveArchive();

    expect(await readCorpus(BASE)).toBeNull();
  });
});

describe('readCorpusStatistics', () => {
  it("gives each archive's DPT, reference image hash and checked points", async () => {
    const options = corpusOptions();
    options.archives.get('bob/shed.r49')!.set(
      'images/a.jpg.json',
      jsonBytes({
        labeled_complete: true,
        labels: [],
        checked: [
          { x: 10, y: 20, reason: 'car end' },
          { x: 30.5, y: 40 },
        ],
      })
    );
    options.archives.get('carol/loop.r49')!.set('ref.jpg', new Uint8Array([7]));
    serveArchive(undefined, { corpus: options });

    const archives = await readCorpusStatistics(BASE);

    // 100 px for 10 mm, and N's gauge of about 8.97 mm.
    const dpt = 89.6875;
    const shared = '039058c6f2c0cb492c533b0a4d14ef77cc0f78abccced5287d84a1a2011cfb81';
    expect(archives).toEqual([
      { path: 'alice/yard.r49', dpt, referenceSha256: shared, checked: [] },
      {
        path: 'bob/shed.r49',
        dpt,
        referenceSha256: shared,
        checked: [
          { image: 'images/a.jpg', x: 10, y: 20, reason: 'car end' },
          { image: 'images/a.jpg', x: 30.5, y: 40, reason: null },
        ],
      },
      {
        path: 'carol/loop.r49',
        dpt,
        referenceSha256: 'ca358758f6d27e6cf45272937977a748fd88391db679ceda7dc7bf1f005ee879',
        checked: [],
      },
    ]);
  });

  it('throws where the service has no copy', async () => {
    serveArchive();

    await expect(readCorpusStatistics(BASE)).rejects.toThrow('404');
  });
});

describe('loadFindings', () => {
  it('reads both files and the model tag of each', async () => {
    serveArchive(undefined, { corpus: corpusOptions() });

    const findings = await loadFindings(BASE);

    expect(findings.served).toBe(true);
    expect(findings.files.predictions!.confidenceThreshold).toBe(0.25);
    expect(findings.files.scoredPositions!.threshold).toBe(0.5);
    expect(findings.modelTags).toEqual({ predictions: DETECTOR_TAG, scoredPositions: CLASSIFIER_TAG });
    expect(findings.refusal).toBeNull();
  });

  it('serves nothing where the service has no copy', async () => {
    serveArchive();

    const findings = await loadFindings(BASE);

    expect(findings.served).toBe(false);
    expect(findings.files).toEqual({ predictions: null, scoredPositions: null });
  });

  it('reads the one file served', async () => {
    const options = corpusOptions();
    serveArchive(undefined, {
      corpus: { ...options, findings: { 'predictions.json': options.findings!['predictions.json'] } },
    });

    const findings = await loadFindings(BASE);

    expect(findings.served).toBe(true);
    expect(findings.files.predictions).not.toBeNull();
    expect(findings.files.scoredPositions).toBeNull();
    expect(findings.modelTags).toEqual({ predictions: DETECTOR_TAG, scoredPositions: null });
  });

  it("gives a file the reader refuses as a refusal, and keeps the other's", async () => {
    const options = corpusOptions();
    serveArchive(undefined, {
      corpus: {
        ...options,
        findings: {
          ...options.findings,
          'scored-positions.json': { modelTag: CLASSIFIER_TAG, text: '{"format": "predictions-1"}' },
        },
      },
    });

    const findings = await loadFindings(BASE);

    expect(findings.served).toBe(true);
    expect(findings.files.predictions).not.toBeNull();
    expect(findings.files.scoredPositions).toBeNull();
    expect(findings.refusal).toBe(
      `The scored-positions file of ${CLASSIFIER_TAG} was not read: the scored-positions file states ` +
        'format "predictions-1", but the editor reads format "scored-positions-2"'
    );
  });
});

describe('countFindings', () => {
  it('gives each archive its count of findings, most first', async () => {
    serveArchive(undefined, { corpus: corpusOptions() });
    const corpus = (await readCorpus(BASE))!;
    const { files } = await loadFindings(BASE);

    const rows = await countFindings(BASE, corpus.archives, files);

    expect(rows.map(row => [row.path, row.findings])).toEqual([
      ['bob/shed.r49', 3],
      ['alice/yard.r49', 1],
      ['carol/loop.r49', 0],
    ]);
  });

  it("gives each archive its count of a row's findings, most first", async () => {
    const options = corpusOptions({
      yard: [
        { track: 0, carClass: 'stock.loco' },
        { track: 1, carClass: 'stock.loco' },
      ],
      shed: [
        { track: 0, carClass: 'stock.loco' },
        { track: 0, carClass: 'stock.freight' },
        { track: 1, carClass: 'stock.freight' },
      ],
    });
    serveArchive(undefined, { corpus: options });
    const corpus = (await readCorpus(BASE))!;
    const { files } = await loadFindings(BASE);

    const rows = await countFindings(BASE, corpus.archives, files, { carClass: 'stock.loco' });

    expect(rows.map(row => [row.path, row.findings])).toEqual([
      ['alice/yard.r49', 2],
      ['bob/shed.r49', 1],
      ['carol/loop.r49', 0],
    ]);
  });

  it('counts an archive that will not load as unread, last', async () => {
    const options = corpusOptions();
    options.archives.get('alice/yard.r49')!.set('images/a.jpg.json', jsonBytes({ unknown: 1 }));
    serveArchive(undefined, { corpus: options });
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const corpus = (await readCorpus(BASE))!;
    const { files } = await loadFindings(BASE);

    const rows = await countFindings(BASE, corpus.archives, files);

    expect(rows.map(row => [row.path, row.findings])).toEqual([
      ['bob/shed.r49', 3],
      ['carol/loop.r49', 0],
      ['alice/yard.r49', null],
    ]);
  });
});

describe('openCorpusArchive', () => {
  it("opens a corpus archive writable and saves to that archive's face", async () => {
    const service = serveArchive(undefined, { corpus: corpusOptions() });

    const { archive, files } = await openCorpusArchive(BASE, 'bob/shed.r49');
    expect(archive.getManifest().id).toBe('shed');
    expect(files.etag).not.toBeNull();

    const manifest = archive.getManifest();
    manifest.layout.tracks = [{ nodes: [{ x: 0, y: 400, heading: 0 }, { x: 4000, y: 400, heading: 0 }] }];
    archive.setManifest(manifest);
    expect(await saveToService(archive)).toEqual({ kind: 'wrote' });

    const saved = JSON.parse(textOf(service.corpus()!.archives.get('bob/shed.r49')!.get('manifest.json')!));
    expect(saved.id).toBe('shed');
    expect(saved.layout.tracks[0].nodes[0].y).toBe(400);
    expect(service.writes()).toEqual(['PUT /live/corpus/bob/shed.r49/manifest.json']);
  });
});

describe('bringToMain', () => {
  it("brings the copy to main and gives main's commit", async () => {
    const service = serveArchive(undefined, { corpus: corpusOptions() });

    expect(await bringToMain(BASE)).toEqual({ kind: 'moved', commit: MAIN_COMMIT });
    expect(service.corpus()!.commit).toBe(MAIN_COMMIT);
    expect(service.writes()).toEqual(['POST /live/corpus/main']);
  });

  it('names the files not yet sent where the service refuses', async () => {
    serveArchive(undefined, { corpus: corpusOptions() });
    const { archive } = await openCorpusArchive(BASE, 'alice/yard.r49');
    archive.getImages().find(image => image.filename === 'images/a.jpg')!.labeled_complete = false;
    await saveToService(archive);

    expect(await bringToMain(BASE)).toEqual({
      kind: 'unsent',
      files: ['alice/yard.r49/images/a.jpg.json'],
    });
  });

  it("gives the service's words for any other refusal", async () => {
    const service = serveArchive(undefined, { corpus: corpusOptions() });
    service.override(() =>
      new Response(JSON.stringify({ error: 'corpus/fetch', reason: 'no route to host' }), {
        status: 502,
        headers: { 'content-type': 'application/json' },
      })
    );

    expect(await bringToMain(BASE)).toEqual({
      kind: 'failed',
      message: 'The occupancy service did not bring its copy of the corpus to main: corpus/fetch (no route to host)',
    });
  });
});
