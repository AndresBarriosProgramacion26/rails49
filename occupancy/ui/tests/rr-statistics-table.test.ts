import { describe, it, expect, vi } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import '../src/rr-statistics-table.js';
import type { RRStatisticsTable } from '../src/rr-statistics-table.js';
import type { StatisticsTable } from '../src/statisticsTable.js';

const row = (label: string, occupied: number, clear: number, falseClear: number, falseOccupied: number) => ({
  key: label,
  label,
  filter: { carClass: label },
  occupied,
  clear,
  falseClear,
  falseOccupied,
});

/** A module result, written out: the component shows it as it is. */
const TABLE: StatisticsTable = {
  pose: [row('alice/yard.r49', 30, 20, 4, 1), row('bob/shed.r49', 7, 9, 0, 2)],
  track: [row('alice/yard.r49 track 0', 30, 20, 4, 1)],
  dpt: [row('16–17 px', 37, 29, 4, 3)],
  carClass: [row('stock.loco', 12, 3, 2, 0)],
  distance: [row('0.0–0.5 g', 5, 6, 3, 2), row('0.5–1.0 g', 4, 4, 1, 0)],
  reasons: [
    { label: 'car end', checked: 2 },
    { label: 'No reason', checked: 3 },
  ],
};

async function mount(table: StatisticsTable | null) {
  const el = await fixture<RRStatisticsTable>(html`<rr-statistics-table></rr-statistics-table>`);
  el.table = table;
  await el.updateComplete;
  return el;
}

const text = (el: Element | null | undefined) => el?.textContent?.replace(/\s+/g, ' ').trim() ?? '';

describe('rr-statistics-table (#464)', () => {
  it("shows each group's rows with the module's counts", async () => {
    const el = await mount(TABLE);
    const groups = [...el.shadowRoot!.querySelectorAll('tbody')];

    expect(groups.map(group => text(group.querySelector('th')))).toEqual([
      'Pose',
      'Track',
      'DPT',
      'Car class',
      "Distance from the car's end",
      'Checked points by reason',
    ]);
    const cells = (group: Element) =>
      [...group.querySelectorAll('tr.row')].map(tr => [...tr.querySelectorAll('td')].map(td => text(td)));
    expect(cells(groups[0])).toEqual([
      ['alice/yard.r49', '30', '20', '4', '1'],
      ['bob/shed.r49', '7', '9', '0', '2'],
    ]);
    expect(cells(groups[4])).toEqual([
      ['0.0–0.5 g', '5', '6', '3', '2'],
      ['0.5–1.0 g', '4', '4', '1', '0'],
    ]);
    expect(cells(groups[5])).toEqual([
      ['car end', '2'],
      ['No reason', '3'],
    ]);
  });

  it('names its columns', async () => {
    const el = await mount(TABLE);

    expect([...el.shadowRoot!.querySelectorAll('thead th')].map(th => text(th))).toEqual([
      '',
      'Occupied',
      'Clear',
      'False clear',
      'False occupied',
    ]);
  });

  it('says so where a group has no rows', async () => {
    const el = await mount({ ...TABLE, carClass: [] });
    const group = el.shadowRoot!.querySelectorAll('tbody')[3];

    expect(group.querySelectorAll('tr.row')).toHaveLength(0);
    expect(text(group.querySelector('.none'))).toBe('None');
  });

  it('says it is counting before the table comes', async () => {
    const el = await mount(null);

    expect(el.shadowRoot!.querySelector('table')).toBeNull();
    expect(text(el.shadowRoot!.querySelector('.counting'))).toBe('Counting the statistics…');
  });

  it('fires the row picked, with the findings it counts', async () => {
    const el = await mount(TABLE);
    const picked = vi.fn();
    el.addEventListener('rr-statistics-pick', e => picked((e as CustomEvent).detail));
    const groups = el.shadowRoot!.querySelectorAll('tbody');

    groups[3].querySelector<HTMLButtonElement>('tr.row button.pick')!.click();

    expect(picked).toHaveBeenCalledWith({ row: TABLE.carClass[0] });
  });

  it('marks the row picked', async () => {
    const el = await mount(TABLE);
    el.picked = 'bob/shed.r49';
    await el.updateComplete;

    const pressed = [...el.shadowRoot!.querySelectorAll('button.pick')].map(b => b.getAttribute('aria-pressed'));
    expect(pressed).toEqual(['false', 'true', 'false', 'false', 'false', 'false', 'false']);
  });

  it('offers no pick on a row of checked points', async () => {
    const el = await mount(TABLE);
    const group = el.shadowRoot!.querySelectorAll('tbody')[5];

    expect(group.querySelector('button')).toBeNull();
  });
});
