// How the delay bands (D22) are named, coloured and summarised.

import type { Band, BandProbability } from './api'

export const BANDS: Band[] = ['on time', '6-15', '15-30', '30-60', '60+', 'cancelled']

export const BAND_LABELS: Record<Band, string> = {
  'on time': 'On time',
  '6-15': '6–15 min',
  '15-30': '15–30 min',
  '30-60': '30–60 min',
  '60+': '1 h or more',
  cancelled: 'Cancelled',
}

// The delay bands are ordered, so they share one blue ramp, light to dark
// (validated as an ordinal ramp); cancelled is a neutral grey. The colours
// live in index.css as --band-* so dark mode can swap them.
export const BAND_SLUGS: Record<Band, string> = {
  'on time': 'ontime',
  '6-15': 'b6',
  '15-30': 'b15',
  '30-60': 'b30',
  '60+': 'b60',
  cancelled: 'cancelled',
}

export function bandColor(band: Band): string {
  return `var(--band-${BAND_SLUGS[band]})`
}

export function bandInk(band: Band): string {
  return `var(--band-${BAND_SLUGS[band]}-ink)`
}

export function probabilityOf(bands: BandProbability[], band: Band): number {
  return bands.find((b) => b.band === band)?.probability ?? 0
}

/** A share as a whole percentage, with "<1%" for small non-zero values. */
export function percent(p: number): string {
  if (p > 0 && p < 0.005) return '<1%'
  return `${Math.round(p * 100)}%`
}

export interface Outlook {
  headline: string
  detail: string
}

/**
 * The summary on each card: on time if that's more likely than not,
 * otherwise the likeliest delay; and the chance of being late. "On time"
 * is nearly always the single biggest band, even when lateness is more
 * likely overall, so the delay bands are compared among themselves.
 */
export function outlook(bands: BandProbability[]): Outlook {
  const onTime = probabilityOf(bands, 'on time')
  const late = bands
    .filter((b) => b.band !== 'on time')
    .reduce((best, b) => (b.probability > best.probability ? b : best))
  if (onTime >= 0.5) {
    return {
      headline: 'Probably on time',
      detail: `${percent(onTime)} chance · otherwise likeliest ${delayPhrase(late.band)}`,
    }
  }
  return {
    headline: `Probably ${delayPhrase(late.band)}`,
    detail: `${percent(1 - onTime)} chance late · ${BAND_LABELS[late.band]}: ${percent(late.probability)}`,
  }
}

/** A face for the chance of being on time. */
export function face(onTime: number): string {
  if (onTime >= 0.8) return '😊'
  if (onTime >= 0.6) return '🙂'
  if (onTime >= 0.4) return '😐'
  return '😟'
}

/** "on time", "cancelled", or the delay, e.g. "6–15 min late". */
export function delayPhrase(band: Band): string {
  if (band === 'on time') return 'on time'
  if (band === 'cancelled') return 'cancelled'
  return `${BAND_LABELS[band]} late`
}

/** "09:05" from a local ISO time such as "2026-12-10T09:05:00". */
export function clock(iso: string): string {
  return iso.slice(11, 16)
}

/** "1 h 58 min" from minutes. */
export function duration(minutes: number): string {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  if (h === 0) return `${m} min`
  return m === 0 ? `${h} h` : `${h} h ${m} min`
}

/** "Thursday 10 December" from "2026-12-10". */
export function longDate(isoDate: string): string {
  const [y, m, d] = isoDate.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-GB', {
    weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC',
  })
}
