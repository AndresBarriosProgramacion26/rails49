import { describe, it, expect } from 'vitest';
import { fixture, html } from '@open-wc/testing';
import '../src/rr-corpus-list.js';
import type { CorpusOpenDetail, RRCorpusList } from '../src/rr-corpus-list.js';
import type { CorpusRow } from '../src/serviceCorpus.js';

const ROWS: CorpusRow[] = [
  { path: 'bob/shed.r49', id: 'shed', name: "Bob's Shed", findings: 3 },
  { path: 'alice/yard.r49', id: 'yard', name: "Alice's Yard", findings: 1 },
  { path: 'dave/attic.r49', id: 'attic', name: null, findings: null },
];

const COMMIT = '0123456789abcdef0123456789abcdef01234567';

async function mount(props: Partial<RRCorpusList> = {}) {
  const el = await fixture<RRCorpusList>(html`<rr-corpus-list></rr-corpus-list>`);
  Object.assign(el, { commit: COMMIT, rows: ROWS, ...props });
  await el.updateComplete;
  return el;
}

const text = (el: Element | null | undefined) => el?.textContent?.replace(/\s+/g, ' ').trim() ?? '';

describe('rr-corpus-list (#463)', () => {
  it('lists each archive with its count of findings, in the order given', async () => {
    const el = await mount();
    const rows = [...el.shadowRoot!.querySelectorAll('.archive')];

    expect(rows.map(row => text(row.querySelector('.name')))).toEqual([
      "Bob's Shed",
      "Alice's Yard",
      'dave/attic.r49',
    ]);
    expect(rows.map(row => text(row.querySelector('.count')))).toEqual(['3', '1', 'not read']);
  });

  it('names the row of the statistics table its counts are for', async () => {
    const plain = await mount();
    expect(plain.shadowRoot!.querySelector('.row-picked')).toBeNull();

    const el = await mount({ rowLabel: 'stock.loco' });
    expect(text(el.shadowRoot!.querySelector('.row-picked'))).toBe('Findings of stock.loco');
  });

  it('says it is counting before the rows come', async () => {
    const el = await mount({ rows: null });

    expect(el.shadowRoot!.querySelectorAll('.archive')).toHaveLength(0);
    expect(text(el.shadowRoot!.querySelector('.counting'))).toBe('Counting the findings…');
  });

  it('sends the path of the archive picked', async () => {
    const el = await mount();
    const picked: string[] = [];
    el.addEventListener('rr-corpus-open', e => picked.push((e as CustomEvent<CorpusOpenDetail>).detail.path));

    el.shadowRoot!.querySelectorAll<HTMLElement>('.archive')[1].click();

    expect(picked).toEqual(['alice/yard.r49']);
  });

  it('marks the archive open', async () => {
    const el = await mount({ open: 'alice/yard.r49' });
    const rows = [...el.shadowRoot!.querySelectorAll('.archive')];

    expect(rows.map(row => row.getAttribute('aria-current'))).toEqual(['false', 'true', 'false']);
  });

  it('shows the commit the copy is at and the model tag of each file', async () => {
    const el = await mount({
      modelTags: { predictions: 'model-2026-12-10b', scoredPositions: 'classifier-2026-12-11' },
    });

    expect(text(el.shadowRoot!.querySelector('.commit'))).toBe('Copy of the corpus at 0123456');
    expect(el.shadowRoot!.querySelector('.commit')!.getAttribute('title')).toBe(COMMIT);
    expect([...el.shadowRoot!.querySelectorAll('.model-tag')].map(text)).toEqual([
      'Predictions from model-2026-12-10b',
      'Scored positions from classifier-2026-12-11',
    ]);
  });

  it('names no model tag for a file not served', async () => {
    const el = await mount({ modelTags: { predictions: 'model-2026-12-10b', scoredPositions: null } });

    expect([...el.shadowRoot!.querySelectorAll('.model-tag')].map(text)).toEqual([
      'Predictions from model-2026-12-10b',
      'No scored-positions file',
    ]);
  });

  it('asks for the copy to be brought to main', async () => {
    const el = await mount();
    let asked = 0;
    el.addEventListener('rr-corpus-main', () => asked++);

    el.shadowRoot!.querySelector<HTMLElement>('.main')!.click();

    expect(asked).toBe(1);
  });

  it('turns the button off while the copy is being brought to main', async () => {
    const el = await mount({ busy: true });

    expect(el.shadowRoot!.querySelector('.main')!.hasAttribute('disabled')).toBe(true);
  });

  it('lists the files not yet sent after a refusal', async () => {
    const el = await mount({ unsent: ['alice/yard.r49/images/a.jpg.json', 'bob/shed.r49/images/b.jpg'] });

    expect(text(el.shadowRoot!.querySelector('.unsent p'))).toBe(
      'The copy was not brought to main. These changes are not yet sent:'
    );
    expect([...el.shadowRoot!.querySelectorAll('.unsent li')].map(text)).toEqual([
      'alice/yard.r49/images/a.jpg.json',
      'bob/shed.r49/images/b.jpg',
    ]);
  });

  it('puts its children under the archives (#464)', async () => {
    const el = await mount();
    const slot = el.shadowRoot!.querySelector('slot')!;

    expect(slot.previousElementSibling!.classList.contains('archives')).toBe(true);
  });
});
