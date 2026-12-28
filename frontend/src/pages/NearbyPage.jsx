import { useCallback, useEffect, useRef, useState } from 'react'
import { Trans, useTranslation } from 'react-i18next'
import {
  AlertTriangle, Check, Clock, ExternalLink, Info, Loader2, LocateFixed,
  MapPin, MessageSquare, RefreshCw, Sparkles, Star, UserRound,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { fmtNumber } from '../i18n/format'
import { fetchNearby } from '../services/api'
import { listTrips, putPlace } from '../services/tripsApi'
import { useJourney } from '../hooks/useJourney'
import { announceGame } from '../game/announce'
import { enqueue } from '../offline/outbox'
import { emit } from '../telemetry/client'
import { placeKey } from '../utils/placeKey'
import { localToday } from '../utils/tripPhase'
import { track } from '../utils/analytics'
import ItemDetailModal from '../components/ItemDetailModal'
import { nearbyModalContent } from '../utils/nearbyDetail'
import {
  NEARBY_SECTIONS, browserLanguage, geoErrorMessage, liveErrorMessage, nearbyAccent,
  nearbyDistance, nearbySections, placeLabel, priceSymbol, roundCoord, safeHttpUrl,
} from '../utils/liveResults'

const GEO_OPTIONS = { enableHighAccuracy: false, timeout: 15000, maximumAge: 5 * 60 * 1000 }
// The geolocation timeout only starts once permission is granted: a dismissed
// (not blocked) prompt in Firefox/Safari never calls back. Give up after this.
export const GEO_WATCHDOG_MS = 20000

// Google-Maps-grounded items (the v2 sections) may not be stored: Google's terms
// keep them with the requesting user. Only non-Google local-data results can be
// saved to a trip with "I'm here".
export const fromMaps = (item, data) => !!(item?.maps_uri || item?.place_id || data?.attribution || data?.sources)

/** An accessible on/off switch (role="switch"); state lives in the page only. */
function Switch({ on, onToggle, labelId, tid, accent = 'sky' }) {
  const bg = on ? (accent === 'fuchsia' ? 'bg-fuchsia-600' : 'bg-sky-600') : 'bg-slate-300'
  return (
    <button type="button" role="switch" aria-checked={on} aria-labelledby={labelId} data-tid={tid}
      onClick={onToggle}
      className={`relative h-6 w-11 shrink-0 rounded-full transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-offset-2 ${bg}`}>
      <span aria-hidden="true"
        className={`absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${on ? 'translate-x-5' : ''}`} />
    </button>
  )
}

function ToggleRow({ icon: Icon, labelId, label, hint, on, onToggle, tid, accent }) {
  return (
    <div className="flex items-center gap-3">
      <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${on ? (accent === 'fuchsia' ? 'bg-fuchsia-50 text-fuchsia-600' : 'bg-sky-50 text-sky-600') : 'bg-slate-100 text-slate-500'}`}>
        <Icon size={16} aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1">
        <span id={labelId} className="block text-sm font-semibold text-slate-800">{label}</span>
        <span className="block text-xs text-slate-500">{hint}</span>
      </span>
      <Switch on={on} onToggle={onToggle} labelId={labelId} tid={tid} accent={accent} />
    </div>
  )
}

/** A small rounded tag; price/distance/rating/review pills on a card. */
function Pill({ icon: Icon, children, className = '', srLabel }) {
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${className}`}>
      {Icon && <Icon size={11} aria-hidden="true" />}
      {srLabel && <span className="sr-only">{srLabel} </span>}
      {children}
    </span>
  )
}

function BucketChip({ bucket, t }) {
  if (bucket === 'personalized') {
    return <Pill icon={UserRound} className="shrink-0 border border-sky-200 bg-sky-50 text-sky-700">{t('nearby.bucket.personalized')}</Pill>
  }
  if (bucket === 'gem') {
    return <Pill icon={Sparkles} className="shrink-0 border border-fuchsia-200 bg-fuchsia-50 text-fuchsia-600">{t('nearby.bucket.gem')}</Pill>
  }
  return null
}

