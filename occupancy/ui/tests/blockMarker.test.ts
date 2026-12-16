import { describe, it, expect } from 'vitest';
import { render, svg } from 'lit';
import { blockMarkerStyles, renderBlock, renderPendingBlock } from '../src/blockMarker.js';
import type { BlockDrawing, BlockSymbolSize } from '../src/blockMarker.js';
import { HIGHLIGHT_CLASS } from '../src/highlight.js';

/** Render a lit SVGTemplateResult into a detached <svg> and return it. */
function renderSvg(template: ReturnType<typeof svg>): SVGElement {
  const container = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  render(template, container);
  return container;
}

const size: BlockSymbolSize = { strokePx: 2, dotPx: 12, labelPx: 40 };

/** Big enough that the blocks below are nowhere near an edge. */
const frame = { width: 1920, height: 1080 };

const block: BlockDrawing = {
  name: 'c3',
  points: [
    { x: 100, y: 500 },
    { x: 200, y: 450 },
    { x: 300, y: 400 },
  ],
  label: 'c3: 412 mm',
  marked: false,
};

describe('blockMarkerStyles', () => {
  it('carries the block rules, so the host cannot render an unstyled one', () => {
    expect(blockMarkerStyles.cssText).toContain('.block');
  });
});

describe('renderBlock', () => {
  it('draws the block through its points, with its label at the middle one', () => {
    const el = renderSvg(renderBlock(block, size, frame));
    expect(el.querySelector('g.block')!.classList.contains('marked')).toBe(false);
    expect(el.querySelector('polyline')!.getAttribute('points')).toBe('100,500 200,450 300,400');
    const text = el.querySelector('text')!;
    expect(text.textContent).toBe('c3: 412 mm');
    expect(Number(text.getAttribute('x'))).toBeCloseTo(200 + size.dotPx);
  });

  it('marks a block with no length', () => {
    const el = renderSvg(renderBlock({ ...block, marked: true }, size, frame));
    expect(el.querySelector('g.block')!.classList.contains('marked')).toBe(true);
    expect(el.querySelector('polyline')!.getAttribute('stroke-dasharray')).toBe('12 6');
  });
});

describe('renderBlock under a reveal (#1948)', () => {
  it('carries the highlight class on the group of the band and the label', () => {
    const lit = (highlighted?: boolean) =>
      renderSvg(renderBlock(block, size, frame, highlighted)).querySelector('g.block')!.classList.contains(HIGHLIGHT_CLASS);
    expect(lit(true)).toBe(true);
    expect(lit()).toBe(false);
  });
});

describe('renderPendingBlock', () => {
  it('draws a dot at the first end', () => {
    const el = renderSvg(renderPendingBlock({ x: 100, y: 500 }, size));
    const dot = el.querySelector('g.block-pending circle')!;
    expect([dot.getAttribute('cx'), dot.getAttribute('cy')]).toEqual(['100', '500']);
  });
});
