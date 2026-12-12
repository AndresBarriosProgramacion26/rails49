import { describe, it, expect } from 'vitest';
import { CHECKED_REASONS } from '@rails49/r49';
import { fixture, html, oneEvent } from '@open-wc/testing';
import type { Detection } from '../src/detection.js';
import '../src/rr-findings-queue.js';
import type { FindingsReasonDetail, FindingsStepDetail, RRFindingsQueue } from '../src/rr-findings-queue.js';
import type { ClassifierFinding, DetectorFinding, QueuedFinding } from '../src/findingsQueue.js';

const BOX: Detection = {
  centre: { x: 50, y: 0 },
  length: 100,
  width: 20,
  angle: 0,
  class: 'stock',
  confidence: 0.83,
};

const PHANTOM: DetectorFinding = {
  model: 'detector',
  kind: 'phantom',
  filename: 'a.jpg',
  score: 0.83,
  match: { kind: 'phantom', label: null, detection: BOX, iou: null, deviation: null },
};

const FALSE_CLEAR: ClassifierFinding = {
  model: 'classifier',
  kind: 'false-clear',
  filename: 'a.jpg',
  score: 0.71,
  track: 0,
  positions: [4, 5, 6].map(alongG => ({
    alongG,
    point: { x: alongG * 10, y: 0 },
    label: 'occupied' as const,
    score: 0.29,
    endG: 1,
    carClass: 'stock',
  })),
  labels: [],
};

const COMMIT = '8d0e41a3b7c2f95e6a1d4c07b3e9f2a5c6d81b40';

function text(el: RRFindingsQueue, selector: string) {
  return el.shadowRoot!.querySelector(selector)!.textContent!.replace(/\s+/g, ' ').trim();
}

function texts(el: RRFindingsQueue, selector: string) {
  return [...el.shadowRoot!.querySelectorAll(selector)].map(node =>
    node.textContent!.replace(/\s+/g, ' ').trim()
  );
}

function press(key: string) {
  window.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
}

