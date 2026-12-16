// Derive the fields of a normal trip search from an imported booking preview,
// so "Plan a trip around this booking" can prefill the known-destination form.
// Pure and defensive: the preview comes from the model via the backend, so
// every field may be missing or oddly shaped.

/** Extract a YYYY-MM-DD date from an ISO-ish string ("2026-04-01T09:15" → "2026-04-01"). */
export function bookingDate(value) {
  if (typeof value !== 'string') return ''
  const m = value.match(/\d{4}-\d{2}-\d{2}/)
  return m ? m[0] : ''
}

/**
 * Best-effort { origin, destination, departure_date, return_date } from a
 * BookingPreview. Flights lead (they carry origin + both ends); stays fill any
 * gap. Returns '' for anything we can't determine.
 */
export function tripFromBooking(preview) {
  const flights = Array.isArray(preview?.flights) ? preview.flights : []
  const stays = Array.isArray(preview?.stays) ? preview.stays : []

  let origin = ''
  let destination = ''
  let departure_date = ''
  let return_date = ''

  if (flights.length) {
    const first = flights[0]
    const last = flights[flights.length - 1]
    origin = (first.origin || '').trim()
    destination = (first.destination || '').trim()
    departure_date = bookingDate(first.depart_at)
    // A return flight's destination usually equals the outbound origin; its
    // departure is the trip's end. Only treat the last leg as a return when it
    // flies back toward the origin, else leave the return open.
    if (flights.length > 1) {
      const back = bookingDate(last.depart_at)
      if (back && back !== departure_date) return_date = back
    }
  }

  if (stays.length) {
    const firstStay = stays[0]
    const lastStay = stays[stays.length - 1]
    if (!destination) destination = (firstStay.city || '').trim()
    if (!departure_date) departure_date = bookingDate(firstStay.check_in)
    if (!return_date) return_date = bookingDate(lastStay.check_out)
  }

  return { origin, destination, departure_date, return_date }
}
