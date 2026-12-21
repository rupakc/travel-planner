// @vitest-environment node
import { describe, it, expect } from 'vitest'
import {
  carbonBand, normalizeCarbonAppetite, normalizeTripType, tripOptionsPayload, tripTypeForSearch,
  DEFAULT_CARBON_APPETITE, DEFAULT_TRIP_TYPE,
} from './tripOptions'

describe('tripOptions', () => {
  it('defaults to a round trip and a balanced carbon dial', () => {
    expect(DEFAULT_TRIP_TYPE).toBe('round_trip')
    expect(DEFAULT_CARBON_APPETITE).toBe(0.5)
    expect(tripOptionsPayload({})).toEqual({ trip_type: 'round_trip', carbon_appetite: 0.5 })
    expect(tripOptionsPayload(null)).toEqual({ trip_type: 'round_trip', carbon_appetite: 0.5 })
  })

  it('accepts only the two trip types', () => {
    expect(normalizeTripType('one_way')).toBe('one_way')
    expect(normalizeTripType('round_trip')).toBe('round_trip')
    expect(normalizeTripType('multi_city')).toBe('round_trip')
    expect(normalizeTripType(undefined, 'one_way')).toBe('one_way')
  })

  it('infers the trip type of a legacy saved search from its return date', () => {
    expect(tripTypeForSearch({ return_date: '2027-01-02' })).toBe('round_trip')
    expect(tripTypeForSearch({ return_date: null })).toBe('one_way')
    expect(tripTypeForSearch({ trip_type: 'round_trip', return_date: null })).toBe('round_trip')
    expect(tripTypeForSearch({ trip_type: 'one_way', return_date: '2027-01-02' })).toBe('one_way')
  })

  it('clamps and parses the carbon dial; junk falls back to balanced', () => {
    expect(normalizeCarbonAppetite(0.2)).toBe(0.2)
    expect(normalizeCarbonAppetite('0.8')).toBe(0.8)
    expect(normalizeCarbonAppetite(-1)).toBe(0)
    expect(normalizeCarbonAppetite(3)).toBe(1)
    expect(normalizeCarbonAppetite(0)).toBe(0)
    for (const bad of [null, undefined, '', 'abc', NaN, Infinity]) {
      expect(normalizeCarbonAppetite(bad)).toBe(0.5)
    }
  })

  it('bands match the backend (<0.34 low, <0.67 balanced, else flexible)', () => {
    expect(carbonBand(0)).toBe('low')
    expect(carbonBand(0.3)).toBe('low')
    expect(carbonBand(0.34)).toBe('balanced')
    expect(carbonBand(0.5)).toBe('balanced')
    expect(carbonBand(0.65)).toBe('balanced')
    expect(carbonBand(0.67)).toBe('flexible')
    expect(carbonBand(1)).toBe('flexible')
  })
})
