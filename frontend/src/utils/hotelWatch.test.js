// @vitest-environment node
import { describe, it, expect } from 'vitest'
import { hotelGuests, hotelStay, hotelWatchSpec, hotelPreview, legacyHotelWatchSpec, matchedElsewhere } from './hotelWatch'
import { computeTripCost } from './tripCost'

const TODAY = new Date('2026-11-05T12:00:00Z')
const SEARCH = { destination: 'Lisbon, Portugal', departure_date: '2026-12-10', return_date: '2026-12-14', num_travelers: 2, adults: 2 }
const HOTEL = { name: 'Lumen Hotel', price_per_night_usd: 100, total_price_usd: 410 }

describe('hotelGuests', () => {
  it('counts every traveller as a guest (Google Hotels takes adults only), one room per two', () => {
    expect(hotelGuests({ adults: 2 })).toEqual({ adults: 2, rooms: 1 })
    expect(hotelGuests({ adults: 2, children: 2, seniors: 0 })).toEqual({ adults: 4, rooms: 2 })
    expect(hotelGuests({ adults: 0, seniors: 1 })).toEqual({ adults: 1, rooms: 1 })
    expect(hotelGuests({ num_travelers: 5 })).toEqual({ adults: 5, rooms: 3 })
    expect(hotelGuests({ adults: 9 })).toEqual({ adults: 9, rooms: 5 })
    expect(hotelGuests({})).toEqual({ adults: 1, rooms: 1 })
    expect(hotelGuests({ adults: 30 })).toEqual({ adults: 16, rooms: 8 })
  })
  it('takes the party the money ledger takes, infants included, so the rooms are My Plan’s', () => {
    // 2 adults and an infant: num_travelers is 3, and My Plan prices 2 rooms
    const family = { num_travelers: 3, adults: 2, infants: 1 }
    expect(hotelGuests(family)).toEqual({ adults: 3, rooms: 2 })
    for (const sd of [family, { num_travelers: 1, adults: 1 }, { num_travelers: 4, adults: 2, children: 1, infants: 1 }, { num_travelers: 7, adults: 4, seniors: 2, infants: 1 }]) {
      const ledger = computeTripCost({ search: sd, selections: {} })
      expect(hotelGuests(sd)).toEqual({ adults: ledger.party.travellers, rooms: ledger.party.rooms })
    }
  })
  it('stops at 16 guests in 8 rooms, and then says so rather than claim My Plan’s figure', () => {
    // 18 travellers: My Plan prices 9 rooms (100 × 4 × 9 = 3,600); the watch is for 16 guests in 8 rooms
    const sd = { ...SEARCH, num_travelers: 18, adults: 18 }
    const hotel = { name: 'Lumen Hotel', price_per_night_usd: 100 }
    const spec = hotelWatchSpec(hotel, sd, TODAY)
    expect([spec.adults, spec.rooms, spec.estimate_total]).toEqual([16, 8, 3200])
    expect(computeTripCost({ search: sd, selections: { hotel } }).total.lo).toBe(3600)
    const p = hotelPreview(hotel, spec)
    expect(p.subtitle).toBe('10–14 Dec · 4 nights · 16 guests · 8 rooms')
    expect(p.estimateLabel).toBe('AI estimate: 8 rooms × $400, whole stay')
  })
  it('scales the estimate to those rooms, as My Plan’s hotel line', () => {
    const sd = { ...SEARCH, num_travelers: 3, adults: 2, infants: 1 }
    const hotel = { name: 'Lumen Hotel', price_per_night_usd: 110 }
    const spec = hotelWatchSpec(hotel, sd, TODAY)
    expect([spec.adults, spec.rooms, spec.estimate_total]).toEqual([3, 2, 880]) // 110 × 4 nights × 2 rooms
    expect(spec.estimate_total).toBe(computeTripCost({ search: sd, selections: { hotel } }).total.lo)
  })
})

