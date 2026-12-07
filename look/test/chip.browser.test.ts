/// <reference types="@vitest/browser/providers/playwright" />
import { afterEach, describe, expect, it } from 'vitest';
import '../dist/look.css';
import '../src/index.ts';
import type { LookChip } from '../src/index.ts';

/** The tooltip's body, open, for a chip with `label`. */
async function tooltipBody(label: string) {
  document.body.innerHTML = '<look-chip>fault</look-chip>';
  const chip = document.querySelector('look-chip') as LookChip;
  chip.label = label;
  await chip.updateComplete;
  const tooltip = chip.shadowRoot!.querySelector('sl-tooltip')!;
  await tooltip.show();
  return tooltip.shadowRoot!.querySelector('[part~="body"]') as HTMLElement;
}

const lines = (body: HTMLElement) => {
  const { height } = body.getBoundingClientRect();
  const style = getComputedStyle(body);
  const padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
  return Math.round((height - padding) / parseFloat(style.lineHeight));
};

afterEach(() => {
  document.body.innerHTML = '';
});

describe('look-chip (#72)', () => {
  it('shows a label with line breaks one line each in its tooltip', async () => {
    expect(lines(await tooltipBody('one\ntwo\nthree'))).toBe(3);
  });

  it('shows a label without line breaks on one line', async () => {
    expect(lines(await tooltipBody('one two three'))).toBe(1);
  });
});
