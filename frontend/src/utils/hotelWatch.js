// Pure helpers for hotel price watches: which stay a hotel card is for (dates,
// guests, rooms) and the spec the backend's hotel source matches to a live
// Google Hotels property. API shapes: docs/API-Reference.md.
import { allocateDays, allocateDaysHalfUp, cityKey } from './mustInclude'
import i18n from '../i18n'
import { intlLocale } from '../i18n/format'
import { isEnglish } from './fareCalendar'
import { formatPrice } from './priceWatch'
import { defaultRooms, stayForParty } from './tripCost'

const tt = (key, opts) => i18n.t(`alerts:${key}`, opts)

const MAX_ADULTS = 16
const DAY_MS = 86400000


const isoDay = (d) => d.toISOString().slice(0, 10)
const addDays = (iso, n) => isoDay(new Date(Date.parse(`${iso}T00:00:00Z`) + n * DAY_MS))
const nightsBetween = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / DAY_MS)

/**
 * The party as Google Hotels guests: every traveller, exactly as the money
 * ledger counts the party (utils/tripCost.js partySize: `num_travelers`,
 * which includes children, seniors and infants), so the watch asks for the
 * rooms My Plan prices: one room per two travellers, rounded up
 * (defaultRooms, the one room rule of the app). Google Hotels (and our
 * adapter) price adults only, so each traveller is a guest; a whole-trip
 * watch and the server's own suggestions send the same party. Only a search
 * saved without `num_travelers` falls back to adults + seniors + children.
 *
 * A hotel watch stops at 16 guests (8 rooms), the server's limit; My Plan
 * goes on to 20 travellers (10 rooms). So for 17–20 travellers the watch is
 * for 16 guests in 8 rooms and its estimate is for those 8 rooms, not My
 * Plan's hotel line; the preview's subtitle and estimate text say the
 * guests and rooms it covers (hotelPreview).
 */
export function hotelGuests(sd) {
  const n = Number(sd?.num_travelers)
  const party = Number.isInteger(n) && n >= 1
    ? n
    : (Number(sd?.adults) || 0) + (Number(sd?.seniors) || 0) + (Number(sd?.children) || 0)
  const guests = Math.min(MAX_ADULTS, Math.max(1, party || 1))
  return { adults: guests, rooms: defaultRooms(guests) }
}

/**
 * The stay a hotel card is for: { check_in, check_out, city }, or null when
 * the dates can't be told (no return date, a multi-city hotel we can't place
 * in one of the trip's cities) or check-in is today or past.
 */
export function hotelStay(hotel, sd, now = new Date(), split = allocateDays) {
  if (!hotel || !sd?.departure_date || !sd?.return_date) return null
  const stops = sd.destinations || []
  let stay
  if (stops.length > 1) {
    const at = stops.findIndex(c => hotel.city && cityKey(c) === cityKey(hotel.city))
    if (at < 0) return null
    const total = Math.max(stops.length, nightsBetween(sd.departure_date, sd.return_date))
    const alloc = split(stops.length, total, sd.destination_nights)
    const start = alloc.slice(0, at).reduce((t, d) => t + d, 0)
    stay = {
      check_in: addDays(sd.departure_date, start),
      check_out: addDays(sd.departure_date, start + alloc[at]),
      city: hotel.city,
    }
  } else {
    // A hotel from another city than the trip's isn't this trip's stay
    if (hotel.city && sd.destination && cityKey(hotel.city) !== cityKey(sd.destination)) return null
    stay = { check_in: sd.departure_date, check_out: sd.return_date, city: hotel.city || sd.destination }
  }
  if (!stay.city || nightsBetween(stay.check_in, stay.check_out) < 1) return null
  return stay.check_in > isoDay(now) ? stay : null
}

/**
 * The hotel's AI price for one room and the whole stay, or null: the money
 * ledger's own reading (utils/tripCost.js stayForParty: the nightly rate ×
 * nights, else the stated total), so a watch's estimate is counted as My
 * Plan counts a stay.
 */
