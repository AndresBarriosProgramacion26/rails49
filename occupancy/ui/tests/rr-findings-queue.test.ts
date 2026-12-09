import { describe, it, expect } from 'vitest';
import { fixture, html, oneEvent } from '@open-wc/testing';
import type { Detection } from '@rails49/detector';
import '../src/rr-findings-queue.js';
import type { RRFindingsQueue } from '../src/rr-findings-queue.js';
import type { DetectorFinding } from '../src/findingsQueue.js';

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

function text(el: RRFindingsQueue, selector: string) {
  return el.shadowRoot!.querySelector(selector)!.textContent!.replace(/\s+/g, ' ').trim();
}

function press(key: string) {
  window.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
}

describe('rr-findings-queue', () => {
  async function render(finding: DetectorFinding | null = PHANTOM) {
    return fixture<RRFindingsQueue>(html`<rr-findings-queue
      .finding=${finding}
      .position=${finding ? 2 : 0}
      .total=${5}
      .r49Commit=${'8d0e41a3b7c2f95e6a1d4c07b3e9f2a5c6d81b40'}
      .elsewhere=${3}
      .canPrevious=${true}
      .canNext=${true}
    ></rr-findings-queue>`);
  }

  it("shows the file's r49 commit and its entries for other archives", async () => {
    const el = await render();

    expect(text(el, '.file')).to.contain('8d0e41a');
    expect(text(el, '.file')).to.contain('3 entries for other archives');
  });

  it('says when the file was made from no r49 commit', async () => {
    const el = await render();
    el.r49Commit = null;
    await el.updateComplete;

    expect(text(el, '.file')).to.contain('no r49 commit');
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
