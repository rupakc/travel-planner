import { describe, it, expect } from 'vitest'
import {
  slotKeyOf, planSlotFromSlot, daySlots, allSlots, mergeSlots, removeSlotsByKey, keysOf, allAdded,
} from './itineraryPlan'

const slot = (time_of_day, activity, extra = {}) => ({ time_of_day, activity, location: `${activity} St`, estimated_cost_usd: 10, ...extra })

const DAYS = [
  { day_number: 1, slots: [slot('morning', 'Cathedral'), slot('afternoon', 'Market', { estimated_cost_usd: 20 })] },
  { day_number: 2, slots: [slot('morning', 'Museum', { estimated_cost_usd: 15 })] },
]

describe('slotKeyOf', () => {
  it('prefers the slot key when present', () => {
    expect(slotKeyOf({ key: '3-evening', time_of_day: 'evening' }, 1)).toBe('3-evening')
  })
  it('falls back to day-time key', () => {
    expect(slotKeyOf({ time_of_day: 'morning' }, 2)).toBe('2-morning')
  })
  it('returns null when it cannot be keyed', () => {
    expect(slotKeyOf({}, null)).toBeNull()
    expect(slotKeyOf({ time_of_day: 'morning' }, null)).toBeNull()
  })
})

describe('planSlotFromSlot', () => {
  it('builds the plan slot object with day/time key and cost', () => {
    expect(planSlotFromSlot(slot('morning', 'Cathedral'), 1)).toEqual({
      key: '1-morning', day_number: 1, time_of_day: 'morning', activity: 'Cathedral', location: 'Cathedral St', estimated_cost_usd: 10,
    })
  })
  it('merges saved edits over the original slot', () => {
    const edits = { '1-morning': { activity: 'Renamed', location: 'New loc', cost: 99 } }
    expect(planSlotFromSlot(slot('morning', 'Cathedral'), 1, edits)).toMatchObject({
      activity: 'Renamed', location: 'New loc', estimated_cost_usd: 99,
    })
  })
  it('carries picked times through', () => {
    const s = slot('morning', 'Tour', { key: '1-morning', start_time: '09:00', end_time: '11:00', duration_hours: 2 })
    expect(planSlotFromSlot(s, 1)).toMatchObject({ start_time: '09:00', end_time: '11:00', duration_hours: 2 })
  })
})

describe('daySlots / allSlots', () => {
  it('builds slots for one day', () => {
    expect(daySlots(DAYS[0]).map((s) => s.key)).toEqual(['1-morning', '1-afternoon'])
  })
  it('flattens all days', () => {
    expect(allSlots(DAYS).map((s) => s.key)).toEqual(['1-morning', '1-afternoon', '2-morning'])
  })
  it('is empty for missing input', () => {
    expect(allSlots(null)).toEqual([])
    expect(daySlots(null)).toEqual([])
  })
})

describe('mergeSlots', () => {
  it('adds new slots and reports their keys', () => {
    const { next, addedKeys } = mergeSlots([], allSlots(DAYS))
    expect(next.map((s) => s.key)).toEqual(['1-morning', '1-afternoon', '2-morning'])
    expect(addedKeys).toEqual(['1-morning', '1-afternoon', '2-morning'])
  })
  it('dedupes against existing keys (no duplicate on repeat add)', () => {
    const existing = daySlots(DAYS[0])
    const { next, addedKeys } = mergeSlots(existing, allSlots(DAYS))
    expect(next.map((s) => s.key)).toEqual(['1-morning', '1-afternoon', '2-morning'])
    expect(addedKeys).toEqual(['2-morning'])
  })
  it('returns the same array reference when nothing is added', () => {
    const existing = allSlots(DAYS)
    const { next, addedKeys } = mergeSlots(existing, allSlots(DAYS))
    expect(next).toBe(existing)
    expect(addedKeys).toEqual([])
  })
})

describe('removeSlotsByKey', () => {
  it('removes by a Set or array of keys', () => {
    const existing = allSlots(DAYS)
    expect(removeSlotsByKey(existing, ['1-morning']).map((s) => s.key)).toEqual(['1-afternoon', '2-morning'])
    expect(removeSlotsByKey(existing, new Set(['1-afternoon', '2-morning'])).map((s) => s.key)).toEqual(['1-morning'])
  })
  it('returns the input when no keys given', () => {
    const existing = allSlots(DAYS)
    expect(removeSlotsByKey(existing, [])).toBe(existing)
  })
})

describe('keysOf / allAdded', () => {
  it('collects keys into a Set', () => {
    expect([...keysOf(allSlots(DAYS))]).toEqual(['1-morning', '1-afternoon', '2-morning'])
  })
  it('allAdded is true only when every slot is selected', () => {
    const slots = allSlots(DAYS)
    expect(allAdded(slots, keysOf(slots))).toBe(true)
    expect(allAdded(slots, new Set(['1-morning']))).toBe(false)
    expect(allAdded([], new Set())).toBe(false)
  })
})
