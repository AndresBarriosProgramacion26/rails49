import { describe, it, expect } from 'vitest';
import { localTime, localTimeOfDay } from '../src/serviceTime.js';

// A time from the service, shown in this page's local time (rails49/occupancy-service#188).

const AT = '2026-11-05T10:03:41.882Z';

describe('serviceTime', () => {
  it('shows a time as the local date and time, or the time of day alone', () => {
    const local = new Date(AT);
    expect(localTime(AT)).toBe(local.toLocaleString());
    expect(localTimeOfDay(AT)).toBe(local.toLocaleTimeString());
  });

  it('shows a time that does not read as sent', () => {
    expect(localTime('this morning')).toBe('this morning');
    expect(localTimeOfDay('this morning')).toBe('this morning');
  });
});
