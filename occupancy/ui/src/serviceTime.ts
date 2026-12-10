/**
 * A time from an occupancy service in this page's local time, so every
 * service time on the page reads the same way. A time that does not read is
 * shown as sent. It is never compared with this page's clock.
 */

/** The local date and time. */
export function localTime(time: string): string {
  return shown(time, at => at.toLocaleString());
}

/** The local time of day alone. */
export function localTimeOfDay(time: string): string {
  return shown(time, at => at.toLocaleTimeString());
}

function shown(time: string, format: (at: Date) => string): string {
  const at = new Date(time);
  return Number.isNaN(at.getTime()) ? time : format(at);
}
