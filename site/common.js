// Shared helpers for the site's pages.

// Normally the longest stretch without an alert is an overnight gap of under a day. A silence longer than
// this almost always means the collector was not running (the alerts it missed cannot be fetched later),
// so charts mark these stretches instead of showing them as quiet news.
export const GAP_HOURS = 36;
const HOUR = 36e5;
const DAY = 864e5;

/** Stretches with no alerts collected: [{start, end}] in ms, from a list of alert times in any order. */
export function findGaps(times) {
  const t = Float64Array.from(times).sort();
  const gaps = [];
  for (let i = 1; i < t.length; i++) {
    if (t[i] - t[i - 1] > GAP_HOURS * HOUR) gaps.push({ start: t[i - 1], end: t[i] });
  }
  return gaps;
}

/** Gaps that overlap [lo, hi]. */
export function gapsIn(gaps, lo, hi) {
  return gaps.filter(g => g.end > lo && g.start < hi);
}

/** Days of [lo, hi] that fall inside gaps. */
export function missingDays(gaps, lo, hi) {
  return gaps.reduce((s, g) => s + Math.max(0, Math.min(hi, g.end) - Math.max(lo, g.start)), 0) / DAY;
}

const fmt = (t, withYear) => new Date(t).toLocaleDateString('en-US', {
  timeZone: 'America/New_York', month: 'short', day: 'numeric', ...(withYear ? { year: 'numeric' } : {}),
});

/** "Oct. 24 – Nov. 11, 2024 (18 days)" style list, for notes. */
export function describeGaps(gaps) {
  return gaps.map(g => {
    const sameYear = new Date(g.start).getFullYear() === new Date(g.end).getFullYear();
    const days = (g.end - g.start) / DAY;
    const len = days < 2 ? `${Math.round(days * 24)} hours` : `${Math.round(days)} days`;
    return `${fmt(g.start, !sameYear)} – ${fmt(g.end, true)} (${len})`;
  });
}

/** A sentence for a note under a chart, or '' when there are no gaps. */
export function gapSentence(gaps) {
  if (!gaps.length) return '';
  const list = describeGaps(gaps);
  const joined = list.length > 1 ? `${list.slice(0, -1).join(', ')} and ${list[list.length - 1]}` : list[0];
  return `No alerts were collected ${joined}, most likely because the collector was not running; `
    + `${gaps.length > 1 ? 'those stretches are' : 'that stretch is'} shaded, and counts there are too low.`;
}
