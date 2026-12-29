// Plan export: a self-contained, print-friendly HTML page of the plan. The
// user prints it or saves it as a PDF from the browser's print dialog.
//
// Everything in a plan comes from AI agents or user input, so every value is
// HTML-escaped and only http(s) links are kept.

import { planCostDetail, unknownNames, unplacedHotels } from './planHelpers'
import { computePlanTrust } from './planTrust'
import { planItineraryDays } from './planExport'
import { timeRange } from './schedule'
import { slotKey } from './itineraryLayout'
import { toRecentSearch, describeRecentSearch } from './recentSearches'
import i18n from '../i18n'
import { fmtNumber, intlLocale } from '../i18n/format'
import { langAttr, quotedValue } from './placeFactText'

// Resolved at call time, so the page follows the language in use when it is built
const tr = (key, opts) => i18n.t(`plan:${key}`, opts)

const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }

export function escapeHtml(value) {
  return value == null ? '' : String(value).replace(/[&<>"']/g, (c) => ESCAPES[c])
}

/** The URL if it is a web link, else null (no javascript:, data:, etc.). */
export function safeUrl(value) {
  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null
  } catch {
    return null
  }
}

const usd = (n) => fmtNumber(Math.round(Number(n)), { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })
const esc = escapeHtml

const link = (url, label) => {
  const href = safeUrl(url)
  return href ? ` <a href="${esc(href)}">${esc(label)}</a>` : ''
}

// A fact kept in My Plan: a crawler fact keeps its source (linked), as-of
// date and licence attribution (linked to the licence); its language tags
// (optional) become lang attributes
function factText(f) {
  const parts = quotedValue(f.text, f.value_lang)
  const body = parts
    ? `${esc(parts.before)}<span lang="${esc(parts.lang)}">${esc(parts.value)}</span>${esc(parts.after)}`
    : esc(f.text)
  const lang = langAttr(f.lang)
  return lang ? `<span lang="${esc(lang)}">${body}</span>` : body
}

function factLine(f) {
  const text = factText(f)
  const head = `${f.place ? `<strong>${esc(f.place)}</strong> — ` : ''}${text}`
  const c = f.origin === 'crawler' ? f.citation : null
  if (!c?.name) return head
  const href = safeUrl(c.url)
  const name = href ? `<a href="${esc(href)}">${esc(c.name)}</a>` : esc(c.name)
  const asOf = typeof c.as_of === 'string' && /^\d{4}-\d{2}-\d{2}/.test(c.as_of) ? ` · ${esc(c.as_of.slice(0, 10))}` : ''
  const lic = safeUrl(c.licence_url)
  const attribution = c.attribution
    ? ` · ${lic ? `<a href="${esc(lic)}">${esc(c.attribution)}</a>` : esc(c.attribution)}`
    : ''
  return `${head} <span class="muted">· ${name}${asOf}${attribution}</span>`
}

const section = (title, body) => (body ? `<section><h2>${esc(title)}</h2>${body}</section>` : '')

const list = (items, render) => (items?.length ? `<ul>${items.map((it) => `<li>${render(it)}</li>`).join('')}</ul>` : '')

// "ANA NH9 · JFK → HND · 2027-04-01 11:55"
function legText(leg, fallback = {}) {
  const route = leg.origin && leg.destination
    ? `${leg.origin} → ${leg.destination}`
    : [fallback.from, fallback.to].filter(Boolean).map((p) => p.split(',')[0]).join(' → ')
  return [
    [leg.airline, leg.flight_number].filter(Boolean).join(' '),
    route,
    [leg.departure_date || fallback.date, leg.departure_time].filter(Boolean).join(' '),
  ].filter(Boolean).join(' · ')
}

function flightLine(f) {
  const out = legText(f.outbound || f, { from: f.leg_from, to: f.leg_to, date: f.leg_date })
  const ret = f.return ? `<br><span class="muted">${esc(tr('modal.flight.return'))}</span> ${esc(legText(f.return))}` : ''
  const price = Number(f.price_usd) > 0 ? ` <span class="amt">${usd(f.price_usd)}</span>` : ''
  return `${esc(out)}${price}${link(f.booking_url, tr('print.book'))}${ret}`
}

function breakdownTable(selections, searchData) {
  const d = planCostDetail(selections, searchData)
  const { parts, total, unknown, party } = d
  if (!parts.length && !unknown.length) return ''
  const rows = parts
    .map((p) => `<tr><td>${esc(tr(`cost.cat.${p.key}`, { defaultValue: p.label }))}</td><td class="amt">${usd(p.amount)}</td><td class="pct">${Math.round((p.amount / total) * 100)}%</td></tr>`)
    .join('')
  const table = parts.length
    ? `<table class="costs">${rows}<tr class="total"><td>${esc(tr('cost.total'))}</td><td class="amt">${usd(total)}</td><td></td></tr></table>`
    : ''
  // The same plain sentences as the drawer: who the total is for, what is an
  // estimate, what has no price (never shown as $0) and what is left out.
  const notes = []
  if (parts.length) notes.push(tr('cost.party', { count: party.travellers }))
  if (d.byEstimates) notes.push(tr(d.allEstimates ? 'cost.byEstimates' : 'cost.someEstimates'))
  if (unknown.length) notes.push(tr('cost.unknown', { count: unknown.length, names: unknownNames(unknown, tr).join(', ') }))
  for (const name of unplacedHotels(unknown, tr)) notes.push(tr('cost.hotelCity', { name }))
  if (d.assumptions.includes('rooms_default')) notes.push(tr('cost.assume.rooms', { count: party.rooms }))
  if (d.assumptions.includes('children_full_price')) notes.push(tr('cost.assume.children'))
  if (d.assumptions.includes('live_fare_all_adults')) notes.push(tr('cost.assume.liveAdults'))
  if (d.assumptions.includes('travellers_default')) notes.push(tr('cost.assume.travellers'))
  if (searchData?.budget_usd > 0) notes.push(tr('cost.budget', { amount: usd(searchData.budget_usd) }))
  notes.push(tr('cost.notIncluded'))
  return `${table}${notes.map((n) => `<p class="muted">${esc(n)}</p>`).join('')}`
}

function itineraryHtml(days, selections) {
  if (!days.length) return ''
  return days.map((day) => {
    const slots = (day.slots || []).map((slot) => {
      const key = slot.key ?? slotKey(day.day_number, slot.time_of_day)
      const edit = selections?.itinerary_edits?.[key] || {}
      const note = selections?.itinerary_notes?.[key]
      const activity = edit.activity || slot.activity
      const location = edit.location ?? slot.location
      const cost = edit.cost ?? slot.estimated_cost_usd
      const notes = [slot.notes, note].filter(Boolean).map((n) => `<div class="note">${esc(n)}</div>`).join('')
      const range = timeRange(slot)
      const time = range ? `<span class="time">${esc(range)}</span> ` : ''
      const fromLink = slot.from_link
        ? ` <span class="link">${esc(tr('print.fromLink'))}</span>${slot.link_quote ? ` <span class="muted">“${esc(slot.link_quote)}”</span>` : ''}`
        : ''
      return `<li><span class="when">${esc(tr(`modal.timeOfDay.${slot.time_of_day}`, { defaultValue: slot.time_of_day }))}</span> ${time}${esc(activity)}${location ? ` <span class="muted">· ${esc(location)}</span>` : ''}${cost > 0 ? ` <span class="amt">${usd(cost)}</span>` : ''}${fromLink}${notes}</li>`
    }).join('')
    const extras = (day.link_extras || []).length
      ? `<p class="note">${esc(tr('print.alsoFromLink', { names: day.link_extras.map((x) => x.name).join(', ') }))}</p>`
      : ''
    const heading = [tr('modal.day', { n: day.day_number }), day.date, day.city, day.theme].filter(Boolean).map(esc).join(' · ')
    return `<div class="day"><h3>${heading}</h3><ul>${slots}</ul>${extras}</div>`
  }).join('')
}

// The page shares the app's origin (it is a Blob URL), so as defence in depth
// nothing may run on it except the print button's handler, pinned by hash
// (sha256 of "window.print()").
const PRINT_HANDLER = 'window.print()'
const CSP = [
  "default-src 'none'",
  "style-src 'unsafe-inline'",
  'img-src https: data:',
  "script-src 'unsafe-hashes' 'sha256-MguIPR6qNR8D3B+eAlK+bIRTZe8t3wkOY4B/56Me9FU='",
  "base-uri 'none'",
  "form-action 'none'",
].join('; ')

const STYLES = `
  :root{color-scheme: light}
  *{box-sizing:border-box}
  body{font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:#1f2937;background:#fff;margin:0 auto;max-width:780px;padding:32px 24px}
  h1{font-size:24px;margin:0 0 4px;color:#0f766e}
  h2{font-size:15px;margin:24px 0 8px;padding-bottom:4px;border-bottom:2px solid #ccfbf1;color:#115e59;text-transform:uppercase;letter-spacing:.04em}
  h3{font-size:14px;margin:12px 0 4px}
  ul{margin:0;padding-left:18px} li{margin:3px 0}
  a{color:#0d9488}
  .muted{color:#6b7280} .amt{font-weight:600;font-variant-numeric:tabular-nums}
  .when{display:inline-block;min-width:76px;text-transform:capitalize;color:#0f766e;font-weight:600}
  .note{margin:2px 0 4px 80px;font-style:italic;color:#4b5563}
  .day{break-inside:avoid}
  .link{display:inline-block;font-size:11px;font-weight:600;color:#9a3412;background:#ffedd5;border-radius:999px;padding:0 8px}
  table.costs{border-collapse:collapse;min-width:320px} table.costs td{padding:3px 12px 3px 0}
  table.costs .pct{color:#6b7280} table.costs .total td{border-top:1px solid #d1d5db;font-weight:700}
  .toolbar{display:flex;justify-content:flex-end;margin-bottom:16px}
  .no-print{font:inherit;font-weight:600;color:#fff;background:#0d9488;border:0;border-radius:8px;padding:8px 14px;cursor:pointer}
  footer{margin-top:32px;font-size:12px;color:#9ca3af}
  @media print { .no-print { display: none } body{padding:0} a{color:inherit;text-decoration:none} }
`

/** A complete HTML document for printing / saving as PDF. */
// Trip-level trust rollup for the printed/PDF plan, mirroring TripTrustSummary:
// how much of the plan is independently confirmed, plus estimate / official
// notes. Reads only the verification already on the selected items.
function trustBlock(selections, searchData) {
  const trust = computePlanTrust(selections, searchData?.results || null)
  if (!trust.total) return ''
  const extras = []
  if (trust.live > 0) extras.push(esc(tr('trust.live', { count: trust.live })))
  const of = trust.officialFacts || {}
  if (of.visa && of.emergency) extras.push(esc(tr('trust.officialFacts')))
  if (trust.estimatedPrices > 0) extras.push(esc(tr('trust.estimates', { count: trust.estimatedPrices })))
  const confirmed = `<p>${esc(tr('trust.confirmed', { confirmed: trust.confirmed, total: trust.total }))}</p>`
  return confirmed + (extras.length ? `<p class="muted">${extras.join(' · ')}</p>` : '')
}

export function buildPlanPrintHtml({ planName, searchData, selections, itinerary = null }) {
  const sel = selections || {}
  const name = planName || tr('print.defaultName')
  const trip = searchData?.origin && searchData?.destination && searchData?.departure_date
    ? describeRecentSearch(toRecentSearch(searchData))
    : null
  const summary = trip
    ? `<p class="muted">${esc(trip.route)} · ${esc(trip.dates)} · ${esc(tr('print.travelers', { count: trip.travelers }))}</p>`
    : ''
  const source = searchData?.import_source
  const inspired = source?.title || safeUrl(source?.url)
    ? `<p class="muted">${esc(tr('print.inspiredBy', { source: '\u0000' })).replace('\u0000', () => (safeUrl(source.url) ? `<a href="${esc(safeUrl(source.url))}">${esc(source.title || safeUrl(source.url))}</a>` : esc(source.title)))}</p>`
    : ''

  const flights = [...(sel.flight ? [sel.flight] : []), ...(sel.flights || [])]
  const hotel = sel.hotel
    ? `<p><strong>${esc(sel.hotel.name)}</strong>${sel.hotel.location ? ` <span class="muted">· ${esc(sel.hotel.location)}</span>` : ''}${sel.hotel.price_per_night_usd > 0 ? ` · ${esc(tr('modal.hotel.perNight', { price: usd(sel.hotel.price_per_night_usd) }))}` : ''}${sel.hotel.total_price_usd > 0 ? ` · <span class="amt">${esc(tr('print.hotelTotal', { price: usd(sel.hotel.total_price_usd) }))}</span>` : ''}${link(sel.hotel.booking_url, tr('print.book'))}</p>`
    : ''

  const body = [
    section(tr('cost.heading'), breakdownTable(sel, searchData)),
    section(tr('print.section.flights'), list(flights, flightLine)),
    section(tr('print.section.hotel'), hotel),
    section(tr('print.section.itinerary'), itineraryHtml(planItineraryDays(sel, itinerary), sel)),
    section(tr('print.section.activities'), list(sel.activities, (a) => `${esc(a.name)}${Number(a.price_usd) > 0 ? ` <span class="amt">${usd(a.price_usd)}</span>` : ''}${a.location ? ` <span class="muted">· ${esc(a.location)}</span>` : ''}${link(a.booking_url, tr('print.book'))}`)),
    section(tr('print.section.places'), list(sel.places_to_see, (p) => `${esc(p.name)}${p.neighbourhood ? ` <span class="muted">· ${esc(p.neighbourhood)}</span>` : ''}`)),
    section(tr('print.section.walkingTours'), list(sel.walking_tours, (t) => `${esc(t.name)}${[t.provider, t.city].filter(Boolean).length ? ` <span class="muted">· ${esc([t.provider, t.city].filter(Boolean).join(' · '))}</span>` : ''}${link(t.url, tr('print.viewTour'))}`)),
    section(tr('print.section.events'), list(sel.events, (e) => `${esc(e.name)}${e.start_date ? ` <span class="muted">· ${esc(e.start_date)}${e.end_date && e.end_date !== e.start_date ? ` – ${esc(e.end_date)}` : ''}</span>` : ''}`)),
    section(tr('print.section.sim'), sel.sim ? `<p>${esc([sel.sim.provider, sel.sim.plan_name].filter(Boolean).join(' — '))}${Number(sel.sim.price_usd) > 0 ? ` <span class="amt">${usd(sel.sim.price_usd)}</span>` : ''}${link(sel.sim.url, tr('print.getPlan'))}</p>` : ''),
    section(tr('print.section.gettingAround'), list(sel.getting_around, (t) => `${esc(t.name)}${t.price_info ? ` <span class="muted">· ${esc(t.price_info)}</span>` : ''}`)),
    section(tr('print.section.tips'), list(sel.tips, (t) => `<strong>${esc(t.title)}</strong>${t.body ? ` — ${esc(t.body)}` : ''}`)),
    section(tr('print.section.placeFacts'), list(sel.place_facts, factLine)),
    section(tr('print.section.layovers'), list(sel.layovers, (l) => `<strong>${esc(l.title)}</strong>${l.summary ? ` — ${esc(l.summary)}` : ''}${(l.sources || []).filter((s) => s && s.url).map((s) => link(s.url, esc(s.title || s.publisher || s.url))).join('')}`)),
  ].join('')

  return `<!doctype html>
<html lang="${esc(intlLocale(i18n.resolvedLanguage || i18n.language))}">
<head>
<meta charset="utf-8">
<meta name="color-scheme" content="light">
<meta http-equiv="Content-Security-Policy" content="${CSP}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(name)}</title>
<style>${STYLES}</style>
</head>
<body>
<div class="toolbar"><button type="button" class="no-print" onclick="${PRINT_HANDLER}">${esc(tr('print.printButton'))}</button></div>
<h1>${esc(name)}</h1>
${summary}
${inspired}
${body}
<footer>${esc(tr('print.footer'))}</footer>
</body>
</html>
`
}
