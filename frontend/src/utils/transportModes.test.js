import { describe, it, expect } from 'vitest'
import { wantsFlights } from './transportModes'

describe('wantsFlights', () => {
  it('is true for the default (unset/empty) and any flight-including set', () => {
    expect(wantsFlights(null)).toBe(true)
    expect(wantsFlights(undefined)).toBe(true)
    expect(wantsFlights([])).toBe(true)
    expect(wantsFlights(['flight'])).toBe(true)
    expect(wantsFlights(['flight', 'train'])).toBe(true)
  })
  it('is false only for a non-empty ground-only set', () => {
    expect(wantsFlights(['train'])).toBe(false)
    expect(wantsFlights(['train', 'bus', 'car'])).toBe(false)
  })
})
