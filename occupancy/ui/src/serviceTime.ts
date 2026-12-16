/**
 * A time from an occupancy service in this page's local time, so every
 * service time on the page reads the same way. It is never compared with this
 * page's clock.
 */

/** The local date and time. */
export function localTime(time: string): string {
  return new Date(time).toLocaleString();
}

/** The local time of day alone. */
export function localTimeOfDay(time: string): string {
  return new Date(time).toLocaleTimeString();
}