describe('hotelStay', () => {
  it('uses the trip dates for a single-city trip', () => {
    expect(hotelStay(HOTEL, SEARCH, TODAY)).toEqual({ check_in: '2026-12-10', check_out: '2026-12-14', city: 'Lisbon, Portugal' })
    expect(hotelStay({ ...HOTEL, city: 'Lisbon' }, SEARCH, TODAY).city).toBe('Lisbon')
  })
  it('is null for a hotel in another city than the trip’s', () => {
    expect(hotelStay({ ...HOTEL, city: 'Tokyo' }, SEARCH, TODAY)).toBeNull()
    expect(hotelStay({ ...HOTEL, city: 'lisboa' }, SEARCH, TODAY)).toBeNull()
  })
  it('is null without both dates, or once check-in is today or past', () => {
    expect(hotelStay(HOTEL, { ...SEARCH, return_date: null }, TODAY)).toBeNull()
    expect(hotelStay(HOTEL, { ...SEARCH, departure_date: '' }, TODAY)).toBeNull()
    expect(hotelStay(HOTEL, { ...SEARCH, departure_date: '2026-11-05' }, TODAY)).toBeNull()
    expect(hotelStay(HOTEL, null, TODAY)).toBeNull()
    expect(hotelStay(null, SEARCH, TODAY)).toBeNull()
  })
  it('uses the city’s own nights on a multi-city trip', () => {
    const multi = {
      ...SEARCH, destination: 'Paris', destinations: ['Paris, France', 'Rome, Italy', 'Madrid'],
      departure_date: '2026-12-01', return_date: '2026-12-10', destination_nights: [2, null, null],
    }
    expect(hotelStay({ ...HOTEL, city: 'Paris' }, multi, TODAY)).toEqual({ check_in: '2026-12-01', check_out: '2026-12-03', city: 'Paris' })
    expect(hotelStay({ ...HOTEL, city: 'rome' }, multi, TODAY)).toEqual({ check_in: '2026-12-03', check_out: '2026-12-07', city: 'rome' })
    expect(hotelStay({ ...HOTEL, city: 'Madrid, Spain' }, multi, TODAY)).toEqual({ check_in: '2026-12-07', check_out: '2026-12-10', city: 'Madrid, Spain' })
    // A hotel we can't place in a city, or a city not on the trip: no dates
    expect(hotelStay(HOTEL, multi, TODAY)).toBeNull()
    expect(hotelStay({ ...HOTEL, city: 'Berlin' }, multi, TODAY)).toBeNull()
  })
})

describe('hotelWatchSpec', () => {
  it('builds the spec the hotel source matches, with the AI total as an estimate', () => {
    expect(hotelWatchSpec(HOTEL, SEARCH, TODAY)).toEqual({
      name: 'Lumen Hotel', city: 'Lisbon, Portugal', check_in: '2026-12-10', check_out: '2026-12-14',
      adults: 2, rooms: 1, estimate_total: 400, // 100 a night × 4 nights, as My Plan (not the stated 410)
    })
  })
  it('estimates the total from the nightly price when there is none', () => {
    expect(hotelWatchSpec({ name: 'X', price_per_night_usd: 90 }, SEARCH, TODAY).estimate_total).toBe(360)
    expect('estimate_total' in hotelWatchSpec({ name: 'X' }, SEARCH, TODAY)).toBe(false)
    // only a stated total: it is for one room, as the ledger reads it
    expect(hotelWatchSpec({ name: 'X', total_price_usd: 410 }, { ...SEARCH, num_travelers: 3 }, TODAY).estimate_total).toBe(820)
  })
  it('scales the one-room AI estimate to the rooms watched', () => {
    expect(hotelWatchSpec(HOTEL, { ...SEARCH, adults: 6, num_travelers: 6 }, TODAY)).toMatchObject({ adults: 6, rooms: 3, estimate_total: 1200 })
  })
  it('is null without a name or dates', () => {
    expect(hotelWatchSpec({ ...HOTEL, name: ' ' }, SEARCH, TODAY)).toBeNull()
    expect(hotelWatchSpec(HOTEL, { ...SEARCH, return_date: null }, TODAY)).toBeNull()
  })
})

