import { describe, expect, it } from 'vitest'
import type { BandProbability } from './api'
import { BANDS, clock, delayPhrase, duration, face, longDate, outlook, percent, probabilityOf } from './bands'

const bands: BandProbability[] = BANDS.map((band, i) => ({ band, probability: [0.6, 0.2, 0.1, 0.05, 0.03, 0.02][i] }))

describe('bands', () => {
  it('formats shares as whole percentages, with <1% for tiny ones', () => {
    expect(percent(0.724)).toBe('72%')
    expect(percent(0.003)).toBe('<1%')
    expect(percent(0)).toBe('0%')
  })

  it('looks up a band', () => {
    expect(probabilityOf(bands, '6-15')).toBe(0.2)
  })

  it('says on time when that is more likely than not, with the likeliest delay otherwise', () => {
    expect(outlook(bands)).toEqual({
      headline: 'Probably on time',
      detail: '60% chance · otherwise likeliest 6–15 min late',
    })
  })

  it('names the likeliest delay when lateness is more likely, even if on time is the biggest band', () => {
    const late = BANDS.map((band, i) => ({ band, probability: [0.41, 0.3, 0.16, 0.07, 0.03, 0.03][i] }))
    expect(outlook(late)).toEqual({ headline: 'Probably 6–15 min late', detail: '59% chance late · 6–15 min: 30%' })
  })

  it('can expect a cancellation', () => {
    const cancelled = BANDS.map((band, i) => ({ band, probability: [0.3, 0.1, 0.05, 0.05, 0.05, 0.45][i] }))
    expect(outlook(cancelled).headline).toBe('Probably cancelled')
  })

  it('gets friendlier as the chance of being on time rises', () => {
    expect(face(0.9)).toBe('😊')
    expect(face(0.7)).toBe('🙂')
    expect(face(0.5)).toBe('😐')
    expect(face(0.2)).toBe('😟')
  })

  it('names each delay band', () => {
    expect(delayPhrase('on time')).toBe('on time')
    expect(delayPhrase('6-15')).toBe('6–15 min late')
    expect(delayPhrase('60+')).toBe('1 h or more late')
    expect(delayPhrase('cancelled')).toBe('cancelled')
  })

  it('formats clock times, durations and dates', () => {
    expect(clock('2026-12-10T09:05:00')).toBe('09:05')
    expect(duration(118)).toBe('1 h 58 min')
    expect(duration(120)).toBe('2 h')
    expect(duration(45)).toBe('45 min')
    expect(longDate('2026-12-10')).toBe('Thursday 10 December')
  })
})
