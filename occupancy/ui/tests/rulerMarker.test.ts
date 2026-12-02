import { describe, it, expect } from 'vitest';
import { render, svg } from 'lit';
import { renderRuler, rulerMarkerStyles } from '../src/rulerMarker.js';
import type { RulerDrawing, RulerSymbolSize } from '../src/rulerMarker.js';

/** Render a lit SVGTemplateResult into a detached <svg> and return it. */
function renderSvg(template: ReturnType<typeof svg>): SVGElement {
  const container = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  render(template, container);
  return container;
}

const size: RulerSymbolSize = { strokePx: 2, dotPx: 12, labelPx: 40 };

/** Big enough that the marks below are nowhere near an edge. */
const frame = { width: 1920, height: 1080 };

/** Three marks: a leg along a curve, then a straight one. */
const ruler: RulerDrawing = {
  marks: [
    { x: 100, y: 500 },
    { x: 300, y: 400 },
    { x: 600, y: 400 },
  ],
  legs: [
    [
      { x: 100, y: 500 },
      { x: 180, y: 430 },
      { x: 300, y: 400 },
    ],
    [
      { x: 300, y: 400 },
      { x: 600, y: 400 },
    ],
  ],
  label: '412 mm at 0 mm',
};

describe('rulerMarkerStyles', () => {
  it('carries the ruler rules, so the host cannot render an unstyled one', () => {
    expect(rulerMarkerStyles.cssText).toContain('.ruler');
  });

  it('does not pin the label placement in CSS, which would beat the flipped attribute', () => {
    expect(rulerMarkerStyles.cssText).not.toContain('dominant-baseline:');
    expect(rulerMarkerStyles.cssText).not.toContain('text-anchor:');
  });
});

describe('renderRuler', () => {
  it('draws a dot per mark at its pixel, a dotPx across', () => {
    const el = renderSvg(renderRuler(ruler, size, frame));
    const dots = [...el.querySelectorAll('circle.mark')];
    expect(dots.map(d => [Number(d.getAttribute('cx')), Number(d.getAttribute('cy'))])).toEqual([
      [100, 500],
      [300, 400],
      [600, 400],
    ]);
    expect(dots[0].getAttribute('r')).toBe(String(size.dotPx / 2));
  });

  it('draws each leg as a polyline through its points', () => {
    const el = renderSvg(renderRuler(ruler, size, frame));
    const legs = [...el.querySelectorAll('polyline.leg')];
    expect(legs.map(l => l.getAttribute('points'))).toEqual(['100,500 180,430 300,400', '300,400 600,400']);
    expect(legs[0].getAttribute('stroke-width')).toBe(String(size.strokePx));
  });

  it('draws the label beside the last mark, up and to the right', () => {
    const text = renderSvg(renderRuler(ruler, size, frame)).querySelector('text')!;
    expect(text.textContent).toBe('412 mm at 0 mm');
    expect(text.getAttribute('text-anchor')).toBe('start');
    expect(text.getAttribute('dominant-baseline')).toBe('text-after-edge');
    expect(Number(text.getAttribute('x'))).toBeGreaterThan(600);
    expect(Number(text.getAttribute('y'))).toBeLessThan(400);
    expect(text.getAttribute('font-size')).toBe(String(size.labelPx));
  });

  it('flips the label inwards beside a last mark at the top right corner', () => {
    const corner = { x: frame.width - 10, y: 5 };
    const el = renderSvg(renderRuler({ ...ruler, marks: [...ruler.marks.slice(0, 2), corner] }, size, frame));
    const text = el.querySelector('text')!;
    expect(text.getAttribute('text-anchor')).toBe('end');
    expect(text.getAttribute('dominant-baseline')).toBe('text-before-edge');
    expect(Number(text.getAttribute('x'))).toBeLessThan(corner.x);
    expect(Number(text.getAttribute('y'))).toBeGreaterThan(corner.y);
  });

  it('draws no label without a total', () => {
    const el = renderSvg(renderRuler({ ...ruler, label: null }, size, frame));
    expect(el.querySelector('text')).toBeNull();
  });

  it('draws one dot and no leg for a single mark', () => {
    const el = renderSvg(renderRuler({ marks: [{ x: 100, y: 500 }], legs: [], label: null }, size, frame));
    expect(el.querySelectorAll('circle.mark')).toHaveLength(1);
    expect(el.querySelectorAll('polyline.leg')).toHaveLength(0);
  });
});
