import { describe, expect, it } from 'vitest'
import type { BandProbability } from './api'
import { BANDS, clock, duration, longDate, mood, mostLikely, percent, probabilityOf } from './bands'

const bands: BandProbability[] = BANDS.map((band, i) => ({ band, probability: [0.6, 0.2, 0.1, 0.05, 0.03, 0.02][i] }))

describe('bands', () => {
  it('formats shares as whole percentages, with <1% for tiny ones', () => {
    expect(percent(0.724)).toBe('72%')
    expect(percent(0.003)).toBe('<1%')
    expect(percent(0)).toBe('0%')
  })

  it('looks up a band and finds the most likely one', () => {
    expect(probabilityOf(bands, '6-15')).toBe(0.2)
    expect(mostLikely(bands)).toBe('on time')
  })

  it('gets friendlier as the chance of being on time rises', () => {
    expect(mood(0.9).face).toBe('😊')
    expect(mood(0.7).face).toBe('🙂')
    expect(mood(0.5).face).toBe('😐')
    expect(mood(0.2).face).toBe('😟')
  })

  it('formats clock times, durations and dates', () => {
    expect(clock('2026-12-10T09:05:00')).toBe('09:05')
    expect(duration(118)).toBe('1 h 58 min')
    expect(duration(120)).toBe('2 h')
    expect(duration(45)).toBe('45 min')
    expect(longDate('2026-12-10')).toBe('Thursday 10 December')
  })
})
