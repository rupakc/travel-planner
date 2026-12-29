import { useEffect, useMemo, useRef } from 'react'
import { fetchItemImages } from '../../services/api'
import { ItemPhotoContext } from './itemPhotoContext'

const SECTIONS = { hotel: 'hotels', activity: 'activities', place: 'places_to_see', event: 'events' }
const FIELDS = ['city', 'location', 'neighborhood', 'neighbourhood', 'venue', 'category']
const COLLECT_MS = 60 // cards of a section ask together
const BATCH = 12
const PARALLEL = 2

const text = (v) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, 300) : undefined)

function describe(item) {
  const out = { name: text(item.name) || text(item.title) }
  for (const f of FIELDS) if (text(item[f])) out[f] = text(item[f])
  if (out.city?.length > 100) delete out.city
  return out
}

/** Groups single requests per section and destination; answers are kept. */
export function createPhotoRequests(fetchImages) {
  const answers = new Map()
  let queue = []
  let timer = null
  let running = 0
  let off = false // this backend can't, or won't for this visitor: stop asking

  const run = () => {
    timer = null
    while (queue.length && running < PARALLEL) {
      const { group } = queue[0]
      const batch = queue.filter(q => q.group === group).slice(0, BATCH)
      queue = queue.filter(q => !batch.includes(q))
      running += 1
      const { section, destination } = batch[0]
      const failedUrls = [...new Set(batch.flatMap(q => q.failedUrls))].slice(0, 48)
      ;(off ? Promise.resolve([]) : fetchImages({ section, destination, items: batch.map(q => q.item), failedUrls }))
        .catch((err) => {
          if ([401, 403, 404, 405, 429].includes(err?.response?.status)) off = true
          return []
        })
        .then((images) => {
          batch.forEach((q, i) => q.resolve(images[i] || null))
          running -= 1
          run()
        })
    }
  }

  return ({ category, destination, item, failedUrls = [] }) => {
    const section = SECTIONS[category]
    const described = describe(item || {})
    if (!section || !described.name) return Promise.resolve(null)
    const place = (text(destination) || '').slice(0, 100)
    const key = JSON.stringify([section, place, described, failedUrls])
    if (!answers.has(key)) {
      answers.set(key, new Promise((resolve) => {
        queue.push({ group: `${section}|${place}`, section, destination: place, item: described, failedUrls, resolve })
        timer ??= setTimeout(run, COLLECT_MS)
      }))
    }
    return answers.get(key)
  }
}

/**
 * Lets the ItemHero cards inside ask the backend for a missing photo.
 * `ready`: the search has finished, so no photo is still on its way.
 * `enabled`: the hero-image feature is on (`features.item_images`). When off,
 * the context is null, exactly as if no provider were mounted, so cards neither
 * show a hero nor ask `/item-images` — they render calmly with no shimmer.
 */
export default function ItemPhotoProvider({ token = null, ready = true, enabled = true, children }) {
  const tokenRef = useRef(token)
  useEffect(() => { tokenRef.current = token }, [token])
  // A sign-in changes what the backend answers: start over then
  const signedIn = !!token
  const request = useMemo(
    () => createPhotoRequests((ask) => fetchItemImages(ask, tokenRef.current)),
    [signedIn],
  )
  const value = useMemo(() => (enabled ? { ready, request } : null), [enabled, ready, request])
  return <ItemPhotoContext.Provider value={value}>{children}</ItemPhotoContext.Provider>
}