describe('rr-findings-queue', () => {
  async function render(finding: QueuedFinding | null = PHANTOM) {
    return fixture<RRFindingsQueue>(html`<rr-findings-queue
      .finding=${finding}
      .position=${finding ? 2 : 0}
      .total=${5}
      .files=${[{ name: 'Predictions', r49Commit: COMMIT, elsewhere: 3 }]}
      .canPrevious=${true}
      .canNext=${true}
    ></rr-findings-queue>`);
  }

  it("shows the file's r49 commit and its entries for other archives", async () => {
    const el = await render();

    expect(text(el, '.file')).to.contain('Predictions from r49 8d0e41a');
    expect(text(el, '.file')).to.contain('3 entries for other archives');
  });

  it('shows each open file', async () => {
    const el = await render();
    el.files = [
      { name: 'Predictions', r49Commit: COMMIT, elsewhere: 3 },
      { name: 'Scored positions', r49Commit: null, elsewhere: 1 },
    ];
    await el.updateComplete;

    expect(texts(el, '.file')).to.deep.equal([
      'Predictions from r49 8d0e41a · 3 entries for other archives',
      'Scored positions from no r49 commit · 1 entry for other archives',
    ]);
  });

  it("shows a classifier finding's kind, score and stretch", async () => {
    const el = await render(FALSE_CLEAR);

    expect(text(el, '.kind')).to.equal('False clear');
    expect(text(el, '.score')).to.equal('score 0.71');
    expect(text(el, '.description')).to.equal(
      'Scored clear where the labels say occupied — 3 positions'
    );
  });

  it("shows the finding's kind and score, and where it is in the queue", async () => {
    const el = await render();

    expect(text(el, '.kind')).to.equal('Phantom box');
    expect(text(el, '.score')).to.equal('score 0.83');
    expect(text(el, '.counter')).to.equal('2 of 5');
  });

  it('says so on an image with no findings', async () => {
    const el = await render(null);

    expect(text(el, '.finding')).to.contain('No findings on this image');
    expect(text(el, '.counter')).to.equal('5 findings');
  });

  it('asks for a step on with the down arrow or j, and back with the up arrow or k', async () => {
    const el = await render();

    for (const [key, delta] of [
      ['ArrowDown', 1],
      ['j', 1],
      ['ArrowUp', -1],
      ['k', -1],
    ] as const) {
      setTimeout(() => press(key));
      const event = await oneEvent(el, 'rr-findings-step');
      expect(event.detail).to.deep.equal({ delta });
    }
  });

  it('asks for a step from its buttons, and disables one with nowhere to go', async () => {
    const el = await render();
    el.canNext = false;
    await el.updateComplete;

    const [previous, next] = el.shadowRoot!.querySelectorAll('sl-button');
    expect(next.disabled).to.be.true;
    setTimeout(() => previous.click());
    const event = await oneEvent(el, 'rr-findings-step');
    expect(event.detail).to.deep.equal({ delta: -1 });
  });

  it('shows the count of findings hidden by checked points', async () => {
    const el = await render();
    el.hiddenByChecked = 4;
    await el.updateComplete;

    expect(text(el, '.hidden')).to.equal('4 hidden by checked points');
  });

  it('names the row of the statistics table picked, and asks to clear it from its button', async () => {
    const el = await render();
    expect(el.shadowRoot!.querySelector('.row-filter')).to.equal(null);

    el.rowLabel = 'stock.loco';
    await el.updateComplete;
    expect(text(el, '.row-filter')).to.contain('Only stock.loco');

    setTimeout(() => el.shadowRoot!.querySelector<HTMLElement>('.row-filter sl-button')!.click());
    await oneEvent(el, 'rr-findings-clear');
  });

  it('asks for a check with c or its button, and not with a modifier held', async () => {
    const el = await render();
    el.canCheck = true;
    await el.updateComplete;
    let checks = 0;
    el.addEventListener('rr-findings-check', () => checks++);

    press('c');
    el.shadowRoot!.querySelector<HTMLElement>('sl-button.check')!.click();
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'c', metaKey: true }));
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'c', ctrlKey: true }));

    expect(checks).to.equal(2);
  });

  describe('a reason for the point just set (#462)', () => {
    async function checking() {
      const el = await render();
      el.canCheck = true;
      await el.updateComplete;
      const events: string[] = [];
      el.addEventListener('rr-findings-check', () => events.push('check'));
      el.addEventListener('rr-findings-reason', e =>
        events.push(`reason ${(e as CustomEvent<FindingsReasonDetail>).detail.reason}`)
      );
      el.addEventListener('rr-findings-step', e =>
        events.push(`step ${(e as CustomEvent<FindingsStepDetail>).detail.delta}`)
      );
      return { el, events };
    }

    it("offers no reason before a check, and r49's reasons in its order after one", async () => {
      const { el } = await checking();
      expect(texts(el, '.reason')).to.deep.equal([]);

      press('c');
      await el.updateComplete;

      expect(texts(el, '.reason')).to.deep.equal(CHECKED_REASONS.map((r, i) => `${i + 1} ${r}`));
    });

    it('the key sets the point, and one more key sets its reason', async () => {
      const { el, events } = await checking();

      press('c');
      press('2');
      await el.updateComplete;

      expect(events).to.deep.equal(['check', `reason ${CHECKED_REASONS[1]}`]);
      expect(texts(el, '.reason')).to.deep.equal([]);
    });

    it('a click on a reason sets it', async () => {
      const { el, events } = await checking();
      press('c');
      await el.updateComplete;

      el.shadowRoot!.querySelectorAll<HTMLElement>('sl-button.reason')[4].click();

      expect(events).to.deep.equal(['check', `reason ${CHECKED_REASONS[4]}`]);
    });

    it('a step without that key leaves the point with no reason, and a digit after it does nothing', async () => {
      const { el, events } = await checking();

      press('c');
      press('j');
      press('1');
      await el.updateComplete;

      expect(events).to.deep.equal(['check', 'step 1']);
      expect(texts(el, '.reason')).to.deep.equal([]);
    });

    it('takes no digit before a check', async () => {
      const { events } = await checking();

      press('1');

      expect(events).to.deep.equal([]);
    });
  });

  it('asks for no check while it cannot, and disables its button', async () => {
    const el = await render(null);
    let checks = 0;
    el.addEventListener('rr-findings-check', () => checks++);

    press('c');

    expect(checks).to.equal(0);
    expect(el.shadowRoot!.querySelector<HTMLButtonElement>('sl-button.check')!.disabled).to.be.true;
  });

  it('declines a key typed into a field', async () => {
    const el = await render();
    let stepped = false;
    el.addEventListener('rr-findings-step', () => (stepped = true));

    const input = document.createElement('input');
    document.body.appendChild(input);
    const event = new KeyboardEvent('keydown', { key: 'j', bubbles: true });
    Object.defineProperty(event, 'composedPath', { value: () => [input] });
    window.dispatchEvent(event);
    input.remove();

    expect(stepped).to.be.false;
  });
});
