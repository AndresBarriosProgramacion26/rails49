import { describe, it, expect } from 'vitest';
import { render, svg } from 'lit';
import { renderCheckedPoint, checkedMarkerStyles } from '../src/checkedMarker.js';

/** Render a lit SVGTemplateResult into a detached <svg> and return it. */
function renderSvg(template: ReturnType<typeof svg>): SVGElement {
  const container = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  render(template, container);
  return container;
}

describe('checkedMarkerStyles', () => {
  it('carries the checked point rules, so the host cannot render an unstyled one', () => {
    expect(checkedMarkerStyles.cssText).toContain('checked-point');
  });
});

describe('renderCheckedPoint()', () => {
  it('draws a disc centred on the pixel, half the symbol size across, with a tick in it', () => {
    const el = renderSvg(renderCheckedPoint({ x: 100, y: 200 }, 40));

    const circle = el.querySelector('.checked-point circle')!;
    expect(circle.getAttribute('cx')).toBe('100');
    expect(circle.getAttribute('cy')).toBe('200');
    expect(circle.getAttribute('r')).toBe('10');
    expect(el.querySelector('.checked-point path')!.getAttribute('d')).toMatch(/^M /);
  });
});