function ItemCard({ item, sectionId, onHere, visited, onDetails }) {
  const { t } = useTranslation('misc')
  const { t: tt } = useTranslation('nearbyTrip')
  const href = safeHttpUrl(item.maps_uri) || safeHttpUrl(item.google_maps_uri)
  const dist = nearbyDistance(item.distance_m)
  const price = item.price_level === 0 ? t('nearby.pill.free') : priceSymbol(item.price_level)
  const hasPills = item.rating != null || item.review_count != null || price
    || dist || typeof item.open_now === 'boolean'
  const accent = nearbyAccent(sectionId, item.bucket)
  return (
    <li className={`flex h-full flex-col rounded-xl border border-slate-100 bg-white p-4 shadow-sm ${item.bucket === 'gem' ? 'ring-1 ring-fuchsia-100' : ''}`}>
      <div className="flex items-start justify-between gap-2">
        <h3 className="min-w-0 font-semibold text-slate-900">{item.name}</h3>
        <BucketChip bucket={item.bucket} t={t} />
      </div>

      {hasPills && (
        <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1">
          {item.rating != null && (
            <Pill icon={Star} className="bg-amber-50 text-amber-700" srLabel={t('nearby.detail.rating')}>
              {fmtNumber(item.rating, { maximumFractionDigits: 1 })}
            </Pill>
          )}
          {item.review_count != null && (
            <Pill icon={MessageSquare} className="bg-slate-50 text-slate-600">
              {t('nearby.pill.reviews', { count: item.review_count, countText: fmtNumber(item.review_count) })}
            </Pill>
          )}
          {price && <Pill className="bg-emerald-50 text-emerald-700" srLabel={t('nearby.detail.price')}>{price}</Pill>}
          {dist && (
            <Pill icon={MapPin} className="bg-slate-50 text-slate-600" srLabel={t('nearby.detail.distance')}>
              {dist.unit === 'm'
                ? t('nearby.pill.distM', { m: fmtNumber(dist.value) })
                : t('nearby.pill.distKm', { km: fmtNumber(dist.value, { maximumFractionDigits: 1 }) })}
            </Pill>
          )}
          {typeof item.open_now === 'boolean' && (
            <Pill icon={Clock} className={item.open_now ? 'bg-green-50 text-green-700' : 'bg-slate-50 text-slate-500'}>
              {item.open_now ? t('nearby.pill.openNow') : t('nearby.pill.closed')}
            </Pill>
          )}
        </div>
      )}

      {item.summary && <p className="mt-2 flex-1 text-sm text-slate-600">{item.summary}</p>}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => onDetails(item, sectionId)} data-tid="nearby.details"
          aria-label={t('nearby.detailAria', { name: item.name })}
          className="inline-flex items-center gap-1 rounded text-xs font-medium text-slate-600 hover:text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-500">
          <Info size={13} aria-hidden="true" /> {t('nearby.detail.view')}
        </button>
        {href && (
          <a href={href} target="_blank" rel="noopener noreferrer"
            aria-label={t('nearby.openMapsAria', { name: item.name })}
            data-tid="nearby.open-maps"
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 px-3 py-1 text-xs font-medium text-sky-700 hover:border-sky-300 hover:bg-sky-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-500">
            <ExternalLink size={12} aria-hidden="true" /> {t('nearby.openMaps')}
          </a>
        )}
        {onHere && (visited ? (
          <span data-tid="nearby.visited"
            className="inline-flex items-center gap-1.5 rounded-full bg-teal-50 px-3 py-1 text-xs font-semibold text-teal-800">
            <Check size={12} aria-hidden="true" /> {tt('visited')}
          </span>
        ) : (
          <button type="button" onClick={() => onHere(item)} data-tid="nearby.here"
            aria-label={tt('hereAria', { name: item.name })}
            className="inline-flex min-h-[44px] items-center gap-1.5 rounded-full bg-teal-700 px-4 py-1 text-xs font-semibold text-white hover:bg-teal-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-500 sm:min-h-0">
            <MapPin size={12} aria-hidden="true" /> {tt('here')}
          </button>
        ))}
      </div>
    </li>
  )
}

function SkeletonSection({ title }) {
  return (
    <section aria-hidden="true" className="space-y-3">
      <h2 className="text-sm font-semibold text-slate-700">{title}</h2>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {[0, 1].map(i => (
          <li key={i} className="h-28 animate-pulse rounded-xl border border-slate-100 bg-white/70 p-4">
            <div className="h-4 w-1/2 rounded bg-slate-200" />
            <div className="mt-3 h-3 w-5/6 rounded bg-slate-100" />
            <div className="mt-2 h-3 w-2/3 rounded bg-slate-100" />
          </li>
        ))}
      </ul>
    </section>
  )
}

/**
 * Near me: what's around the traveller right now, from Google Maps grounding,
 * enriched with Google Places details (rating, price, distance, hours). Two
 * switches re-run the search — Personalize (tuned to the user's tastes) and
 * Serendipity (hidden gems); default off shows the most popular & trending.
 * Location and results live in component state and are gone when the page is
 * left (never stored).
 */
