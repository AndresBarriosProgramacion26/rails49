import { describe, it, expect } from 'vitest';
import { render, svg } from 'lit';
import { renderZone, renderPendingZone, zoneMarkerStyles } from '../src/zoneMarker.js';
import type { ZoneSymbolSize } from '../src/zoneMarker.js';

/** Render a lit SVGTemplateResult into a detached <svg> and return it. */
function renderSvg(template: ReturnType<typeof svg>): SVGElement {
  const container = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  render(template, container);
  return container;
}

const size: ZoneSymbolSize = { strokePx: 2, dotPx: 12 };

const zone = [
  { x: 100, y: 100 },
  { x: 400, y: 100 },
  { x: 250, y: 300 },
];

describe('zoneMarkerStyles', () => {
  it('carries the zone rules, so the host cannot render an unstyled one', () => {
    expect(zoneMarkerStyles.cssText).toContain('.zone');
    expect(zoneMarkerStyles.cssText).toContain('.zone-pending');
  });
});

describe('renderZone', () => {
  it('draws the zone as a polygon through its points', () => {
    const el = renderSvg(renderZone(zone, size, false));
    const polygon = el.querySelector('g.zone polygon')!;
    expect(polygon.getAttribute('points')).toBe('100,100 400,100 250,300');
    expect(polygon.getAttribute('stroke-width')).toBe(String(size.strokePx));
  });

  it('draws no dots without points', () => {
    const el = renderSvg(renderZone(zone, size, false));
    expect(el.querySelectorAll('circle.point')).toHaveLength(0);
  });

  it('draws a dot at each point with points, a dotPx across', () => {
    const el = renderSvg(renderZone(zone, size, true));
    const dots = [...el.querySelectorAll('g.zone circle.point')];
    expect(dots.map(d => [Number(d.getAttribute('cx')), Number(d.getAttribute('cy'))])).toEqual([
      [100, 100],
      [400, 100],
      [250, 300],
    ]);
    expect(dots[0].getAttribute('r')).toBe(String(size.dotPx / 2));
  });
});

describe('renderPendingZone', () => {
  it('draws the zone being drawn as a pending polygon with a dot at each point', () => {
    const el = renderSvg(renderPendingZone(zone.slice(0, 2), size));
    expect(el.querySelector('g.zone')).toBeNull();
    expect(el.querySelector('g.zone-pending polygon')!.getAttribute('points')).toBe('100,100 400,100');
    expect(el.querySelectorAll('g.zone-pending circle.point')).toHaveLength(2);
  });
});
