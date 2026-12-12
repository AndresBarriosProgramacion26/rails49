import fs from 'fs';
import path from 'path';
import { describe, expect, it } from 'vitest';
import { readPredictions, readScoredPositions } from '../src/findingsFiles.js';

/** The example files `docs/SYSTEM.md` § Findings files defines, which the trainers' writers copy. */
const examples = path.resolve(__dirname, '../../docs/findings');

function example(name: string): string {
  return fs.readFileSync(path.join(examples, name), 'utf8');
}

describe('readPredictions', () => {
  it('reads the example file', () => {
    const predictions = readPredictions(example('predictions.json'));

    expect(predictions.r49Commit).toBe('8d0e41a3b7c2f95e6a1d4c07b3e9f2a5c6d81b40');
    expect(predictions.confidenceThreshold).toBe(0.25);
    expect(predictions.confidenceFloor).toBe(0.05);
    expect(predictions.images.map(i => [i.archive, i.filename, i.mainModel, i.boxes.length])).toEqual([
      ['example-a', 'images/IMG_0001.jpg', true, 2],
      ['example-a', 'images/IMG_0002.jpg', false, 0],
      ['example-b', 'images/capture_0001.jpg', false, 1],
    ]);
    expect(predictions.images[0].boxes[1]).toEqual({
      centre: { x: 2050.0, y: 1490.2 },
      length: 380.4,
      width: 101.0,
      angle: -1.4802,
      class: 'stock',
      confidence: 0.12,
    });
  });

  it('refuses a file in another format, naming the format found and the one expected', () => {
    expect(() => readPredictions(example('scored-positions.json'))).toThrow(
      'the predictions file states format "scored-positions-2", but the editor reads format "predictions-1"'
    );
  });

  it('refuses a file that states no format', () => {
    const { format: _, ...rest } = JSON.parse(example('predictions.json'));
    expect(() => readPredictions(JSON.stringify(rest))).toThrow(
      'the predictions file states no format, but the editor reads format "predictions-1"'
    );
  });

  it('refuses a file without a field, naming it', () => {
    const file = JSON.parse(example('predictions.json'));
    delete file.images[2].boxes[0].confidence;
    expect(() => readPredictions(JSON.stringify(file))).toThrow(
      'the predictions file has no number at images[2].boxes[0].confidence'
    );
  });
});

describe('readScoredPositions', () => {
  it('reads the example file', () => {
    const scored = readScoredPositions(example('scored-positions.json'));

    expect(scored.r49Commit).toBeNull();
    expect(scored.threshold).toBe(0.42);
    expect(scored.patch).toEqual({ acrossG: 3, alongG: 6 });
    expect(scored.images.map(i => [i.archive, i.filename, i.tracks.map(t => t.track)])).toEqual([
      ['example-a', 'images/IMG_0001.jpg', [0, 2]],
      ['example-b', 'images/capture_0001.jpg', [1]],
    ]);
    const track = scored.images[0].tracks[0];
    expect(track.positions.map(p => p.alongG)).toEqual([0, 1, 2, 3, 5, 6]);
    expect(track.positions[1]).toEqual({
      alongG: 1,
      point: { x: 1020, y: 815 },
      label: 'clear',
      score: 0.6071,
      endG: 0.6,
      carClass: 'stock.loco.steam',
    });
    expect(track.positions[2].label).toBe('occupied');
    expect(scored.images[0].tracks[1].positions.map(p => [p.endG, p.carClass])).toEqual([
      [null, null],
      [null, null],
    ]);
  });

  it('refuses a scored-positions-1 file by name', () => {
    const file = JSON.parse(example('scored-positions.json'));
    file.format = 'scored-positions-1';
    expect(() => readScoredPositions(JSON.stringify(file))).toThrow(
      'the scored-positions file states format "scored-positions-1", but the editor reads format "scored-positions-2"'
    );
  });

  it('refuses a track whose end_g is shorter than its score, naming the field', () => {
    const file = JSON.parse(example('scored-positions.json'));
    file.images[0].tracks[0].end_g.pop();
    expect(() => readScoredPositions(JSON.stringify(file))).toThrow(
      'the scored-positions file has 5 entries at images[0].tracks[0].end_g, not 6'
    );
  });

  it('refuses a car class that is neither a string nor null, naming the field', () => {
    const file = JSON.parse(example('scored-positions.json'));
    file.images[1].tracks[0].car_class[0] = 3;
    expect(() => readScoredPositions(JSON.stringify(file))).toThrow(
      'the scored-positions file has a value that is not a string or null at images[1].tracks[0].car_class'
    );
  });

  it('refuses a file in another format, naming the format found and the one expected', () => {
    expect(() => readScoredPositions(example('predictions.json'))).toThrow(
      'the scored-positions file states format "predictions-1", but the editor reads format "scored-positions-2"'
    );
  });

  it('refuses a file that states no format', () => {
    const { format: _, ...rest } = JSON.parse(example('scored-positions.json'));
    expect(() => readScoredPositions(JSON.stringify(rest))).toThrow(
      'the scored-positions file states no format, but the editor reads format "scored-positions-2"'
    );
  });

  it('refuses a track whose columns differ in length', () => {
    const file = JSON.parse(example('scored-positions.json'));
    file.images[0].tracks[1].score.pop();
    expect(() => readScoredPositions(JSON.stringify(file))).toThrow(
      'the scored-positions file has 1 entries at images[0].tracks[1].score, not 2'
    );
  });

  it('refuses a track index that is not an integer, naming it', () => {
    const file = JSON.parse(example('scored-positions.json'));
    file.images[1].tracks[0].track = 1.5;
    expect(() => readScoredPositions(JSON.stringify(file))).toThrow(
      'the scored-positions file has no integer at images[1].tracks[0].track'
    );
  });

  it('refuses a position along the track that is not an integer, naming the list', () => {
    const file = JSON.parse(example('scored-positions.json'));
    file.images[0].tracks[1].along_g[1] = 4.5;
    expect(() => readScoredPositions(JSON.stringify(file))).toThrow(
      'the scored-positions file has a value that is not an integer at images[0].tracks[1].along_g'
    );
  });

  it('refuses an r49 commit that is neither a string nor null', () => {
    const file = JSON.parse(example('scored-positions.json'));
    delete file.r49_commit;
    expect(() => readScoredPositions(JSON.stringify(file))).toThrow(
      'the scored-positions file has no string or null at r49_commit'
    );
  });
});
