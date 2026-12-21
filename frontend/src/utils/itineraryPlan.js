// Pure helpers for adding whole-itinerary or whole-day slots to My Plan.
//
// Shared by ItinerarySection (Discover/Results itinerary) and TimelineView
// (Itinerary Studio timeline) so both build My-Plan slot objects with the same
// shape and key the page's `selections.itinerary_slots` already uses.
import { slotKey } from './itineraryLayout'
import { pickedTimes } from './schedule'

// Stable key for a slot. Arranged slots carry `slot.key`; raw itinerary slots
// (e.g. the Studio timeline) fall back to the day/time key, matching
// itineraryLayout's `slotKey(day, timeOfDay)` so per-slot and bulk adds dedupe
// against each other.
export function slotKeyOf(slot, dayNumber) {
  if (slot?.key) return slot.key
  if (dayNumber == null || !slot?.time_of_day) return null
  return slotKey(dayNumber, slot.time_of_day)
}

// Build the My-Plan slot object for one slot, merging any saved edits
// (activity/location/cost) exactly like ItinerarySection's per-slot Plan
// button. Returns null when the slot cannot be keyed.
export function planSlotFromSlot(slot, dayNumber, edits) {
  const key = slotKeyOf(slot, dayNumber)
  if (!key) return null
  const edit = edits?.[key] || {}
  const activity = edit.activity || slot.activity
  const location = edit.location ?? slot.location
  const cost = edit.cost ?? slot.estimated_cost_usd
  return {
    key,
    day_number: dayNumber,
    time_of_day: slot.time_of_day,
    activity,
    location,
    estimated_cost_usd: cost,
    ...pickedTimes(slot),
  }
}

// Every plannable My-Plan slot for one day (a day with `.slots`).
export function daySlots(day, edits) {
  if (!day) return []
  const dayNumber = day.day_number
  return (day.slots || [])
    .map((s) => planSlotFromSlot(s, dayNumber, edits))
    .filter(Boolean)
}

// Every plannable My-Plan slot across the given days.
export function allSlots(days, edits) {
  return (days || []).flatMap((d) => daySlots(d, edits))
}

// Merge new plan slots into the existing array, deduped by key (existing wins,
// so a repeat add never duplicates). Returns { next, addedKeys }; `next` is the
// same reference when nothing new was added.
export function mergeSlots(existing, toAdd) {
  const have = new Set((existing || []).map((s) => s.key))
  const addedKeys = []
  const extra = []
  for (const s of toAdd || []) {
    if (!s?.key || have.has(s.key)) continue
    have.add(s.key)
    addedKeys.push(s.key)
    extra.push(s)
  }
  return { next: extra.length ? [...(existing || []), ...extra] : (existing || []), addedKeys }
}

// Remove plan slots whose key is in `keys` (array or Set).
export function removeSlotsByKey(existing, keys) {
  const drop = keys instanceof Set ? keys : new Set(keys || [])
  if (!drop.size) return existing || []
  return (existing || []).filter((s) => !drop.has(s.key))
}

// Set of keys for the given plan slots.
export function keysOf(slots) {
  return new Set((slots || []).map((s) => s.key).filter(Boolean))
}

// True when every slot is already present in `selectedKeys` (a Set), and there
// is at least one slot. Used to show the "Added" state.
export function allAdded(slots, selectedKeys) {
  const keys = (slots || []).map((s) => s.key).filter(Boolean)
  return keys.length > 0 && keys.every((k) => selectedKeys.has(k))
}
