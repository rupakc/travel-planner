import { useState, useEffect, useRef, useMemo } from 'react'
import { useTranslation, Trans } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useSearchData } from '../context/SearchDataContext'
import { track } from '../utils/analytics'
import { Calendar, Users, DollarSign, Globe, Search, Plane, MapPin, Plus, X, Link2, ImagePlus, Route } from 'lucide-react'
import ImportPanel from '../components/import/ImportPanel'
import ImportPreview from '../components/import/ImportPreview'
import { importLinkFromQuery } from '../utils/linkImport'
import usePageFileDrop from '../hooks/usePageFileDrop'
import AirportSearch from '../components/ui/AirportSearch'
import NationalitySearch from '../components/ui/NationalitySearch'
import TagInput from '../components/ui/TagInput'
import TravelerPanel from '../components/ui/TravelerPanel'
import RecentSearches from '../components/RecentSearches'
import OnboardingTour from '../components/OnboardingTour'
import useFirstRunTour from '../hooks/useFirstRunTour'
import { useJourney } from '../hooks/useJourney'
import { discoverDestinations, compareDestination, getRecentSearches, saveRecentSearch, deleteRecentSearch } from '../services/api'
import CompareTable from '../components/CompareTable'
import { buildCompareRequests, compareErrorReason, apiReturnDate } from '../utils/compare'
import { axiosErrorDetail } from '../utils/httpError'
import { toRecentSearch, recentSearchToForm, describeRecentSearch } from '../utils/recentSearches'
import { fmtNumber } from '../i18n/format'
import TripTypeToggle from '../components/search/TripTypeToggle'
import CarbonAppetiteSlider from '../components/search/CarbonAppetiteSlider'
import TransportModePicker from '../components/ui/TransportModePicker'
import { useClientConfig, featureOn } from '../hooks/useClientConfig'
import { spendingStyleHint, spendingStylePayload } from '../utils/spendingStyle'
import { DEFAULT_CARBON_APPETITE, DEFAULT_PACE, DEFAULT_TRIP_TYPE, PACE_VALUES, normalizeCarbonAppetite, normalizePace, normalizeTripType, tripOptionsPayload } from '../utils/tripOptions'

const INTEREST_IDS = ['food', 'history', 'adventure', 'culture', 'nature', 'shopping', 'nightlife', 'wellness', 'art', 'family']

// First-run tour of the Search page, in page order (the nav is sticky, so
// its step never scrolls). Steps whose element isn't on screen — no recent
// searches yet, or the nav collapsed on a phone — are skipped.
const buildTourSteps = (t) => [
  { id: 'recent', target: '[data-tour="recent-searches"]', title: t('tour.recent.title'), body: t('tour.recent.body') },
  { id: 'route', target: '[data-tour="route"]', title: t('tour.route.title'), body: t('tour.route.body') },
  { id: 'interests', target: '[data-tour="interests"]', title: t('tour.interests.title'), body: t('tour.interests.body') },
  { id: 'preferences', target: '[data-tour="nav-preferences"]', title: t('tour.preferences.title'), body: t('tour.preferences.body') },
  { id: 'plan', target: '[data-tour="plan-button"]', title: t('tour.plan.title'), body: t('tour.plan.body') },
  { id: 'my-plan', target: null, title: t('tour.myPlan.title'), body: t('tour.myPlan.body') },
]
// A short pause after the page is ready so preference pre-fill settles
const TOUR_START_DELAY_MS = 400


export function DestinationCard({ dest, onSelect, travellers = null }) {
  const { t } = useTranslation('search')
  const visaLabel = { 'visa-free': t('discover.visaFree'), 'visa-on-arrival': t('discover.visaOnArrival'), 'e-visa': t('discover.eVisa'), required: t('discover.visaRequired') }[dest.visa_type] || t('discover.visaVerify')
  return (
    <div className="bg-white border border-gray-200 rounded-2xl p-4 shadow-sm hover:shadow-md transition-shadow flex flex-col gap-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h4 className="font-semibold text-gray-900">{dest.city}</h4>
          <p className="text-xs text-gray-500">{dest.country}</p>
        </div>
        <span className="text-2xl">{dest.weather_emoji || '🌍'}</span>
      </div>

      {/* Visa badge */}
      <span className={`self-start text-xs px-2 py-0.5 rounded-full font-medium ${
        dest.visa_type === 'visa-free' ? 'bg-green-100 text-green-700' :
        dest.visa_type === 'visa-on-arrival' ? 'bg-blue-100 text-blue-700' :
        dest.visa_type === 'e-visa' ? 'bg-sky-100 text-sky-700' :
        dest.visa_type === 'required' ? 'bg-orange-100 text-orange-700' :
        'bg-amber-100 text-amber-700'
      }`}>
        {dest.visa_verified ? '' : '⚠️ '}{visaLabel}
      </span>

      {/* Weather */}
      <p className="text-xs text-gray-600">{dest.weather_description}</p>

      {/* Flight duration */}
      {dest.flight_duration_label && (
        <p className="text-xs text-gray-500 flex items-center gap-1"><Plane size={11} />{dest.flight_duration_label}</p>
      )}

      {/* Overland journey (ground-only searches; backend nulls the flight label) */}
      {dest.transport_label && (
        <p className="text-xs text-gray-500 flex items-center gap-1"><Route size={11} />{dest.transport_label}</p>
      )}

      {/* Cost estimate */}
      {/* The range is written by the model: say so, and say what it covers
          when the backend tells us (cost_covers; an older backend does not,
          and then we claim nothing about the party) and only when its count
          is the party this search was sent for (`travellers`): a count the
          traveller did not enter is never stated. */}
      {dest.estimated_cost_usd_low && (
        <div>
          <p className="text-sm font-medium text-teal-700">
            {t('discover.costRange', { low: fmtNumber(dest.estimated_cost_usd_low), high: fmtNumber(dest.estimated_cost_usd_high) })} <span className="text-xs font-normal text-gray-500">{t('discover.roughEstimate')}</span>
          </p>
          {dest.cost_covers === 'party' && Number.isInteger(dest.cost_travelers) && dest.cost_travelers >= 1 && dest.cost_travelers === travellers && (
            <p className="text-xs text-gray-500" data-testid="discover-cost-covers">{t('discover.covers', { count: dest.cost_travelers })}</p>
          )}
        </div>
      )}

      {/* Match reasons */}
      {dest.match_reasons?.length > 0 && (
        <ul className="space-y-1">
          {dest.match_reasons.slice(0, 2).map((r, i) => (
            <li key={i} className="text-xs text-gray-600 flex gap-1.5"><span className="text-teal-500 mt-0.5">✓</span><span>{r}</span></li>
          ))}
        </ul>
      )}

      <button type="button" onClick={onSelect} data-tid="search.destination-plan"
        className="mt-auto w-full py-2 px-3 bg-teal-700 hover:bg-teal-800 text-white text-sm font-medium rounded-lg transition-colors">
        {t('discover.planThisTrip')}
      </button>
    </div>
  )
}