describe('hotelPreview', () => {
  it('describes the stay as guests and rooms and never offers the estimate as the price', () => {
    const spec = hotelWatchSpec(HOTEL, SEARCH, TODAY)
    expect(hotelPreview(HOTEL, spec)).toEqual({
      title: 'Lumen Hotel', subtitle: '10–14 Dec · 4 nights · 2 guests · 1 room', price: null,
      estimate: 400, estimateLabel: 'AI estimate for 1 room, whole stay', currency: 'USD',
    })
    expect(hotelPreview(HOTEL, { ...spec, check_out: '2026-12-11', adults: 1 }).subtitle).toBe('10–11 Dec · 1 night · 1 guest · 1 room')
    expect(hotelPreview(HOTEL, { ...spec, check_in: '2026-12-30', check_out: '2027-01-02' }).subtitle).toBe('30 Dec – 2 Jan · 3 nights · 2 guests · 1 room')
  })
  it('names the per-room basis when more than one room is watched', () => {
    const spec = hotelWatchSpec(HOTEL, { ...SEARCH, adults: 6, num_travelers: 6 }, TODAY)
    const p = hotelPreview(HOTEL, spec)
    expect(p.subtitle).toBe('10–14 Dec · 4 nights · 6 guests · 3 rooms')
    expect(p.estimate).toBe(1200)
    expect(p.estimateLabel).toBe('AI estimate: 3 rooms × $400, whole stay')
  })
})

describe('matchedElsewhere', () => {
  it('is true only when Google Hotels names a clearly different property', () => {
    expect(matchedElsewhere({ title: 'Lumen Hotel & The Lisbon Light Show', subject: { requested_name: 'Lumen Hotel' } })).toBe(true)
    expect(matchedElsewhere({ title: 'Lumen Hotel', subject: { requested_name: 'lumen  hotel' } })).toBe(false)
    expect(matchedElsewhere({ title: 'Lumen Hotel', subject: {} })).toBe(false)
    expect(matchedElsewhere(null)).toBe(false)
  })
})

describe('a watch made before the trip was split like the server (2 cities, 5 nights)', () => {
  // The server gives 2 + 3 nights; this app used to give 3 + 2
  const multi = { ...SEARCH, destination: 'Rome', destinations: ['Paris', 'Rome'], departure_date: '2026-12-10', return_date: '2026-12-15' }
  it('the card is dated like the server now', () => {
    expect(hotelStay({ ...HOTEL, city: 'Paris' }, multi, TODAY)).toMatchObject({ check_in: '2026-12-10', check_out: '2026-12-12' })
    expect(hotelStay({ ...HOTEL, city: 'Rome' }, multi, TODAY)).toMatchObject({ check_in: '2026-12-12', check_out: '2026-12-15' })
  })
  it('and the old dates are still looked for, for the same property', () => {
    const paris = legacyHotelWatchSpec({ ...HOTEL, city: 'Paris' }, multi, TODAY)
    expect(paris).toMatchObject({ name: 'Lumen Hotel', city: 'Paris', check_in: '2026-12-10', check_out: '2026-12-13', adults: 2, rooms: 1 })
    const rome = legacyHotelWatchSpec({ ...HOTEL, city: 'Rome' }, multi, TODAY)
    expect(rome).toMatchObject({ check_in: '2026-12-13', check_out: '2026-12-15' })
  })
  it('there is no second look when the dates never moved', () => {
    expect(legacyHotelWatchSpec(HOTEL, SEARCH, TODAY)).toBeNull()
    expect(legacyHotelWatchSpec({ ...HOTEL, city: 'Paris' }, { ...multi, return_date: '2026-12-16' }, TODAY)).toBeNull()
    expect(legacyHotelWatchSpec({ ...HOTEL, city: 'Paris' }, { ...multi, destination_nights: [2, null] }, TODAY)).toBeNull()
    expect(legacyHotelWatchSpec({ ...HOTEL, city: 'Oslo' }, multi, TODAY)).toBeNull()
  })
})