export default function NearbyPage() {
  const { t } = useTranslation('misc')
  const { token, user } = useAuth()
  const { t: tt } = useTranslation('nearbyTrip')
  const { enabled: journey } = useJourney()
  const [tripId, setTripId] = useState(null)   // pinned trip, only while on the road
  const [visited, setVisited] = useState(() => new Set())
  const [tripNote, setTripNote] = useState('')
  const here = useRef(null)                    // last located coordinates
  // intro → locating → loading → done | error
  const [phase, setPhase] = useState('intro')
  const [error, setError] = useState(null)   // { kind: 'geo'|'api', code, text, retry }
  const [data, setData] = useState(null)
  const [personalize, setPersonalize] = useState(false)
  const [serendipity, setSerendipity] = useState(false)
  const [detail, setDetail] = useState(null) // { item, sectionId } for the modal
  const run = useRef(0)
  const watchdog = useRef(null)
  const headingRef = useRef(null)
  const startRef = useRef(null)

  const clearWatchdog = () => { clearTimeout(watchdog.current); watchdog.current = null }
  useEffect(() => () => { run.current += 1; clearWatchdog() }, []) // drop answers that land after leaving

  // "I'm here" only with the journey on and the pinned trip on the road
  useEffect(() => {
    if (!journey || !token) { setTripId(null); return undefined }
    let live = true
    listTrips(token).then((res) => {
      const pinned = res?.trips?.find((tr) => tr.id === res.pinned_id)
      if (live) setTripId(pinned?.phase === 'on_the_road' ? pinned.id : null)
    }).catch(() => { if (live) setTripId(null) })
    return () => { live = false }
  }, [journey, token])

  const imHere = useCallback(async (item) => {
    const key = placeKey('nearby', item.name)
    const body = { name: item.name, kind: 'nearby', visited: true, day: localToday() }
    const lat = Number.isFinite(item.lat) ? item.lat : here.current?.lat
    const lng = Number.isFinite(item.lng) ? item.lng : here.current?.lng
    if (Number.isFinite(lat) && Number.isFinite(lng)) { body.lat = lat; body.lng = lng }
    try { emit('today_action', { action: 'visited' }) } catch { /* telemetry never blocks */ }
    setTripNote('')
    try {
      const res = await putPlace(token, tripId, key, body)
      setVisited((v) => new Set(v).add(key))
      announceGame(res?.game)
    } catch (err) {
      if (err?.code !== 'network') { setTripNote(tt('failed')); return }
      await enqueue(user?.id, { method: 'PUT', path: `/trips/${tripId}/places/${encodeURIComponent(key)}`, body, key: `place:${tripId}:${key}` })
      setVisited((v) => new Set(v).add(key))
      setTripNote(tt('queued'))
    }
  }, [token, tripId, user, tt])

  // One fetch + render at known coordinates, with the current toggle flags.
  const fetchAndRender = useCallback(async (lat, lng, id, flags) => {
    setPhase('loading')
    try {
      const res = await fetchNearby({
        lat, lng, language: browserLanguage(),
        personalize: flags.personalize, serendipity: flags.serendipity,
      }, token)
      if (run.current !== id) return
      here.current = { lat, lng }
      setData(res)
      setPhase('done')
      track('nearby_loaded', 'nearby')
    } catch (err) {
      if (run.current !== id) return
      setError({ kind: 'api', ...liveErrorMessage(err, 'nearby') })
      setPhase('error')
    }
  }, [token])

  const load = useCallback((coords, id, flags) => (
    fetchAndRender(roundCoord(coords.latitude), roundCoord(coords.longitude), id, flags)
  ), [fetchAndRender])

  // Re-run the search for the same spot when a toggle flips (no new geo prompt).
  const reload = useCallback((flags) => {
    if (!here.current) return
    const id = ++run.current
    clearWatchdog()
    setError(null)
    fetchAndRender(here.current.lat, here.current.lng, id, flags)
  }, [fetchAndRender])

  const togglePersonalize = useCallback(() => {
    setPersonalize((prev) => { const next = !prev; reload({ personalize: next, serendipity }); return next })
  }, [reload, serendipity])

  const toggleSerendipity = useCallback(() => {
    setSerendipity((prev) => { const next = !prev; reload({ personalize, serendipity: next }); return next })
  }, [reload, personalize])

  const locate = useCallback(() => {
    const id = ++run.current
    clearWatchdog()
    setError(null)
    setData(null)
    const geo = typeof navigator !== 'undefined' ? navigator.geolocation : null
    if (!geo?.getCurrentPosition) {
      setError({ kind: 'geo', retry: false, ...geoErrorMessage('unsupported') })
      setPhase('error')
      return
    }
    setPhase('locating')
    const fail = (code) => {
      if (run.current !== id) return
      run.current += 1 // a late answer from the browser is ignored
      clearWatchdog()
      setError({ kind: 'geo', retry: true, ...geoErrorMessage(code) })
      setPhase('error')
    }
    watchdog.current = setTimeout(() => fail(3), GEO_WATCHDOG_MS)
    geo.getCurrentPosition(
      (pos) => {
        if (run.current !== id) return
        clearWatchdog()
        load(pos.coords, id, { personalize, serendipity })
      },
      (err) => fail(err?.code),
      GEO_OPTIONS,
    )
  }, [load, personalize, serendipity])

  // Stop waiting for the browser (e.g. its prompt was dismissed) and go back to the start
  const cancel = useCallback(() => {
    run.current += 1
    clearWatchdog()
    setPhase('intro')
    requestAnimationFrame(() => startRef.current?.focus())
  }, [])

  // Move focus to the result heading so keyboard and screen-reader users land on it
  useEffect(() => {
    if (phase === 'done' || phase === 'error') headingRef.current?.focus()
  }, [phase])

  const busy = phase === 'locating' || phase === 'loading'
  const sections = phase === 'done' ? nearbySections(data) : []
  const total = sections.reduce((n, s) => n + s.items.length, 0)
  const showTuner = !!here.current && (phase === 'done' || phase === 'loading')
  // Section titles/empty lines and the browser-geolocation and network errors
  // come from utils/liveResults.js in English; translate them by id/code. A
  // title or message the backend supplied is shown as it came.
  const sectionTitle = (s) => {
    const def = NEARBY_SECTIONS.find(x => x.id === s.id)
    return def && s.title === def.title ? t(`nearby.section.${s.id}`) : s.title
  }
  const errorText = (e) => {
    if (!e) return ''
    if (e.kind === 'geo' && ['denied', 'unavailable', 'timeout', 'unsupported'].includes(e.code)) return t(`nearby.geo.${e.code}`)
    if (e.kind === 'api' && ['network', 'grounding_unavailable'].includes(e.code)) return t(`nearby.api.${e.code}`)
    return e.text
  }
  const status = phase === 'locating' ? t('nearby.finding')
    : phase === 'loading' ? t('nearby.looking')
      : phase === 'done' ? t('nearby.found', { count: total, place: data?.place?.name || t('nearby.you') })
        : phase === 'error' ? errorText(error) : ''

  return (
    <main className="mx-auto max-w-5xl px-4 pb-16 pt-8 sm:px-6">
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-bold text-slate-900">{t('nearby.title')}</h1>
          <p className="mt-1 max-w-xl text-sm text-slate-600">
            {t('nearby.subtitle')}
          </p>
        </div>
        {phase === 'done' && (
          <button type="button" onClick={() => reload({ personalize, serendipity })} data-tid="nearby.refresh"
            className="inline-flex items-center gap-1.5 rounded-full border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-500">
            <RefreshCw size={13} aria-hidden="true" /> {t('nearby.refresh')}
          </button>
        )}
      </header>

      <p className="sr-only" role="status" aria-live="polite" data-testid="nearby-status">{status}</p>

      {phase === 'intro' && (
        <section aria-labelledby="nearby-intro" className="rounded-2xl border border-white/60 bg-white/90 px-6 py-8 text-center">
          <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-sky-50 text-sky-600">
            <MapPin size={22} aria-hidden="true" />
          </span>
          <h2 id="nearby-intro" className="mt-4 text-lg font-semibold text-slate-900">{t('nearby.introTitle')}</h2>
          <p className="mx-auto mt-2 max-w-md text-sm text-slate-600">
            {t('nearby.introBody')}
          </p>
          <button type="button" ref={startRef} onClick={locate} data-tid="nearby.use-location"
            className="mt-5 inline-flex items-center gap-2 rounded-full bg-sky-600 px-5 py-2 text-sm font-semibold text-white hover:bg-sky-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-500">
            <LocateFixed size={15} aria-hidden="true" /> {t('nearby.useLocation')}
          </button>
        </section>
      )}

      {/* Personalize / Serendipity switches: shown once results begin, and they
          re-run the search on toggle (even while a reload is in flight). */}
      {showTuner && (
        <section aria-label={t('nearby.tuneLabel')} data-testid="nearby-tuner"
          className="mb-6 grid gap-4 rounded-2xl border border-slate-200 bg-white/80 p-4 sm:grid-cols-2">
          <ToggleRow icon={UserRound} labelId="nearby-personalize" tid="nearby.personalize"
            label={t('nearby.personalize')} hint={t('nearby.personalizeHint')}
            on={personalize} onToggle={togglePersonalize} accent="sky" />
          <ToggleRow icon={Sparkles} labelId="nearby-serendipity" tid="nearby.serendipity"
            label={t('nearby.serendipity')} hint={t('nearby.serendipityHint')}
            on={serendipity} onToggle={toggleSerendipity} accent="fuchsia" />
        </section>
      )}

      {busy && (
        <div aria-busy="true" data-testid="nearby-loading" className="space-y-8">
          <p className="flex flex-wrap items-center gap-2 text-sm text-slate-500">
            <Loader2 size={15} className="animate-spin" aria-hidden="true" />
            {phase === 'locating' ? t('nearby.finding') : t('nearby.looking')}
            {phase === 'locating' && (
              <button type="button" onClick={cancel} data-tid="nearby.cancel"
                className="ml-1 rounded-full border border-slate-300 bg-white px-3 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-500">
                {t('nearby.cancel')}
              </button>
            )}
          </p>
          {phase === 'loading' && NEARBY_SECTIONS.map(s => <SkeletonSection key={s.id} title={t(`nearby.section.${s.id}`)} />)}
        </div>
      )}

      {phase === 'error' && error && (
        <div role="alert" className="rounded-2xl border border-amber-200 bg-amber-50 px-5 py-5 text-amber-900">
          <h2 ref={headingRef} tabIndex={-1} className="flex items-center gap-2 font-semibold focus:outline-none">
            <AlertTriangle size={16} aria-hidden="true" />
            {error.kind === 'geo' ? t('nearby.geoErrorTitle') : t('nearby.apiErrorTitle')}
          </h2>
          <p className="mt-1 text-sm">{errorText(error)}</p>
          {(error.retry || error.code === 'no_place') && (
            <button type="button" onClick={locate} data-tid="nearby.retry"
              className="mt-3 rounded-full border border-amber-300 bg-white px-3 py-1 text-xs font-semibold hover:bg-amber-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-500">
              {error.code === 'no_place' ? t('nearby.checkAgain') : t('nearby.tryAgain')}
            </button>
          )}
        </div>
      )}

      {phase === 'done' && (
        <div className="space-y-8">
          <div>
            <h2 ref={headingRef} tabIndex={-1} className="font-display text-xl font-semibold text-slate-900 focus:outline-none">
              {placeLabel(data?.place) || t('nearby.aroundYou')}
            </h2>
            {data?.place?.distance_km != null && (
              <p className="mt-0.5 text-xs text-slate-500">
                {t('nearby.distance', { km: fmtNumber(Number(data.place.distance_km), { maximumFractionDigits: 1 }) })}
              </p>
            )}
          </div>

          {tripNote && <p role="status" className="text-sm text-slate-600" data-tid="nearby.trip-note">{tripNote}</p>}

          {sections.map(s => (
            <section key={s.id} aria-labelledby={`nearby-${s.id}`} data-testid={`nearby-section-${s.id}`} className="space-y-3">
              <h2 id={`nearby-${s.id}`} className="text-sm font-semibold text-slate-700">
                {sectionTitle(s)} <span className="font-normal text-slate-400">({s.items.length})</span>
              </h2>
              {s.items.length > 0 ? (
                <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {s.items.map((item, i) => <ItemCard key={item.place_id || `${item.name}-${i}`} item={item} sectionId={s.id}
                    onDetails={(it, sid) => setDetail({ item: it, sectionId: sid })}
                    onHere={tripId && !fromMaps(item, data) ? imHere : null} visited={visited.has(placeKey('nearby', item.name))} />)}
                </ul>
              ) : (
                <p className="rounded-xl bg-white/70 px-4 py-4 text-sm text-slate-500">{t(`nearby.empty.${s.id}`)}</p>
              )}
            </section>
          ))}

          <footer className="border-t border-slate-200/70 pt-4 text-xs text-slate-500">
            <p data-testid="nearby-attribution">
              <Trans t={t} i18nKey="nearby.attribution" components={{
                src: <span className="font-medium text-slate-700" translate="no">{data?.attribution || 'Google Maps'}</span>,
              }} />
            </p>
          </footer>
        </div>
      )}

      <ItemDetailModal
        open={!!detail}
        content={detail ? nearbyModalContent(detail.item, detail.sectionId, t, fmtNumber) : null}
        onClose={() => setDetail(null)}
      />
    </main>
  )
}