// The second date of a trip. Round trip: the return flight's date
// (required). One way: no return flight is searched, so it becomes the
// optional "Trip ends" date that sizes the stays and the itinerary.
function ReturnDateField({ id, tid, oneWay, required, value, min, onChange, labelClass, inputClass }) {
  const { t } = useTranslation('search')
  const hintId = `${id}-hint`
  return (
    <div>
      <label htmlFor={id} className={labelClass}>
        <span className="inline-flex items-center gap-1.5"><Calendar size={13} /> {oneWay ? t('tripOptions.tripType.tripEnds') : t('form.return')}</span>
      </label>
      <input id={id} data-tid={tid} type="date" value={value} min={min} required={required}
        aria-describedby={oneWay ? hintId : undefined}
        onChange={e => onChange(e.target.value)} className={inputClass} />
      {oneWay && <p id={hintId} className="alert-pop mt-1 text-xs text-gray-500">{t('tripOptions.tripType.tripEndsHint')}</p>}
    </div>
  )
}

export default function SearchPage() {
  const { t } = useTranslation('search')
  const { t: tx } = useTranslation('explore')
  const { enabled: journeyOn } = useJourney()
  const tourSteps = useMemo(() => buildTourSteps(t), [t])
  const interestOptions = INTEREST_IDS.map(id => ({ id, label: t(`interests.${id}`) }))
  const { preferences, updatePreferences, token, user } = useAuth()
  const { setPendingSearchData, hasSearchResults, clearSearchResults } = useSearchData()
  const { config } = useClientConfig()
  // Feature-detect: against an older backend (no flags) these controls hide and
  // the form keeps the legacy "blank return = one way" behaviour, so we never
  // promise "no return flight" to a server that would still price a round trip.
  const tripOptionsOn = featureOn(config, 'trip_type')
  const carbonDialOn = featureOn(config, 'carbon_appetite')
  // Only a backend that passes the saved spending style on as a hint
  const spendingStyleOn = featureOn(config, 'spending_style')
  const location = useLocation()
  const navigate = useNavigate()

  const today     = new Date().toISOString().split('T')[0]
  const nextWeek  = new Date(Date.now() + 7  * 86400000).toISOString().split('T')[0]
  const twoWeeks  = new Date(Date.now() + 14 * 86400000).toISOString().split('T')[0]

  const [mode, setMode] = useState('known')  // 'known' | 'discover' | 'compare' | 'import'
  // Plan from a link: the reviewed preview, and what to prefill the input
  // with (a deep-linked URL or a screenshot dropped anywhere on the page)
  const [importPreview, setImportPreview] = useState(null)
  const [importSeed, setImportSeed] = useState(null)
  // Arrived to import (deep link or a dropped screenshot): no first-run tour
  const [importEntry, setImportEntry] = useState(false)
  const formCardRef = useRef(null)
  const modeRowRef = useRef(null)
  const [discoverForm, setDiscoverForm] = useState({
    origin: '',
    nationality: '',
    departure_date: nextWeek,
    return_date: twoWeeks,
    budget_usd: '',
    interests: [],
    adults: 1, children: 0, seniors: 0, infants: 0,
    transport_modes: [],
  })
  const [discovering, setDiscovering] = useState(false)
  const [destinations, setDestinations] = useState(null)
  // The party the shown suggestions were asked for (the form may change afterwards)
  const [discoveredFor, setDiscoveredFor] = useState(null)
  const [discoverError, setDiscoverError] = useState(null)

  const [form, setForm] = useState({
    origin: '', destination: '',
    departure_date: nextWeek, return_date: twoWeeks,
    nationality: '', residence_permits: [], existing_visas: [],
    interests: [], budget_usd: '',
    num_travelers: 1,
    adults: 1, children: 0, seniors: 0, infants: 0,
    accessibility_needs: [],
    serendipity: 0.5,
    pace: DEFAULT_PACE,
    trip_type: DEFAULT_TRIP_TYPE,
    carbon_appetite: DEFAULT_CARBON_APPETITE,
    transport_modes: [],
  })
  // Multi-city: up to 3 additional cities after the primary destination
  // Intermediate stops on the way to the final destination (the To field).
  // Each: { city, nights } — nights optional; leftovers go to the final stop.
  const [extraStops, setExtraStops] = useState([])

  // Compare mode: shared trip fields + 2-3 destinations, one summary call each
  const [compareForm, setCompareForm] = useState(null)
  const [compareError, setCompareError] = useState(null)
  const [compareColumns, setCompareColumns] = useState(null)
  const compareRequests = useRef([])
  // Bumped on every run so responses from an older run are ignored
  const compareRun = useRef(0)

  const [recentSearches, setRecentSearches] = useState([])
  const [recentLoaded, setRecentLoaded] = useState(false)
  const [recentNotice, setRecentNotice] = useState(null)
  // While a loaded recent search is being edited it owns the form —
  // preferences arriving or re-syncing must not overwrite it. Cleared on submit.
  const loadedRecentRef = useRef(false)
  // Bumped by every list fetch and delete, so a slow fetch can't resurrect
  // a card the user has just removed
  const recentListSeq = useRef(0)

  const refreshRecentSearches = () => {
    if (!token) return
    const seq = ++recentListSeq.current
    getRecentSearches(token)
      .then(list => { if (seq === recentListSeq.current) setRecentSearches(list) })
      .catch(() => {})
      .finally(() => setRecentLoaded(true))
  }
  // SearchPage stays mounted behind the results, so refetch whenever it is
  // shown again — searches refined on the Results page are saved from there
  useEffect(() => { if (!hasSearchResults) refreshRecentSearches() }, [token, hasSearchResults])

  // First-run tour. SearchPage stays mounted behind Chat/Preferences and the
  // results, so it may only show while the Search form itself is on screen.
  // It opens by itself only for people new to the app — no search history —
  // and waits for that history to load so the page has stopped shifting.
  const tour = useFirstRunTour({
    username: user?.username,
    visible: !journeyOn && location.pathname === '/' && !hasSearchResults && mode === 'known' && !importEntry
      && !importLinkFromQuery(location.search),
    eligible: recentLoaded && recentSearches.length === 0,
    delayMs: TOUR_START_DELAY_MS,
    token,
    stepsCount: tourSteps.length,
  })

  // Arrived from a trip or a suggestion with a destination to plan
  const prefillDestination = location.state?.prefill?.destination
  useEffect(() => {
    if (typeof prefillDestination !== 'string' || !prefillDestination) return
    setMode('known')
    setForm(f => ({ ...f, destination: prefillDestination }))
  }, [prefillDestination, location.key])

  // The mode row scrolls sideways on phones: keep the active tab in view
  useEffect(() => {
    const el = modeRowRef.current?.querySelector('[data-active="true"]')
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ block: 'nearest', inline: 'center' })
    }
  }, [mode, journeyOn])

  // Pre-fill from saved preferences
  useEffect(() => {
    if (!preferences || loadedRecentRef.current) return
    setForm(f => ({
      ...f,
      nationality: preferences.nationality || f.nationality,
      residence_permits: preferences.residence_permits?.length ? preferences.residence_permits : f.residence_permits,
      existing_visas: preferences.existing_visas?.length ? preferences.existing_visas : f.existing_visas,
      interests: preferences.interests?.length ? preferences.interests : f.interests,
      num_travelers: preferences.num_travelers || f.num_travelers,
      // The budget is never pre-filled: the saved spending style is a hint,
      // not an amount (see utils/spendingStyle.js)
      adults: preferences.adults ?? f.adults,
      children: preferences.children ?? f.children,
      seniors: preferences.seniors ?? f.seniors,
      infants: preferences.infants ?? f.infants,
      accessibility_needs: preferences.accessibility_needs?.length ? preferences.accessibility_needs : f.accessibility_needs,
      // Trip options: only when the backend stores them (older ones don't)
      trip_type: normalizeTripType(preferences.trip_type, f.trip_type),
      carbon_appetite: preferences.carbon_appetite != null ? normalizeCarbonAppetite(preferences.carbon_appetite) : f.carbon_appetite,
    }))
    setDiscoverForm(f => ({
      ...f,
      nationality: preferences.nationality || f.nationality,
      interests: preferences.interests?.length ? preferences.interests : f.interests,
      adults: preferences.adults ?? f.adults,
      children: preferences.children ?? f.children,
      seniors: preferences.seniors ?? f.seniors,
      infants: preferences.infants ?? f.infants,
    }))
    setCompareForm(c => c && ({
      ...c,
      nationality: preferences.nationality || c.nationality,
      residence_permits: preferences.residence_permits?.length ? preferences.residence_permits : c.residence_permits,
      existing_visas: preferences.existing_visas?.length ? preferences.existing_visas : c.existing_visas,
      interests: preferences.interests?.length ? preferences.interests : c.interests,
      adults: preferences.adults ?? c.adults,
      children: preferences.children ?? c.children,
      seniors: preferences.seniors ?? c.seniors,
      infants: preferences.infants ?? c.infants,
      accessibility_needs: preferences.accessibility_needs?.length ? preferences.accessibility_needs : c.accessibility_needs,
      trip_type: normalizeTripType(preferences.trip_type, c.trip_type),
      carbon_appetite: preferences.carbon_appetite != null ? normalizeCarbonAppetite(preferences.carbon_appetite) : c.carbon_appetite,
    }))
  }, [preferences])

  const toggleInterest = (id) =>
    setForm(f => ({ ...f, interests: f.interests.includes(id) ? f.interests.filter(i => i !== id) : [...f.interests, id] }))

  const startSearch = (form, extraStops, { preferenceInterests = form.interests } = {}) => {
    const totalTravelers = Math.max(1, form.adults + form.children + form.seniors + form.infants)
    const stops = extraStops
      .map(s => ({ city: (s.city || '').trim(), nights: s.nights }))
      .filter(s => s.city)
    const parseNights = (v) => {
      const n = parseInt(v, 10)
      return Number.isFinite(n) && n > 0 ? n : null
    }
    const searchData = {
      ...form,
      // trip_type (one way = no return flight; return_date stays the trip
      // end) and the carbon footprint dial, normalised for the API
      ...tripOptionsPayload(form),
      num_travelers: totalTravelers,
      budget_usd: form.budget_usd ? parseInt(form.budget_usd, 10) : null,
      return_date: apiReturnDate(form.return_date),
      // Journey order: stops along the way first, the To city (final
      // destination) last
      destinations: stops.length ? [...stops.map(s => s.city), form.destination] : null,
      destination_nights: stops.length ? [...stops.map(s => parseNights(s.nights)), null] : null,
    }
    // Only send transport_modes when the traveller picked some; an empty/absent
    // value is today's flights-only behaviour (and keeps the search cache key).
    if (!searchData.transport_modes?.length) delete searchData.transport_modes

    // Two-way binding: sync search values back to preferences
    updatePreferences({
      nationality: form.nationality,
      current_residence: preferences?.current_residence || '',
      residence_permits: form.residence_permits,
      existing_visas: form.existing_visas,
      interests: preferenceInterests,
      num_travelers: totalTravelers,
      // The spending style is chosen in Preferences only: a budget typed for
      // one trip says nothing about it, so the search never rewrites it
      ...spendingStylePayload(preferences, { backendKeeps: spendingStyleOn }),
      adults: form.adults,
      children: form.children,
      seniors: form.seniors,
      infants: form.infants,
      accessibility_needs: form.accessibility_needs,
      ...tripOptionsPayload(form),
    })

    track('search_submit', 'search', {
      destination: form.destination,
      num_interests: form.interests.length,
      num_travelers: totalTravelers,
      num_cities: 1 + stops.length,
    })
    setRecentNotice(null)
    loadedRecentRef.current = false
    if (token) {
      saveRecentSearch(token, toRecentSearch(searchData))
        .then(refreshRecentSearches)
        .catch(err => console.warn('Could not save recent search', err))
    }
    setPendingSearchData(searchData)
  }

  const handleSubmit = (e) => {
    e.preventDefault()
    startSearch(form, extraStops)
  }

  const applyRecentSearch = (entry) => {
    const restored = recentSearchToForm(entry.search, today)
    loadedRecentRef.current = true
    setForm(f => ({ ...f, ...restored.form }))
    setExtraStops(restored.extraStops)
    return restored
  }

  const handleLoadRecent = (entry) => {
    const { datesShifted } = applyRecentSearch(entry)
    const { route } = describeRecentSearch(entry.search)
    setRecentNotice(datesShifted
      ? t('recent.loadedShifted', { route })
      : t('recent.loaded', { route }))
    track('recent_search_load', 'search', { dates_shifted: datesShifted })
  }

  const handleRerunRecent = (entry) => {
    const restored = applyRecentSearch(entry)
    track('recent_search_rerun', 'search', {})
    startSearch({ ...form, ...restored.form }, restored.extraStops)
  }

  const handleRemoveRecent = (entry) => {
    recentListSeq.current++
    setRecentSearches(list => list.filter(e => e.id !== entry.id))
    deleteRecentSearch(token, entry.id).catch(refreshRecentSearches)
  }

  // Entering Compare seeds it, once, from the known-destination form
  const openCompare = () => {
    setMode('compare')
    setCompareForm(c => c || {
      origin: form.origin, destinations: [form.destination, ''],
      departure_date: form.departure_date, return_date: form.return_date,
      nationality: form.nationality, residence_permits: form.residence_permits,
      existing_visas: form.existing_visas, interests: form.interests,
      budget_usd: form.budget_usd,
      adults: form.adults, children: form.children, seniors: form.seniors, infants: form.infants,
      accessibility_needs: form.accessibility_needs, serendipity: form.serendipity,
      trip_type: form.trip_type, carbon_appetite: form.carbon_appetite,
      transport_modes: form.transport_modes || [],
    })
  }

  const setCompareDestination = (i, v) =>
    setCompareForm(c => ({ ...c, destinations: c.destinations.map((d, j) => (j === i ? v : d)) }))

  const loadCompareColumn = async (index) => {
    const run = compareRun.current
    const request = compareRequests.current[index]
    const patch = (p) => setCompareColumns(cols => (cols ? cols.map((c, i) => (i === index ? { ...c, ...p } : c)) : cols))
    patch({ status: 'loading', error: null })
    try {
      const summary = await compareDestination(request, token)
      if (run === compareRun.current) patch({ status: 'done', summary })
    } catch (err) {
      if (run === compareRun.current) {
        patch({ status: 'error', error: compareErrorReason(err) })
      }
    }
  }

  const retryCompareColumn = (index) => {
    if (compareColumns?.[index]?.status === 'loading') return
    loadCompareColumn(index)
  }

  const compareLoading = !!compareColumns?.some(c => c.status === 'loading')

  const handleCompare = (e) => {
    e.preventDefault()
    if (compareLoading) return
    const requests = buildCompareRequests(compareForm)
    if (requests.length < 2) {
      setCompareError(t('compare.needTwo'))
      return
    }
    setCompareError(null)
    compareRun.current++
    compareRequests.current = requests
    setCompareColumns(requests.map(r => ({ destination: r.destination, status: 'loading' })))
    track('compare_run', 'search', { count: requests.length })
    requests.forEach((_, i) => loadCompareColumn(i))
  }

  // Runs the compared request as a normal full search, through startSearch
  const handlePlanCompared = (index) => {
    const request = compareRequests.current[index]
    if (!request) return
    // Only the fields Compare shows come from the compared request; the rest
    // (permits, visas, accessibility, serendipity, carbon dial) stay as in the known form
    const { destination, origin, departure_date, return_date, nationality, interests,
      budget_usd, adults, children, seniors, infants, trip_type } = request
    // The compared request carries nulls; the form's inputs want ''
    const planForm = { ...form, destination, origin, departure_date, return_date: return_date ?? '',
      nationality, interests, budget_usd: budget_usd ?? '', adults, children, seniors, infants,
      trip_type: normalizeTripType(trip_type, form.trip_type) }
    setForm(planForm)
    setExtraStops([])
    setMode('known')
    startSearch(planForm, [])
  }

  // ── Plan from a link ──────────────────────────────────────────────────
  const openImport = (seed = null) => {
    setMode('import')
    setImportPreview(null)
    if (seed) {
      setImportEntry(true)
      setImportSeed({ ...seed, nonce: Date.now() })
    }
  }

  // /?import=<url> (e.g. from Chat) opens the import flow and starts reading
  useEffect(() => {
    const url = importLinkFromQuery(location.search)
    if (!url) return
    clearSearchResults() // show the Search page even if results were open
    openImport({ url, autoStart: true })
    navigate('/', { replace: true })
  }, [location.search])

  const handleImportPreview = (preview) => {
    setImportPreview(preview)
    track('import_preview_shown', 'search', { place_count: (preview.places || []).length })
    formCardRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  }

  const handleImportPlan = ({ form: planForm, stops, placeCount }) => {
    track('import_planned', 'search', { place_count: placeCount, stops: stops.length + 1 })
    startSearch(planForm, stops, { preferenceInterests: form.interests })
  }

  // A screenshot dragged anywhere over the Search page opens the import tab
  const pageDrop = usePageFileDrop((files) => openImport({ files }))

  const handleDiscover = async () => {
    setDiscovering(true)
    setDiscoverError(null)
    setDestinations(null)
    try {
      const totalTravelers = Math.max(1, discoverForm.adults + discoverForm.children + discoverForm.seniors + discoverForm.infants)
      const result = await discoverDestinations({
        origin: discoverForm.origin,
        nationality: discoverForm.nationality,
        departure_date: discoverForm.departure_date,
        return_date: discoverForm.return_date || null,
        budget_usd: discoverForm.budget_usd ? parseInt(discoverForm.budget_usd, 10) : null,
        interests: discoverForm.interests,
        adults: discoverForm.adults,
        children: discoverForm.children,
        seniors: discoverForm.seniors,
        infants: discoverForm.infants,
        // Only when some are picked; empty/absent = flights (today's behaviour)
        ...(discoverForm.transport_modes?.length ? { transport_modes: discoverForm.transport_modes } : {}),
      }, token)
      setDiscoveredFor(discoverForm.adults + discoverForm.children + discoverForm.seniors + discoverForm.infants)
      setDestinations(result.destinations || [])
    } catch (err) {
      setDiscoverError(axiosErrorDetail(err).detail || t('discover.failed'))
    } finally {
      setDiscovering(false)
    }
  }

  // "No budget set: your saved style is used as a hint" (known form only:
  // the backend adds it to /search, not to compare or discover)
  const styleHint = spendingStyleHint({ preferences, budget: form.budget_usd, enabled: spendingStyleOn })

  const inputClass = "w-full px-3 py-2.5 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-400 focus:border-teal-400 transition-colors text-sm bg-white"
  const labelClass = "block text-sm font-medium text-gray-700 mb-1"

  return (
    <div {...pageDrop.handlers} className="relative">
      <OnboardingTour open={tour.open} steps={tourSteps} onClose={tour.close} />
      {pageDrop.dragging && (
        <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-amber-50/85 backdrop-blur-sm" aria-hidden="true">
          <div className="rounded-3xl border-2 border-dashed border-amber-400 bg-white/90 px-10 py-8 text-center shadow-xl">
            <ImagePlus size={36} className="mx-auto text-amber-600" />
            <p className="mt-3 font-display text-xl font-bold text-gray-900">{t('drop.title')}</p>
            <p className="mt-1 text-sm text-gray-500">{t('drop.body')}</p>
          </div>
        </div>
      )}

      {/* Hero */}
      <div className="max-w-4xl mx-auto px-4 pt-10 pb-6 text-center">
        {journeyOn ? (
          <>
            <h1 data-tid="explore.title" className="font-display text-3xl sm:text-4xl font-bold mb-3 tracking-tight leading-[1.1] text-gray-900">{tx('title')}</h1>
            <p className="text-slate-500 text-lg">{tx('subtitle')}</p>
          </>
        ) : (
          <>
          <div className="inline-flex items-center gap-1.5 px-3 py-1 bg-teal-50 border border-teal-200 rounded-full text-teal-700 text-xs font-semibold mb-4">
            <Plane size={12} strokeWidth={2.5} />
            {t('hero.badge')}
          </div>
          <h1 className="font-display text-3xl sm:text-4xl md:text-5xl font-bold mb-3 tracking-tight leading-[1.1] bg-gradient-to-r from-teal-700 via-teal-600 to-sky-600 bg-clip-text text-transparent">{t('hero.title')}</h1>
          <p className="text-slate-500 text-lg">{t('hero.subtitle')}</p>
          <button type="button" onClick={() => { setMode('known'); tour.start() }} data-tid="search.tour-start"
            className="mt-2 text-sm font-medium text-teal-600 hover:text-teal-800 underline-offset-2 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-400 rounded">
            {t('hero.tour')}
          </button>
          {mode !== 'import' && (
            <p className="mt-3">
              <button type="button" onClick={() => openImport()} data-tid="search.import-open"
                className="inline-flex items-center gap-1.5 rounded-full bg-amber-100/80 px-3.5 py-1.5 text-sm text-amber-900 ring-1 ring-amber-200 hover:bg-amber-100 dark:bg-amber-500/15 dark:ring-amber-500/40 dark:hover:bg-amber-500/25 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-400">
                <Link2 size={14} /> {t('hero.importLead')} <span className="font-semibold">{t('hero.importLink')}</span>
              </button>
            </p>
          )}
          </>
        )}
      </div>

      {/* Form card */}
      <div className="max-w-4xl mx-auto px-4 pb-16 -mt-2">
        <div ref={formCardRef} className="bg-white rounded-3xl shadow-2xl ring-1 ring-gray-100 p-4 sm:p-6 md:p-8 scroll-mt-20">
          {/* Mode toggle: one scrolling row, never wraps */}
          <div ref={modeRowRef} data-tid="search.modes" className="flex items-center gap-1 sm:gap-2 mb-6 p-1 bg-gray-100 rounded-xl w-fit max-w-full mx-auto overflow-x-auto whitespace-nowrap snap-x">
            <button type="button" data-tid="search.mode-known" data-active={mode === 'known'}
              onClick={() => setMode('known')}
              className={`px-4 py-1.5 rounded-lg text-sm font-medium transition-all shrink-0 snap-start min-h-[44px] inline-flex items-center justify-center ${mode === 'known' ? 'bg-white shadow text-gray-900' : 'text-gray-500 hover:text-gray-700'}`}>
              {journeyOn ? tx('modes.known') : t('modes.known')}
            </button>
            <button type="button" data-tid="search.mode-discover" data-active={mode === 'discover'}
              onClick={() => setMode('discover')}
              className={`px-4 py-1.5 rounded-lg text-sm font-medium transition-all shrink-0 snap-start min-h-[44px] inline-flex items-center justify-center ${mode === 'discover' ? 'bg-white shadow text-gray-900' : 'text-gray-500 hover:text-gray-700'}`}>
              {journeyOn ? tx('modes.discover') : t('modes.discover')}
            </button>
            <button type="button" data-tid="search.mode-compare" data-active={mode === 'compare'}
              onClick={openCompare}
              className={`px-4 py-1.5 rounded-lg text-sm font-medium transition-all shrink-0 snap-start min-h-[44px] inline-flex items-center justify-center ${mode === 'compare' ? 'bg-white shadow text-gray-900' : 'text-gray-500 hover:text-gray-700'}`}>
              {journeyOn ? tx('modes.compare') : t('modes.compare')}
            </button>
            <button type="button" data-tid="search.mode-import" data-active={mode === 'import'}
              onClick={() => { if (mode !== 'import') openImport() }}
              className={`px-4 py-1.5 rounded-lg text-sm font-medium transition-all shrink-0 snap-start min-h-[44px] inline-flex items-center justify-center ${mode === 'import' ? 'bg-white shadow text-gray-900' : 'text-gray-500 hover:text-gray-700'}`}>
              {journeyOn ? tx('modes.import') : t('modes.import')}
            </button>
          </div>

          {mode === 'import' && (importPreview ? (
            <ImportPreview key={importPreview.title + (importPreview.places || []).length}
              preview={importPreview} form={form} today={today} token={token}
              onPlan={handleImportPlan}
              onManual={() => { setImportPreview(null); setImportSeed(null); setMode('known') }}
              onPasteText={() => { setImportPreview(null); setImportSeed({ focus: true, nonce: Date.now() }) }}
              onStartOver={() => { setImportPreview(null); setImportSeed(null) }} />
          ) : (
            <div className="space-y-4">
              <div className="text-center">
                <h2 className="font-display text-xl font-bold text-gray-900 sm:text-2xl">{t('import.heading')}</h2>
                <p className="mt-1 text-sm text-gray-500">{t('import.subheading')}</p>
              </div>
              <ImportPanel token={token} onPreview={handleImportPreview} seed={importSeed} />
            </div>
          ))}

          {mode === 'known' && (
            <RecentSearches entries={recentSearches} today={today}
              onLoad={handleLoadRecent} onRerun={handleRerunRecent} onRemove={handleRemoveRecent} />
          )}

          {mode === 'known' && <form onSubmit={handleSubmit} className="space-y-6">

            {recentNotice && (
              <div role="status" className="flex items-start gap-2 px-3 py-2 bg-teal-50 border border-teal-200 rounded-lg text-sm text-teal-800">
                <span className="flex-1">{recentNotice}</span>
                <button type="button" onClick={() => setRecentNotice(null)} aria-label={t('recent.dismiss')} data-tid="search.notice-dismiss"
                  className="text-teal-500 hover:text-teal-700 shrink-0 mt-0.5"><X size={14} /></button>
              </div>
            )}

            {/* Origin + Destination */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4" data-tour="route">
              <AirportSearch
                label={<span className="inline-flex items-center gap-1.5"><Plane size={13} /> {t('form.from')}</span>}
                value={form.origin}
                onChange={v => setForm(f => ({ ...f, origin: v }))}
                placeholder={t('form.cityOrAirport')}
                required
              />
              <AirportSearch
                label={<span className="inline-flex items-center gap-1.5"><MapPin size={13} /> {t('form.to')}</span>}
                value={form.destination}
                onChange={v => setForm(f => ({ ...f, destination: v }))}
                placeholder={t('form.cityOrAirport')}
                required
              />
            </div>

            {/* Intermediate stops — visited on the way to the To city */}
            <div className="space-y-3">
              {extraStops.map((stop, i) => (
                <div key={i} className="flex items-end gap-2">
                  <div className="flex-1">
                    <AirportSearch
                      label={<span className="inline-flex items-center gap-1.5"><MapPin size={13} /> {t('stops.label', { n: i + 1 })}</span>}
                      value={stop.city}
                      onChange={v => setExtraStops(stops => stops.map((s, j) => (j === i ? { ...s, city: v } : s)))}
                      placeholder={t('stops.placeholder')}
                      required
                    />
                  </div>
                  <div className="w-24">
                    <label className="block text-xs font-medium text-gray-500 mb-1">{t('stops.nights')} <span className="text-gray-300">{t('stops.optional')}</span></label>
                    <input data-tid="search.stop-nights" type="number" min="1" max="30" value={stop.nights}
                      onChange={e => setExtraStops(stops => stops.map((s, j) => (j === i ? { ...s, nights: e.target.value } : s)))}
                      placeholder={t('stops.auto')}
                      className="w-full px-2.5 py-2.5 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-400 text-sm" />
                  </div>
                  <button type="button" title={t('stops.remove')} data-tid="search.stop-remove"
                    onClick={() => setExtraStops(stops => stops.filter((_, j) => j !== i))}
                    className="mb-1 p-2.5 rounded-lg border border-gray-200 text-gray-400 hover:text-red-500 hover:border-red-200 transition-colors">
                    <X size={14} />
                  </button>
                </div>
              ))}
              {extraStops.length < 3 && (
                <button type="button" data-tid="search.stop-add"
                  onClick={() => setExtraStops(stops => [...stops, { city: '', nights: '' }])}
                  className="inline-flex min-h-[44px] items-center gap-1.5 text-sm font-medium text-teal-600 hover:text-teal-800 transition-colors">
                  <Plus size={14} /> {t('stops.add')}
                </button>
              )}
              {extraStops.length > 0 && (
                <p className="text-xs text-gray-400">
                  <Trans t={t} i18nKey="stops.route"
                    values={{
                      origin: form.origin ? form.origin.split(',')[0] : t('stops.originFallback'),
                      stops: extraStops.filter(s => (s.city || '').trim()).map(s => s.city.split(',')[0]).join(' → ') || t('stops.stopsFallback'),
                      destination: form.destination ? form.destination.split(',')[0] : t('stops.destinationFallback'),
                    }}
                    components={{ b: <span className="font-medium text-gray-500" /> }} />
                  {' '}{t('stops.routeNote')}
                </p>
              )}
            </div>

            {/* Trip type + Dates. One way: no return flight; the second date
                is the (optional) trip end used for stays and the itinerary */}
            <div className="space-y-3">
              {tripOptionsOn && <TripTypeToggle value={form.trip_type} onChange={v => setForm(f => ({ ...f, trip_type: v }))} />}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className={labelClass}><span className="inline-flex items-center gap-1.5"><Calendar size={13} /> {t('form.departure')}</span></label>
                  <input data-tid="search.departure-date" type="date" required value={form.departure_date} min={today}
                    onChange={e => setForm(f => ({ ...f, departure_date: e.target.value }))} className={inputClass} />
                </div>
                <ReturnDateField id="search-return-date" tid="search.return-date"
                  oneWay={tripOptionsOn && form.trip_type === 'one_way'}
                  required={tripOptionsOn ? form.trip_type !== 'one_way' : false}
                  value={form.return_date} min={form.departure_date}
                  onChange={v => setForm(f => ({ ...f, return_date: v }))}
                  labelClass={labelClass} inputClass={inputClass} />
              </div>
            </div>

            {/* Nationality + Budget + Travelers */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-start">
              <NationalitySearch
                label={<span className="inline-flex items-center gap-1.5"><Globe size={13} /> {t('form.nationality')}</span>}
                value={form.nationality}
                onChange={v => setForm(f => ({ ...f, nationality: v }))}
                placeholder={t('form.nationalityPlaceholder')}
                required
              />
              <div>
                <label className={labelClass}><span className="inline-flex items-center gap-1.5"><DollarSign size={13} /> {t('form.budget')}</span></label>
                <input data-tid="search.budget" type="number" value={form.budget_usd} min="0" step="1"
                  onChange={e => setForm(f => ({ ...f, budget_usd: e.target.value }))}
                  aria-describedby="search-budget-help"
                  placeholder={t('form.optional')} className={inputClass} />
                <p id="search-budget-help" data-tid="search.budget-help" className="mt-1 text-xs text-slate-500 dark:text-slate-400 break-words">
                  {t('form.budgetHelp')}
                  {styleHint && <> {t('form.budgetStyleHint', { style: t(styleHint === 'low' ? 'form.styleLow' : 'form.styleHigh') })}</>}
                </p>
              </div>
              <div>
                <label className={labelClass}><span className="inline-flex items-center gap-1.5"><Users size={13} /> {t('form.travelers')}</span></label>
                <TravelerPanel form={form} setForm={setForm} />
              </div>
            </div>

            {/* Permits & Visas */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <TagInput label={t('form.permits')} value={form.residence_permits}
                onChange={v => setForm(f => ({ ...f, residence_permits: v }))} placeholder={t('form.permitsPlaceholder')} />
              <TagInput label={t('form.visas')} value={form.existing_visas}
                onChange={v => setForm(f => ({ ...f, existing_visas: v }))} placeholder={t('form.visasPlaceholder')} />
            </div>

            {/* Interests */}
            <div data-tour="interests">
              <label className={labelClass}>{t('form.interests')}</label>
              <div className="flex flex-wrap gap-2 mt-1">
                {interestOptions.map(({ id, label }) => (
                  <button key={id} type="button" onClick={() => toggleInterest(id)} data-tid={`search.interest-${id}`}
                    className={`px-3 py-1.5 rounded-full text-sm font-medium border-2 transition-all min-h-[44px] inline-flex items-center ${form.interests.includes(id) ? 'bg-teal-700 border-teal-600 text-white shadow-sm ring-2 ring-teal-200 ring-offset-1' : 'bg-white border-gray-200 text-gray-600 hover:border-teal-300 hover:text-teal-600'}`}>
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {/* Transport modes: which ways to get there to consider. Phase 2
                records the choice (flights still answer); routing/comparison
                across modes arrives in Phase 3. */}
            {featureOn(config, 'multimodal_transport') && (
              <TransportModePicker
                value={form.transport_modes}
                onChange={modes => setForm(f => ({ ...f, transport_modes: modes }))}
              />
            )}

            {/* Serendipity dial */}
            <div>
              <div className="flex items-center justify-between mb-1">
                <label className={labelClass}>{t('dial.label')}</label>
                <span className="text-xs font-semibold text-teal-600">
                  {form.serendipity < 0.33 ? t('dial.classics') : form.serendipity > 0.66 ? t('dial.gems') : t('dial.balanced')}
                </span>
              </div>
              <input data-tid="search.serendipity"
                type="range" min="0" max="1" step="0.05"
                value={form.serendipity}
                onChange={e => setForm(f => ({ ...f, serendipity: parseFloat(e.target.value) }))}
                className="w-full accent-teal-600 cursor-pointer"
                aria-label={t('dial.aria')}
              />
              <div className="flex justify-between text-[11px] text-gray-400 mt-0.5">
                <span>{t('dial.iconic')}</span>
                <span>{t('dial.offBeaten')}</span>
              </div>
            </div>

            {/* Carbon footprint dial: shapes flights, stays, getting around and the itinerary */}
            {carbonDialOn && (
              <CarbonAppetiteSlider value={form.carbon_appetite} labelClass={labelClass}
                onChange={v => setForm(f => ({ ...f, carbon_appetite: v }))} />
            )}

            {/* Trip pace: how full each day's itinerary is (optional; parity with the mobile app) */}
            <div>
              <label className={labelClass} id="search-pace-label">{t('pace.label')}</label>
              <div role="radiogroup" aria-labelledby="search-pace-label" className="flex flex-wrap gap-2 mt-1">
                {PACE_VALUES.map((value) => {
                  const selected = normalizePace(form.pace) === value
                  return (
                    <button key={value} type="button" role="radio" aria-checked={selected}
                      data-tid={`search.pace-${value}`}
                      onClick={() => setForm(f => ({ ...f, pace: value }))}
                      className={`px-3 py-1.5 rounded-full text-sm font-medium border-2 transition-all min-h-[44px] inline-flex items-center ${selected ? 'bg-teal-700 border-teal-600 text-white shadow-sm ring-2 ring-teal-200 ring-offset-1' : 'bg-white border-gray-200 text-gray-600 hover:border-teal-300 hover:text-teal-600'}`}>
                      {t(`pace.${value}`)}
                    </button>
                  )
                })}
              </div>
              <p className="mt-1 text-[11px] text-gray-400">{t('pace.hint')}</p>
            </div>

            <button type="submit" data-tour="plan-button" data-tid="search.plan"
              className="w-full flex items-center justify-center gap-2 py-3.5 px-6 bg-gradient-to-r from-teal-600 to-teal-700 hover:from-teal-700 hover:to-teal-800 text-white font-semibold rounded-xl shadow-lg hover:shadow-xl active:scale-[0.99] transition-all text-base">
              <Search size={18} /> {t('form.plan')}
            </button>
          </form>}

          {mode === 'discover' && (
            <div className="space-y-6">
              {/* Origin + Dates row */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <AirportSearch
                  label={<span className="inline-flex items-center gap-1.5"><Plane size={13} /> {t('form.flyingFrom')}</span>}
                  value={discoverForm.origin}
                  onChange={v => setDiscoverForm(f => ({ ...f, origin: v }))}
                  placeholder={t('form.cityOrAirport')}
                  required
                />
                <div>
                  <label className={labelClass}><span className="inline-flex items-center gap-1.5"><Calendar size={13} /> {t('form.departure')}</span></label>
                  <input data-tid="search.discover-departure" type="date" required value={discoverForm.departure_date} min={today}
                    onChange={e => setDiscoverForm(f => ({ ...f, departure_date: e.target.value }))} className={inputClass} />
                </div>
                <div>
                  <label className={labelClass}><span className="inline-flex items-center gap-1.5"><Calendar size={13} /> {t('form.return')}</span></label>
                  <input data-tid="search.discover-return" type="date" value={discoverForm.return_date} min={discoverForm.departure_date}
                    onChange={e => setDiscoverForm(f => ({ ...f, return_date: e.target.value }))} className={inputClass} />
                </div>
              </div>

              {/* Nationality + Budget */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <NationalitySearch
                  label={<span className="inline-flex items-center gap-1.5"><Globe size={13} /> {t('form.nationality')}</span>}
                  value={discoverForm.nationality}
                  onChange={v => setDiscoverForm(f => ({ ...f, nationality: v }))}
                  placeholder={t('form.nationalityPlaceholder')}
                  required
                />
                <div>
                  <label className={labelClass}><span className="inline-flex items-center gap-1.5"><DollarSign size={13} /> {t('form.budgetOptional')}</span></label>
                  <input data-tid="search.discover-budget" type="number" value={discoverForm.budget_usd} min="0" step="1"
                    onChange={e => setDiscoverForm(f => ({ ...f, budget_usd: e.target.value }))}
                    aria-describedby="discover-budget-help"
                    placeholder={t('form.totalBudget')} className={inputClass} />
                  <p id="discover-budget-help" className="mt-1 text-xs text-slate-500 dark:text-slate-400 break-words">{t('form.budgetHelp')}</p>
                </div>
              </div>

              {/* Interests */}
              <div>
                <label className={labelClass}>{t('form.interestsDiscover')}</label>
                <div className="flex flex-wrap gap-2 mt-1">
                  {interestOptions.map(({ id, label }) => (
                    <button key={id} type="button" data-tid={`search.discover-interest-${id}`}
                      onClick={() => setDiscoverForm(f => ({ ...f, interests: f.interests.includes(id) ? f.interests.filter(i => i !== id) : [...f.interests, id] }))}
                      className={`px-3 py-1.5 rounded-full text-sm font-medium border-2 transition-all min-h-[44px] inline-flex items-center ${discoverForm.interests.includes(id) ? 'bg-teal-700 border-teal-600 text-white shadow-sm ring-2 ring-teal-200 ring-offset-1' : 'bg-white border-gray-200 text-gray-600 hover:border-teal-300 hover:text-teal-600'}`}>
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {featureOn(config, 'multimodal_transport') && (
                <TransportModePicker
                  value={discoverForm.transport_modes || []}
                  onChange={modes => setDiscoverForm(f => ({ ...f, transport_modes: modes }))}
                />
              )}

              {/* Submit button */}
              <button type="button" data-tid="search.discover-submit"
                disabled={discovering || !discoverForm.origin || !discoverForm.nationality}
                onClick={handleDiscover}
                className="w-full flex items-center justify-center gap-2 py-3.5 px-6 bg-gradient-to-r from-teal-600 to-teal-700 hover:from-teal-700 hover:to-teal-800 disabled:opacity-50 disabled:cursor-not-allowed text-white font-semibold rounded-xl shadow-lg hover:shadow-xl active:scale-[0.99] transition-all text-base">
                {discovering ? (
                  <><span className="animate-spin inline-block w-4 h-4 border-2 border-white border-t-transparent rounded-full" /> {t('discover.finding')}</>
                ) : (
                  <><Search size={18} /> {t('discover.find')}</>
                )}
              </button>

              {/* Error */}
              {discoverError && (
                <p className="text-center text-red-500 text-sm">{discoverError}</p>
              )}

              {/* Results: DestinationCard grid */}
              {destinations && destinations.length > 0 && (
                <div>
                  <h3 className="text-lg font-semibold text-gray-800 mb-3">{t('discover.picks')}</h3>
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                    {destinations.map((dest, i) => (
                      <DestinationCard
                        key={i}
                        dest={dest}
                        travellers={discoveredFor}
                        onSelect={() => {
                          setForm(f => ({ ...f, destination: dest.city + ', ' + dest.country, origin: discoverForm.origin, departure_date: discoverForm.departure_date, return_date: discoverForm.return_date, nationality: discoverForm.nationality, budget_usd: discoverForm.budget_usd, interests: discoverForm.interests }))
                          setMode('known')
                          setDestinations(null)
                          window.scrollTo({ top: 0, behavior: 'smooth' })
                        }}
                      />
                    ))}
                  </div>
                </div>
              )}

              {destinations && destinations.length === 0 && (
                <p className="text-center text-gray-500 text-sm py-4">{t('discover.none')}</p>
              )}
            </div>
          )}

          {mode === 'compare' && compareForm && (
            <div className="space-y-6">
              <form onSubmit={handleCompare} className="space-y-6">
                <p className="text-sm text-gray-500 text-center">{t('compare.intro')}</p>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <AirportSearch
                    label={<span className="inline-flex items-center gap-1.5"><Plane size={13} /> {t('form.from')}</span>}
                    value={compareForm.origin}
                    onChange={v => setCompareForm(c => ({ ...c, origin: v }))}
                    placeholder={t('form.cityOrAirport')}
                    required
                  />
                </div>

                <div className="space-y-3">
                  {compareForm.destinations.map((dest, i) => (
                    <div key={i} className="flex items-end gap-2">
                      <div className="flex-1">
                        <AirportSearch
                          label={<span className="inline-flex items-center gap-1.5"><MapPin size={13} /> {t('compare.destination', { n: i + 1 })}</span>}
                          value={dest}
                          onChange={v => setCompareDestination(i, v)}
                          placeholder={t('form.cityOrAirport')}
                        />
                      </div>
                      {compareForm.destinations.length > 2 && (
                        <button type="button" title={t('compare.removeDestination')} aria-label={t('compare.removeDestinationN', { n: i + 1 })} data-tid="search.compare-remove"
                          onClick={() => setCompareForm(c => ({ ...c, destinations: c.destinations.filter((_, j) => j !== i) }))}
                          className="mb-1 p-2.5 rounded-lg border border-gray-200 text-gray-400 hover:text-red-500 hover:border-red-200 transition-colors">
                          <X size={14} />
                        </button>
                      )}
                    </div>
                  ))}
                  {compareForm.destinations.length < 3 && (
                    <button type="button" data-tid="search.compare-add"
                      onClick={() => setCompareForm(c => ({ ...c, destinations: [...c.destinations, ''] }))}
                      className="inline-flex min-h-[44px] items-center gap-1.5 text-sm font-medium text-teal-600 hover:text-teal-800 transition-colors">
                      <Plus size={14} /> {t('compare.addAnother')}
                    </button>
                  )}
                </div>

                <div className="space-y-3">
                  {tripOptionsOn && <TripTypeToggle tidPrefix="search.compare" value={compareForm.trip_type}
                    onChange={v => setCompareForm(c => ({ ...c, trip_type: v }))} />}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className={labelClass}><span className="inline-flex items-center gap-1.5"><Calendar size={13} /> {t('form.departure')}</span></label>
                      <input data-tid="search.compare-departure" type="date" required value={compareForm.departure_date} min={today}
                        onChange={e => setCompareForm(c => ({ ...c, departure_date: e.target.value }))} className={inputClass} />
                    </div>
                    <ReturnDateField id="search-compare-return" tid="search.compare-return"
                      oneWay={tripOptionsOn && compareForm.trip_type === 'one_way'}
                      required={tripOptionsOn ? compareForm.trip_type !== 'one_way' : false}
                      value={compareForm.return_date} min={compareForm.departure_date}
                      onChange={v => setCompareForm(c => ({ ...c, return_date: v }))}
                      labelClass={labelClass} inputClass={inputClass} />
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-start">
                  <NationalitySearch
                    label={<span className="inline-flex items-center gap-1.5"><Globe size={13} /> {t('form.nationality')}</span>}
                    value={compareForm.nationality}
                    onChange={v => setCompareForm(c => ({ ...c, nationality: v }))}
                    placeholder={t('form.nationalityPlaceholder')}
                    required
                  />
                  <div>
                    <label className={labelClass}><span className="inline-flex items-center gap-1.5"><DollarSign size={13} /> {t('form.budget')}</span></label>
                    <input data-tid="search.compare-budget" type="number" value={compareForm.budget_usd} min="0" step="1"
                      onChange={e => setCompareForm(c => ({ ...c, budget_usd: e.target.value }))}
                      aria-describedby="compare-budget-help"
                      placeholder={t('form.optional')} className={inputClass} />
                    <p id="compare-budget-help" className="mt-1 text-xs text-slate-500 dark:text-slate-400 break-words">{t('form.budgetHelp')}</p>
                  </div>
                  <div>
                    <label className={labelClass}><span className="inline-flex items-center gap-1.5"><Users size={13} /> {t('form.travelers')}</span></label>
                    <TravelerPanel form={compareForm} setForm={setCompareForm} />
                  </div>
                </div>

                <div>
                  <label className={labelClass}>{t('form.interests')}</label>
                  <div className="flex flex-wrap gap-2 mt-1">
                    {interestOptions.map(({ id, label }) => (
                      <button key={id} type="button" data-tid={`search.compare-interest-${id}`}
                        onClick={() => setCompareForm(c => ({ ...c, interests: c.interests.includes(id) ? c.interests.filter(i => i !== id) : [...c.interests, id] }))}
                        className={`px-3 py-1.5 rounded-full text-sm font-medium border-2 transition-all min-h-[44px] inline-flex items-center ${compareForm.interests.includes(id) ? 'bg-teal-700 border-teal-600 text-white shadow-sm ring-2 ring-teal-200 ring-offset-1' : 'bg-white border-gray-200 text-gray-600 hover:border-teal-300 hover:text-teal-600'}`}>
                        {label}
                      </button>
                    ))}
                  </div>
                </div>

                {featureOn(config, 'multimodal_transport') && (
                  <TransportModePicker
                    value={compareForm.transport_modes || []}
                    onChange={modes => setCompareForm(c => ({ ...c, transport_modes: modes }))}
                  />
                )}

                {compareError && <p role="alert" className="text-center text-red-500 text-sm">{compareError}</p>}

                <button type="submit" disabled={compareLoading} data-tid="search.compare-submit"
                  className="w-full flex items-center justify-center gap-2 py-3.5 px-6 bg-gradient-to-r from-teal-600 to-teal-700 hover:from-teal-700 hover:to-teal-800 text-white font-semibold rounded-xl shadow-lg hover:shadow-xl active:scale-[0.99] transition-all text-base disabled:opacity-60 disabled:cursor-not-allowed">
                  <Search size={18} /> {compareLoading ? t('compare.comparing') : t('compare.submit')}
                </button>
              </form>

              {compareColumns && (
                <CompareTable columns={compareColumns} onPlan={handlePlanCompared} onRetry={retryCompareColumn} />
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
