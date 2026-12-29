/**
 * Builds the `content` descriptor for `ItemDetailModal` from one Near Me item.
 * Every field is feature-detected and shown only when present (never
 * invented): rating / price / distance / open-now / address pills, an About
 * paragraph, opening hours, real Google review quotes, and a website link.
 * The card's Google Maps link is the modal's primary action.
 */
import { priceSymbol, nearbyAccent, nearbyDistance, safeHttpUrl } from './liveResults'

function reviewAttribution(q) {
  const parts = []
  if (q.author) parts.push(q.author)
  if (q.when) parts.push(q.when)
  return parts.length ? `— ${parts.join(' · ')}` : ''
}

/**
 * @param {object} item     a nearby section item (with optional Places fields)
 * @param {string} sectionId  'see' | 'eat' | 'shop' | 'stay'
 * @param {(key:string, opts?:object)=>string} t  bound to the 'misc' namespace
 * @param {(n:number, opts?:object)=>string} fmtNumber
 */
export function nearbyModalContent(item, sectionId, t, fmtNumber) {
  if (!item) return null

  const facts = []
  if (typeof item.rating === 'number') {
    const stars = `★ ${fmtNumber(item.rating, { maximumFractionDigits: 1 })}`
    facts.push({
      label: t('nearby.detail.rating'),
      value: item.review_count
        ? t('nearby.detail.ratingValue', { stars, reviews: fmtNumber(item.review_count) })
        : stars,
    })
  }
  const price = item.price_level === 0 ? t('nearby.pill.free') : priceSymbol(item.price_level)
  if (price) facts.push({ label: t('nearby.detail.price'), value: price })

  const dist = nearbyDistance(item.distance_m)
  if (dist) {
    facts.push({
      label: t('nearby.detail.distance'),
      value: dist.unit === 'm'
        ? t('nearby.pill.distM', { m: fmtNumber(dist.value) })
        : t('nearby.pill.distKm', { km: fmtNumber(dist.value, { maximumFractionDigits: 1 }) }),
    })
  }
  if (typeof item.open_now === 'boolean') {
    facts.push({
      label: t('nearby.detail.status'),
      value: item.open_now ? t('nearby.pill.openNow') : t('nearby.pill.closed'),
    })
  }
  if (item.address) facts.push({ label: t('nearby.detail.address'), value: item.address })

  const rows = []
  if (facts.length) rows.push({ type: 'facts', items: facts })

  const about = item.description || item.summary
  if (about) rows.push({ type: 'paragraph', title: t('nearby.detail.about'), text: about })
  // When we have both a Google description and the model's one-liner, keep the
  // one-liner as a short "why go" note below the fuller description.
  if (item.description && item.summary && item.summary !== item.description) {
    rows.push({ type: 'paragraph', title: t('nearby.detail.why'), text: item.summary })
  }

  if (Array.isArray(item.hours) && item.hours.length) {
    rows.push({ type: 'bullets', title: t('nearby.detail.hours'), items: item.hours })
  }

  const quotes = (Array.isArray(item.review_quotes) ? item.review_quotes : [])
    .filter((q) => q && typeof q.text === 'string' && q.text.trim())
    .slice(0, 3)
  quotes.forEach((q, i) => {
    rows.push(i === 0
      ? { type: 'paragraph', title: t('nearby.detail.reviews'), text: q.text }
      : { type: 'paragraph', text: q.text })
    const attribution = reviewAttribution(q)
    if (attribution) rows.push({ type: 'note', text: attribution })
  })

  const website = safeHttpUrl(item.website)
  if (website) {
    rows.push({ type: 'links', title: t('nearby.detail.links'), items: [{ label: t('nearby.detail.website'), url: website }] })
  }

  return {
    title: item.name,
    subtitle: item.primary_type || undefined,
    kind: 'place',
    accent: nearbyAccent(sectionId, item.bucket),
    rows,
    bookingUrl: safeHttpUrl(item.maps_uri) || safeHttpUrl(item.google_maps_uri) || undefined,
    bookingLabel: t('nearby.openMaps'),
  }
}