const perRoomEstimate = (hotel, nights) => stayForParty(hotel, nights, 1)

/** POST /price-watches `hotel` spec for a hotel card, or null if it can't be
 * watched. `estimate_total` is the AI estimate for the rooms watched: the
 * rate × nights × rooms, which is My Plan's hotel line up to 16 travellers
 * (see hotelGuests for larger parties). */
export function hotelWatchSpec(hotel, sd, now = new Date(), split = allocateDays) {
  const name = String(hotel?.name || '').trim()
  const stay = name && hotelStay(hotel, sd, now, split)
  if (!stay) return null
  const spec = { name, city: stay.city, check_in: stay.check_in, check_out: stay.check_out, ...hotelGuests(sd) }
  const perRoom = perRoomEstimate(hotel, nightsBetween(stay.check_in, stay.check_out))
  if (perRoom) spec.estimate_total = stayForParty(hotel, nightsBetween(stay.check_in, stay.check_out), spec.rooms)
  return spec
}

/**
 * The spec this hotel card had before the app split a multi-city trip the
 * way the server does (a half used to go up: 5 nights over 2 cities was
 * 3 + 2, now 2 + 3), or null when the dates are the same. A watch made back
 * then has those dates, so it is looked for under them too and the card
 * still reads "Watching"; nothing new is ever created with them.
 */
export function legacyHotelWatchSpec(hotel, sd, now = new Date()) {
  const spec = hotelWatchSpec(hotel, sd, now)
  const old = hotelWatchSpec(hotel, sd, now, allocateDaysHalfUp)
  if (!spec || !old) return null
  return old.check_in === spec.check_in && old.check_out === spec.check_out ? null : old
}

/** '10–14 Dec', '30 Dec – 2 Jan' (UTC calendar days). */
function stayDates(ci, co) {
  if (!isEnglish()) {
    try {
      const fmt = new Intl.DateTimeFormat(intlLocale(i18n.resolvedLanguage || i18n.language), { day: 'numeric', month: 'short', timeZone: 'UTC' })
      return fmt.formatRange(new Date(`${ci}T00:00:00Z`), new Date(`${co}T00:00:00Z`))
    } catch { return `${ci} – ${co}` }
  }
  const fmt = (iso, month) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', ...(month ? { month: 'short' } : {}), timeZone: 'UTC' })
  return ci.slice(0, 7) === co.slice(0, 7) ? `${fmt(ci, false)}–${fmt(co, true)}` : `${fmt(ci, true)} – ${fmt(co, true)}`
}

/**
 * What the dialog shows before the live look: { title, subtitle, price,
 * estimate, estimateLabel, currency }. `price` stays null — the AI estimate
 * is no live price and must not seed the target — and the estimate says
 * what it covers.
 */
export function hotelPreview(hotel, spec) {
  const nights = nightsBetween(spec.check_in, spec.check_out)
  const rooms = spec.rooms || 1
  const parts = [
    stayDates(spec.check_in, spec.check_out),
    tt('hotel.nights', { count: nights }), tt('hotel.guests', { count: spec.adults }), tt('hotel.rooms', { count: rooms }),
  ]
  const perRoom = perRoomEstimate(hotel, nights)
  return {
    title: hotel.name,
    subtitle: parts.join(' · '),
    price: null,
    estimate: spec.estimate_total ?? null,
    estimateLabel: rooms > 1 && perRoom
      ? tt('hotel.estimateRooms', { rooms, price: formatPrice(perRoom) })
      : tt('hotel.estimateOne'),
    currency: 'USD',
  }
}

const fold = (s) => String(s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()

/** True when Google Hotels lists the watched property under another name than the card's. */
export function matchedElsewhere(watch) {
  const asked = watch?.subject?.requested_name
  return !!asked && !!watch.title && fold(asked) !== fold(watch.title)
}
