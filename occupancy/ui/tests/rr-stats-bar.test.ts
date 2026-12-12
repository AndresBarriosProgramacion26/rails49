import { describe, it, expect } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import '../src/rr-stats-bar.js';
import { RRStatsBar } from '../src/rr-stats-bar.js';

describe('rr-stats-bar', () => {
  const rows = (el: RRStatsBar) =>
    [...el.shadowRoot!.querySelectorAll('.stat')].map(r => r.textContent?.replace(/\s+/g, ' ').trim() ?? '');
  const delays = { since: '2026-11-05T09:58:12.500Z', count: 1716, max_ms: 212, median_ms: 45, mean_ms: 47.5 };

  it('is defined', () => {
    const el = document.createElement('rr-stats-bar');
    expect(el).to.be.instanceOf(RRStatsBar);
  });

  it('shows the service delay max, then the median and mean, then since', async () => {
    const el = await fixture<RRStatsBar>(html`<rr-stats-bar .delays=${delays}></rr-stats-bar>`);

    expect(rows(el)).toEqual([
      'Service delay max: 212ms',
      'Service delay median / mean: 45 / 48ms',
      `Since: ${new Date('2026-11-05T09:58:12.500Z').toLocaleString()}`,
    ]);
    expect(el.hidden).toBe(false);
  });

  it('shows no row without delays, and hides itself', async () => {
    const el = await fixture<RRStatsBar>(html`<rr-stats-bar></rr-stats-bar>`);

    expect(rows(el)).toEqual([]);
    // An empty box would still show on the picture.
    expect(el.hidden).toBe(true);
  });
});
