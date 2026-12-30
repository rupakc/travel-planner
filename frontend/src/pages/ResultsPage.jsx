import { useState, useEffect, useRef, useMemo, useCallback, startTransition } from 'react'
import { useTranslation } from 'react-i18next'
import i18n from '../i18n'
import { fmtDate, fmtNumber } from '../i18n/format'
import {
  ArrowLeft, Plane, Hotel, MapPin, Shield, Smartphone,
  Lightbulb, Calendar, CheckCircle2, Loader2, Clock,
  Star, AlertTriangle, Info, AlertCircle, ExternalLink,
  DollarSign, Users, Globe, Zap, BookmarkPlus, X,
  ChevronDown, ChevronUp, Check, PenLine, MessageSquare, Trash2,
  LogOut, User, Save, RefreshCw, Bookmark, Plus, Minus, Eye,
  Bus, Map as MapIcon, SlidersHorizontal, Wifi, Bath, Cloud, Car,
  ShoppingBag, TrendingUp, CalendarDays, HeartPulse,
  Wand2, ArrowDown, ArrowUp, PartyPopper, Share2, Footprints, Link2, BookOpen,
  Package, Wallet, Leaf, Satellite, Router, Phone, Mail, Utensils, TrainFront
} from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { streamSearch, searchFlightsFiltered, searchHotelsFiltered, searchActivitiesFiltered, saveRecentSearch, recheckStressTest, getSerpapiConfigured, generatePlanNameRemote, fetchLayoverDetails, fetchLayover } from '../services/api'
import { useAuth } from '../context/AuthContext'
import { useSearchData } from '../context/SearchDataContext'
import { generatePlanName, computePlanCost, planBudgetStatus, budgetTone, countSelections, sameFlight, EMPTY_SELECTIONS, layoverKey, applyPlanAction as applyPlanActionToSelections } from '../utils/planHelpers'
import { clearPendingVerification, stripLinkEvidence } from '../utils/verification'
import { enumLabel } from '../utils/enumLabel'
import { REMIX_PRESETS, applyRemix, snapshotMetrics, diffMetrics, formatMetricValue } from '../utils/remix'
import { track } from '../utils/analytics'
import { buildBestValuePackage, applyPackage } from '../utils/bestValuePackage'
import BestValuePackage from '../components/BestValuePackage'
import BudgetPlanner from '../components/BudgetPlanner'
import WithinBudget from '../components/WithinBudget'
import { resultsWithinBudget } from '../utils/budgetFit'
import { defaultAllocation, reallocate, withTotal, fitResults, capsFromFit, flightKey } from '../utils/budgetPlanner'
import { cleanReplanPatch, mergeReplanPatch } from '../utils/replan'
import { wantsFlights } from '../utils/transportModes'
import { buildEmergencyCardHtml } from '../utils/emergencyCardPrint'
import WalkingToursSection, { WalkingTourPlanRow } from '../components/WalkingToursSection'
import PlaceFactsSection, { hasPlaceFacts, SelectedFact } from '../components/PlaceFactsSection'
import TransportSection, { hasTransport } from '../components/TransportSection'
import ItemDetailModal from '../components/ItemDetailModal'
import ItemHero from '../components/items/ItemHero'
import ItemPhotoProvider from '../components/items/ItemPhotoProvider'
import SectionFooter from '../components/SectionFooter'
import MissingCitiesNote from '../components/MissingCitiesNote'
import { useAirportCities } from '../hooks/useAirportCities'
import { mergeSlots, removeSlotsByKey } from '../utils/itineraryPlan'
import { layoverBucket, pickPrefetchedLayover, layoverPlanSelection } from '../utils/layover'
import { WeatherSection, WeatherAdvice } from '../components/results/WeatherForecast'
import { FlightBookButton, FlightCompareLinks } from '../components/results/FlightBookLinks'
import EmissionsChip from '../components/EmissionsChip'
import { RateSource, EmergencyOfficial, PhoneUnverified, VisaOfficial, HolidayNotice, TypicalFares } from '../components/OfficialData'
import { orderSectionByCity } from '../utils/orderSectionByCity'
import AirportSearch from '../components/ui/AirportSearch'
import NationalitySearch from '../components/ui/NationalitySearch'
import TagInput from '../components/ui/TagInput'
import CostBreakdown from '../components/CostBreakdown'
import { fareUnitLabel, faresForParty, partyUnitLabel, travellersOf } from '../utils/fareLabel'
import { asStringList } from '../utils/toList'
import { isPartyFare } from '../utils/tripCost'
import CarbonFootprint from '../components/CarbonFootprint'
import { selectionsHaveTravel } from '../utils/carbon'
import PlanExport from '../components/PlanExport'
import { toRecentSearch } from '../utils/recentSearches'
import { apiReturnDate } from '../utils/compare'
import TripTypeToggle from '../components/search/TripTypeToggle'
import CarbonAppetiteSlider from '../components/search/CarbonAppetiteSlider'
import { tripOptionsPayload, tripTypeForSearch, PACE_VALUES, normalizePace } from '../utils/tripOptions'
import { axiosErrorDetail } from '../utils/httpError'
import { saveFailure, isPlanLimit } from '../utils/planSave'
import { snapshotFromResults, hasSnapshotData, searchMatchesPlan } from '../utils/tripSnapshot'
import { putSnapshot } from '../services/tripsApi'
import { useJourney } from '../hooks/useJourney'
import WorkspaceTabs from '../components/workspace/WorkspaceTabs'
import ItineraryStudio from '../components/workspace/ItineraryStudio'
import WalletSummary from '../components/workspace/WalletSummary'
import RightNowCard from '../components/workspace/RightNowCard'
import { useRegisterCoPilot } from '../context/CoPilotContext'
import { tripPath } from '../journey/paths'
import CompletenessMeter from '../components/trips/CompletenessMeter'
import { buildStressTestPayload, recheckFingerprint, recheckErrorMessage } from '../utils/stressTestPayload'
import PlanViewModal from '../components/PlanViewModal'
import PlanInvites from '../components/PlanInvites'
import ShareDialog from '../components/share/ShareDialog'
import PublishIdeaButton from '../components/social/PublishIdeaButton'
import { sharingEnabled } from '../utils/share'
import { useClientConfig, featureOn } from '../hooks/useClientConfig'
import ItinerarySection from '../components/ItinerarySection'
import { StressTestSection, ReviewProgress } from '../components/results/TripOptimization'
import FromLinkChip, { InspiredBy } from '../components/FromLinkChip'
import LinkPlanBanner from '../components/LinkPlanBanner'
import { ensureMustInclude, cityForDay } from '../utils/mustInclude'
import FareCalendarStrip, { PriceInsightsChip } from '../components/FareCalendarStrip'
import WatchFareButton from '../components/alerts/WatchFareButton'
import WatchActivityButton from '../components/alerts/WatchActivityButton'
import { ActivityTripContext } from '../components/alerts/activityTripContext'
import WatchHotelButton from '../components/alerts/WatchHotelButton'
import WatchTripButton from '../components/alerts/WatchTripButton'
import WatchSuggestions from '../components/alerts2/WatchSuggestions'
import { useAlertsV2 } from '../hooks/useAlertsV2'
import { cheapestFlightPrice, tripFromPlan, tripFromSearch } from '../utils/fareWatch'
import { googleSearchUrl } from '../utils/liveResults'
import { daysUntil, priceInsightsChip } from '../utils/fareCalendar'
import VerificationBadge, { VerificationConflictBanner } from '../components/VerificationBadge'
import ItemVerifiedBadge from '../components/items/ItemVerifiedBadge'
import TripTrustSummary from '../components/TripTrustSummary'
import {
  arrangeItinerary, moveTargets, moveSlot, removeSlot, restoreSlot,
  layoutChangeCount, syncPlannedSlots,
} from '../utils/itineraryLayout'
import { scheduleDays, slotWhen, timeRange, syncPlannedSlotTimes } from '../utils/schedule'
import TravelerPanel from '../components/ui/TravelerPanel'

// ─── Constants ───────────────────────────────────────────────────────────────

// Labels live in the results catalogue (agents.<id>.label / .badge).
const AGENT_CONFIG = {
  flights:        { icon: Plane,       color: 'blue'    },
  weather:        { icon: Cloud,       color: 'sky'     },
  hotels:         { icon: Hotel,       color: 'purple'  },
  activities:     { icon: MapPin,      color: 'green'   },
  places_to_see:  { icon: MapIcon,     color: 'lime'    },
  shopping:       { icon: ShoppingBag, color: 'rose'    },
  gastronomy:     { icon: Utensils,    color: 'orange'  },
  walking_tours:  { icon: Footprints, color: 'teal'   },
  events:         { icon: PartyPopper, color: 'fuchsia' },
  visa:           { icon: Shield,      color: 'orange'  },
  sim:            { icon: Smartphone,  color: 'pink'    },
  tips:           { icon: Lightbulb,   color: 'yellow'  },
  getting_around: { icon: Bus,         color: 'cyan'    },
  forex:          { icon: DollarSign,  color: 'emerald' },
  insurance:      { icon: Shield,      color: 'emerald' },
  itinerary:      { icon: Calendar,    color: 'indigo'  },
  stress_test:    { icon: HeartPulse, color: 'rose'    },
  emergency_card: { icon: Shield,      color: 'red'     },
  packing_list:   { icon: ShoppingBag, color: 'teal'    },
  // Place facts: rendered only when the backend sends the section (not in AGENT_ORDER)
  facts:          { icon: BookOpen,    color: 'orange'  },
  // Transport ("how to get there"): optional, like facts — only when a ground
  // mode was selected and the backend sends it (NOT in AGENT_ORDER, so it never
  // changes the default-search progress count).
  transport:      { icon: TrainFront,  color: 'cyan'    },
}
export const AGENT_ORDER = ['flights', 'weather', 'hotels', 'activities', 'places_to_see', 'shopping', 'gastronomy', 'walking_tours', 'events', 'visa', 'sim', 'tips', 'emergency_card', 'getting_around', 'forex', 'insurance', 'itinerary', 'stress_test', 'packing_list']

// Workspace v2 (3-tab results UI, behind features.workspace_v2): the same
// section cards grouped into three workflow tabs instead of one long scroll.
// Every AGENT_ORDER key appears in exactly one group; order within a group
// follows the classic reading order. (facts renders after tips — handled
// where the group is rendered.)
export const WORKSPACE_TAB_IDS = ['discover', 'itinerary', 'wallet']
export const WORKSPACE_GROUPS = {
  discover: ['flights', 'weather', 'hotels', 'activities', 'places_to_see', 'shopping', 'gastronomy', 'walking_tours', 'events'],
  itinerary: ['itinerary', 'stress_test'],
  wallet: ['visa', 'sim', 'tips', 'emergency_card', 'getting_around', 'forex', 'insurance', 'packing_list'],
}


const COLOR_MAP = {
  blue:   { badge: 'bg-sky-50 text-sky-700 border-sky-200',       header: 'from-sky-400 to-sky-500' },
  sky:    { badge: 'bg-sky-50 text-sky-700 border-sky-200',       header: 'from-sky-300 to-blue-400' },
  purple: { badge: 'bg-violet-50 text-violet-700 border-violet-200', header: 'from-violet-400 to-violet-500' },
  green:  { badge: 'bg-emerald-50 text-emerald-700 border-emerald-200', header: 'from-emerald-500 to-emerald-600' },
  orange: { badge: 'bg-orange-50 text-orange-700 border-orange-200', header: 'from-amber-400 to-orange-400' },
  pink:   { badge: 'bg-rose-50 text-rose-700 border-rose-200',    header: 'from-rose-400 to-rose-500' },
  yellow: { badge: 'bg-amber-50 text-amber-700 border-amber-200', header: 'from-amber-400 to-yellow-400' },
  cyan:   { badge: 'bg-cyan-50 text-cyan-700 border-cyan-200',    header: 'from-cyan-500 to-cyan-600' },
  emerald:{ badge: 'bg-emerald-50 text-emerald-700 border-emerald-200', header: 'from-emerald-500 to-emerald-600' },
  indigo: { badge: 'bg-teal-50 text-teal-700 border-teal-200',    header: 'from-teal-500 to-teal-600' },
  lime:   { badge: 'bg-lime-50 text-lime-700 border-lime-200',    header: 'from-lime-500 to-green-500' },
  red:    { badge: 'bg-red-50 text-red-700 border-red-200',       header: 'from-red-500 to-red-600'   },
  teal:   { badge: 'bg-teal-50 text-teal-700 border-teal-200',    header: 'from-teal-500 to-teal-600' },
  rose:   { badge: 'bg-rose-50 text-rose-700 border-rose-200',    header: 'from-rose-500 to-red-500'  },
  fuchsia:{ badge: 'bg-fuchsia-50 text-fuchsia-700 border-fuchsia-200', header: 'from-fuchsia-400 to-purple-500' },
}

const SECTION_ACCENT = {
  blue:    { icon: 'text-sky-600',     line: 'border-l-sky-400',     bg: 'bg-sky-50/40'     },
  sky:     { icon: 'text-sky-500',     line: 'border-l-sky-300',     bg: 'bg-sky-50/30'     },
  purple:  { icon: 'text-violet-600',  line: 'border-l-violet-400',  bg: 'bg-violet-50/30'  },
  green:   { icon: 'text-emerald-600', line: 'border-l-emerald-400', bg: 'bg-emerald-50/30' },
  orange:  { icon: 'text-amber-600',   line: 'border-l-amber-400',   bg: 'bg-amber-50/30'   },
  pink:    { icon: 'text-rose-600',    line: 'border-l-rose-400',    bg: 'bg-rose-50/30'    },
  yellow:  { icon: 'text-amber-500',   line: 'border-l-amber-300',   bg: 'bg-amber-50/20'   },
  cyan:    { icon: 'text-cyan-600',    line: 'border-l-cyan-400',    bg: 'bg-cyan-50/30'    },
  emerald: { icon: 'text-emerald-600', line: 'border-l-emerald-400', bg: 'bg-emerald-50/30' },
  indigo:  { icon: 'text-teal-600',    line: 'border-l-teal-400',    bg: 'bg-teal-50/30'    },
  lime:    { icon: 'text-lime-600',    line: 'border-l-lime-400',    bg: 'bg-lime-50/30'    },
  red:     { icon: 'text-red-600',     line: 'border-l-red-400',     bg: 'bg-red-50/30'     },
  teal:    { icon: 'text-teal-600',    line: 'border-l-teal-400',    bg: 'bg-teal-50/30'    },
  rose:    { icon: 'text-rose-600',    line: 'border-l-rose-400',    bg: 'bg-rose-50/30'    },
  fuchsia: { icon: 'text-fuchsia-600', line: 'border-l-fuchsia-400', bg: 'bg-fuchsia-50/30' },
}

const INTEREST_IDS = ['food', 'history', 'adventure', 'culture', 'nature', 'shopping', 'nightlife', 'wellness', 'art', 'family']
// Resolved at read time so a language switch shows without a reload.
const INTEREST_LABELS = {}
INTEREST_IDS.forEach(id => Object.defineProperty(INTEREST_LABELS, id, { get: () => i18n.t(`results:interests.${id}`), enumerable: true }))

// ─── Small sub-components ────────────────────────────────────────────────────

export const sectionBodyId = (agent) => `section-body-${agent}`

export function SectionHeader({ agent, status, isOpen, onToggle, actions, verification }) {
  const { t } = useTranslation('results')
  const { icon: Icon, color } = AGENT_CONFIG[agent]
  const label = t(`agents.${agent}.label`)
  const acc = SECTION_ACCENT[color] || SECTION_ACCENT.indigo
  // The title is the keyboard toggle; the chip and actions stay outside it
  // (no nested interactive elements). The row itself stays clickable for
  // pointer users — the button stops propagation so a click toggles once.
  return (
    <div
      onClick={onToggle}
      className={`flex items-center gap-3 px-4 py-3.5 w-full text-left border-l-4 ${acc.line} ${acc.bg} bg-white cursor-pointer transition-colors hover:bg-gray-50/80 ${isOpen ? 'rounded-t-xl' : 'rounded-xl'}`}
    >
      <h2 className="font-semibold text-base text-slate-800 flex-1 min-w-0">
        <button type="button" data-tid="results.section.toggle" aria-expanded={isOpen} aria-controls={isOpen ? sectionBodyId(agent) : undefined}
          onClick={(e) => { e.stopPropagation(); onToggle() }}
          className="flex items-center gap-3 w-full text-left rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-400">
          <Icon size={18} className={acc.icon} aria-hidden="true" />
          <span className="min-w-0">{label}</span>
        </button>
      </h2>
      {actions}
      <VerificationBadge verification={verification} />
      {status === 'loading'   && <Loader2 size={15} className="animate-spin text-gray-400" />}
      {status === 'enhancing' && <span title={t('status.enhancingTitle')} className="flex items-center gap-1.5 text-xs bg-amber-50 text-amber-700 border border-amber-200 px-2 py-0.5 rounded-full"><Loader2 size={11} className="animate-spin" /> {t('status.enhancing')}</span>}
      {status === 'done'      && <CheckCircle2 size={15} className="text-teal-500 opacity-70" />}
      <ChevronDown size={16} aria-hidden="true" className={`text-slate-400 transition-transform duration-200 ${isOpen ? 'rotate-180' : ''}`} />
    </div>
  )
}

// A self-contained collapsible card for non-agent content (best-value, budget,
// carbon) so it matches the agent section accordions (Trip Health Check & co.):
// same accent header, chevron, data-tid toggle and closed-by-default behaviour.
// The embedded child renders without its own card chrome or title.
// Scroll a section's card back to the top of the viewport (item 5 "Back to top").
export const scrollSectionToTop = (id) =>
  document.getElementById(`section-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })

export function CollapsibleCard({ id, title, Icon, color = 'indigo', tid, isOpen, onToggle, children }) {
  const acc = SECTION_ACCENT[color] || SECTION_ACCENT.indigo
  const bodyId = `section-body-${id}`
  return (
    <div id={`section-${id}`} className="bg-white rounded-xl shadow-md border border-gray-100 ring-1 ring-black/5 overflow-hidden transition-all duration-500" style={{ animation: 'fadeSlideIn 0.5s ease-out forwards', scrollMarginTop: '12rem' }}>
      <div
        onClick={onToggle}
        className={`flex items-center gap-3 px-4 py-3.5 w-full text-left border-l-4 ${acc.line} ${acc.bg} bg-white cursor-pointer transition-colors hover:bg-gray-50/80 ${isOpen ? 'rounded-t-xl' : 'rounded-xl'}`}
      >
        <h2 className="font-semibold text-base text-slate-800 flex-1 min-w-0">
          <button type="button" data-tid={tid} aria-expanded={isOpen} aria-controls={isOpen ? bodyId : undefined}
            onClick={(e) => { e.stopPropagation(); onToggle() }}
            className="flex items-center gap-3 w-full text-left rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-400">
            {Icon && <Icon size={18} className={acc.icon} aria-hidden="true" />}
            <span className="min-w-0">{title}</span>
          </button>
        </h2>
        <ChevronDown size={16} aria-hidden="true" className={`text-slate-400 transition-transform duration-200 ${isOpen ? 'rotate-180' : ''}`} />
      </div>
      {isOpen && (
        <div id={bodyId}>
          {children}
          <div className="px-4 pb-4">
            <SectionFooter onCollapse={onToggle} onScrollTop={() => scrollSectionToTop(id)} tidPrefix={tid ? tid.replace(/\.toggle$/, '') : `section.${id}`} />
          </div>
        </div>
      )}
    </div>
  )
}

const OUTDOOR_CATS = ['adventure', 'nature', 'outdoor', 'sports', 'hiking', 'beach']

// Three rotating messages per section: loading.<agent>.m1..m3 in the catalogue.
const LOADING_AGENTS = new Set(['flights', 'hotels', 'activities', 'visa', 'sim', 'tips', 'getting_around', 'forex', 'insurance', 'itinerary', 'places_to_see', 'shopping', 'gastronomy', 'walking_tours', 'events', 'weather', 'emergency_card', 'packing_list', 'stress_test'])

function Skeleton({ agent }) {
  const { t } = useTranslation('results')
  const [msgIdx, setMsgIdx] = useState(0)
  const msgs = LOADING_AGENTS.has(agent) ? [1, 2, 3].map(n => t(`loading.${agent}.m${n}`)) : [t('loading.default')]

  useEffect(() => {
    const timer = setInterval(() => setMsgIdx(i => (i + 1) % msgs.length), 3000)
    return () => clearInterval(timer)
  }, [msgs.length])

  return (
    <div className="p-6 flex flex-col items-center justify-center gap-3">
      <div className="flex items-center gap-2 text-sm text-gray-500">
        <Loader2 size={16} className="animate-spin text-teal-500" />
        <span className="animate-pulse">{msgs[msgIdx]}</span>
      </div>
      <div className="w-full space-y-3">
        <div className="flex gap-3"><div className="h-4 skeleton-shimmer rounded w-3/4" /><div className="h-4 skeleton-shimmer rounded w-1/4" /></div>
        <div className="flex gap-3"><div className="h-4 skeleton-shimmer rounded w-1/2" /><div className="h-4 skeleton-shimmer rounded w-1/2" /></div>
        <div className="flex gap-3"><div className="h-4 skeleton-shimmer rounded w-5/6" /><div className="h-4 skeleton-shimmer rounded w-1/6" /></div>
      </div>
    </div>
  )
}

// ─── Section renderers ────────────────────────────────────────────────────────

// Weather: WeatherSection / WeatherAdvice live in components/results/WeatherForecast.jsx
// (re-exported below for existing importers).
export { WeatherSection, WeatherAdvice }

const LONG_LAYOVER_HOURS = 5

// "2h 30m"
const durationLabel = (t, mins) => t('flights.duration', { h: Math.floor(mins / 60), min: mins % 60 })

// ─── Item detail modal (per-item "View details") ─────────────────────────────
// Only http(s) links are ever surfaced as Book/Visit affordances.
const isHttpUrl = (u) => typeof u === 'string' && /^https?:\/\//i.test(u.trim())

// A small, keyboard-accessible "View details" trigger used across result cards.
// Stops propagation so it never toggles the card's select handler.
function DetailsButton({ onClick, tid, className = '' }) {
  const { t } = useTranslation('results')
  return (
    <button type="button" data-tid={tid}
      onClick={e => { e.stopPropagation(); onClick() }}
      className={`flex items-center gap-1 text-xs text-gray-500 hover:text-gray-800 font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 rounded ${className}`}>
      <Info size={11} /> {t('detail.view')}
    </button>
  )
}

const fact = (label, value) => ({ label, value })
// Trimmed string or null (feature-detects optional text fields like `about`).
const textOf = (v) => (typeof v === 'string' && v.trim() ? v.trim() : null)

// Build the detail-modal `content` descriptor for each kind. Every field is
// feature-detected: rows render only when the data is present.
function flightModalContent(f, t) {
  const leg = f.outbound || f
  const airline = [leg.airline, leg.flight_number].filter(Boolean).join(' ')
  const price = f.price_usd != null ? `$${fmtNumber(Number(f.price_usd))}` : null
  const stops = leg.stops === 0 ? t('flights.nonStop') : (leg.stops != null ? t('flights.stops', { count: leg.stops }) : null)
  const rows = [{ type: 'facts', items: [
    fact(t('detail.airline'), airline || null),
    fact(t('detail.price'), price),
    fact(t('detail.duration'), leg.duration_minutes ? durationLabel(t, leg.duration_minutes) : null),
    fact(t('detail.stops'), stops),
    fact(t('detail.departs'), leg.departure_time),
    fact(t('detail.arrives'), leg.arrival_time),
  ] }]
  const layovers = (leg.layovers || []).filter(lv => lv && (lv.city || lv.airport))
  if (layovers.length) {
    rows.push({ type: 'chips', title: t('detail.layovers'), items: layovers.map(lv => {
      const place = lv.city || lv.airport
      return lv.duration_hours ? t('flights.layoverIn', { hours: lv.duration_hours, place }) : t('flights.stopIn', { place })
    }) })
  }
  if (f.return && f.trip_type !== 'one_way') {
    const r = f.return
    const line = [[r.airline, r.flight_number].filter(Boolean).join(' '), [r.departure_time, r.arrival_time].filter(Boolean).join(' – ')].filter(Boolean).join(' · ')
    if (line) rows.push({ type: 'paragraph', title: t('flights.return'), text: line })
  }
  if (f.fare_note) rows.push({ type: 'paragraph', text: f.fare_note })
  return {
    title: airline || t('detail.flight'),
    subtitle: [price, f.trip_type === 'one_way' || !f.return ? t('flights.oneWay') : t('flights.roundTrip')].filter(Boolean).join(' · ') || null,
    kind: 'flight', accent: 'sky', rows: Array.isArray(f.booking_links) && f.booking_links.length
      ? [...rows, { type: 'links', title: i18n.t('common:detailLinks.title'), newTabLabel: i18n.t('common:detailLinks.newTab'), items: f.booking_links }]
      : rows,
    bookingUrl: f.booking_url, bookingLabel: t('detail.book'),
    verification: f.verification, verificationKind: 'flight', liveFare: f.live_fare === true,
  }
}

function hotelModalContent(h, t, destination) {
  const price = h.price_per_night_usd != null ? t('detail.perNight', { price: `$${fmtNumber(h.price_per_night_usd)}` }) : null
  const rating = h.review_score ? `${h.review_score}/10` : (h.star_rating ? '★'.repeat(Math.round(h.star_rating)) : null)
  const rows = [{ type: 'facts', items: [
    fact(t('detail.price'), price),
    fact(t('detail.rating'), rating),
    fact(t('detail.neighborhood'), h.location),
  ] }]
  if (h.amenities?.length) rows.push({ type: 'chips', title: t('detail.amenities'), items: h.amenities })
  const why = h.why_pick || h.why_recommended || h.description
  if (why) rows.push({ type: 'paragraph', title: t('detail.whyPick'), text: why })
  return {
    title: h.name, subtitle: price, kind: 'hotel', accent: 'purple', rows,
    bookingUrl: h.booking_url, bookingLabel: t('detail.book'),
    hero: { item: h, category: 'hotel', destination: h.city || destination },
  }
}

function activityModalContent(a, t, destination) {
  const price = a.price_usd != null ? (Number(a.price_usd) === 0 ? t('detail.free') : `$${fmtNumber(a.price_usd)}`) : null
  const rows = [{ type: 'facts', items: [
    fact(t('detail.price'), price),
    fact(t('detail.duration'), a.duration_hours ? t('activities.hours', { h: a.duration_hours }) : null),
    fact(t('detail.bestTime'), a.best_time || a.best_time_to_visit),
    fact(t('detail.category'), a.category),
    fact(t('detail.location'), a.day_trip ? null : a.location),
    fact(a.cross_border ? t('tags.dayTripIntl') : t('tags.dayTrip'), a.day_trip ? a.location : null),
    fact(t('detail.rating'), a.rating != null ? `${a.rating}${a.review_count ? ` (${fmtNumber(a.review_count)})` : ''}` : null),
  ] }]
  if (a.highlights?.length) rows.push({ type: 'bullets', title: t('detail.highlights'), items: a.highlights })
  if (a.whats_included?.length) rows.push({ type: 'bullets', title: t('detail.included'), items: a.whats_included })
  if (a.description) rows.push({ type: 'paragraph', title: t('detail.about'), text: a.description })
  return {
    title: a.name, subtitle: price, kind: 'activity', accent: 'green', rows,
    bookingUrl: a.booking_url, bookingLabel: t('detail.book'),
    hero: { item: a, category: 'activity', destination: a.city || destination },
    verification: a.verification,
  }
}

function placeModalContent(p, t, destination) {
  const fee = p.admission_fee_usd === 0 ? t('places.freeEntry') : (p.admission_fee_usd ? `~$${p.admission_fee_usd}` : null)
  const rows = [{ type: 'facts', items: [
    fact(t('detail.visitDuration'), p.visit_duration_hours ? t('places.approxHours', { h: p.visit_duration_hours }) : null),
    fact(t('detail.bestTime'), p.best_time_to_visit),
    fact(t('detail.category'), p.category),
    fact(t('detail.price'), fee),
    fact(t('detail.location'), p.day_trip ? null : (p.neighbourhood || p.address)),
    fact(p.cross_border ? t('tags.dayTripIntl') : t('tags.dayTrip'), p.day_trip ? (p.neighbourhood || p.address) : null),
    fact(t('detail.rating'), p.rating != null ? `${p.rating.toFixed(1)}${p.review_count ? ` (${fmtNumber(p.review_count)})` : ''}` : null),
  ] }]
  if (p.why_visit) rows.push({ type: 'paragraph', title: t('detail.whyVisit'), text: p.why_visit })
  if (p.highlights?.length) rows.push({ type: 'bullets', title: t('detail.highlights'), items: p.highlights })
  if (p.description) rows.push({ type: 'paragraph', title: t('detail.about'), text: p.description })
  return {
    title: p.name, subtitle: p.category || p.neighbourhood || null, kind: 'place', accent: 'green', rows,
    bookingUrl: p.info_url, bookingLabel: t('detail.visitSite'),
    hero: { item: p, category: 'place', destination: p.city || destination },
    verification: p.verification,
  }
}

function shopModalContent(s, t, destination) {
  const buys = s.kind === 'item' ? s.where_to_buy : s.things_to_buy
  const rows = [{ type: 'facts', items: [
    fact(t('detail.category'), s.category),
    fact(t('detail.price'), s.price_note),
    fact(t('detail.location'), s.neighbourhood || s.address),
    fact(t('shopping.hours'), s.opening_hours),
    fact(t('detail.bestTime'), s.best_time),
  ] }]
  if (s.why_visit) rows.push({ type: 'paragraph', title: t('detail.whyVisit'), text: s.why_visit })
  if (buys?.length) rows.push({ type: 'bullets', title: s.kind === 'item' ? t('shopping.whereToBuy') : t('shopping.thingsToBuy'), items: buys })
  if (s.local_impact_note) rows.push({ type: 'paragraph', title: t('shopping.localImpact'), text: s.local_impact_note })
  if (s.description) rows.push({ type: 'paragraph', title: t('detail.about'), text: s.description })
  const links = isHttpUrl(s.maps_url) ? [{ label: t('shopping.openInMaps'), url: s.maps_url }] : []
  if (links.length) rows.push({ type: 'links', title: i18n.t('common:detailLinks.title'), newTabLabel: i18n.t('common:detailLinks.newTab'), items: links })
  return {
    title: s.name, subtitle: s.category || s.neighbourhood || null, kind: 'shop', accent: 'rose', rows,
    bookingUrl: s.info_url, bookingLabel: t('detail.visitSite'),
    hero: { item: s, category: 'place', destination: s.city || destination },
    verification: s.verification,
  }
}

// A street-food market has `specialties` and no `cuisine`/`kind`; an eatery is
// anything else (restaurant, chain, fine dining, street-food stall).
const isGastroMarket = (x) => !!x && Array.isArray(x.specialties) && !x.cuisine && x.kind == null

function gastronomyModalContent(g, t, destination) {
  if (isGastroMarket(g)) {
    const rows = [{ type: 'facts', items: [
      fact(t('detail.location'), g.location || g.address),
      fact(t('gastronomy.hours'), g.hours),
      fact(t('gastronomy.city'), g.city),
    ] }]
    if (g.specialties?.length) rows.push({ type: 'chips', title: t('gastronomy.specialties'), items: g.specialties })
    if (g.description) rows.push({ type: 'paragraph', title: t('detail.about'), text: g.description })
    const mlinks = []
    if (isHttpUrl(g.maps_url)) mlinks.push({ label: t('gastronomy.openInMaps'), url: g.maps_url })
    if (mlinks.length) rows.push({ type: 'links', title: i18n.t('common:detailLinks.title'), newTabLabel: i18n.t('common:detailLinks.newTab'), items: mlinks })
    return {
      title: g.name, subtitle: t('gastronomy.markets'), kind: 'restaurant', accent: 'orange', rows,
      bookingUrl: g.info_url, bookingLabel: t('detail.visitSite'),
      hero: { item: g, category: 'place', destination: g.city || destination },
      verification: g.verification,
    }
  }
  const price = g.price_tier || g.price_note
  const ratingVal = g.rating != null ? `${Number(g.rating).toFixed(1)}${g.review_count ? ` (${fmtNumber(g.review_count)})` : ''}` : null
  const michelin = g.michelin_stars ? `${'★'.repeat(g.michelin_stars)} ${t('gastronomy.michelin')}` : (g.world_renowned ? t('gastronomy.worldRenowned') : null)
  const rows = [{ type: 'facts', items: [
    fact(t('gastronomy.cuisine'), g.cuisine),
    fact(t('detail.price'), price),
    fact(t('gastronomy.dietary'), g.dietary?.length ? g.dietary.join(', ') : null),
    fact(t('gastronomy.calories'), g.calorie_level),
    fact(t('gastronomy.carbon'), g.carbon_level),
    fact(t('detail.location'), g.neighbourhood || g.address),
    fact(t('gastronomy.hours'), g.opening_hours),
    fact(t('gastronomy.michelin'), michelin),
    fact(t('detail.rating'), ratingVal),
  ] }]
  if (g.must_try?.length) rows.push({ type: 'bullets', title: t('gastronomy.mustTry'), items: g.must_try })
  if (g.highlights?.length) rows.push({ type: 'chips', title: t('detail.highlights'), items: g.highlights })
  if (g.why_eat) rows.push({ type: 'paragraph', title: t('gastronomy.whyEat'), text: g.why_eat })
  const about = textOf(g.about) || textOf(g.description)
  if (about) rows.push({ type: 'paragraph', title: t('detail.about'), text: about })
  const links = []
  if (isHttpUrl(g.maps_url)) links.push({ label: t('gastronomy.openInMaps'), url: g.maps_url })
  if (isHttpUrl(g.reservation_url)) links.push({ label: t('gastronomy.reserve'), url: g.reservation_url })
  if (links.length) rows.push({ type: 'links', title: i18n.t('common:detailLinks.title'), newTabLabel: i18n.t('common:detailLinks.newTab'), items: links })
  return {
    title: g.name, subtitle: [g.cuisine, price].filter(Boolean).join(' · ') || null,
    kind: 'restaurant', accent: 'orange', rows,
    bookingUrl: g.info_url, bookingLabel: t('detail.visitSite'),
    hero: { item: g, category: 'place', destination: g.city || destination },
    verification: g.verification,
  }
}

// Every What's On item carries a linked source (constitution): its own ticket
// page when the model gave one, else a real page the verifier found
// (`source_url`), else a labelled web search so the item is never source-less.
function eventSource(ev, destination) {
  if (isHttpUrl(ev?.url)) return { url: ev.url, labelKey: 'detail.tickets' }
  if (isHttpUrl(ev?.source_url)) return { url: ev.source_url, labelKey: 'events.moreInfo' }
  const q = [ev?.name, ev?.city || destination].filter(Boolean).join(' ')
  return { url: googleSearchUrl(q), labelKey: 'events.findOnline' }
}

function eventModalContent(ev, t, destination) {
  const dates = formatEventDates(ev.start_date, ev.end_date)
  const src = eventSource(ev, destination)
  const rows = [{ type: 'facts', items: [
    fact(t('detail.dates'), dates),
    fact(t('detail.venue'), ev.location || ev.venue),
    fact(t('detail.category'), ev.category),
    fact(t('detail.price'), ev.price),
  ] }]
  // C4: the modal's About is the longer `about` text when the backend sent it
  // (3–6 sentences), else the card description — never clamped in the modal.
  const about = textOf(ev.about) || textOf(ev.description)
  if (about) rows.push({ type: 'paragraph', title: t('detail.about'), text: about })
  return {
    title: ev.name, subtitle: dates, kind: 'event', accent: 'fuchsia', rows,
    bookingUrl: src.url, bookingLabel: t(src.labelKey),
    hero: { item: ev, category: 'event', destination: ev.city || destination },
    verification: ev.verification,
  }
}

// Build a labelled rating string ("4.6 (1,284)") only when a rating exists.
// Never invents a score; review count is shown only when present.
function insuranceRatingLabel(item) {
  if (item.rating == null) return null
  const n = Number(item.rating)
  if (!Number.isFinite(n)) return null
  return `${n.toFixed(1)}${item.review_count != null ? ` (${fmtNumber(Number(item.review_count))})` : ''}`
}

// The best booking/info link for an insurance plan, or a labelled web search so
// the item is never source-less (constitution: every item carries a real link).
function insuranceBookingLink(item, destination) {
  if (isHttpUrl(item.booking_url)) return { url: item.booking_url, labelKey: 'insurance.getQuote' }
  if (isHttpUrl(item.info_url)) return { url: item.info_url, labelKey: 'insurance.viewPlan' }
  const q = [item.provider, item.name, 'travel insurance', destination].filter(Boolean).join(' ')
  return { url: googleSearchUrl(q), labelKey: 'insurance.findOnline' }
}

// Detail-modal content for a travel-insurance plan. Mirrors activity/gastronomy
// builders: every row is feature-detected and renders only when data is present.
function insuranceModalContent(item, t, destination) {
  const rating = insuranceRatingLabel(item)
  const planType = textOf(item.plan_type) ? String(item.plan_type).replace(/_/g, ' ') : null
  const rows = [{ type: 'facts', items: [
    fact(t('detail.provider'), textOf(item.provider)),
    fact(t('detail.price'), textOf(item.price_info)),
    fact(t('insurance.deductible'), textOf(item.deductible)),
    fact(t('insurance.planType'), planType),
    fact(t('insurance.reputation'), textOf(item.reputation)),
    fact(t('insurance.easeOfUse'), textOf(item.ease_of_use)),
    fact(t('detail.rating'), rating),
  ] }]

  // Coverage highlights + the family/senior cover badges as one chip row.
  const chips = [
    ...(Array.isArray(item.coverage_highlights) ? item.coverage_highlights.filter(Boolean) : []),
    ...(item.family_coverage ? [t('insurance.family')] : []),
    ...(item.senior_coverage ? [t('insurance.senior')] : []),
  ]
  if (chips.length) rows.push({ type: 'chips', title: t('insurance.highlights'), items: chips })

  // Coverage breakdown: the coverage object (area → text) as readable bullets.
  const coverageLines = item.coverage && typeof item.coverage === 'object' && !Array.isArray(item.coverage)
    ? Object.entries(item.coverage)
        .filter(([, v]) => textOf(v))
        .map(([k, v]) => `${String(k).replace(/_/g, ' ')}: ${v}`)
    : []
  if (coverageLines.length) rows.push({ type: 'bullets', title: t('insurance.coverage'), items: coverageLines })

  if (Array.isArray(item.inclusions) && item.inclusions.filter(Boolean).length) {
    rows.push({ type: 'bullets', title: t('insurance.inclusions'), items: item.inclusions.filter(Boolean) })
  }
  if (Array.isArray(item.exclusions) && item.exclusions.filter(Boolean).length) {
    rows.push({ type: 'bullets', title: t('insurance.exclusions'), items: item.exclusions.filter(Boolean) })
  }
  const about = textOf(item.description)
  if (about) rows.push({ type: 'paragraph', title: t('detail.about'), text: about })

  // Links: booking/info plus any cited https sources (deduped by the modal).
  const links = []
  if (isHttpUrl(item.booking_url)) links.push({ label: t('insurance.getQuote'), url: item.booking_url })
  if (isHttpUrl(item.info_url)) links.push({ label: t('insurance.viewPlan'), url: item.info_url })
  for (const s of Array.isArray(item.sources) ? item.sources : []) {
    if (isHttpUrl(s?.url)) links.push({ label: [s.publisher || s.title, s.as_of].filter(Boolean).join(' · ') || s.url, url: s.url })
  }
  if (links.length) rows.push({ type: 'links', title: i18n.t('common:detailLinks.title'), newTabLabel: i18n.t('common:detailLinks.newTab'), items: links })

  return {
    title: item.name,
    subtitle: [textOf(item.provider), textOf(item.price_info)].filter(Boolean).join(' · ') || null,
    kind: 'insurance', accent: 'green', rows,
    bookingUrl: item.booking_url || item.info_url || insuranceBookingLink(item, destination).url,
    bookingLabel: t(insuranceBookingLink(item, destination).labelKey),
    verification: item.verification,
  }
}

function FlightLeg({ leg, direction, onLayover, onLayoverDetails }) {
  const { t } = useTranslation('results')
  if (!leg) return null
  const fmtDur = leg.duration_minutes ? durationLabel(t, leg.duration_minutes) : null
  const layovers = (leg.layovers || []).filter(lv => lv && (lv.city || lv.airport))
  return (
    <div className="text-xs space-y-1">
      <div className="flex items-center gap-2">
        <span className={`shrink-0 px-1.5 py-0.5 rounded font-semibold ${direction === 'outbound' ? 'bg-sky-100 text-sky-700' : 'bg-violet-100 text-violet-700'}`}>
          {direction === 'outbound' ? t('flights.depart') : t('flights.return')}
        </span>
        <div className="flex-1 min-w-0">
          <span className="font-medium text-gray-900">{leg.airline || '—'}</span>
          {leg.flight_number && <span className="text-gray-400 ml-1">{leg.flight_number}</span>}
        </div>
        <span className={`shrink-0 px-1.5 py-0.5 rounded-full font-medium ${leg.stops === 0 ? 'bg-green-100 text-green-700' : 'bg-orange-100 text-orange-700'}`}>
          {leg.stops === 0 ? t('flights.direct') : t('flights.stops', { count: leg.stops })}
        </span>
      </div>
      <div className="flex items-center gap-2 text-gray-500 pl-1 flex-wrap">
        <span>{leg.origin || '—'} → {leg.destination || '—'}</span>
        <span className="text-gray-300">·</span>
        <span>{leg.departure_time || '—'} – {leg.arrival_time || '—'}</span>
        {fmtDur && <><span className="text-gray-300">·</span><span className="text-gray-400">{fmtDur}</span></>}
      </div>
      {layovers.length > 0 && (
        <div className="flex items-center gap-1.5 pl-1 flex-wrap">
          {layovers.map((lv, i) => {
            const label = lv.city || lv.airport
            const isLong = (lv.duration_hours || 0) >= LONG_LAYOVER_HOURS
            return (
              <span key={i} className="inline-flex items-center gap-1">
                <span className={`px-1.5 py-0.5 rounded-full border ${isLong ? 'bg-amber-50 text-amber-700 border-amber-200' : 'bg-gray-50 text-gray-500 border-gray-200'}`}>
                  🛬 {lv.duration_hours ? t('flights.layoverIn', { hours: lv.duration_hours, place: label }) : t('flights.stopIn', { place: label })}
                </span>
                {onLayoverDetails && lv.airport && (
                  <>
                    <button type="button" data-tid="results.flight.layover-details"
                      aria-label={t('layoverDetails.open', { place: label })}
                      title={t('layoverDetails.title')}
                      onClick={e => { e.stopPropagation(); onLayoverDetails(lv, leg, direction) }}
                      className="inline-flex items-center justify-center min-w-[2rem] min-h-[2rem] rounded-full border border-teal-200 text-teal-700 hover:bg-teal-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 transition-colors">
                      <Info size={14} aria-hidden="true" />
                    </button>
                    <button type="button" data-tid="results.flight.layover-details-link"
                      aria-label={t('layoverDetails.open', { place: label })}
                      onClick={e => { e.stopPropagation(); onLayoverDetails(lv, leg, direction) }}
                      className="px-1 py-0.5 text-[11px] font-semibold text-teal-700 hover:text-teal-900 underline decoration-dotted underline-offset-2 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 transition-colors">
                      {t('layoverDetails.viewDetails')}
                    </button>
                  </>
                )}
                {isLong && onLayover && (
                  <button type="button" data-tid="results.flight.layover"
                    onClick={e => { e.stopPropagation(); onLayover(lv) }}
                    className="px-1.5 py-0.5 rounded-full bg-teal-700 text-white font-semibold hover:bg-teal-800 transition-colors">
                    ✨ {t('flights.makeMostOfIt')}
                  </button>
                )}
              </span>
            )
          })}
        </div>
      )}
    </div>
  )
}

// Short city label for chips — "Rome, Italy" → "Rome"
const cityName = (c) => String(c || '').split(',')[0].trim()

function CityChip({ city }) {
  if (!city || (Array.isArray(city) && !city.length)) return null
  const label = Array.isArray(city) ? city.map(cityName).join(' · ') : cityName(city)
  return (
    <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-full bg-indigo-50 text-indigo-600 border border-indigo-200 text-[10px] font-semibold whitespace-nowrap">
      <MapPin size={9} /> {label}
    </span>
  )
}

// Multi-city flights: one group per leg, users pick one flight per leg
// ─── Budget planner card states ──────────────────────────────────────────────
// `budget` props are null until the planner is in use. Over-budget cards are
// dimmed, or hidden when "Show only what fits" is on; a selected card always
// stays visible and undimmed, and unknown prices are never treated as over.

// Applied to the card's content, never to the card itself, so the
// over-budget tag (outside the content) stays at full opacity
const OVER_BUDGET_DIM = 'opacity-60 transition-opacity group-hover/budget:opacity-100 group-focus-within/budget:opacity-100'

function OverBudgetTag({ children }) {
  return <span className="inline-flex px-1.5 py-0.5 rounded-full text-[10px] font-semibold bg-amber-50 text-amber-700 border border-amber-200">{children}</span>
}

// The plain sentence under a budget tag: what the verdict rests on. The pill
// keeps its short words; a verdict on an AI-written price is "by estimates".
function BudgetNote({ children }) {
  return <p data-testid="budget-note" className="mt-1 text-[11px] leading-snug font-normal text-gray-600 text-left whitespace-normal">{children}</p>
}

// A live fare is an observed price; any other fare was written by AI
const flightNote = (fare, t) => (isPartyFare(fare) ? null : <BudgetNote>{t('budget.noteEst')}</BudgetNote>)

function HiddenByBudgetRow({ count, onShowAll }) {
  const { t } = useTranslation('results')
  if (!count) return null
  return (
    <button type="button" data-tid="results.budget.show-all" onClick={onShowAll}
      className="w-full border border-dashed border-gray-300 rounded-xl px-4 py-2 text-xs text-gray-500 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500">
      {t('budget.hiddenShowAll', { count })}
    </button>
  )
}

// Splits items into shown ones (with an `over` flag) and a hidden count
function budgetView(items, budget, keyOf, isSelected) {
  const shown = []
  let hidden = 0
  items.forEach((item, i) => {
    const over = !!budget?.over?.has(keyOf(item))
    const selected = isSelected(item)
    if (over && budget.hideOver && !selected) hidden += 1
    else shown.push({ item, i, over, dim: over && !selected })
  })
  return { shown, hidden }
}

function MultiCityFlightsSection({ legs, selections, onSelect, pricingData, departureDate, onLayover, onLayoverDetails, budget = null, travellers = 1 }) {
  const { t } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  const chosen = selections.flights || []
  // Each leg's fare for the whole party (a live fare as read, an AI fare × travellers)
  const chosenTotal = faresForParty(chosen, travellers)
  const detailChosen = !!detail && chosen.some(x => sameFlight(x, detail))
  return (
    <div className="p-4 space-y-5">
      <ItemDetailModal open={!!detail} content={detail ? flightModalContent(detail, t) : null}
        isSelected={detailChosen}
        onAddToPlan={() => { if (detail) onSelect('flights', detail) }}
        onClose={() => setDetail(null)} />
      {pricingData && <PricingAdvisorBanner data={pricingData} departureDate={departureDate} />}
      <div className="flex items-center justify-between bg-sky-50 border border-sky-200 rounded-lg px-3 py-2 text-sm">
        <span className="text-sky-800 font-medium">✈️ {t('flights.multiCity', { chosen: chosen.length, total: legs.length })}</span>
        {chosenTotal > 0 && <span className="text-sky-700 font-bold">{t('total', { amount: `$${fmtNumber(chosenTotal)}` })}{travellers > 1 && <span className="font-normal text-gray-600"> {partyUnitLabel(travellers)}</span>}</span>}
      </div>
      {legs.map((leg, li) => {
        const legDate = leg.date ? fmtDate(new Date(`${leg.date}T00:00:00`), { month: 'short', day: 'numeric' }) : null
        return (
          <div key={li}>
            <div className="flex items-center gap-2 mb-2">
              <span className="px-2 py-0.5 rounded-full bg-sky-600 text-white text-xs font-bold">{t('flights.leg', { n: (leg.leg_index ?? li) + 1 })}</span>
              <span className="text-sm font-semibold text-gray-800">{cityName(leg.from)} → {cityName(leg.to)}</span>
              {legDate && <span className="text-xs text-gray-400">· {legDate}</span>}
            </div>
            {!(leg.results?.length) ? (
              <div className="border border-dashed border-gray-300 rounded-xl px-4 py-3 text-xs text-gray-500">
                {t('flights.noLegFlights')}
              </div>
            ) : (() => {
              const { shown, hidden } = budgetView(leg.results, budget, flightKey, f => chosen.some(x => sameFlight(x, f)))
              return (
              <div className="space-y-2">
                {shown.map(({ item: f, i, over, dim }) => {
                  const isSelected = chosen.some(x => sameFlight(x, f))
                  return (
                    <div key={i}
                      onClick={() => onSelect('flights', f)}
                      className={`border rounded-xl p-3 cursor-pointer transition-all ${isSelected ? 'border-teal-400 ring-2 ring-teal-300 bg-teal-50' : 'border-gray-200 hover:shadow-md'} group/budget`}>
                      {over && <div className="mb-2"><OverBudgetTag>{t('budget.overFlight')}</OverBudgetTag>{flightNote(f, t)}</div>}
                      <div className={dim ? OVER_BUDGET_DIM : undefined}>
                        <div className="flex items-start justify-between gap-3">
                          <div className="flex-1 min-w-0">
                            <FlightLeg leg={f.outbound} direction="outbound" onLayover={onLayover} onLayoverDetails={onLayoverDetails} />
                          </div>
                          <div className="text-right shrink-0">
                            <p className="text-base font-bold text-teal-700">{f.price_usd ? `$${fmtNumber(Number(f.price_usd))}` : '—'}</p>
                            <p className="text-[10px] text-gray-500">{fareUnitLabel(f, travellers)}</p>
                          </div>
                        </div>
                        <div className="mt-2 pt-2 border-t border-gray-100 flex items-center justify-between">
                          <div className="flex flex-wrap items-center gap-3">
                            <DetailsButton tid="results.flight.details" onClick={() => setDetail(f)} />
                            <FlightBookButton flight={f} tid="results.flight.book" />
                            <FlightCompareLinks flight={f} />
                            {f.source && <span className="px-1.5 py-0.5 rounded-full text-[10px] font-medium bg-sky-50 text-sky-600 border border-sky-200">{f.source.replace(/_/g, ' ')}</span>}
                            <ItemVerifiedBadge item={f} kind="flight" />
                          </div>
                          <button type="button" data-tid="results.flight.add" onClick={e => { e.stopPropagation(); onSelect('flights', f) }}
                            className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all ${isSelected ? 'bg-teal-700 text-white' : 'bg-gray-100 text-gray-600 hover:bg-teal-100 hover:text-teal-700'}`}>
                            {isSelected ? <><Check size={11}/> {t('plan.added')}</> : <><Plus size={11}/> {t('plan.add')}</>}
                          </button>
                        </div>
                      </div>
                    </div>
                  )
                })}
                <HiddenByBudgetRow count={hidden} onShowAll={budget?.onShowAll} />
              </div>
              )
            })()}
          </div>
        )
      })}
    </div>
  )
}

export function FlightsSection({ data, selections, onSelect, pricingData, departureDate, fareCalendar = null, onLayover, onLayoverDetails, budget = null, travellers = 1 }) {
  if (data?.legs?.length) {
    return <MultiCityFlightsSection legs={data.legs} selections={selections} onSelect={onSelect} pricingData={pricingData} departureDate={departureDate} onLayover={onLayover} onLayoverDetails={onLayoverDetails} budget={budget} travellers={travellers} />
  }
  // The pricing banner, Google Flights' own price verdict (live data,
  // single-city only) and the opt-in fare calendar sit above the flights in
  // one fixed slot, so the calendar keeps its state (and its request) when
  // results arrive, change layout or empty out.
  const hasHeader = !!(pricingData || priceInsightsChip(data?.price_insights) || fareCalendar)
  return (
    <div>
      <div className={hasHeader ? 'px-4 pt-4' : undefined}>
        {pricingData ? <PricingAdvisorBanner data={pricingData} departureDate={departureDate} /> : null}
        <PriceInsightsChip insights={data?.price_insights} />
        {fareCalendar}
      </div>
      <FlightResults data={data} selections={selections} onSelect={onSelect} onLayover={onLayover} onLayoverDetails={onLayoverDetails} budget={budget} hasHeader={hasHeader} travellers={travellers} />
    </div>
  )
}

function FlightResults({ data, selections, onSelect, onLayover, onLayoverDetails, budget = null, hasHeader, travellers = 1 }) {
  const { t } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  const flightModal = (isSel) => (
    <ItemDetailModal open={!!detail} content={detail ? flightModalContent(detail, t) : null}
      isSelected={!!detail && isSel(detail)}
      onAddToPlan={() => { if (detail) onSelect('flight', isSel(detail) ? null : detail) }}
      onClose={() => setDetail(null)} />
  )
  if (!data?.results?.length) return <div className="p-4 text-sm text-gray-500">{t('flights.none')}</div>
  const selected = selections.flight

  // Detect format: new round-trip (has outbound/return objects) vs legacy flat
  const isRoundTripFormat = data.results[0]?.outbound != null

  if (!isRoundTripFormat) {
    // Legacy flat format fallback
    const isLegacySelected = (f) => !!selected && selected.airline === f.airline && selected.price_usd === f.price_usd
    const legacyView = budgetView(data.results, budget, flightKey, isLegacySelected)
    return (
      <div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 text-gray-600 text-xs uppercase">
            <tr>
              <th className="px-3 py-3 w-8"></th>
              <th className="px-4 py-3 text-left">{t('flights.col.airline')}</th>
              <th className="px-4 py-3 text-right">{t('flights.col.price')}</th>
              <th className="px-4 py-3 text-center">{t('flights.col.stops')}</th>
              <th className="px-4 py-3 text-center">{t('flights.col.duration')}</th>
              <th className="px-4 py-3 text-center">{t('flights.col.departArrive')}</th>
              <th className="px-4 py-3 text-center">{t('flights.col.source')}</th>
              <th className="px-4 py-3 text-center">{t('flights.col.book')}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {legacyView.shown.map(({ item: f, i, over, dim }) => {
              const isSelected = isLegacySelected(f)
              const dimCell = dim ? ` ${OVER_BUDGET_DIM}` : ''
              return (
                <tr key={i} onClick={() => onSelect('flight', isSelected ? null : f)}
                  className={`cursor-pointer transition-colors ${isSelected ? 'bg-teal-50 ring-1 ring-inset ring-teal-300' : 'hover:bg-gray-50'} group/budget`}>
                  <td className={`px-3 py-3 text-center${dimCell}`}>
                    <div className={`w-4 h-4 rounded-full border-2 mx-auto flex items-center justify-center ${isSelected ? 'border-teal-600 bg-teal-600' : 'border-gray-300'}`}>
                      {isSelected && <div className="w-2 h-2 bg-white rounded-full" />}
                    </div>
                  </td>
                  <td className={`px-4 py-3 font-medium${dimCell}`}>{f.airline} {f.flight_number && <span className="text-xs text-gray-400 ml-1">{f.flight_number}</span>}{f.emissions && <div className="mt-1"><EmissionsChip emissions={f.emissions} /></div>}</td>
                  <td className="px-4 py-3 text-right font-bold text-teal-700"><span className={dimCell.trim() || undefined}>{f.price_usd ? `$${fmtNumber(f.price_usd)}` : '—'}</span>{over && <div className="font-normal"><OverBudgetTag>{t('budget.overFlight')}</OverBudgetTag>{flightNote(f, t)}</div>}</td>
                  <td className={`px-4 py-3 text-center${dimCell}`}>
                    <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${f.stops === 0 ? 'bg-green-100 text-green-700' : 'bg-orange-100 text-orange-700'}`}>
                      {f.stops === 0 ? t('flights.nonStop') : t('flights.stops', { count: f.stops })}
                    </span>
                  </td>
                  <td className={`px-4 py-3 text-center text-gray-600${dimCell}`}>{f.duration_minutes ? durationLabel(t, f.duration_minutes) : '—'}</td>
                  <td className={`px-4 py-3 text-center text-gray-500 text-xs${dimCell}`}>{f.departure_time || '—'} → {f.arrival_time || '—'}</td>
                  <td className={`px-4 py-3 text-center${dimCell}`}>{f.source && <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-sky-50 text-sky-600 border border-sky-200">{f.source.replace(/_/g,' ')}</span>}</td>
                  <td className={`px-4 py-3 text-center${dimCell}`}>
                    <div className="flex items-center justify-center gap-2">
                      <button type="button" data-tid="results.flight.details" aria-label={t('detail.view')}
                        onClick={e => { e.stopPropagation(); setDetail(f) }}
                        className="text-gray-400 hover:text-gray-700"><Info size={13} /></button>
                      <FlightBookButton flight={f} tid="results.flight.book-link" variant="icon" />
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {legacyView.hidden > 0 && <div className="p-4"><HiddenByBudgetRow count={legacyView.hidden} onShowAll={budget?.onShowAll} /></div>}
      {flightModal(isLegacySelected)}
      </div>
    )
  }

  // Round-trip card layout
  const isRoundTripSelected = (f) => !!(selected && selected === f || (selected?.price_usd === f.price_usd && selected?.outbound?.airline === f.outbound?.airline))
  const roundTripView = budgetView(data.results, budget, flightKey, isRoundTripSelected)
  return (
    <div className={`space-y-3 px-4 pb-4 ${hasHeader ? '' : 'pt-4'}`}>
      {roundTripView.shown.map(({ item: f, i, over, dim }) => {
        const isSelected = isRoundTripSelected(f)
        const isOneWay = f.trip_type === 'one_way' || !f.return
        return (
          <div key={i}
            onClick={() => onSelect('flight', isSelected ? null : f)}
            className={`border rounded-xl p-4 cursor-pointer transition-all ${isSelected ? 'border-teal-400 ring-2 ring-teal-300 bg-teal-50' : 'border-gray-200 hover:shadow-md'} group/budget`}
          >
            {over && <div className="mb-2"><OverBudgetTag>{t('budget.overFlight')}</OverBudgetTag>{flightNote(f, t)}</div>}
            <div className={dim ? OVER_BUDGET_DIM : undefined}>
              <div className="flex items-start justify-between mb-3">
                <div className="flex flex-wrap items-center gap-2">
                  <div className={`w-5 h-5 rounded-full border-2 flex items-center justify-center ${isSelected ? 'border-teal-600 bg-teal-600' : 'border-gray-300'}`}>
                    {isSelected && <div className="w-2.5 h-2.5 bg-white rounded-full" />}
                  </div>
                  <span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${isOneWay ? 'bg-gray-100 text-gray-600' : 'bg-sky-100 text-sky-700'}`}>
                    {isOneWay ? t('flights.oneWay') : t('flights.roundTrip')}
                  </span>
                  {f.source && <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-sky-50 text-sky-600 border border-sky-200">{f.source.replace(/_/g,' ')}</span>}
                  <ItemVerifiedBadge item={f} kind="flight" />
                  <EmissionsChip emissions={f.emissions} />
                </div>
                <div className="text-right">
                  <p className="text-lg font-bold text-teal-700">{f.price_usd ? `$${fmtNumber(f.price_usd)}` : '—'}</p>
                  <p className="text-xs text-gray-500">{fareUnitLabel(f, travellers, { roundTrip: !isOneWay })}</p>
                </div>
              </div>

              {/* Outbound leg */}
              <FlightLeg leg={f.outbound} direction="outbound" onLayover={onLayover} onLayoverDetails={onLayoverDetails} />

              {/* Return leg — never for a one-way trip (outbound only) */}
              {!isOneWay && f.return && (
                <>
                  <div className="border-t border-dashed border-gray-200 my-2" />
                  <FlightLeg leg={f.return} direction="return" onLayover={onLayover} onLayoverDetails={onLayoverDetails} />
                </>
              )}

              {/* View details + booking link */}
              <div className="mt-2 pt-2 border-t border-gray-100 flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-3 flex-wrap">
                  <DetailsButton tid="results.flight.details" onClick={() => setDetail(f)} />
                  <FlightBookButton flight={f} tid="results.flight.book-this" label={t('flights.bookThis')} />
                  <FlightCompareLinks flight={f} />
                </div>
                {isSelected && <span className="flex items-center gap-1 text-xs font-semibold text-teal-700"><Check size={12} /> {t('plan.addedToPlan')}</span>}
              </div>
            </div>
          </div>
        )
      })}
      <HiddenByBudgetRow count={roundTripView.hidden} onShowAll={budget?.onShowAll} />
      {flightModal(isRoundTripSelected)}
    </div>
  )
}

// ─── Flight Filter Modal ─────────────────────────────────────────────────────

function FlightFilterModal({ isOpen, onClose, onApply, currentResults, isLoading }) {
  const { t } = useTranslation('results')
  const [stops, setStops] = useState(null)
  const [maxPrice, setMaxPrice] = useState(null)
  const [depEarliest, setDepEarliest] = useState(0)
  const [depLatest, setDepLatest] = useState(24)
  const [arrEarliest, setArrEarliest] = useState(0)
  const [arrLatest, setArrLatest] = useState(24)

  const prices = (currentResults?.results || []).map(f => f.price_usd).filter(Boolean)
  const priceCeil = prices.length ? Math.ceil(Math.max(...prices) * 1.5 / 100) * 100 : 5000
  const priceFloor = 100
  const effectiveMaxPrice = maxPrice ?? priceCeil

  const fmtHour = (h) => {
    const hh = Math.floor(h)
    return `${hh.toString().padStart(2, '0')}:00`
  }

  const handleApply = () => {
    const filters = {}
    if (stops !== null) filters.max_stops = stops
    if (maxPrice !== null) filters.max_price_usd = maxPrice
    if (depEarliest > 0) filters.departure_time_earliest = fmtHour(depEarliest)
    if (depLatest < 24) filters.departure_time_latest = fmtHour(depLatest)
    if (arrEarliest > 0) filters.arrival_time_earliest = fmtHour(arrEarliest)
    if (arrLatest < 24) filters.arrival_time_latest = fmtHour(arrLatest)
    onApply(filters)
  }

  const handleReset = () => {
    setStops(null)
    setMaxPrice(null)
    setDepEarliest(0)
    setDepLatest(24)
    setArrEarliest(0)
    setArrLatest(24)
    onApply({})
  }

  const hasFilters = stops !== null || maxPrice !== null || depEarliest > 0 || depLatest < 24 || arrEarliest > 0 || arrLatest < 24
  const activeCount = (stops !== null ? 1 : 0) + (maxPrice !== null ? 1 : 0) + (depEarliest > 0 || depLatest < 24 ? 1 : 0) + (arrEarliest > 0 || arrLatest < 24 ? 1 : 0)

  const stopsOptions = [
    { value: null, label: t('filter.any') },
    { value: 0, label: t('flights.nonStop') },
    { value: 1, label: t('flights.stopsBtn', { count: 1 }) },
    { value: 2, label: t('flights.stopsBtn', { count: 2 }) },
  ]

  const sliderThumb = '[&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-4 [&::-webkit-slider-thumb]:h-4 [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-sky-500 [&::-webkit-slider-thumb]:cursor-pointer [&::-webkit-slider-thumb]:shadow-md [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-white'

  return (
    <div className={`fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm${!isOpen ? ' hidden' : ''}`} onClick={onClose}>
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md mx-4 overflow-hidden animate-in" onClick={e => e.stopPropagation()}>
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100 bg-gradient-to-r from-sky-50 to-white">
          <h3 className="font-bold text-lg text-gray-800 flex items-center gap-2">
            <SlidersHorizontal size={18} className="text-sky-500" /> {t('flights.filterTitle')}
          </h3>
          <button onClick={onClose} data-tid="results.flight-filter.close" aria-label={t('common.close')} className="text-gray-400 hover:text-gray-600 transition-colors"><X size={18} /></button>
        </div>

        <div className="px-6 py-5 space-y-6 max-h-[65vh] overflow-y-auto">
          {/* Stops */}
          <div>
            <label className="block text-sm font-semibold text-gray-700 mb-2">{t('flights.numStops')}</label>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {stopsOptions.map(opt => (
                <button key={String(opt.value)} type="button" data-tid="results.flight-filter.stops" onClick={() => setStops(opt.value)}
                  className={`px-3 py-2 rounded-lg text-sm font-medium border-2 transition-all ${stops === opt.value ? 'bg-sky-500 border-sky-500 text-white shadow-sm' : 'bg-white border-gray-200 text-gray-600 hover:border-sky-300 hover:text-sky-600'}`}>
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          {/* Max Price */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <label className="text-sm font-semibold text-gray-700">{t('flights.maxPrice')}</label>
              <span className="text-sm font-bold text-sky-600">{maxPrice !== null ? `$${fmtNumber(effectiveMaxPrice)}` : t('filter.any')}</span>
            </div>
            <input
              type="range" data-tid="results.flight-filter.max-price"
              min={priceFloor} max={priceCeil} step={50}
              value={effectiveMaxPrice}
              onChange={e => { const v = Number(e.target.value); setMaxPrice(v >= priceCeil ? null : v) }}
              className={`w-full h-2 bg-gray-200 rounded-full appearance-none cursor-pointer accent-sky-500 ${sliderThumb}`}
            />
            <div className="flex justify-between text-xs text-gray-400 mt-1">
              <span>${priceFloor}</span>
              <span>${fmtNumber(priceCeil)}</span>
            </div>
          </div>

          {/* Departure Time */}
          <div>
            <label className="block text-sm font-semibold text-gray-700 mb-2">{t('flights.departureTime')}</label>
            <div className="space-y-3">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs text-gray-500">{t('filter.earliest')}</span>
                  <span className="text-xs font-semibold text-sky-600">{fmtHour(depEarliest)}</span>
                </div>
                <input type="range" data-tid="results.flight-filter.dep-earliest" min={0} max={23} step={1} value={depEarliest}
                  onChange={e => { const v = Number(e.target.value); setDepEarliest(Math.min(v, depLatest - 1)) }}
                  className={`w-full h-2 bg-gray-200 rounded-full appearance-none cursor-pointer accent-sky-500 ${sliderThumb}`}
                />
              </div>
              <div>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs text-gray-500">{t('filter.latest')}</span>
                  <span className="text-xs font-semibold text-sky-600">{fmtHour(depLatest)}</span>
                </div>
                <input type="range" data-tid="results.flight-filter.dep-latest" min={1} max={24} step={1} value={depLatest}
                  onChange={e => { const v = Number(e.target.value); setDepLatest(Math.max(v, depEarliest + 1)) }}
                  className={`w-full h-2 bg-gray-200 rounded-full appearance-none cursor-pointer accent-sky-500 ${sliderThumb}`}
                />
              </div>
              <div className="flex justify-between text-xs text-gray-400">
                <span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span>
              </div>
            </div>
          </div>

          {/* Arrival Time */}
          <div>
            <label className="block text-sm font-semibold text-gray-700 mb-2">{t('flights.arrivalTime')}</label>
            <div className="space-y-3">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs text-gray-500">{t('filter.earliest')}</span>
                  <span className="text-xs font-semibold text-sky-600">{fmtHour(arrEarliest)}</span>
                </div>
                <input type="range" data-tid="results.flight-filter.arr-earliest" min={0} max={23} step={1} value={arrEarliest}
                  onChange={e => { const v = Number(e.target.value); setArrEarliest(Math.min(v, arrLatest - 1)) }}
                  className={`w-full h-2 bg-gray-200 rounded-full appearance-none cursor-pointer accent-sky-500 ${sliderThumb}`}
                />
              </div>
              <div>
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs text-gray-500">{t('filter.latest')}</span>
                  <span className="text-xs font-semibold text-sky-600">{fmtHour(arrLatest)}</span>
                </div>
                <input type="range" data-tid="results.flight-filter.arr-latest" min={1} max={24} step={1} value={arrLatest}
                  onChange={e => { const v = Number(e.target.value); setArrLatest(Math.max(v, arrEarliest + 1)) }}
                  className={`w-full h-2 bg-gray-200 rounded-full appearance-none cursor-pointer accent-sky-500 ${sliderThumb}`}
                />
              </div>
              <div className="flex justify-between text-xs text-gray-400">
                <span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span>
              </div>
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-gray-100 bg-gray-50 flex items-center justify-between">
          <button onClick={handleReset} disabled={!hasFilters} data-tid="results.filter.clear"
            className={`text-sm font-medium transition-colors ${hasFilters ? 'text-gray-600 hover:text-red-600' : 'text-gray-300 cursor-default'}`}>
            {t('filter.clearAll')}
          </button>
          <button onClick={handleApply} disabled={isLoading} data-tid="results.filter.apply"
            className="flex items-center gap-2 px-5 py-2.5 bg-sky-500 text-white text-sm font-semibold rounded-xl hover:bg-sky-600 disabled:opacity-60 transition-all shadow-md">
            {isLoading ? <><Loader2 size={14} className="animate-spin" /> {t('filter.searching')}</> : <><SlidersHorizontal size={14} /> {t('filter.apply')}{activeCount > 0 ? ` (${activeCount})` : ''}</>}
          </button>
        </div>
      </div>
    </div>
  )
}

export function HotelsSection({ data, selections, onSelect, budget = null, searchData = null }) {
  const destination = searchData?.destination
  const { t } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  const selected = selections.hotel
  const isHotelSelected = (h) => !!selected && selected.name === h.name
  if (!data?.results?.length) return <div className="p-4 text-sm text-gray-500">{t('hotels.none')}</div>
  const { shown, hidden } = budgetView(data.results, budget, h => h.name, isHotelSelected)
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4 p-4">
      <ItemDetailModal open={!!detail} content={detail ? hotelModalContent(detail, t, destination) : null}
        isSelected={!!detail && isHotelSelected(detail)}
        onAddToPlan={() => { if (detail) onSelect('hotel', isHotelSelected(detail) ? null : detail) }}
        onClose={() => setDetail(null)} />
      <MissingCitiesNote cities={data.missing_cities} className="md:col-span-2" />
      {shown.map(({ item: h, i, over, dim }) => {
        const isSelected = isHotelSelected(h)
        return (
          <div key={i}
            onClick={() => onSelect('hotel', isSelected ? null : h)}
            className={`border rounded-xl p-4 transition-all cursor-pointer min-w-0 ${isSelected ? 'border-purple-400 ring-2 ring-purple-300 bg-purple-50' : 'border-gray-200 hover:shadow-md'} group/budget`}>
            <ItemHero item={h} category="hotel" destination={h.city || destination} className="mb-3" />
            {over && <div className="mb-2"><OverBudgetTag>{t('budget.overStay')}</OverBudgetTag><BudgetNote>{t('budget.noteEst')}</BudgetNote></div>}
            <div className={dim ? OVER_BUDGET_DIM : undefined}>
              <div className="flex justify-between items-start mb-2">
                <div className="flex-1 min-w-0 mr-2">
                  <h3 className="font-semibold text-gray-900 truncate">{h.name}</h3>
                  <div className="flex items-center gap-1.5 mt-0.5 flex-wrap">
                    <p className="text-xs text-gray-500">{h.location}</p>
                    {h.city && <CityChip city={h.city} />}
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <p className="font-bold text-purple-700">${fmtNumber(h.price_per_night_usd)}<span className="text-xs font-normal text-gray-500">{t('hotels.perNight')}</span></p>
                  {h.total_price_usd && <p className="text-xs text-gray-400">{t('total', { amount: `$${fmtNumber(h.total_price_usd)}` })}</p>}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 mb-2">
                <div className="flex">{[...Array(Math.round(h.star_rating || 0))].map((_, j) => <Star key={j} size={11} className="text-yellow-400 fill-yellow-400" />)}</div>
                {h.review_score && <span className="text-xs text-gray-500">{h.review_score}/10</span>}
              </div>
              {h.amenities?.length > 0 && (
                <div className="flex flex-wrap gap-1 mb-3">
                  {h.amenities.slice(0, 4).map(a => <span key={a} className="px-1.5 py-0.5 bg-gray-100 text-gray-600 rounded text-xs">{a}</span>)}
                  {h.amenities.length > 4 && <span className="px-1.5 py-0.5 bg-gray-100 text-gray-500 rounded text-xs">+{h.amenities.length-4}</span>}
                </div>
              )}
              <div className="flex flex-wrap items-center justify-between gap-2 mt-2">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 min-w-0">
                  <DetailsButton tid="results.hotel.details" onClick={() => setDetail(h)} />
                  {isHttpUrl(h.booking_url) && <a href={h.booking_url} target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()} data-tid="results.hotel.book" className="flex items-center gap-1 text-xs text-purple-600 hover:text-purple-800 font-medium"><ExternalLink size={11} /> {t('hotels.viewBook')}</a>}
                  {h.source && <span className="px-1.5 py-0.5 rounded text-xs bg-violet-50 text-violet-500 border border-violet-200">{h.source}</span>}
                  <ItemVerifiedBadge item={h} kind="hotel" />
                  <WatchHotelButton hotel={h} searchData={searchData} source="results" />
                </div>
                <button type="button" data-tid="results.hotel.add" onClick={e => { e.stopPropagation(); onSelect('hotel', isSelected ? null : h) }}
                  className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold transition-all ${isSelected ? 'bg-purple-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-purple-100 hover:text-purple-700'}`}>
                  {isSelected ? <><Check size={11}/> {t('plan.addedToPlan')}</> : <><Plus size={11}/> {t('plan.addToPlan')}</>}
                </button>
              </div>
            </div>
          </div>
        )
      })}
      {hidden > 0 && <div className="md:col-span-2"><HiddenByBudgetRow count={hidden} onShowAll={budget?.onShowAll} /></div>}
    </div>
  )
}

// ─── Hotel Filter Modal ──────────────────────────────────────────────────────

function HotelFilterModal({ isOpen, onClose, onApply, currentResults, isLoading }) {
  const { t } = useTranslation('results')
  const [numBeds, setNumBeds] = useState(null)
  const [maxPricePerNight, setMaxPricePerNight] = useState(null)
  const [wifiQuality, setWifiQuality] = useState(null)
  const [maxDistance, setMaxDistance] = useState(null)
  const [privateWashroom, setPrivateWashroom] = useState(false)

  const prices = (currentResults?.results || []).map(h => h.price_per_night_usd).filter(Boolean)
  const priceCeil = prices.length ? Math.ceil(Math.max(...prices) * 1.5 / 50) * 50 : 1000
  const priceFloor = 20
  const effectiveMaxPrice = maxPricePerNight ?? priceCeil
  const effectiveMaxDist = maxDistance ?? 20
  const distanceCeil = 20

  const handleApply = () => {
    const filters = {}
    if (numBeds !== null) filters.num_beds = numBeds
    if (maxPricePerNight !== null) filters.max_price_per_night_usd = maxPricePerNight
    if (wifiQuality !== null) filters.wifi_quality = wifiQuality
    if (maxDistance !== null) filters.max_distance_from_center_km = maxDistance
    if (privateWashroom) filters.private_washroom = true
    onApply(filters)
  }

  const handleReset = () => {
    setNumBeds(null)
    setMaxPricePerNight(null)
    setWifiQuality(null)
    setMaxDistance(null)
    setPrivateWashroom(false)
    onApply({})
  }

  const hasFilters = numBeds !== null || maxPricePerNight !== null || wifiQuality !== null || maxDistance !== null || privateWashroom
  const activeCount = (numBeds !== null ? 1 : 0) + (maxPricePerNight !== null ? 1 : 0) + (wifiQuality !== null ? 1 : 0) + (maxDistance !== null ? 1 : 0) + (privateWashroom ? 1 : 0)

  const bedOptions = [
    { value: null, label: t('filter.any') },
    { value: 1, label: t('hotels.beds', { count: 1 }) },
    { value: 2, label: t('hotels.beds', { count: 2 }) },
    { value: 3, label: t('hotels.beds', { count: 3 }) },
    { value: 4, label: '4+' },
  ]

  const wifiOptions = [
    { value: null, label: t('filter.any') },
    { value: 'basic', label: t('hotels.wifi.basic') },
    { value: 'good', label: t('hotels.wifi.good') },
    { value: 'excellent', label: t('hotels.wifi.excellent') },
  ]

  const sliderThumb = '[&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-4 [&::-webkit-slider-thumb]:h-4 [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-violet-500 [&::-webkit-slider-thumb]:cursor-pointer [&::-webkit-slider-thumb]:shadow-md [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-white'

  return (
    <div className={`fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm${!isOpen ? ' hidden' : ''}`} onClick={onClose}>
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md mx-4 overflow-hidden animate-in" onClick={e => e.stopPropagation()}>
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100 bg-gradient-to-r from-violet-50 to-white">
          <h3 className="font-bold text-lg text-gray-800 flex items-center gap-2">
            <SlidersHorizontal size={18} className="text-violet-500" /> {t('hotels.filterTitle')}
          </h3>
          <button onClick={onClose} data-tid="results.hotel-filter.close" aria-label={t('common.close')} className="text-gray-400 hover:text-gray-600 transition-colors"><X size={18} /></button>
        </div>

        <div className="px-6 py-5 space-y-6 max-h-[65vh] overflow-y-auto">
          {/* Number of Beds */}
          <div>
            <label className="block text-sm font-semibold text-gray-700 mb-2">{t('hotels.numBeds')}</label>
            <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
              {bedOptions.map(opt => (
                <button key={String(opt.value)} type="button" data-tid="results.hotel-filter.beds" onClick={() => setNumBeds(opt.value)}
                  className={`px-3 py-2 rounded-lg text-sm font-medium border-2 transition-all ${numBeds === opt.value ? 'bg-violet-500 border-violet-500 text-white shadow-sm' : 'bg-white border-gray-200 text-gray-600 hover:border-violet-300 hover:text-violet-600'}`}>
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          {/* Max Price per Night */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <label className="text-sm font-semibold text-gray-700">{t('hotels.maxCost')}</label>
              <span className="text-sm font-bold text-violet-600">{maxPricePerNight !== null ? `$${fmtNumber(effectiveMaxPrice)}` : t('filter.any')}</span>
            </div>
            <input
              type="range" data-tid="results.hotel-filter.max-price"
              min={priceFloor} max={priceCeil} step={10}
              value={effectiveMaxPrice}
              onChange={e => { const v = Number(e.target.value); setMaxPricePerNight(v >= priceCeil ? null : v) }}
              className={`w-full h-2 bg-gray-200 rounded-full appearance-none cursor-pointer accent-violet-500 ${sliderThumb}`}
            />
            <div className="flex justify-between text-xs text-gray-400 mt-1">
              <span>${priceFloor}</span>
              <span>${fmtNumber(priceCeil)}</span>
            </div>
          </div>

          {/* WiFi Quality */}
          <div>
            <label className="block text-sm font-semibold text-gray-700 mb-2 flex items-center gap-1.5"><Wifi size={14} /> {t('hotels.wifiQuality')}</label>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {wifiOptions.map(opt => (
                <button key={String(opt.value)} type="button" data-tid="results.hotel-filter.wifi" onClick={() => setWifiQuality(opt.value)}
                  className={`px-3 py-2 rounded-lg text-sm font-medium border-2 transition-all ${wifiQuality === opt.value ? 'bg-violet-500 border-violet-500 text-white shadow-sm' : 'bg-white border-gray-200 text-gray-600 hover:border-violet-300 hover:text-violet-600'}`}>
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          {/* Distance from City Center */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <label className="text-sm font-semibold text-gray-700 flex items-center gap-1.5"><MapPin size={14} /> {t('hotels.distance')}</label>
              <span className="text-sm font-bold text-violet-600">{maxDistance !== null ? t('hotels.km', { km: effectiveMaxDist }) : t('filter.any')}</span>
            </div>
            <input
              type="range" data-tid="results.hotel-filter.distance"
              min={0.5} max={distanceCeil} step={0.5}
              value={effectiveMaxDist}
              onChange={e => setMaxDistance(Number(e.target.value))}
              className={`w-full h-2 bg-gray-200 rounded-full appearance-none cursor-pointer accent-violet-500 ${sliderThumb}`}
            />
            <div className="flex justify-between text-xs text-gray-400 mt-1">
              <span>{t('hotels.km', { km: 0.5 })}</span>
              <span>{t('hotels.km', { km: distanceCeil })}</span>
            </div>
          </div>

          {/* Private Washroom */}
          <div>
            <label className="flex items-center gap-3 cursor-pointer group" data-tid="results.hotel-filter.washroom" onClick={() => setPrivateWashroom(v => !v)}>
              <div className={`w-10 h-6 rounded-full transition-all relative ${privateWashroom ? 'bg-violet-500' : 'bg-gray-300'}`}>
                <div className={`absolute top-0.5 w-5 h-5 bg-white rounded-full shadow-md transition-all ${privateWashroom ? 'left-[18px]' : 'left-0.5'}`} />
              </div>
              <div className="flex items-center gap-1.5">
                <Bath size={14} className={privateWashroom ? 'text-violet-600' : 'text-gray-400'} />
                <span className="text-sm font-semibold text-gray-700">{t('hotels.privateWashroom')}</span>
              </div>
              {privateWashroom && <span className="text-xs text-violet-500 font-medium ml-auto">{t('hotels.required')}</span>}
            </label>
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-gray-100 bg-gray-50 flex items-center justify-between">
          <button onClick={handleReset} disabled={!hasFilters} data-tid="results.filter.clear"
            className={`text-sm font-medium transition-colors ${hasFilters ? 'text-gray-600 hover:text-red-600' : 'text-gray-300 cursor-default'}`}>
            {t('filter.clearAll')}
          </button>
          <button onClick={handleApply} disabled={isLoading} data-tid="results.filter.apply"
            className="flex items-center gap-2 px-5 py-2.5 bg-violet-500 text-white text-sm font-semibold rounded-xl hover:bg-violet-600 disabled:opacity-60 transition-all shadow-md">
            {isLoading ? <><Loader2 size={14} className="animate-spin" /> {t('filter.searching')}</> : <><SlidersHorizontal size={14} /> {t('filter.apply')}{activeCount > 0 ? ` (${activeCount})` : ''}</>}
          </button>
        </div>
      </div>
    </div>
  )
}

export function ActivitiesSection({ data, selections, onSelect, weatherData, budget = null, destination }) {
  const { t } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  const isActivitySelected = (a) => selections.activities.some(x => x.name === a.name)
  if (!data?.results?.length) return <div className="p-4 text-sm text-gray-500">{t('activities.none')}</div>
  const catColors = { food:'bg-orange-100 text-orange-700',history:'bg-amber-100 text-amber-700',adventure:'bg-red-100 text-red-700',culture:'bg-purple-100 text-purple-700',nature:'bg-green-100 text-green-700',shopping:'bg-pink-100 text-pink-700',nightlife:'bg-indigo-100 text-indigo-700',wellness:'bg-teal-100 text-teal-700',art:'bg-violet-100 text-violet-700',family:'bg-blue-100 text-blue-700',general:'bg-gray-100 text-gray-700' }
  const poorDays = weatherData?.poor_weather_day_count ?? 0
  const weatherLoaded = !!weatherData?.days?.length
  // Over-budget activities (priced, didn't fit the planner's activities share)
  // are dimmed+tagged, and hidden when "Show only what fits" is on.
  const { shown, hidden } = budgetView(data.results, budget, a => a.name, isActivitySelected)
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4 p-4">
      <ItemDetailModal open={!!detail} content={detail ? activityModalContent(detail, t, destination) : null}
        isSelected={!!detail && isActivitySelected(detail)}
        onAddToPlan={() => { if (detail) onSelect('activities', detail) }}
        onClose={() => setDetail(null)} />
      <MissingCitiesNote cities={data.missing_cities} className="md:col-span-2" />
      {shown.map(({ item: a, i, over, dim }) => {
        const isSelected = isActivitySelected(a)
        const isOutdoor = OUTDOOR_CATS.some(c => (a.category || '').toLowerCase().includes(c))
        return (
          <div key={i} data-activity-card
            onClick={() => onSelect('activities', a)}
            className={`border rounded-xl p-4 transition-all cursor-pointer min-w-0 group/budget ${isSelected ? 'border-green-400 ring-2 ring-green-300 bg-green-50' : a.from_link ? 'border-amber-200 bg-amber-50/30 hover:shadow-md' : 'border-gray-200 hover:shadow-md'}`}>
            <ItemHero item={a} category="activity" destination={a.city || destination} className="mb-3" />
            {over && <div className="mb-2"><OverBudgetTag>{t('budget.overActivity')}</OverBudgetTag><BudgetNote>{t('budget.noteActivityOver')}</BudgetNote></div>}
            <div className={dim ? OVER_BUDGET_DIM : undefined}>
            <div className="flex justify-between items-start mb-2">
              <span className="flex flex-wrap items-start gap-1.5">
                <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${catColors[a.category] || catColors.general}`}>{a.category}</span>
                {a.from_link && <FromLinkChip quote={a.link_quote} note={a.verification_note} />}
              </span>
              <div className="flex items-center gap-2">
                {a.similarity_score && !a.from_link && <span className="text-xs text-gray-400">{t('activities.match', { percent: Math.round(a.similarity_score*100) })}</span>}
                <button type="button" data-tid="results.activity.add" onClick={e => { e.stopPropagation(); onSelect('activities', a) }}
                  className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all ${isSelected ? 'bg-green-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-green-100 hover:text-green-700'}`}>
                  {isSelected ? <><Check size={11}/> {t('plan.added')}</> : <><Plus size={11}/> {t('plan.add')}</>}
                </button>
              </div>
            </div>
            <h3 className="font-semibold text-gray-900 mb-1">{a.name}</h3>
            <p className="text-sm text-gray-600 mb-2 line-clamp-2">{a.description}</p>
            <div className="flex items-center gap-3 text-xs text-gray-500">
              {a.duration_hours && <span className="flex items-center gap-1"><Clock size={10} />{t('activities.hours', { h: a.duration_hours })}</span>}
              {a.price_usd != null && <span className="flex items-center gap-1"><DollarSign size={10} />${a.price_usd}</span>}
              {a.location && <span className="flex items-center gap-1"><MapPin size={10} />{a.location}</span>}
              {a.rating && <span className="flex items-center gap-1"><Star size={10} className="text-yellow-400 fill-yellow-400" />{a.rating}{a.review_count ? ` (${fmtNumber(a.review_count)})` : ''}</span>}
            </div>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 mt-1.5">
              {a.day_trip && (a.cross_border
                ? <span data-tid="results.activity.daytrip.intl" className="inline-flex items-center gap-1 text-xs bg-violet-50 text-violet-700 border border-violet-200 rounded-full px-2 py-0.5 whitespace-nowrap">🌍 {t('tags.dayTripIntl')}</span>
                : <span data-tid="results.activity.daytrip" className="inline-flex items-center gap-1 text-xs bg-sky-50 text-sky-700 border border-sky-200 rounded-full px-2 py-0.5 whitespace-nowrap">🧭 {t('tags.dayTrip')}</span>)}
              {a.city && <CityChip city={a.city} />}
              <DetailsButton tid="results.activity.details" onClick={() => setDetail(a)} />
              {isHttpUrl(a.booking_url) && <a href={a.booking_url} target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()} data-tid="results.activity.book" className="flex items-center gap-1 text-xs text-green-600 hover:text-green-800 font-medium"><ExternalLink size={10} /> {t('activities.bookNow')}</a>}
              <WatchActivityButton activity={a} source="results_activity" />
              {a.source && !a.from_link && <span className="px-1.5 py-0.5 rounded text-xs bg-emerald-50 text-emerald-500 border border-emerald-200">{a.source}</span>}
              <ItemVerifiedBadge item={a} kind="activity" />
              {budget?.picked.has(a.name) && <span className="text-xs bg-green-50 text-green-700 border border-green-200 rounded-full px-2 py-0.5">{t('activities.fitsBudget')}</span>}
              {a.hidden_gem && <span className="text-xs bg-fuchsia-50 text-fuchsia-600 border border-fuchsia-200 rounded-full px-2 py-0.5">💎 {t('tags.hiddenGem')}</span>}
              {a.family_friendly && <span className="text-xs bg-blue-50 text-blue-600 border border-blue-200 rounded-full px-2 py-0.5">👨‍👩‍👧 {t('tags.family')}</span>}
              {a.accessibility_features?.length > 0 && <span className="text-xs bg-purple-50 text-purple-600 border border-purple-200 rounded-full px-2 py-0.5">♿ {t('tags.accessible')}</span>}
              {isOutdoor && poorDays > 0 && <span className="text-xs bg-amber-50 text-amber-700 border border-amber-200 rounded-full px-2 py-0.5">⚠️ {t('tags.checkWeather')}</span>}
              {isOutdoor && poorDays === 0 && weatherLoaded && <span className="text-xs bg-green-50 text-green-600 border border-green-200 rounded-full px-2 py-0.5">☀️ {t('tags.goodWeather')}</span>}
              {/* What the "Fits your budget" pill rests on, as a plain sentence under the row */}
              {budget?.picked.has(a.name) && <p data-testid="budget-note" className="basis-full text-[11px] leading-snug text-gray-600">{t('budget.noteActivityFits')}</p>}
            </div>
            </div>
          </div>
        )
      })}
      {hidden > 0 && <div className="md:col-span-2"><HiddenByBudgetRow count={hidden} onShowAll={budget?.onShowAll} /></div>}
    </div>
  )
}

export function PlacesToSeeSection({ data, selections, onSelect, weatherData, destination }) {
  const { t } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  const isPlaceSelected = (p) => (selections.places_to_see || []).some(x => x.name === p.name)
  if (!data?.results?.length) return <div className="p-4 text-sm text-gray-500">{t('places.none')}</div>
  const catColors = { Landmark:'bg-lime-100 text-lime-700', 'Temple/Mosque/Church':'bg-violet-100 text-violet-700', Museum:'bg-sky-100 text-sky-700', Viewpoint:'bg-cyan-100 text-cyan-700', 'Park/Garden':'bg-green-100 text-green-700', Market:'bg-orange-100 text-orange-700', 'Palace/Castle':'bg-amber-100 text-amber-700', 'Natural Wonder':'bg-teal-100 text-teal-700', 'Historic District':'bg-rose-100 text-rose-700', Monument:'bg-gray-100 text-gray-700' }
  const poorDays = weatherData?.poor_weather_day_count ?? 0
  const weatherLoaded = !!weatherData?.days?.length
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4 p-4">
      <ItemDetailModal open={!!detail} content={detail ? placeModalContent(detail, t, destination) : null}
        isSelected={!!detail && isPlaceSelected(detail)}
        onAddToPlan={() => { if (detail) onSelect('places_to_see', detail) }}
        onClose={() => setDetail(null)} />
      <MissingCitiesNote cities={data.missing_cities} className="md:col-span-2" />
      {data.results.map((place, i) => {
        const isSelected = isPlaceSelected(place)
        return (
          <div key={i}
            onClick={() => onSelect('places_to_see', place)}
            className={`border rounded-xl p-4 cursor-pointer transition-all min-w-0 ${isSelected ? 'border-lime-400 ring-2 ring-lime-300 bg-lime-50' : 'border-gray-200 hover:shadow-md'}`}
          >
            <ItemHero item={place} category="place" destination={place.city || destination} className="mb-3" />
            <div className="flex items-start justify-between gap-2 mb-2">
              <span className="flex flex-wrap items-center gap-1.5 min-w-0">
                <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${catColors[place.category] || catColors.Landmark}`}>
                  {place.category || t('places.landmark')}
                </span>
              </span>
              <div className="flex items-center gap-2">
                {place.rating != null && (
                  <span className="text-xs text-amber-600 font-semibold flex items-center gap-0.5">
                    <Star size={10} className="fill-amber-400 text-amber-400" />
                    {place.rating.toFixed(1)}
                    {place.review_count ? <span className="text-gray-400 font-normal ml-0.5">({fmtNumber(place.review_count)})</span> : null}
                  </span>
                )}
                <button type="button" data-tid="results.place.add" onClick={e => { e.stopPropagation(); onSelect('places_to_see', place) }}
                  className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all ${isSelected ? 'bg-lime-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-lime-100 hover:text-lime-700'}`}>
                  {isSelected ? <><Check size={11}/> {t('plan.added')}</> : <><Plus size={11}/> {t('plan.add')}</>}
                </button>
              </div>
            </div>
            <h3 className="font-semibold text-gray-900 mb-1">{place.name}</h3>
            {(place.neighbourhood || place.address) && (
              <p className="text-xs text-gray-500 mb-1.5 flex items-center gap-1">
                <MapPin size={10} />{place.neighbourhood || place.address}
              </p>
            )}
            <p className="text-sm text-gray-600 mb-2 line-clamp-2">{place.description}</p>
            <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500 mb-2">
              {place.visit_duration_hours && <span className="flex items-center gap-1"><Clock size={10} />{t('places.approxHours', { h: place.visit_duration_hours })}</span>}
              {place.best_time_to_visit && <span className="flex items-center gap-1"><Info size={10} />{place.best_time_to_visit}</span>}
              {place.admission_fee_usd === 0
                ? <span className="text-green-600 font-medium">{t('places.freeEntry')}</span>
                : place.admission_fee_usd
                ? <span className="flex items-center gap-1"><DollarSign size={10} />~${place.admission_fee_usd}</span>
                : null}
            </div>
            {place.highlights?.length > 0 && (
              <div className="flex flex-wrap gap-1 mb-2">
                {place.highlights.map((h, j) => (
                  <span key={j} className="text-xs bg-gray-100 text-gray-600 px-2 py-0.5 rounded-full">{h}</span>
                ))}
              </div>
            )}
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 mt-1.5">
              {place.day_trip && (place.cross_border
                ? <span data-tid="results.place.daytrip.intl" className="inline-flex items-center gap-1 text-xs bg-violet-50 text-violet-700 border border-violet-200 rounded-full px-2 py-0.5 whitespace-nowrap">🌍 {t('tags.dayTripIntl')}</span>
                : <span data-tid="results.place.daytrip" className="inline-flex items-center gap-1 text-xs bg-sky-50 text-sky-700 border border-sky-200 rounded-full px-2 py-0.5 whitespace-nowrap">🧭 {t('tags.dayTrip')}</span>)}
              {place.city && <CityChip city={place.city} />}
              <DetailsButton tid="results.place.details" onClick={() => setDetail(place)} />
              {isHttpUrl(place.info_url) && (
                <a href={place.info_url} target="_blank" rel="noopener noreferrer"
                  onClick={e => e.stopPropagation()} data-tid="results.place.visit"
                  className="flex items-center gap-1 text-xs text-lime-600 hover:text-lime-700 font-medium">
                  <ExternalLink size={10} /> {t('detail.visitSite')}
                </a>
              )}
              <ItemVerifiedBadge item={place} kind="place" />
              {place.hidden_gem && <span className="text-xs bg-fuchsia-50 text-fuchsia-600 border border-fuchsia-200 rounded-full px-2 py-0.5">💎 {t('tags.hiddenGem')}</span>}
              {place.family_friendly && <span className="text-xs bg-blue-50 text-blue-600 border border-blue-200 rounded-full px-2 py-0.5">👨‍👩‍👧 {t('tags.family')}</span>}
              {place.accessibility_features?.length > 0 && <span className="text-xs bg-purple-50 text-purple-600 border border-purple-200 rounded-full px-2 py-0.5">♿ {t('tags.accessible')}</span>}
              {(() => {
                const cat = (place.category || '').toLowerCase()
                const isOutdoor = ['viewpoint', 'park/garden', 'natural wonder', 'market'].some(c => cat.includes(c))
                return (
                  <>
                    {isOutdoor && poorDays > 0 && <span className="text-xs bg-amber-50 text-amber-700 border border-amber-200 rounded-full px-2 py-0.5">⚠️ {t('tags.checkWeather')}</span>}
                    {isOutdoor && poorDays === 0 && weatherLoaded && <span className="text-xs bg-green-50 text-green-600 border border-green-200 rounded-full px-2 py-0.5">☀️ {t('tags.goodWeather')}</span>}
                  </>
                )
              })()}
            </div>
          </div>
        )
      })}
    </div>
  )
}

export function ShoppingSection({ data, selections, onSelect, destination }) {
  const { t } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  const keyOf = (x) => `${x.kind || ''}|${x.name}`
  const isShopSelected = (s) => (selections.shopping || []).some(x => keyOf(x) === keyOf(s))
  if (!data?.results?.length) return <div className="p-4 text-sm text-gray-500">{t('shopping.none')}</div>
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4 p-4">
      <ItemDetailModal open={!!detail} content={detail ? shopModalContent(detail, t, destination) : null}
        isSelected={!!detail && isShopSelected(detail)}
        onAddToPlan={() => { if (detail) onSelect('shopping', detail) }}
        onClose={() => setDetail(null)} />
      <MissingCitiesNote cities={data.missing_cities} className="md:col-span-2" />
      {data.results.map((item, i) => {
        const isSelected = isShopSelected(item)
        const buys = item.kind === 'item' ? item.where_to_buy : item.things_to_buy
        return (
          <div key={i}
            onClick={() => onSelect('shopping', item)}
            className={`border rounded-xl p-4 cursor-pointer transition-all min-w-0 ${isSelected ? 'border-rose-400 ring-2 ring-rose-300 bg-rose-50' : 'border-gray-200 hover:shadow-md'}`}
          >
            <ItemHero item={item} category="place" destination={item.city || destination} className="mb-3" />
            <div className="flex items-start justify-between gap-2 mb-2">
              <span className="flex flex-wrap items-center gap-1.5 min-w-0">
                <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-rose-100 text-rose-700">
                  {item.category || (item.kind === 'item' ? t('shopping.item') : t('shopping.spot'))}
                </span>
                {item.kind === 'item' && <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-700">{t('shopping.toBuy')}</span>}
              </span>
              <button type="button" data-tid="results.shop.add" onClick={e => { e.stopPropagation(); onSelect('shopping', item) }}
                className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all shrink-0 ${isSelected ? 'bg-rose-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-rose-100 hover:text-rose-700'}`}>
                {isSelected ? <><Check size={11}/> {t('plan.added')}</> : <><Plus size={11}/> {t('plan.add')}</>}
              </button>
            </div>
            <h3 className="font-semibold text-gray-900 mb-1">{item.name}</h3>
            {(item.neighbourhood || item.address) && (
              <p className="text-xs text-gray-500 mb-1.5 flex items-center gap-1">
                <MapPin size={10} />{item.neighbourhood || item.address}
              </p>
            )}
            {item.description && <p className="text-sm text-gray-600 mb-2 line-clamp-2">{item.description}</p>}
            <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500 mb-2">
              {item.price_note && <span className="flex items-center gap-1"><DollarSign size={10} />{item.price_note}</span>}
              {item.opening_hours && <span className="flex items-center gap-1"><Clock size={10} />{item.opening_hours}</span>}
              {item.best_time && <span className="flex items-center gap-1"><Info size={10} />{item.best_time}</span>}
            </div>
            {buys?.length > 0 && (
              <div className="mb-2">
                <p className="text-xs font-medium text-gray-500 mb-1">{item.kind === 'item' ? t('shopping.whereToBuy') : t('shopping.thingsToBuy')}</p>
                <div className="flex flex-wrap gap-1">
                  {buys.slice(0, 6).map((b, j) => (
                    <span key={j} className="text-xs bg-gray-100 text-gray-600 px-2 py-0.5 rounded-full">{b}</span>
                  ))}
                </div>
              </div>
            )}
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 mt-1.5">
              {item.city && <CityChip city={item.city} />}
              <DetailsButton tid="results.shop.details" onClick={() => setDetail(item)} />
              {isHttpUrl(item.info_url) && (
                <a href={item.info_url} target="_blank" rel="noopener noreferrer"
                  onClick={e => e.stopPropagation()} data-tid="results.shop.visit"
                  className="flex items-center gap-1 text-xs text-rose-600 hover:text-rose-700 font-medium">
                  <ExternalLink size={10} /> {t('detail.visitSite')}
                </a>
              )}
              {isHttpUrl(item.maps_url) && (
                <a href={item.maps_url} target="_blank" rel="noopener noreferrer"
                  onClick={e => e.stopPropagation()} data-tid="results.shop.maps"
                  className="flex items-center gap-1 text-xs text-rose-600 hover:text-rose-700 font-medium">
                  <MapPin size={10} /> {t('shopping.openInMaps')}
                </a>
              )}
              <ItemVerifiedBadge item={item} kind="place" />
              {item.local_impact && <span className="text-xs bg-green-50 text-green-700 border border-green-200 rounded-full px-2 py-0.5">🌱 {t('shopping.localImpact')}</span>}
              {item.hidden_gem && <span className="text-xs bg-fuchsia-50 text-fuchsia-600 border border-fuchsia-200 rounded-full px-2 py-0.5">💎 {t('tags.hiddenGem')}</span>}
              {item.family_friendly && <span className="text-xs bg-blue-50 text-blue-600 border border-blue-200 rounded-full px-2 py-0.5">👨‍👩‍👧 {t('tags.family')}</span>}
              {item.accessibility_features?.length > 0 && <span className="text-xs bg-purple-50 text-purple-600 border border-purple-200 rounded-full px-2 py-0.5">♿ {t('tags.accessible')}</span>}
            </div>
          </div>
        )
      })}
    </div>
  )
}

// Gastronomy (Discover tab): restaurants, local & international chains, fine
// dining, street-food stalls, street-food markets, must-try dishes, a
// conditional Michelin / world-renowned highlight, and food-delivery apps.
// Models the Places/Shopping card layout and the SimSection sub-block pattern;
// every eatery and market card carries the full pill set + +Add + View details,
// and per-item trust chips stay positive-only (verified items only).
function GastroPill({ children, tone = 'gray', tid }) {
  const tones = {
    gray: 'bg-gray-100 text-gray-600',
    orange: 'bg-orange-50 text-orange-700 border border-orange-200',
    amber: 'bg-amber-50 text-amber-700 border border-amber-200',
    green: 'bg-green-50 text-green-700 border border-green-200',
    red: 'bg-red-50 text-red-700 border border-red-200',
    violet: 'bg-violet-50 text-violet-700 border border-violet-200',
    fuchsia: 'bg-fuchsia-50 text-fuchsia-600 border border-fuchsia-200',
    sky: 'bg-sky-50 text-sky-700 border border-sky-200',
  }
  return <span data-tid={tid} className={`inline-flex items-center gap-1 text-xs rounded-full px-2 py-0.5 whitespace-nowrap ${tones[tone] || tones.gray}`}>{children}</span>
}

// low → green, medium → amber, high → red (honest qualitative band; never grams).
const LEVEL_TONE = { low: 'green', medium: 'amber', high: 'red' }

export function GastronomySection({ data, selections, onSelect, destination }) {
  const { t } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  const keyOf = (x) => `${x.kind || ''}|${x.name}`
  const isSelected = (g) => (selections.gastronomy || []).some(x => keyOf(x) === keyOf(g))
  // Normalise untrusted model list fields to arrays of strings at the data
  // boundary, so every card and the detail modal are safe (a bare-string
  // `dietary` used to crash the whole page via `.join`). See utils/toList.
  const normEatery = (g) => ({ ...g, dietary: asStringList(g.dietary), must_try: asStringList(g.must_try), highlights: asStringList(g.highlights) })
  const normMarket = (m) => ({ ...m, specialties: asStringList(m.specialties), highlights: asStringList(m.highlights) })
  const normDish = (d) => ({ ...d, dietary: asStringList(d.dietary) })
  const results = (Array.isArray(data?.results) ? data.results.filter(r => r && r.name) : []).map(normEatery)
  const markets = (Array.isArray(data?.street_food_markets) ? data.street_food_markets.filter(m => m && m.name) : []).map(normMarket)
  const dishes = (Array.isArray(data?.must_try_dishes) ? data.must_try_dishes.filter(d => d && d.name) : []).map(normDish)
  const apps = Array.isArray(data?.delivery_apps) ? data.delivery_apps.filter(a => a && a.name) : []
  const michelin = results.filter(r => r.michelin_stars || r.world_renowned)
  const regular = results.filter(r => !(r.michelin_stars || r.world_renowned))
  if (!results.length && !markets.length && !dishes.length && !apps.length) {
    return <div className="p-4 text-sm text-gray-500">{t('gastronomy.none')}</div>
  }

  const EateryCard = (g, i) => {
    const sel = isSelected(g)
    const price = g.price_tier || g.price_note
    return (
      <div key={keyOf(g) + i}
        onClick={() => onSelect('gastronomy', g)}
        className={`border rounded-xl p-4 cursor-pointer transition-all min-w-0 ${sel ? 'border-orange-400 ring-2 ring-orange-300 bg-orange-50' : 'border-gray-200 hover:shadow-md'}`}
      >
        <ItemHero item={g} category="place" destination={g.city || destination} className="mb-3" />
        <div className="flex items-start justify-between gap-2 mb-2">
          <span className="flex flex-wrap items-center gap-1.5 min-w-0">
            <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-orange-100 text-orange-700">
              {g.kind ? t(`gastronomy.kind.${g.kind}`, { defaultValue: g.kind.replace(/_/g, ' ') }) : t('gastronomy.eatery')}
            </span>
          </span>
          <div className="flex items-center gap-2">
            {g.rating != null && (
              <span className="text-xs text-amber-600 font-semibold flex items-center gap-0.5">
                <Star size={10} className="fill-amber-400 text-amber-400" />
                {Number(g.rating).toFixed(1)}
                {g.review_count ? <span className="text-gray-400 font-normal ml-0.5">({fmtNumber(g.review_count)})</span> : null}
              </span>
            )}
            <button type="button" data-tid="results.gastronomy.add" onClick={e => { e.stopPropagation(); onSelect('gastronomy', g) }}
              className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all shrink-0 ${sel ? 'bg-orange-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-orange-100 hover:text-orange-700'}`}>
              {sel ? <><Check size={11}/> {t('plan.added')}</> : <><Plus size={11}/> {t('plan.add')}</>}
            </button>
          </div>
        </div>
        <h3 className="font-semibold text-gray-900 mb-1">{g.name}</h3>
        {(g.neighbourhood || g.address) && (
          <p className="text-xs text-gray-500 mb-1.5 flex items-center gap-1"><MapPin size={10} />{g.neighbourhood || g.address}</p>
        )}
        {g.description && <p className="text-sm text-gray-600 mb-2 line-clamp-2">{g.description}</p>}
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5 mb-2">
          {g.cuisine && <GastroPill tone="orange"><Utensils size={10} />{g.cuisine}</GastroPill>}
          {price && <GastroPill tone="gray"><DollarSign size={10} />{price}</GastroPill>}
          {g.dietary?.length > 0 && <GastroPill tone="green"><Leaf size={10} />{g.dietary.join(' · ')}</GastroPill>}
          {g.calorie_level && <GastroPill tone={LEVEL_TONE[g.calorie_level] || 'gray'}><span aria-hidden="true">🔥</span> {t('gastronomy.calories')}: {g.calorie_level}</GastroPill>}
          {g.carbon_level && <GastroPill tone={LEVEL_TONE[g.carbon_level] || 'gray'}><span aria-hidden="true">🌱</span> {t('gastronomy.carbon')}: {g.carbon_level}</GastroPill>}
          {g.michelin_stars ? <GastroPill tone="red"><span aria-hidden="true">{'★'.repeat(g.michelin_stars)}</span> {t('gastronomy.michelin')}</GastroPill>
            : g.world_renowned ? <GastroPill tone="amber"><span aria-hidden="true">🌟</span> {t('gastronomy.worldRenowned')}</GastroPill> : null}
          {g.exotic && <GastroPill tone="violet"><span aria-hidden="true">🦑</span> {t('gastronomy.exotic')}</GastroPill>}
          {g.hidden_gem && <GastroPill tone="fuchsia"><span aria-hidden="true">💎</span> {t('tags.hiddenGem')}</GastroPill>}
        </div>
        {g.must_try?.length > 0 && (
          <div className="mb-2">
            <p className="text-xs font-medium text-gray-500 mb-1">{t('gastronomy.mustTry')}</p>
            <div className="flex flex-wrap gap-1">
              {g.must_try.slice(0, 6).map((d, j) => (
                <span key={j} className="text-xs bg-amber-50 text-amber-700 border border-amber-200 px-2 py-0.5 rounded-full">{d}</span>
              ))}
            </div>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 mt-1.5">
          {g.city && <CityChip city={g.city} />}
          <DetailsButton tid="results.gastronomy.details" onClick={() => setDetail(g)} />
          {isHttpUrl(g.info_url) && (
            <a href={g.info_url} target="_blank" rel="noopener noreferrer"
              onClick={e => e.stopPropagation()} data-tid="results.gastronomy.visit"
              className="flex items-center gap-1 text-xs text-orange-600 hover:text-orange-700 font-medium">
              <ExternalLink size={10} /> {t('detail.visitSite')}
            </a>
          )}
          {isHttpUrl(g.maps_url) && (
            <a href={g.maps_url} target="_blank" rel="noopener noreferrer"
              onClick={e => e.stopPropagation()} data-tid="results.gastronomy.maps"
              className="flex items-center gap-1 text-xs text-orange-600 hover:text-orange-700 font-medium">
              <MapPin size={10} /> {t('gastronomy.openInMaps')}
            </a>
          )}
          {isHttpUrl(g.reservation_url) && (
            <a href={g.reservation_url} target="_blank" rel="noopener noreferrer"
              onClick={e => e.stopPropagation()} data-tid="results.gastronomy.reserve"
              className="flex items-center gap-1 text-xs text-orange-600 hover:text-orange-700 font-medium">
              <ExternalLink size={10} /> {t('gastronomy.reserve')}
            </a>
          )}
          <ItemVerifiedBadge item={g} kind="place" />
        </div>
      </div>
    )
  }

  const MarketCard = (m, i) => {
    const sel = isSelected(m)
    return (
      <div key={keyOf(m) + i}
        onClick={() => onSelect('gastronomy', m)}
        className={`border rounded-xl p-4 cursor-pointer transition-all min-w-0 ${sel ? 'border-orange-400 ring-2 ring-orange-300 bg-orange-50' : 'border-gray-200 hover:shadow-md'}`}
      >
        <ItemHero item={m} category="place" destination={m.city || destination} className="mb-3" />
        <div className="flex items-start justify-between gap-2 mb-2">
          <span className="px-2 py-0.5 rounded-full text-xs font-medium bg-orange-100 text-orange-700">{t('gastronomy.market')}</span>
          <button type="button" data-tid="results.gastronomy.add" onClick={e => { e.stopPropagation(); onSelect('gastronomy', m) }}
            className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all shrink-0 ${sel ? 'bg-orange-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-orange-100 hover:text-orange-700'}`}>
            {sel ? <><Check size={11}/> {t('plan.added')}</> : <><Plus size={11}/> {t('plan.add')}</>}
          </button>
        </div>
        <h3 className="font-semibold text-gray-900 mb-1">{m.name}</h3>
        {(m.location || m.address) && (
          <p className="text-xs text-gray-500 mb-1.5 flex items-center gap-1"><MapPin size={10} />{m.location || m.address}</p>
        )}
        {m.description && <p className="text-sm text-gray-600 mb-2 line-clamp-2">{m.description}</p>}
        <div className="flex flex-wrap items-center gap-3 text-xs text-gray-500 mb-2">
          {m.hours && <span className="flex items-center gap-1"><Clock size={10} />{m.hours}</span>}
        </div>
        {m.specialties?.length > 0 && (
          <div className="mb-2">
            <p className="text-xs font-medium text-gray-500 mb-1">{t('gastronomy.specialties')}</p>
            <div className="flex flex-wrap gap-1">
              {m.specialties.slice(0, 8).map((s, j) => (
                <span key={j} className="text-xs bg-gray-100 text-gray-600 px-2 py-0.5 rounded-full">{s}</span>
              ))}
            </div>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 mt-1.5">
          {m.city && <CityChip city={m.city} />}
          <DetailsButton tid="results.gastronomy.details" onClick={() => setDetail(m)} />
          {isHttpUrl(m.info_url) && (
            <a href={m.info_url} target="_blank" rel="noopener noreferrer"
              onClick={e => e.stopPropagation()} data-tid="results.gastronomy.visit"
              className="flex items-center gap-1 text-xs text-orange-600 hover:text-orange-700 font-medium">
              <ExternalLink size={10} /> {t('detail.visitSite')}
            </a>
          )}
          {isHttpUrl(m.maps_url) && (
            <a href={m.maps_url} target="_blank" rel="noopener noreferrer"
              onClick={e => e.stopPropagation()} data-tid="results.gastronomy.maps"
              className="flex items-center gap-1 text-xs text-orange-600 hover:text-orange-700 font-medium">
              <MapPin size={10} /> {t('gastronomy.openInMaps')}
            </a>
          )}
          <ItemVerifiedBadge item={m} kind="place" />
        </div>
      </div>
    )
  }

  const SubHeading = ({ icon: Icon, children }) => (
    <h3 className="flex items-center gap-1.5 text-sm font-semibold text-gray-700 mb-3">
      {Icon && <Icon size={14} className="text-orange-500" />}{children}
    </h3>
  )

  return (
    <div className="p-4 space-y-6">
      <ItemDetailModal open={!!detail} content={detail ? gastronomyModalContent(detail, t, destination) : null}
        isSelected={!!detail && isSelected(detail)}
        onAddToPlan={() => { if (detail) onSelect('gastronomy', detail) }}
        onClose={() => setDetail(null)} />

      <MissingCitiesNote cities={data.missing_cities} />

      {michelin.length > 0 && (
        <div data-tid="results.gastronomy.michelin">
          <SubHeading icon={Star}>{t('gastronomy.michelinTitle')}</SubHeading>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">{michelin.map(EateryCard)}</div>
        </div>
      )}

      {regular.length > 0 && (
        <div data-tid="results.gastronomy.eateries">
          {michelin.length > 0 && <SubHeading icon={Utensils}>{t('gastronomy.eateries')}</SubHeading>}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">{regular.map(EateryCard)}</div>
        </div>
      )}

      {markets.length > 0 && (
        <div data-tid="results.gastronomy.markets">
          <SubHeading icon={MapIcon}>{t('gastronomy.markets')}</SubHeading>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">{markets.map(MarketCard)}</div>
        </div>
      )}

      {dishes.length > 0 && (
        <div data-tid="results.gastronomy.dishes">
          <SubHeading icon={Utensils}>{t('gastronomy.dishes')}</SubHeading>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {dishes.map((d, i) => (
              <div key={(d.name || '') + i} className="border border-gray-200 rounded-xl p-3 min-w-0">
                <div className="flex items-start justify-between gap-2 mb-1">
                  <h4 className="font-semibold text-gray-900 text-sm">{d.name}</h4>
                  {d.exotic && <GastroPill tone="violet">🦑 {t('gastronomy.exotic')}</GastroPill>}
                </div>
                {d.description && <p className="text-sm text-gray-600 mb-2 line-clamp-3">{d.description}</p>}
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
                  {d.where_to_try && <GastroPill tone="sky"><MapPin size={10} />{t('gastronomy.whereToTry')}: {d.where_to_try}</GastroPill>}
                  {d.dietary?.length > 0 && <GastroPill tone="green"><Leaf size={10} />{d.dietary.join(' · ')}</GastroPill>}
                  {d.calorie_level && <GastroPill tone={LEVEL_TONE[d.calorie_level] || 'gray'}>🔥 {t('gastronomy.calories')}: {d.calorie_level}</GastroPill>}
                  {d.carbon_level && <GastroPill tone={LEVEL_TONE[d.carbon_level] || 'gray'}>🌱 {t('gastronomy.carbon')}: {d.carbon_level}</GastroPill>}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {apps.length > 0 && (
        <div data-tid="results.gastronomy.delivery">
          <SubHeading icon={Smartphone}>{t('gastronomy.deliveryApps')}</SubHeading>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {apps.map((a, i) => {
              const links = [
                { url: a.website_url, label: t('gastronomy.appWebsite'), icon: Globe },
                { url: a.android_url, label: t('gastronomy.appAndroid'), icon: Smartphone },
                { url: a.ios_url, label: t('gastronomy.appIos'), icon: Smartphone },
                { url: a.info_url, label: t('gastronomy.appInfo'), icon: Info },
              ].filter(l => isHttpUrl(l.url))
              return (
                <div key={(a.name || '') + i} data-tid="results.gastronomy.delivery-app" className="border border-gray-200 rounded-xl p-3 min-w-0">
                  <div className="flex items-center gap-1.5 mb-1">
                    <Smartphone size={13} className="text-orange-500 shrink-0" />
                    <h4 className="font-semibold text-gray-900 text-sm">{a.name}</h4>
                  </div>
                  {a.description && <p className="text-sm text-gray-600 mb-1">{a.description}</p>}
                  {a.coverage_note && <p className="text-xs text-gray-500 mb-2">{a.coverage_note}</p>}
                  {links.length > 0 && (
                    <div className="flex flex-wrap gap-2">
                      {links.map((l, j) => {
                        const LI = l.icon
                        return (
                          <a key={j} href={l.url} target="_blank" rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-xs text-orange-600 hover:text-orange-800 font-medium border border-orange-200 rounded-full px-2 py-0.5">
                            <LI size={10} /> {l.label}
                          </a>
                        )
                      })}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}

// ─── Activity Filter Modal ───────────────────────────────────────────────────

const ACTIVITY_INTERESTS = INTEREST_IDS.map(id => ({ id }))

function ActivityFilterModal({ isOpen, onClose, onApply, currentResults, isLoading, searchData }) {
  const { t } = useTranslation('results')
  const [selectedInterests, setSelectedInterests] = useState([])
  const [maxPrice, setMaxPrice] = useState(null)
  const [availFrom, setAvailFrom] = useState(searchData?.departure_date || '')
  const [availTo, setAvailTo] = useState(searchData?.return_date || '')
  const [minRating, setMinRating] = useState(null)

  const prices = (currentResults?.results || []).map(a => a.price_usd).filter(Boolean)
  const priceCeil = prices.length ? Math.ceil(Math.max(...prices) * 1.5 / 10) * 10 : 500
  const priceFloor = 0
  const effectiveMaxPrice = maxPrice ?? priceCeil

  const defaultFrom = searchData?.departure_date || ''
  const defaultTo = searchData?.return_date || ''

  const toggleInterest = (id) =>
    setSelectedInterests(prev => prev.includes(id) ? prev.filter(i => i !== id) : [...prev, id])

  const handleApply = () => {
    const filters = {}
    if (selectedInterests.length > 0) filters.filter_interests = selectedInterests
    if (maxPrice !== null) filters.max_price_usd = maxPrice
    if (availFrom) filters.available_from = availFrom
    if (availTo) filters.available_to = availTo
    if (minRating !== null) filters.min_rating = minRating
    onApply(filters)
  }

  const handleReset = () => {
    setSelectedInterests([])
    setMaxPrice(null)
    setAvailFrom(searchData?.departure_date || '')
    setAvailTo(searchData?.return_date || '')
    setMinRating(null)
    onApply({})
  }

  const hasFilters = selectedInterests.length > 0 || maxPrice !== null || availFrom || availTo || minRating !== null
  const activeCount = (selectedInterests.length > 0 ? 1 : 0) + (maxPrice !== null ? 1 : 0) + (availFrom || availTo ? 1 : 0) + (minRating !== null ? 1 : 0)

  const sliderThumb = '[&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-4 [&::-webkit-slider-thumb]:h-4 [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-emerald-500 [&::-webkit-slider-thumb]:cursor-pointer [&::-webkit-slider-thumb]:shadow-md [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-white'

  const ratingOptions = [
    { value: null, label: t('filter.any') },
    { value: 3, label: '3+' },
    { value: 3.5, label: '3.5+' },
    { value: 4, label: '4+' },
    { value: 4.5, label: '4.5+' },
  ]

  const inputClass = "w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-emerald-400 text-sm bg-white"

  return (
    <div className={`fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm${!isOpen ? ' hidden' : ''}`} onClick={onClose}>
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md mx-4 overflow-hidden animate-in" onClick={e => e.stopPropagation()}>
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100 bg-gradient-to-r from-emerald-50 to-white">
          <h3 className="font-bold text-lg text-gray-800 flex items-center gap-2">
            <SlidersHorizontal size={18} className="text-emerald-500" /> {t('activities.filterTitle')}
          </h3>
          <button onClick={onClose} data-tid="results.activity-filter.close" aria-label={t('common.close')} className="text-gray-400 hover:text-gray-600 transition-colors"><X size={18} /></button>
        </div>

        <div className="px-6 py-5 space-y-6 max-h-[65vh] overflow-y-auto">
          {/* Interests */}
          <div>
            <label className="block text-sm font-semibold text-gray-700 mb-2">{t('activities.interests')}</label>
            <div className="flex flex-wrap gap-2">
              {ACTIVITY_INTERESTS.map(({ id }) => (
                <button key={id} type="button" data-tid="results.activity-filter.interest" onClick={() => toggleInterest(id)}
                  className={`px-3 py-1.5 rounded-full text-sm font-medium border-2 transition-all ${selectedInterests.includes(id) ? 'bg-emerald-500 border-emerald-500 text-white shadow-sm' : 'bg-white border-gray-200 text-gray-600 hover:border-emerald-300 hover:text-emerald-600'}`}>
                  {t(`interests.${id}`)}
                </button>
              ))}
            </div>
          </div>

          {/* Max Price */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <label className="text-sm font-semibold text-gray-700">{t('activities.maxCost')}</label>
              <span className="text-sm font-bold text-emerald-600">{maxPrice !== null ? `$${fmtNumber(effectiveMaxPrice)}` : t('filter.any')}</span>
            </div>
            <input
              type="range" data-tid="results.activity-filter.max-price"
              min={priceFloor} max={priceCeil} step={5}
              value={effectiveMaxPrice}
              onChange={e => { const v = Number(e.target.value); setMaxPrice(v >= priceCeil ? null : v) }}
              className={`w-full h-2 bg-gray-200 rounded-full appearance-none cursor-pointer accent-emerald-500 ${sliderThumb}`}
            />
            <div className="flex justify-between text-xs text-gray-400 mt-1">
              <span>$0</span>
              <span>${fmtNumber(priceCeil)}</span>
            </div>
          </div>

          {/* Availability Dates */}
          <div>
            <label className="block text-sm font-semibold text-gray-700 mb-2 flex items-center gap-1.5"><Calendar size={14} /> {t('activities.availability')}</label>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-gray-500 mb-1">{t('filter.from')}</label>
                <input type="date" data-tid="results.activity-filter.from" value={availFrom || defaultFrom}
                  onChange={e => setAvailFrom(e.target.value)}
                  className={inputClass} />
              </div>
              <div>
                <label className="block text-xs text-gray-500 mb-1">{t('filter.to')}</label>
                <input type="date" data-tid="results.activity-filter.to" value={availTo || defaultTo} min={availFrom || defaultFrom}
                  onChange={e => setAvailTo(e.target.value)}
                  className={inputClass} />
              </div>
            </div>
          </div>

          {/* Star Rating */}
          <div>
            <label className="block text-sm font-semibold text-gray-700 mb-2 flex items-center gap-1.5"><Star size={14} className="text-yellow-400 fill-yellow-400" /> {t('activities.minRating')}</label>
            <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
              {ratingOptions.map(opt => (
                <button key={String(opt.value)} type="button" data-tid="results.activity-filter.rating" onClick={() => setMinRating(opt.value)}
                  className={`px-3 py-2 rounded-lg text-sm font-medium border-2 transition-all ${minRating === opt.value ? 'bg-emerald-500 border-emerald-500 text-white shadow-sm' : 'bg-white border-gray-200 text-gray-600 hover:border-emerald-300 hover:text-emerald-600'}`}>
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-gray-100 bg-gray-50 flex items-center justify-between">
          <button onClick={handleReset} disabled={!hasFilters} data-tid="results.filter.clear"
            className={`text-sm font-medium transition-colors ${hasFilters ? 'text-gray-600 hover:text-red-600' : 'text-gray-300 cursor-default'}`}>
            {t('filter.clearAll')}
          </button>
          <button onClick={handleApply} disabled={isLoading} data-tid="results.filter.apply"
            className="flex items-center gap-2 px-5 py-2.5 bg-emerald-500 text-white text-sm font-semibold rounded-xl hover:bg-emerald-600 disabled:opacity-60 transition-all shadow-md">
            {isLoading ? <><Loader2 size={14} className="animate-spin" /> {t('filter.searching')}</> : <><SlidersHorizontal size={14} /> {t('filter.apply')}{activeCount > 0 ? ` (${activeCount})` : ''}</>}
          </button>
        </div>
      </div>
    </div>
  )
}

const EVENT_CATEGORY_STYLE = {
  festival:   { emoji: '🎉', chip: 'bg-fuchsia-100 text-fuchsia-700' },
  music:      { emoji: '🎵', chip: 'bg-purple-100 text-purple-700' },
  exhibition: { emoji: '🖼️', chip: 'bg-sky-100 text-sky-700' },
  sports:     { emoji: '🏟️', chip: 'bg-emerald-100 text-emerald-700' },
  market:     { emoji: '🛍️', chip: 'bg-orange-100 text-orange-700' },
  seasonal:   { emoji: '🌸', chip: 'bg-pink-100 text-pink-700' },
  holiday:    { emoji: '📅', chip: 'bg-amber-100 text-amber-700' },
  other:      { emoji: '✨', chip: 'bg-gray-100 text-gray-700' },
}

function formatEventDates(start, end) {
  if (!start) return null
  const opts = { month: 'short', day: 'numeric' }
  try {
    const s = fmtDate(new Date(`${start}T00:00:00`), opts)
    if (!end || end === start) return s
    const e = fmtDate(new Date(`${end}T00:00:00`), opts)
    return `${s} – ${e}`
  } catch {
    return start
  }
}

export function EventsSection({ data, selections, onSelect, destination }) {
  const { t } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  const isSelected = (ev) => (selections?.events || []).some(e => e.name === ev.name)
  if (data?.error) return <div className="p-4 text-sm text-gray-500">{t('events.error')}</div>
  if (!data?.results?.length) return (
    <div className="p-4 space-y-4">
      <HolidayNotice holidays={data?.public_holidays} />
      <div className="text-sm text-gray-500">{t('events.none')}</div>
    </div>
  )
  const highlights = data.results.filter(e => e.impact !== 'consider')
  const disruptions = data.results.filter(e => e.impact === 'consider')
  return (
    <div className="p-4 space-y-4">
      <ItemDetailModal open={!!detail} content={detail ? eventModalContent(detail, t, destination) : null}
        isSelected={!!detail && isSelected(detail)}
        onAddToPlan={() => { if (detail) onSelect?.('events', detail) }}
        onClose={() => setDetail(null)} />
      <MissingCitiesNote cities={data.missing_cities} />
      <HolidayNotice holidays={data.public_holidays} />
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {highlights.map((ev, i) => {
          const style = EVENT_CATEGORY_STYLE[ev.category] || EVENT_CATEGORY_STYLE.other
          const dates = formatEventDates(ev.start_date, ev.end_date)
          const added = isSelected(ev)
          const src = eventSource(ev, destination)
          return (
            <div key={i}
              onClick={() => onSelect?.('events', ev)}
              className={`border rounded-xl p-4 transition-all cursor-pointer min-w-0 ${added ? 'border-fuchsia-400 ring-2 ring-fuchsia-300 bg-fuchsia-50' : 'border-gray-200 hover:shadow-md'}`}>
              <ItemHero item={ev} category="event" destination={ev.city || destination} className="mb-3" />
              <div className="flex items-start justify-between gap-2 mb-2">
                <span className="flex flex-wrap items-center gap-1.5 min-w-0">
                  <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${style.chip}`}>{style.emoji} {ev.category}</span>
                </span>
                <div className="flex items-center gap-2 shrink-0">
                  {dates && (
                    <span className="text-xs font-semibold text-fuchsia-600 flex items-center gap-1">
                      <Calendar size={10} />{dates}
                      {ev.date_certainty === 'typical_season' && <span className="text-gray-400 font-normal" title={t('events.typicalSeason')}>~</span>}
                    </span>
                  )}
                  {onSelect && (
                    <button type="button" data-tid="results.event.add" onClick={e => { e.stopPropagation(); onSelect('events', ev) }}
                      className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all ${added ? 'bg-fuchsia-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-fuchsia-100 hover:text-fuchsia-700'}`}>
                      {added ? <><Check size={11}/> {t('plan.added')}</> : <><Plus size={11}/> {t('plan.add')}</>}
                    </button>
                  )}
                </div>
              </div>
              <h3 className="font-semibold text-gray-900 mb-1">{ev.name}</h3>
              <p className="text-sm text-gray-600 mb-2 line-clamp-3">{ev.description}</p>
              <div className="flex flex-wrap items-center gap-2 text-xs text-gray-500">
                {ev.city && <CityChip city={ev.city} />}
                {ev.location && <span className="flex items-center gap-1"><MapPin size={10} />{ev.location}</span>}
                {ev.price && <span className="flex items-center gap-1"><DollarSign size={10} />{ev.price}</span>}
                {(ev.interest_match || []).map(m => (
                  <span key={m} className="px-1.5 py-0.5 rounded bg-teal-50 text-teal-600 border border-teal-100">{INTEREST_LABELS[m] || m}</span>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 mt-2">
                <DetailsButton tid="results.event.details" onClick={() => setDetail(ev)} />
                <ItemVerifiedBadge item={ev} kind="event" />
                <a href={src.url} target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()} data-tid="results.event.book"
                  className="flex items-center gap-1 text-xs text-fuchsia-600 hover:text-fuchsia-800 font-medium">
                  <ExternalLink size={10} /> {t(src.labelKey)}
                </a>
              </div>
            </div>
          )
        })}
      </div>
      {disruptions.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-semibold text-amber-700 uppercase tracking-wide">{t('events.planAround')}</p>
          {disruptions.map((ev, i) => {
            const src = eventSource(ev, destination)
            return (
            <div key={i} className="flex items-start gap-2.5 bg-amber-50 border border-amber-200 rounded-xl p-3">
              <AlertTriangle size={14} className="text-amber-500 mt-0.5 shrink-0" />
              <div className="min-w-0">
                <p className="text-sm font-semibold text-amber-900">
                  {ev.name}
                  {formatEventDates(ev.start_date, ev.end_date) && <span className="ml-2 text-xs font-medium text-amber-600">{formatEventDates(ev.start_date, ev.end_date)}</span>}
                </p>
                <p className="text-xs text-amber-800">{ev.description}</p>
                <a href={src.url} target="_blank" rel="noopener noreferrer" data-tid="results.event.disruption-source"
                  className="inline-flex items-center gap-1 text-xs text-amber-700 hover:text-amber-900 font-medium mt-1">
                  <ExternalLink size={9} /> {t(src.labelKey)}
                </a>
              </div>
            </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

export function VisaSection({ data }) {
  const { t } = useTranslation('results')
  const req = data?.requirement
  const vacc = data?.vaccinations
  const customs = data?.customs
  if (!req && !vacc && !customs) return <div className="p-4 text-sm text-gray-500">{t('visa.unavailable')}</div>
  const typeColors = { 'visa-free':'bg-green-100 text-green-800 border-green-200','visa-on-arrival':'bg-blue-100 text-blue-800 border-blue-200','e-visa':'bg-yellow-100 text-yellow-800 border-yellow-200','visa-required':'bg-red-100 text-red-800 border-red-200' }
  return (
    <div className="p-4 space-y-5">
      <VerificationConflictBanner verification={data?.verification} />
      <VisaOfficial entries={data?.official_entry} />
      {/* Visa Requirements */}
      {req && (
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <span className={`px-4 py-1.5 rounded-full text-sm font-bold border ${typeColors[req.visa_type] || 'bg-gray-100 text-gray-700 border-gray-200'}`}>{req.visa_type?.replace(/-/g,' ').toUpperCase() || 'UNKNOWN'}</span>
            {req.confidence && <span className="text-xs text-gray-500">{t('visa.confidence', { level: enumLabel('level', req.confidence) })}</span>}
          </div>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
            {req.max_stay_days && <div className="bg-gray-50 rounded-lg p-3"><p className="text-xs text-gray-500 mb-1">{t('visa.maxStay')}</p><p className="font-semibold">{t('visa.days', { count: req.max_stay_days })}</p></div>}
            {req.processing_time && <div className="bg-gray-50 rounded-lg p-3"><p className="text-xs text-gray-500 mb-1">{t('visa.processing')}</p><p className="font-semibold text-sm">{req.processing_time}</p></div>}
            {req.fee_usd != null && <div className="bg-gray-50 rounded-lg p-3"><p className="text-xs text-gray-500 mb-1">{t('visa.fee')}</p><p className="font-semibold">{req.fee_usd === 0 ? t('visa.free') : `$${req.fee_usd}`}</p></div>}
          </div>
          {req.requirements?.length > 0 && <ul className="space-y-1">{req.requirements.map((r,i) => <li key={i} className="flex items-start gap-2 text-sm text-gray-600"><CheckCircle2 size={13} className="text-green-500 mt-0.5 shrink-0" />{r}</li>)}</ul>}
          {req.notes && <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 text-sm text-blue-800"><Info size={13} className="inline mr-1.5" />{req.notes}</div>}
          {req.official_url && <a href={req.official_url} target="_blank" rel="noopener noreferrer" data-tid="results.visa.official" className="flex items-center gap-1.5 text-sm text-orange-600 hover:text-orange-800 font-medium"><ExternalLink size={13} /> {t('visa.officialSource')}</a>}
        </div>
      )}

      {/* Vaccinations */}
      {vacc && (
        <div className="border-t border-gray-200 pt-4 space-y-3">
          <h3 className="text-sm font-bold text-gray-800 flex items-center gap-1.5"><AlertTriangle size={14} className="text-amber-500" /> {t('visa.vaccination')}</h3>
          {vacc.required?.length > 0 && (
            <div>
              <p className="text-xs font-semibold text-red-600 uppercase tracking-wide mb-1">{t('visa.required')}</p>
              <ul className="space-y-1">{vacc.required.map((v,i) => <li key={i} className="flex items-start gap-2 text-sm text-gray-700"><AlertCircle size={12} className="text-red-500 mt-0.5 shrink-0" />{v}</li>)}</ul>
            </div>
          )}
          {vacc.recommended?.length > 0 && (
            <div>
              <p className="text-xs font-semibold text-amber-600 uppercase tracking-wide mb-1">{t('visa.recommended')}</p>
              <ul className="space-y-1">{vacc.recommended.map((v,i) => <li key={i} className="flex items-start gap-2 text-sm text-gray-700"><CheckCircle2 size={12} className="text-amber-500 mt-0.5 shrink-0" />{v}</li>)}</ul>
            </div>
          )}
          {vacc.covid_status && <div className="bg-green-50 border border-green-200 rounded-lg p-2.5 text-sm text-green-800"><Info size={12} className="inline mr-1" />{vacc.covid_status}</div>}
          {vacc.notes && <p className="text-xs text-gray-500">{vacc.notes}</p>}
          {vacc.source_url && <a href={vacc.source_url} target="_blank" rel="noopener noreferrer" data-tid="results.visa.health-source" className="flex items-center gap-1 text-xs text-teal-600 hover:text-teal-800 font-medium"><ExternalLink size={10} /> {t('visa.healthSource')}</a>}
        </div>
      )}

      {/* Customs */}
      {customs && (
        <div className="border-t border-gray-200 pt-4 space-y-3">
          <h3 className="text-sm font-bold text-gray-800 flex items-center gap-1.5"><Shield size={14} className="text-orange-500" /> {t('visa.customs')}</h3>
          {customs.duty_free_allowances && (
            <div>
              <p className="text-xs font-semibold text-gray-600 uppercase tracking-wide mb-1">{t('visa.dutyFree')}</p>
              <div className="grid grid-cols-2 gap-2">
                {Object.entries(customs.duty_free_allowances).map(([k,v]) => (
                  <div key={k} className="bg-gray-50 rounded-lg p-2.5">
                    <p className="text-xs text-gray-500 capitalize">{k.replace(/_/g, ' ')}</p>
                    <p className="text-sm font-medium text-gray-800">{v}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
          {customs.prohibited_items?.length > 0 && (
            <div>
              <p className="text-xs font-semibold text-red-600 uppercase tracking-wide mb-1">{t('visa.prohibited')}</p>
              <div className="flex flex-wrap gap-1.5">{customs.prohibited_items.map((item,i) => <span key={i} className="px-2 py-1 bg-red-50 border border-red-200 rounded-full text-xs text-red-700">{item}</span>)}</div>
            </div>
          )}
          {customs.declaration_required?.length > 0 && (
            <div>
              <p className="text-xs font-semibold text-amber-600 uppercase tracking-wide mb-1">{t('visa.mustDeclare')}</p>
              <ul className="space-y-1">{customs.declaration_required.map((d,i) => <li key={i} className="flex items-start gap-2 text-sm text-gray-600"><AlertTriangle size={12} className="text-amber-500 mt-0.5 shrink-0" />{d}</li>)}</ul>
            </div>
          )}
          {customs.notes && <div className="bg-amber-50 border border-amber-200 rounded-lg p-2.5 text-sm text-amber-800"><Info size={12} className="inline mr-1" />{customs.notes}</div>}
          {customs.source_url && <a href={customs.source_url} target="_blank" rel="noopener noreferrer" data-tid="results.visa.customs-source" className="flex items-center gap-1 text-xs text-teal-600 hover:text-teal-800 font-medium"><ExternalLink size={10} /> {t('visa.customsSource')}</a>}
        </div>
      )}
    </div>
  )
}

// SIM v2: informational location-tag chips (where a connectivity option
// applies). These are NOT trust/verification badges — just neutral place
// labels, so they use a calm slate pill distinct from any verified styling.
function LocationTags({ locations }) {
  const list = (Array.isArray(locations) ? locations : []).filter(l => typeof l === 'string' && l.trim())
  if (!list.length) return null
  return (
    <div className="flex flex-wrap gap-1 mt-1" data-tid="results.sim.location-tags">
      {list.map((loc, i) => (
        <span key={i} className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-full bg-slate-100 text-slate-600 border border-slate-200 text-[10px] font-medium whitespace-nowrap">
          <MapPin size={9} className="shrink-0" /> {loc}
        </span>
      ))}
    </div>
  )
}

// SIM v2.1 — reuse the EXISTING `getting_around` selection for the portable-WiFi
// cards and the Starlink card (never `selections.sim`, which is a single value).
// Each card maps to a TransportOption-shaped payload. The mapping MUST match
// Android so a plan saved on one client loads on the other.
function portableWifiPayload(item) {
  return {
    name: item.name,
    type: 'pocket_wifi',
    scope: 'portable_wifi',
    price_info: item.price_info ?? null,
    tips: item.tips ?? null,
    booking_url: item.booking_url ?? null,
  }
}

function starlinkPayload(data) {
  const service = (data?.service || '').trim()
  return {
    name: `Starlink Satellite Internet${service ? ` (${service})` : ''}`,
    type: 'satellite_internet',
    scope: 'starlink',
    price_info: null,
    tips: data?.notes ?? null,
    booking_url: null,
  }
}

// Sources row shared by both SIM v2 cards — mirrors the transfer Sources row.
// Feature-detected and absent-safe: only real http(s) links render.
function SimSourcesRow({ sources, tid, linkTid }) {
  const { t } = useTranslation('results')
  const clean = Array.isArray(sources)
    ? sources.filter(s => /^https?:\/\//i.test(s?.url || ''))
    : []
  if (!clean.length) return null
  return (
    <div className="mt-2" data-tid={tid}>
      <span className="text-[11px] font-semibold uppercase tracking-wide text-gray-400">{t('sim.sources')}</span>
      <ul className="mt-0.5 space-y-0.5">
        {clean.map((s, si) => (
          <li key={si}>
            <a data-tid={linkTid} href={s.url} target="_blank" rel="noopener noreferrer"
              className="inline-flex items-start gap-1 text-xs text-pink-600 hover:text-pink-800 font-medium break-words">
              <ExternalLink size={10} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span className="break-words">{s.publisher || s.title || s.url}{s.as_of ? ` · ${s.as_of}` : ''}</span>
            </a>
          </li>
        ))}
      </ul>
    </div>
  )
}

function PortableWifiBlock({ data, selections, onSelect }) {
  const { t } = useTranslation('results')
  const items = (data?.items || []).filter(it => it && it.name)
  if (!data || data.available === false || !items.length) return null
  const selectedTransport = selections?.getting_around || []
  return (
    <div className="pt-1" data-tid="results.sim.portable-wifi">
      <h3 className="text-sm font-bold text-gray-800 flex items-center gap-1.5 mb-3"><Router size={15} className="text-pink-500 shrink-0" /> {t('sim.portableWifiTitle')}</h3>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {items.map((it, i) => {
          const payload = portableWifiPayload(it)
          const isSelected = selectedTransport.some(a => a.name === payload.name)
          return (
          <div key={i} className={`border rounded-xl p-4 transition-all min-w-0 ${isSelected ? 'border-pink-400 ring-2 ring-pink-300 bg-pink-50' : 'border-gray-200 hover:shadow-md'}`}>
            <div className="flex items-start justify-between gap-2 mb-1.5 min-w-0">
              <h4 className="font-semibold text-gray-900 text-sm leading-snug break-words min-w-0">{it.name}</h4>
              <div className="flex items-center gap-1.5 shrink-0">
                {it.type && <span className="px-2 py-0.5 rounded-full bg-gray-100 text-gray-600 text-[10px] font-semibold uppercase tracking-wide">{it.type === 'purchase' ? t('sim.typePurchase') : t('sim.typeRental')}</span>}
                {onSelect && (
                  <button type="button" data-tid="results.sim.portable-wifi-add" onClick={() => onSelect('getting_around', payload)}
                    className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all ${isSelected ? 'bg-pink-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-pink-100 hover:text-pink-700'}`}>
                    {isSelected ? <><Check size={11}/> {t('plan.addedToPlan')}</> : <><Plus size={11}/> {t('plan.addToPlan')}</>}
                  </button>
                )}
              </div>
            </div>
            <LocationTags locations={it.locations} />
            <div className="space-y-1 text-xs text-gray-600 mt-2">
              {it.price_info && <div className="flex items-start gap-1.5"><DollarSign size={11} className="text-pink-400 mt-0.5 shrink-0" /><span>{it.price_info}</span></div>}
              {it.coverage && <div className="flex items-start gap-1.5"><Globe size={11} className="text-pink-400 mt-0.5 shrink-0" /><span><span className="font-medium">{t('sim.coverageLabel')}</span> {it.coverage}</span></div>}
              {it.device && <div className="flex items-start gap-1.5"><Smartphone size={11} className="text-pink-400 mt-0.5 shrink-0" /><span>{it.device}</span></div>}
              {it.provider_location && <div className="flex items-start gap-1.5"><MapPin size={11} className="text-pink-400 mt-0.5 shrink-0" /><span>{it.provider_location}</span></div>}
            </div>
            {it.tips && <p className="text-[11px] text-gray-400 italic leading-snug mt-2">{it.tips}</p>}
            {it.booking_url && (
              <a href={it.booking_url} target="_blank" rel="noopener noreferrer" data-tid="results.sim.portable-wifi-book" className="inline-flex items-center gap-1 text-xs text-pink-600 hover:text-pink-800 font-medium mt-2"><ExternalLink size={10} /> {t('sim.getPlan')}</a>
            )}
            <SimSourcesRow sources={it.sources} tid="results.sim.portable-wifi-sources" linkTid="results.sim.portable-wifi-source" />
          </div>
          )
        })}
      </div>
      {data.notes && <p className="text-[11px] text-gray-400 leading-snug mt-2">{data.notes}</p>}
    </div>
  )
}

function StarlinkBlock({ data, selections, onSelect }) {
  const { t } = useTranslation('results')
  if (!data) return null
  const avail = data.available
  // Informational availability status (not a trust badge): calm colours.
  const status = avail === true
    ? { label: t('sim.starlinkAvailable'), cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' }
    : avail === false
      ? { label: t('sim.starlinkUnavailable'), cls: 'bg-gray-100 text-gray-500 border-gray-200' }
      : { label: t('sim.starlinkUnknown'), cls: 'bg-amber-50 text-amber-700 border-amber-200' }
  // +Add only when Starlink is actually available — adding an unavailable or
  // unconfirmed service to the plan would be dishonest.
  const payload = starlinkPayload(data)
  const selectedTransport = selections?.getting_around || []
  const isSelected = selectedTransport.some(a => a.name === payload.name)
  const canAdd = avail === true && onSelect
  return (
    <div className="pt-1" data-tid="results.sim.starlink">
      <h3 className="text-sm font-bold text-gray-800 flex items-center gap-1.5 mb-3"><Satellite size={15} className="text-indigo-500 shrink-0" /> {t('sim.starlinkTitle')}</h3>
      <div className={`border rounded-xl p-4 transition-all ${isSelected ? 'border-indigo-400 ring-2 ring-indigo-300 bg-indigo-50' : 'border-gray-200'}`}>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`inline-flex items-center px-2 py-0.5 rounded-full border text-[11px] font-semibold ${status.cls}`}>{status.label}</span>
          {avail === true && data.service && <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-600 border border-indigo-200 text-[10px] font-medium">{t('sim.serviceLabel', { service: data.service })}</span>}
          {data.as_of && <span className="text-[10px] text-gray-400 ml-auto">{t('sim.asOf', { year: data.as_of })}</span>}
          {canAdd && (
            <button type="button" data-tid="results.sim.starlink-add" onClick={() => onSelect('getting_around', payload)}
              className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all ${data.as_of ? '' : 'ml-auto'} ${isSelected ? 'bg-indigo-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-indigo-100 hover:text-indigo-700'}`}>
              {isSelected ? <><Check size={11}/> {t('plan.addedToPlan')}</> : <><Plus size={11}/> {t('plan.addToPlan')}</>}
            </button>
          )}
        </div>
        {avail === true && <LocationTags locations={data.locations} />}
        {data.notes && <p className="text-xs text-gray-600 leading-snug mt-2">{data.notes}</p>}
        <SimSourcesRow sources={data.sources} tid="results.sim.starlink-sources" linkTid="results.sim.starlink-source" />
      </div>
    </div>
  )
}

export function SimSection({ data, selections, onSelect }) {
  const { t } = useTranslation('results')
  const hasPlans = data?.plans?.length
  const hasPortable = data?.portable_wifi && data.portable_wifi.available !== false && (data.portable_wifi.items || []).some(it => it && it.name)
  const hasStarlink = !!data?.starlink
  if (!hasPlans && !hasPortable && !hasStarlink) return <div className="p-4 text-sm text-gray-500">{t('sim.none')}</div>
  const selected = selections.sim
  return (
    <div className="p-4 space-y-6">
      {hasPlans && (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
      {data.plans.map((p, i) => {
        const isSelected = selected && selected.provider === p.provider && selected.plan_name === p.plan_name
        return (
          <div key={i} className={`border rounded-xl p-4 transition-all ${isSelected ? 'border-pink-400 ring-2 ring-pink-300 bg-pink-50' : 'border-gray-200 hover:shadow-md'}`}>
            <div className="flex justify-between items-start mb-1">
              <h3 className="font-semibold text-gray-900 text-sm">{p.provider}</h3>
              <span className="font-bold text-pink-700">${p.price_usd}</span>
            </div>
            <div className="flex items-center gap-1.5 mb-3 flex-wrap">
              <p className="text-xs text-gray-500">{p.plan_name}</p>
              {p.city && <CityChip city={p.city} />}
            </div>
            <div className="space-y-1 text-xs text-gray-600 mb-3">
              {p.data_gb ? <div className="flex items-center gap-1.5"><Zap size={10} className="text-pink-400" />{t('sim.dataGb', { gb: p.data_gb })}</div> : <div className="flex items-center gap-1.5"><Zap size={10} className="text-pink-400" />{t('sim.unlimited')}</div>}
              {p.validity_days && <div className="flex items-center gap-1.5"><Clock size={10} className="text-pink-400" />{t('sim.validity', { count: p.validity_days })}</div>}
              {p.network_quality && (
                <div className="flex items-center gap-1.5"><Wifi size={10} className="text-pink-400" />{p.network_quality.speed}{p.network_quality.coverage_rating && <span className={`ml-1 px-1.5 py-0.5 rounded-full text-[10px] font-medium ${p.network_quality.coverage_rating === 'excellent' ? 'bg-green-100 text-green-700' : p.network_quality.coverage_rating === 'good' ? 'bg-blue-100 text-blue-700' : p.network_quality.coverage_rating === 'moderate' ? 'bg-yellow-100 text-yellow-700' : 'bg-red-100 text-red-700'}`}>{enumLabel('coverage', p.network_quality.coverage_rating)}</span>}</div>
              )}
              {p.network_quality?.coverage_description && <p className="text-[11px] text-gray-400 leading-snug pl-4">{p.network_quality.coverage_description}</p>}
            </div>
            <div className="flex items-center justify-between">
              {p.url
                ? <a href={p.url} target="_blank" rel="noopener noreferrer" data-tid="results.sim.get" className="flex items-center gap-1 text-xs text-pink-600 hover:text-pink-800 font-medium"><ExternalLink size={10} /> {t('sim.getPlan')}</a>
                : <span />}
              <button type="button" data-tid="results.sim.add" onClick={() => onSelect('sim', isSelected ? null : p)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold transition-all ${isSelected ? 'bg-pink-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-pink-100 hover:text-pink-700'}`}>
                {isSelected ? <><Check size={11}/> {t('plan.addedToPlan')}</> : <><Plus size={11}/> {t('plan.addToPlan')}</>}
              </button>
            </div>
          </div>
        )
      })}
    </div>
      )}
      {hasPortable && <PortableWifiBlock data={data.portable_wifi} selections={selections} onSelect={onSelect} />}
      {hasStarlink && <StarlinkBlock data={data.starlink} selections={selections} onSelect={onSelect} />}
    </div>
  )
}

export function TipsSection({ data, selections, onSelect }) {
  const { t } = useTranslation('results')
  // Tips carry a category each. The filter row mirrors the Flights/Hotels
  // filter pattern — a set of toggle chips — but runs entirely client-side
  // since every tip is already loaded. Selecting categories narrows the list
  // to tips in ANY selected category (multi-select); an empty selection (the
  // "All" chip) shows every tip. The outer collapsible accordion is provided
  // by the section card.
  const [selectedCats, setSelectedCats] = useState([])
  if (!data?.tips?.length) return <div className="p-4 text-sm text-gray-500">{t('tips.none')}</div>
  const sc = { danger:{ icon:AlertCircle, bg:'bg-red-50', border:'border-red-200', text:'text-red-800', ic:'text-red-500', badge:'bg-red-100 text-red-700' }, warning:{ icon:AlertTriangle, bg:'bg-yellow-50', border:'border-yellow-200', text:'text-yellow-800', ic:'text-yellow-500', badge:'bg-yellow-100 text-yellow-700' }, info:{ icon:Info, bg:'bg-blue-50', border:'border-blue-200', text:'text-blue-800', ic:'text-blue-400', badge:'bg-blue-100 text-blue-700' } }
  const selectedTips = selections?.tips || []
  // Group tips by category, preserving first-seen order.
  const catOf = (tip) => (tip.category && String(tip.category).trim()) || t('tips.other')
  const cats = []
  const byCat = {}
  for (const tip of data.tips) {
    const cat = catOf(tip)
    if (!byCat[cat]) { byCat[cat] = []; cats.push(cat) }
    byCat[cat].push(tip)
  }
  // Drop any stale selections (e.g. a category that is no longer present).
  const activeCats = selectedCats.filter(c => byCat[c])
  const toggleCat = (cat) => setSelectedCats(prev => prev.includes(cat) ? prev.filter(c => c !== cat) : [...prev, cat])
  const showAll = activeCats.length === 0
  // Preserve the original tip order while filtering by the selected categories.
  const shown = showAll ? data.tips : data.tips.filter(tip => activeCats.includes(catOf(tip)))
  const chip = 'inline-flex items-center justify-center min-h-[44px] rounded-full px-3 py-2 text-xs font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 focus-visible:ring-offset-1'
  return (
    <div className="p-4 space-y-3">
      {cats.length > 1 && (
        <div role="group" aria-label={t('tips.filterLabel')} data-tid="results.tips.filters" className="flex flex-wrap gap-1.5 pb-1">
          <button type="button" aria-pressed={showAll} data-tid="results.tips.filter-all"
            onClick={() => setSelectedCats([])}
            className={`${chip} ${showAll ? 'bg-teal-700 text-white' : 'bg-gray-100 text-gray-600 hover:bg-gray-200'}`}>
            {t('tips.all')}<span className={`ml-1.5 ${showAll ? 'text-white/70' : 'text-gray-400'}`}>{data.tips.length}</span>
          </button>
          {cats.map((cat) => {
            const active = activeCats.includes(cat)
            return (
              <button key={cat} type="button" aria-pressed={active} data-tid="results.tips.filter"
                onClick={() => toggleCat(cat)}
                className={`${chip} ${active ? 'bg-teal-700 text-white' : 'bg-gray-100 text-gray-600 hover:bg-gray-200'}`}>
                {cat}<span className={`ml-1.5 ${active ? 'text-white/70' : 'text-gray-400'}`}>{byCat[cat].length}</span>
              </button>
            )
          })}
        </div>
      )}
      <div className="space-y-2">
      {shown.map((tip, i) => { const c = sc[tip.severity] || sc.info; const SI = c.icon; const isSelected = selectedTips.some(x => x.title === tip.title); return (
        <div key={i} className={`flex gap-3 p-3 rounded-lg border ${isSelected ? 'border-amber-400 ring-1 ring-amber-300' : ''} ${c.bg} ${c.border}`}>
          <SI size={15} className={`shrink-0 mt-0.5 ${c.ic}`} />
          <div className="flex-1"><div className="flex items-center gap-2 mb-0.5"><span className="text-sm font-semibold text-gray-900">{tip.title}</span>{tip.city && <CityChip city={tip.city} />}</div><p className={`text-sm ${c.text}`}>{tip.body}</p>
          <div className="flex items-center gap-3 mt-1.5">
            {tip.source_url && (
              <a href={tip.source_url} target="_blank" rel="noopener noreferrer" data-tid="results.tip.source"
                 className="flex items-center gap-1 text-xs text-teal-600 hover:text-teal-800 font-medium">
                <ExternalLink size={10} /> {t('tips.source')}
              </a>
            )}
            <button type="button" data-tid="results.tip.add" onClick={() => onSelect('tips', tip)}
              className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all ${isSelected ? 'bg-amber-500 text-white' : 'bg-white/70 text-gray-500 hover:bg-amber-100 hover:text-amber-700 border border-gray-200'}`}>
              {isSelected ? <><Check size={10}/> {t('plan.inPlan')}</> : <><Plus size={10}/> {t('plan.addToPlan')}</>}
            </button>
          </div>
          </div>
        </div>
      )})}
      </div>
    </div>
  )
}

export function GettingAroundSection({ data, selections, onSelect }) {
  const { t } = useTranslation('results')
  if (!data?.options?.length) return <div className="p-4 text-sm text-gray-500">{t('transport.none')}</div>
  const scopeColors = { intra_city: 'bg-cyan-100 text-cyan-700', inter_city: 'bg-indigo-100 text-indigo-700' }
  const typeIcons = {
    metro: 'MRT',
    bus: 'BUS',
    tram: 'TRAM',
    taxi: 'TAXI',
    rideshare: 'RIDE',
    bike: 'BIKE',
    scooter: 'MOTO',
    walking: 'WALK',
    water_transport: 'BOAT',
    tourist_transport: 'TOUR',
    train: 'RAIL',
    long_distance_bus: 'COACH',
    domestic_flight: 'FLY',
    car_rental: 'RENT',
    ferry: 'FERRY',
  }
  const selectedTransport = selections?.getting_around || []

  const intraCity = data.options.filter(o => o.scope === 'intra_city')
  const interCity = data.options.filter(o => o.scope === 'inter_city')
  const other = data.options.filter(o => o.scope !== 'intra_city' && o.scope !== 'inter_city')

  const renderGroup = (title, options) => {
    if (!options.length) return null
    return (
      <div className="space-y-3">
        <h3 className="text-sm font-bold text-gray-700 uppercase tracking-wide">{title}</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {options.map((opt, i) => {
            const isSelected = selectedTransport.some(a => a.name === opt.name)
            return (
            <div key={i} className={`border rounded-xl p-4 transition-all ${isSelected ? 'border-cyan-400 ring-2 ring-cyan-300 bg-cyan-50' : 'border-gray-200 hover:shadow-md'}`}>
              <div className="flex items-start justify-between mb-2">
                <div className="flex items-center gap-2">
                  <span className="w-12 h-8 rounded-lg bg-cyan-100 text-cyan-700 flex items-center justify-center text-[10px] font-bold shrink-0">{typeIcons[opt.type] || '?'}</span>
                  <div>
                    <h4 className="font-semibold text-gray-900 text-sm">{opt.name}</h4>
                    <span className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-medium mt-0.5 ${scopeColors[opt.scope] || 'bg-gray-100 text-gray-600'}`}>{opt.type?.replace(/_/g, ' ')}</span>
                    {opt.city && <span className="ml-1"><CityChip city={opt.city} /></span>}
                  </div>
                </div>
                <button type="button" data-tid="results.transport.add" onClick={() => onSelect('getting_around', opt)}
                  className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all ${isSelected ? 'bg-cyan-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-cyan-100 hover:text-cyan-700'}`}>
                  {isSelected ? <><Check size={11}/> {t('plan.added')}</> : <><Plus size={11}/> {t('plan.add')}</>}
                </button>
              </div>
              {opt.description && <p className="text-sm text-gray-600 mb-2">{opt.description}</p>}
              {opt.coverage && <p className="text-sm text-gray-500 mb-1"><span className="font-medium">{t('transport.coverage')}</span> {opt.coverage}</p>}
              {opt.price_info && <p className="text-sm text-gray-500 mb-1"><span className="font-medium">{t('transport.price')}</span> {opt.price_info}</p>}
              {opt.operating_hours && <p className="text-sm text-gray-500 mb-1"><span className="font-medium">{t('transport.hours')}</span> {opt.operating_hours}</p>}
              {opt.tourist_pass && <p className="text-sm text-cyan-600 mb-1"><span className="font-medium">{t('transport.touristPass')}</span> {opt.tourist_pass}</p>}
              {opt.tips && <p className="text-sm text-gray-500 italic mt-1">{opt.tips}</p>}
              {opt.booking_url && (
                <a href={opt.booking_url} target="_blank" rel="noopener noreferrer" data-tid="results.transport.more-info" className="flex items-center gap-1 text-xs text-cyan-600 hover:text-cyan-800 font-medium mt-2"><ExternalLink size={10} /> {t('transport.moreInfo')}</a>
              )}
            </div>
            )
          })}
        </div>
      </div>
    )
  }

  return (
    <div className="p-4 space-y-5">
      {renderGroup(t('transport.inCity'), intraCity)}
      {renderGroup(t('transport.betweenCities'), interCity)}
      {renderGroup(t('transport.other'), other)}
      <RentalCarsSubsection rentalCars={data.rental_cars} selections={selections} onSelect={onSelect} />
      <AirportTransfersSubsection transfers={data.airport_transfers} selections={selections} onSelect={onSelect} />
    </div>
  )
}

// PART A — reuse the EXISTING `getting_around` selection for both new card
// kinds. Each builds a TransportOption-shaped payload and routes it through the
// existing add/toggle (no new selection kind, no handleSelect branch). The
// mapping MUST match Android so selections round-trip.
function rentalCarPayload(item) {
  return {
    name: item.name,
    type: 'car_rental',
    scope: 'rental',
    price_info: item.price_info ?? null,
    tips: item.tips ?? null,
    booking_url: item.booking_url ?? null,
  }
}

function transferOptionPayload(entry, opt) {
  const airportLabel = (entry.airport || '').trim() || (entry.airport_name || '').trim()
  const name = airportLabel ? `${opt.name} (${airportLabel})` : opt.name
  return {
    name,
    type: opt.mode ?? null,
    scope: 'airport_transfer',
    price_info: opt.price_info ?? null,
    operating_hours: opt.hours ?? null,
    tips: opt.how_to ?? null,
    booking_url: opt.booking_url ?? null,
  }
}

// The +Add pill — visually identical to the ordinary transport pill
// (data-tid="results.transport.add"), reused on Rental Cars and Airport
// transfer option cards.
function AddToPlanPill({ isSelected, onClick, t }) {
  return (
    <button type="button" data-tid="results.transport.add" onClick={onClick}
      className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all shrink-0 ${isSelected ? 'bg-cyan-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-cyan-100 hover:text-cyan-700'}`}>
      {isSelected ? <><Check size={11}/> {t('plan.added')}</> : <><Plus size={11}/> {t('plan.add')}</>}
    </button>
  )
}

// Rental Cars subsection (additive, display-only). Hidden when absent or when
// renting is impractical with nothing useful to say. Mobile-first: provider
// rows stack to one column on narrow screens and all text wraps (min-w-0 +
// break-words) so nothing overflows or overlaps.
export function RentalCarsSubsection({ rentalCars, selections, onSelect }) {
  const { t } = useTranslation('results')
  if (!rentalCars) return null
  const items = Array.isArray(rentalCars.items) ? rentalCars.items : []
  const impractical = rentalCars.available === false
  // Nothing to show at all → hide the whole subsection.
  if (!items.length && !rentalCars.notes) return null
  const selectedTransport = selections?.getting_around || []

  return (
    <div className="space-y-3" data-tid="results.transport.rental-cars">
      <h3 className="text-sm font-bold text-gray-700 uppercase tracking-wide flex items-center gap-1.5">
        <Car size={15} className="text-amber-600 shrink-0" /> {t('transport.rentalCars')}
      </h3>
      {impractical && (
        <p className="text-sm text-gray-600">{t('transport.rentalNotPractical')}</p>
      )}
      {items.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {items.map((it, i) => {
            const payload = rentalCarPayload(it)
            const isSelected = selectedTransport.some(a => a.name === payload.name)
            return (
            <div key={i} className={`border rounded-xl p-4 transition-all min-w-0 ${isSelected ? 'border-cyan-400 ring-2 ring-cyan-300 bg-cyan-50' : 'border-gray-200 hover:shadow-md'}`}>
              <div className="flex items-start justify-between gap-2 mb-2 min-w-0">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="w-9 h-9 rounded-lg bg-amber-100 text-amber-700 flex items-center justify-center shrink-0"><Car size={16} /></span>
                  <h4 className="font-semibold text-gray-900 text-sm break-words min-w-0">{it.name}</h4>
                </div>
                {onSelect && <AddToPlanPill isSelected={isSelected} onClick={() => onSelect('getting_around', payload)} t={t} />}
              </div>
              {it.location && <p className="text-sm text-gray-500 mb-1 break-words"><span className="font-medium">{t('transport.rentalWhere')}</span> {it.location}</p>}
              {it.price_info && <p className="text-sm text-gray-500 mb-1 break-words"><span className="font-medium">{t('transport.price')}</span> {it.price_info}</p>}
              {it.requirements && <p className="text-sm text-gray-500 mb-1 break-words"><span className="font-medium">{t('transport.rentalReqs')}</span> {it.requirements}</p>}
              {it.tips && <p className="text-sm text-gray-500 italic mt-1 break-words">{it.tips}</p>}
              {it.booking_url && (
                <a href={it.booking_url} target="_blank" rel="noopener noreferrer" data-tid="results.transport.rental-more" className="flex items-center gap-1 text-xs text-amber-700 hover:text-amber-900 font-medium mt-2"><ExternalLink size={10} /> {t('transport.moreInfo')}</a>
              )}
            </div>
            )
          })}
        </div>
      )}
      {rentalCars.notes && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
          <p className="text-xs font-semibold text-amber-700 uppercase tracking-wide mb-1">{t('transport.drivingNotes')}</p>
          <p className="text-sm text-amber-900 break-words">{rentalCars.notes}</p>
        </div>
      )}
    </div>
  )
}

// Airport ↔ City Center transfers subsection (additive, display-only), grouped
// per airport. Both directions are covered by the per-airport `notes` (which
// state the options run in reverse). Mobile-first: option rows stack and wrap.
export function AirportTransfersSubsection({ transfers, selections, onSelect }) {
  const { t } = useTranslation('results')
  const list = Array.isArray(transfers) ? transfers.filter(e => e && Array.isArray(e.options) && e.options.length) : []
  if (!list.length) return null
  const selectedTransport = selections?.getting_around || []

  const modeIcons = {
    train: <MapIcon size={15} />, metro: <MapIcon size={15} />, bus: <Bus size={15} />,
    shuttle: <Bus size={15} />, taxi: <Car size={15} />, rideshare: <Car size={15} />, ferry: <MapIcon size={15} />,
  }

  return (
    <div className="space-y-3" data-tid="results.transport.airport-transfers">
      <h3 className="text-sm font-bold text-gray-700 uppercase tracking-wide flex items-center gap-1.5">
        <Plane size={15} className="text-indigo-600 shrink-0" /> {t('transport.airportTransfers')}
      </h3>
      {list.map((entry, ei) => (
        <div key={ei} className="border border-gray-200 rounded-xl p-4 min-w-0">
          <div className="flex items-baseline gap-2 flex-wrap mb-3">
            {entry.airport && <span className="px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-700 text-[11px] font-bold shrink-0">{entry.airport}</span>}
            {entry.airport_name && <h4 className="font-semibold text-gray-900 text-sm break-words min-w-0">{entry.airport_name}</h4>}
          </div>
          <div className="space-y-2.5">
            {entry.options.map((opt, oi) => {
              const payload = transferOptionPayload(entry, opt)
              const isSelected = selectedTransport.some(a => a.name === payload.name)
              // Feature-detected (older backend omits these): keep only real
              // https links; absent sources/contact render nothing.
              const sources = Array.isArray(opt.sources)
                ? opt.sources.filter(s => /^https?:\/\//i.test(s?.url || ''))
                : []
              const contact = opt.contact || null
              const contactWebsite = /^https?:\/\//i.test(contact?.website || '') ? contact.website : null
              const hasContact = contactWebsite || contact?.phone || contact?.email
              return (
              <div key={oi} className={`rounded-lg border p-3 min-w-0 transition-all ${isSelected ? 'border-cyan-300 ring-2 ring-cyan-200 bg-cyan-50' : 'bg-gray-50 border-gray-100'}`}>
                <div className="flex items-start justify-between gap-2 mb-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap min-w-0">
                    <span className="w-7 h-7 rounded-md bg-indigo-100 text-indigo-700 flex items-center justify-center shrink-0">{modeIcons[opt.mode] || <Bus size={15} />}</span>
                    <span className="font-semibold text-gray-900 text-sm break-words min-w-0">{opt.name}</span>
                    {opt.duration && <span className="inline-flex items-center gap-1 text-xs text-gray-500 shrink-0"><Clock size={11} /> {opt.duration}</span>}
                  </div>
                  {onSelect && <AddToPlanPill isSelected={isSelected} onClick={() => onSelect('getting_around', payload)} t={t} />}
                </div>
                <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-sm text-gray-500">
                  {opt.price_info && <span className="break-words"><span className="font-medium">{t('transport.price')}</span> {opt.price_info}</span>}
                  {opt.frequency && <span className="break-words"><span className="font-medium">{t('transport.frequency')}</span> {opt.frequency}</span>}
                  {opt.hours && <span className="break-words"><span className="font-medium">{t('transport.hours')}</span> {opt.hours}</span>}
                </div>
                {opt.how_to && <p className="text-sm text-gray-500 italic mt-1 break-words">{opt.how_to}</p>}
                {opt.booking_url && (
                  <a href={opt.booking_url} target="_blank" rel="noopener noreferrer" data-tid="results.transport.transfer-more" className="flex items-center gap-1 text-xs text-indigo-600 hover:text-indigo-800 font-medium mt-1.5"><ExternalLink size={10} /> {t('transport.moreInfo')}</a>
                )}
                {sources.length > 0 && (
                  <div className="mt-2" data-tid="results.transport.transfer-sources">
                    <span className="text-[11px] font-semibold uppercase tracking-wide text-gray-400">{t('transport.sources')}</span>
                    <ul className="mt-0.5 space-y-0.5">
                      {sources.map((s, si) => (
                        <li key={si}>
                          <a data-tid="results.transport.transfer-source" href={s.url} target="_blank" rel="noopener noreferrer"
                            className="inline-flex items-start gap-1 text-xs text-indigo-600 hover:text-indigo-800 font-medium break-words">
                            <ExternalLink size={10} className="mt-0.5 shrink-0" aria-hidden="true" />
                            <span className="break-words">{s.publisher || s.title || s.url}{s.as_of ? ` · ${s.as_of}` : ''}</span>
                          </a>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {hasContact && (
                  <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs" data-tid="results.transport.transfer-contact">
                    <span className="text-[11px] font-semibold uppercase tracking-wide text-gray-400">{t('transport.contact')}</span>
                    {contactWebsite && (
                      <a data-tid="results.transport.transfer-contact-website" href={contactWebsite} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-indigo-600 hover:text-indigo-800 font-medium break-words"><ExternalLink size={10} className="shrink-0" aria-hidden="true" /> {t('transport.website')}</a>
                    )}
                    {contact?.phone && (
                      <a data-tid="results.transport.transfer-contact-phone" href={`tel:${String(contact.phone).replace(/[^\d+*#]/g, '')}`} className="inline-flex items-center gap-1 text-indigo-600 hover:text-indigo-800 font-medium break-words"><Phone size={10} className="shrink-0" aria-hidden="true" /> {contact.phone}</a>
                    )}
                    {contact?.email && (
                      <a data-tid="results.transport.transfer-contact-email" href={`mailto:${contact.email}`} className="inline-flex items-center gap-1 text-indigo-600 hover:text-indigo-800 font-medium break-words"><Mail size={10} className="shrink-0" aria-hidden="true" /> {contact.email}</a>
                    )}
                  </div>
                )}
              </div>
              )
            })}
          </div>
          {entry.notes && (
            <p className="text-xs text-gray-500 mt-3 flex items-start gap-1.5 break-words">
              <RefreshCw size={12} className="shrink-0 mt-0.5 text-indigo-400" /> {entry.notes}
            </p>
          )}
        </div>
      ))}
    </div>
  )
}

// A small InfoPill-style badge (family / senior cover) on an insurance card.
function InsuranceBadge({ icon: Icon, label }) {
  return (
    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-medium bg-teal-50 text-teal-700">
      <Icon size={10} aria-hidden="true" /> {label}
    </span>
  )
}

// Travel Insurance section — destination-specific plans, pre-ranked best-match
// first by the backend. Mirrors GettingAroundSection's card grid (selected ring,
// +Add pill, Sources/Contact rows, http-only links) and the activity cards'
// DetailsButton + ItemDetailModal pattern. Every optional field is
// feature-detected; nothing is invented when the backend omits it.
export function InsuranceSection({ data, selections, onSelect, destination }) {
  const { t } = useTranslation('results')
  const [detail, setDetail] = useState(null)
  const plans = Array.isArray(data?.results) ? data.results : []
  const selected = selections?.insurance || []
  const planKey = (x) => `${x?.provider || ''}|${x?.name || ''}`
  if (!plans.length) return <div className="p-4 text-sm text-gray-500">{t('insurance.none')}</div>

  const detailSelected = detail ? selected.some(p => planKey(p) === planKey(detail)) : false

  return (
    <div className="p-4 space-y-4">
      {data?.notes
        ? <p className="text-sm text-gray-600 break-words">{data.notes}</p>
        : <p className="text-sm text-gray-500">{t('insurance.intro')}</p>}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {plans.map((plan, i) => {
          const isSelected = selected.some(p => planKey(p) === planKey(plan))
          const rating = insuranceRatingLabel(plan)
          const planType = textOf(plan.plan_type) ? String(plan.plan_type).replace(/_/g, ' ') : null
          const highlights = Array.isArray(plan.coverage_highlights) ? plan.coverage_highlights.filter(Boolean).slice(0, 4) : []
          const planLink = [plan.booking_url, plan.info_url].find(u => isHttpUrl(u))
          const sources = Array.isArray(plan.sources) ? plan.sources.filter(s => isHttpUrl(s?.url)) : []
          const contact = plan.contact || null
          const contactWebsite = isHttpUrl(contact?.website) ? contact.website : null
          const hasContact = contactWebsite || contact?.phone || contact?.email
          return (
          <div key={i} className={`border rounded-xl p-4 transition-all min-w-0 ${isSelected ? 'border-emerald-400 ring-2 ring-emerald-300 bg-emerald-50' : 'border-gray-200 hover:shadow-md'}`}>
            <div className="flex items-start justify-between gap-2 mb-2 min-w-0">
              <div className="flex items-start gap-2 min-w-0">
                <span className="w-9 h-9 rounded-lg bg-emerald-100 text-emerald-700 flex items-center justify-center shrink-0"><Shield size={16} /></span>
                <div className="min-w-0">
                  <h4 className="font-semibold text-gray-900 text-sm break-words min-w-0">{plan.name}</h4>
                  {plan.provider && <p className="text-xs text-gray-500 break-words">{plan.provider}</p>}
                  <div className="flex flex-wrap items-center gap-1.5 mt-1">
                    {i === 0 && <span className="inline-block px-1.5 py-0.5 rounded text-[10px] font-semibold bg-emerald-100 text-emerald-700">{t('insurance.bestMatch')}</span>}
                    {planType && <span className="inline-block px-1.5 py-0.5 rounded text-[10px] font-medium bg-gray-100 text-gray-600 capitalize">{planType}</span>}
                    {plan.family_coverage && <InsuranceBadge icon={Users} label={t('insurance.family')} />}
                    {plan.senior_coverage && <InsuranceBadge icon={Shield} label={t('insurance.senior')} />}
                  </div>
                </div>
              </div>
              <button type="button" data-tid="results.insurance.add" onClick={() => onSelect('insurance', plan)}
                className={`flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-semibold transition-all shrink-0 ${isSelected ? 'bg-emerald-600 text-white' : 'bg-gray-100 text-gray-600 hover:bg-emerald-100 hover:text-emerald-700'}`}>
                {isSelected ? <><Check size={11}/> {t('plan.added')}</> : <><Plus size={11}/> {t('plan.add')}</>}
              </button>
            </div>
            {plan.description && <p className="text-sm text-gray-600 mb-2 break-words">{plan.description}</p>}
            {plan.price_info && <p className="text-sm text-gray-500 mb-1 break-words"><span className="font-medium">{t('transport.price')}</span> {plan.price_info}</p>}
            {plan.deductible && <p className="text-sm text-gray-500 mb-1 break-words"><span className="font-medium">{t('insurance.deductible')}:</span> {plan.deductible}</p>}
            {rating && <p className="text-sm text-gray-500 mb-1 flex items-center gap-1"><Star size={12} className="text-amber-500" aria-hidden="true" /> {rating}</p>}
            {highlights.length > 0 && (
              <div className="flex flex-wrap gap-1.5 mt-2">
                {highlights.map((h, hi) => (
                  <span key={hi} className="inline-block px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 text-emerald-700 break-words">{h}</span>
                ))}
              </div>
            )}
            <div className="flex items-center justify-between gap-2 mt-2 flex-wrap">
              <DetailsButton tid="results.insurance.details" onClick={() => setDetail(plan)} />
              {planLink && (
                <a href={planLink} target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()} data-tid="results.insurance.book" className="flex items-center gap-1 text-xs text-emerald-600 hover:text-emerald-800 font-medium"><ExternalLink size={10} /> {t('insurance.getQuote')}</a>
              )}
            </div>
            {sources.length > 0 && (
              <div className="mt-2" data-tid="results.insurance.sources">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-gray-400">{t('transport.sources')}</span>
                <ul className="mt-0.5 space-y-0.5">
                  {sources.map((s, si) => (
                    <li key={si}>
                      <a data-tid="results.insurance.source" href={s.url} target="_blank" rel="noopener noreferrer"
                        className="inline-flex items-start gap-1 text-xs text-emerald-600 hover:text-emerald-800 font-medium break-words">
                        <ExternalLink size={10} className="mt-0.5 shrink-0" aria-hidden="true" />
                        <span className="break-words">{s.publisher || s.title || s.url}{s.as_of ? ` · ${s.as_of}` : ''}</span>
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {hasContact && (
              <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs" data-tid="results.insurance.contact">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-gray-400">{t('transport.contact')}</span>
                {contactWebsite && (
                  <a data-tid="results.insurance.contact-website" href={contactWebsite} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-emerald-600 hover:text-emerald-800 font-medium break-words"><ExternalLink size={10} className="shrink-0" aria-hidden="true" /> {t('transport.website')}</a>
                )}
                {contact?.phone && (
                  <a data-tid="results.insurance.contact-phone" href={`tel:${String(contact.phone).replace(/[^\d+*#]/g, '')}`} className="inline-flex items-center gap-1 text-emerald-600 hover:text-emerald-800 font-medium break-words"><Phone size={10} className="shrink-0" aria-hidden="true" /> {contact.phone}</a>
                )}
                {contact?.email && (
                  <a data-tid="results.insurance.contact-email" href={`mailto:${contact.email}`} className="inline-flex items-center gap-1 text-emerald-600 hover:text-emerald-800 font-medium break-words"><Mail size={10} className="shrink-0" aria-hidden="true" /> {contact.email}</a>
                )}
              </div>
            )}
          </div>
          )
        })}
      </div>
      <ItemDetailModal open={!!detail} content={detail ? insuranceModalContent(detail, t, destination) : null}
        isSelected={detailSelected} onAddToPlan={() => onSelect('insurance', detail)} onClose={() => setDetail(null)} />
    </div>
  )
}

export function ForexSection({ data }) {
  const { t } = useTranslation('results')
  if (!data || data.error) return <div className="p-4 text-sm text-gray-500">{t('forex.unavailable')}</div>
  const ratingColors = { excellent: 'bg-emerald-100 text-emerald-700', good: 'bg-blue-100 text-blue-700', fair: 'bg-yellow-100 text-yellow-700', poor: 'bg-red-100 text-red-700' }
  const locTypeIcons = { atm: '🏧', bank: '🏦', exchange_bureau: '💱', hotel: '🏨', airport: '✈️', online: '🌐' }
  const isHome = (rate) => rate.from_currency !== 'USD' && rate.from_currency !== 'EUR'

  return (
    <div className="p-4 space-y-5">
      {/* Currency & Exchange Rates */}
      {data?.local_currency && (
        <div className="bg-gradient-to-r from-emerald-50 to-green-50 border border-emerald-200 rounded-xl p-4">
          <h3 className="text-sm font-bold text-emerald-800 mb-2 flex items-center gap-2">
            <DollarSign size={16} /> {data.local_currency.name} ({data.local_currency.code}) {data.local_currency.symbol}
          </h3>
          {data.exchange_rates?.length > 0 && (
            <div className={`grid grid-cols-1 ${data.exchange_rates.length >= 3 ? 'md:grid-cols-3' : 'md:grid-cols-2'} gap-3 mt-3`}>
              {data.exchange_rates.map((rate, i) => (
                <div key={i} className={`rounded-lg p-3 border ${isHome(rate) ? 'bg-amber-50 border-amber-200 ring-1 ring-amber-300' : 'bg-white border-emerald-100'}`}>
                  {isHome(rate) && <span className="text-[10px] font-semibold text-amber-600 uppercase tracking-wide">{t('forex.yourCurrency')}</span>}
                  <div className="flex items-baseline gap-2">
                    {rate.rate != null
                      ? <span className={`text-lg font-bold ${isHome(rate) ? 'text-amber-700' : 'text-emerald-700'}`}>{rate.rate}</span>
                      : <span className="flex items-center gap-1 text-sm text-gray-400"><Clock size={12} /> {t('forex.rateLoading')}</span>
                    }
                    <span className="text-sm text-gray-500">{rate.description}</span>
                  </div>
                  {rate.trend && rate.trend !== 'Live rate loading...' && <p className="text-xs text-gray-500 mt-1">{rate.trend}</p>}
                  <RateSource rate={rate} />
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Exchange Locations */}
      {data?.exchange_locations?.length > 0 && (
        <div>
          <h3 className="text-sm font-bold text-gray-700 uppercase tracking-wide mb-3">{t('forex.whereToExchange')}</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {data.exchange_locations.map((loc, i) => (
              <div key={i} className="border border-gray-200 rounded-xl p-4 hover:shadow-md transition-all">
                <div className="flex items-start justify-between mb-2">
                  <div className="flex items-center gap-2">
                    <span className="text-xl">{locTypeIcons[loc.type] || '💰'}</span>
                    <div>
                      <h4 className="font-semibold text-gray-900 text-sm">{loc.name}</h4>
                      {loc.rating && <span className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-medium mt-0.5 ${ratingColors[loc.rating] || 'bg-gray-100 text-gray-600'}`}>{loc.rating}</span>}
                    </div>
                  </div>
                </div>
                {loc.description && <p className="text-sm text-gray-600 mb-2">{loc.description}</p>}
                {loc.fees && <p className="text-sm text-gray-500 mb-1"><span className="font-medium">{t('forex.fees')}</span> {loc.fees}</p>}
                {loc.tip && <p className="text-sm text-emerald-600 italic">{loc.tip}</p>}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Card & Cash Info */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {data?.card_acceptance && (
          <div className="bg-sky-50 border border-sky-200 rounded-xl p-4">
            <h3 className="text-sm font-bold text-sky-800 mb-2">{t('forex.cardAcceptance')}</h3>
            <div className="space-y-1.5 text-sm">
              {data.card_acceptance.visa_mastercard && <p><span className="font-medium text-gray-700">{t('forex.visaMc')}</span> {data.card_acceptance.visa_mastercard}</p>}
              {data.card_acceptance.amex && <p><span className="font-medium text-gray-700">{t('forex.amex')}</span> {data.card_acceptance.amex}</p>}
              {data.card_acceptance.contactless && <p><span className="font-medium text-gray-700">{t('forex.contactless')}</span> {data.card_acceptance.contactless}</p>}
              {data.card_acceptance.digital_wallets && <p><span className="font-medium text-gray-700">{t('forex.digital')}</span> {data.card_acceptance.digital_wallets}</p>}
              {data.card_acceptance.surcharges && <p className="text-amber-600"><span className="font-medium">{t('forex.surcharges')}</span> {data.card_acceptance.surcharges}</p>}
            </div>
          </div>
        )}

        {data?.cash_advice && (
          <div className="bg-amber-50 border border-amber-200 rounded-xl p-4">
            <h3 className="text-sm font-bold text-amber-800 mb-2">{t('forex.cashAdvice')}</h3>
            {data.cash_advice.cash_dependency && (
              <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-semibold mb-2 ${
                data.cash_advice.cash_dependency === 'high' ? 'bg-red-100 text-red-700' :
                data.cash_advice.cash_dependency === 'medium' ? 'bg-yellow-100 text-yellow-700' :
                'bg-green-100 text-green-700'
              }`}>{t('forex.cashDependency', { level: enumLabel('level', data.cash_advice.cash_dependency) })}</span>
            )}
            <div className="space-y-1.5 text-sm">
              {data.cash_advice.recommendation && <p>{data.cash_advice.recommendation}</p>}
              {data.cash_advice.denominations && <p><span className="font-medium text-gray-700">{t('forex.denominations')}</span> {data.cash_advice.denominations}</p>}
              {data.cash_advice.bring_usd_eur && <p><span className="font-medium text-gray-700">{t('forex.bringUsdEur')}</span> {data.cash_advice.bring_usd_eur}</p>}
            </div>
          </div>
        )}
      </div>

      {/* ATM Info */}
      {data?.atm_info && (
        <div className="bg-violet-50 border border-violet-200 rounded-xl p-4">
          <h3 className="text-sm font-bold text-violet-800 mb-2">{t('forex.atmInfo')}</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-1.5 text-sm">
            {data.atm_info.availability && <p><span className="font-medium text-gray-700">{t('forex.availability')}</span> {data.atm_info.availability}</p>}
            {data.atm_info.networks && <p><span className="font-medium text-gray-700">{t('forex.networks')}</span> {data.atm_info.networks}</p>}
            {data.atm_info.withdrawal_limit && <p><span className="font-medium text-gray-700">{t('forex.limit')}</span> {data.atm_info.withdrawal_limit}</p>}
            {data.atm_info.fees && <p><span className="font-medium text-gray-700">{t('forex.fees')}</span> {data.atm_info.fees}</p>}
            {data.atm_info.best_option && <p className="text-emerald-700 font-medium md:col-span-2">{data.atm_info.best_option}</p>}
          </div>
        </div>
      )}

      {/* Tipping */}
      {data?.tipping && (
        <div className={`rounded-xl p-3 border text-sm ${data.tipping.expected ? 'bg-amber-50 border-amber-200' : 'bg-green-50 border-green-200'}`}>
          <span className="font-semibold">{data.tipping.expected ? `💵 ${t('forex.tippingExpected')}` : `✅ ${t('forex.tippingNotExpected')}`}</span>
          {data.tipping.description && <span className="text-gray-600"> — {data.tipping.description}</span>}
        </div>
      )}

      {/* Money Tips */}
      {data?.money_tips?.length > 0 && (
        <div>
          <h3 className="text-sm font-bold text-gray-700 uppercase tracking-wide mb-2">{t('forex.moneyTips')}</h3>
          <div className="space-y-2">
            {data.money_tips.map((tip, i) => (
              <div key={i} className="flex gap-3 p-3 rounded-lg border border-emerald-200 bg-emerald-50">
                <Lightbulb size={15} className="shrink-0 mt-0.5 text-emerald-500" />
                <div>
                  <p className="text-sm font-semibold text-gray-900">{tip.title}</p>
                  <p className="text-sm text-emerald-800 mt-0.5">{tip.body}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Source URLs */}
      {data?.source_urls?.length > 0 && (
        <div className="flex flex-wrap gap-2 pt-2">
          {data.source_urls.map((url, i) => (
            <a key={i} href={url} target="_blank" rel="noopener noreferrer" data-tid="results.forex.source"
               className="flex items-center gap-1 text-xs text-emerald-600 hover:text-emerald-800 font-medium">
              <ExternalLink size={10} /> {t('forex.sourceN', { n: i + 1 })}
            </a>
          ))}
        </div>
      )}
    </div>
  )
}

// ─── Confidence Banner ────────────────────────────────────────────────────────

const CONFIDENCE_GRADE_COLORS = {
  green: { bg: 'bg-green-50', border: 'border-green-200', text: 'text-green-800', score: 'text-green-700', bar: 'bg-green-500', badge: 'bg-green-100 text-green-800' },
  amber: { bg: 'bg-amber-50', border: 'border-amber-200', text: 'text-amber-800', score: 'text-amber-700', bar: 'bg-amber-400', badge: 'bg-amber-100 text-amber-800' },
  red:   { bg: 'bg-red-50',   border: 'border-red-200',   text: 'text-red-800',   score: 'text-red-700',   bar: 'bg-red-500',  badge: 'bg-red-100 text-red-800' },
}
const confidenceColors = (grade) => CONFIDENCE_GRADE_COLORS[grade] || CONFIDENCE_GRADE_COLORS.amber

// Compact factor chip — label + score + mini bar. Legible and non-overlapping
// from 320px up (full-width cells in a responsive grid, text wraps, score pinned).
function ConfidenceFactor({ sub, colors }) {
  const max = sub.max || 20
  const pct = Math.max(0, Math.min(100, (sub.score / max) * 100))
  return (
    <div className="rounded-lg bg-white border border-gray-200 px-2.5 py-2">
      <div className="flex items-start justify-between gap-1.5">
        <span className="text-[11px] font-medium text-gray-600 leading-tight">{sub.label}</span>
        <span className={`text-xs font-bold ${colors.score} shrink-0`}>{sub.score}<span className="font-normal text-gray-400">/{max}</span></span>
      </div>
      <div className="mt-1.5 h-1 bg-gray-200 rounded-full overflow-hidden">
        <div className={`h-full ${colors.bar} rounded-full`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

// Expanded per-factor explanation: weight %, note, "why" rationale and an
// actionable tip. `weight`/`why`/`tip` are feature-detected (old backend omits
// them → that part is simply not rendered).
function ConfidenceFactorDetail({ sub, colors }) {
  const { t } = useTranslation('results')
  const max = sub.max || 20
  const pct = Math.max(0, Math.min(100, (sub.score / max) * 100))
  const hasWeight = typeof sub.weight === 'number'
  return (
    <div className="rounded-lg border border-gray-200 bg-white p-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 min-w-0 flex-wrap">
          <span className="text-xs font-semibold text-gray-700">{sub.label}</span>
          {hasWeight && (
            <span className="text-[10px] font-medium text-gray-500 bg-gray-100 rounded-full px-1.5 py-0.5 shrink-0">
              {t('confidence.weightPct', { pct: Math.round(sub.weight * 100) })}
            </span>
          )}
        </div>
        <span className={`text-xs font-bold ${colors.score} shrink-0`}>{sub.score}/{max}</span>
      </div>
      <div className="mt-1.5 h-1.5 bg-gray-200 rounded-full overflow-hidden">
        <div className={`h-full ${colors.bar} rounded-full`} style={{ width: `${pct}%` }} />
      </div>
      {sub.note && <p className="mt-2 text-xs text-gray-600 leading-relaxed">{sub.note}</p>}
      {sub.why && <p className="mt-1 text-[11px] text-gray-400 leading-relaxed italic">{sub.why}</p>}
      {sub.tip && (
        <p className="mt-2 flex items-start gap-1.5 text-[11px] text-teal-800 bg-teal-50 border border-teal-100 rounded-lg px-2 py-1.5">
          <Lightbulb size={12} className="mt-0.5 shrink-0 text-teal-600" aria-hidden="true" />
          <span><span className="font-semibold">{t('confidence.tip')}:</span> {sub.tip}</span>
        </p>
      )}
    </div>
  )
}

export function ConfidenceBanner({ data }) {
  const { t } = useTranslation('results')
  const [expanded, setExpanded] = useState(false)
  const bannerRef = useRef(null)
  // Collapse from the bottom button: also bring the (now short) banner back into
  // view so the user isn't left staring at whatever scrolled up into its place —
  // they no longer have to scroll all the way back up to hide the details.
  const collapse = () => {
    setExpanded(false)
    bannerRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' })
  }
  if (!data) return null

  const colors = confidenceColors(data.grade)
  const subScores = Object.values(data.sub_scores || {})

  // Feature-detect the new multi-destination contract. Old backend (and the new
  // single-destination case) fall back to the single-destination view built from
  // the top-level fields — unchanged meaning, no crash.
  const perDest = Array.isArray(data.destinations) ? data.destinations : []
  const isMulti = perDest.length > 1 && data.overall && typeof data.overall.total === 'number'
  const methodology = data.methodology && typeof data.methodology === 'object' ? data.methodology : null
  const unknown = Array.isArray(data.unknown_destinations)
    ? data.unknown_destinations.filter(d => typeof d === 'string' && d.trim())
    : []

  return (
    <div ref={bannerRef} className={`rounded-xl border ${colors.bg} ${colors.border} p-4 mb-4`}>
      {/* Top row: score circle + title + grade badge. Always its own row so it
          never collides with the factors or the toggle at any width. */}
      <div className="flex items-center gap-3">
        <div className={`w-12 h-12 rounded-full border-2 ${colors.border} bg-white/60 flex items-center justify-center shrink-0`}>
          <span className={`text-lg font-bold ${colors.score}`}>{data.total}</span>
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <p className={`text-sm font-semibold ${colors.text}`}>
              {isMulti ? t('confidence.overall') : t('confidence.title')}
            </p>
            <span className={`text-[10px] font-semibold uppercase tracking-wide rounded-full px-2 py-0.5 ${colors.badge}`}>
              {t(`confidence.grade.${data.grade}`, { defaultValue: data.grade })}
            </span>
          </div>
          <p className="text-xs text-gray-500 truncate">{data.destination}</p>
        </div>
      </div>

      {/* Factors: full-width responsive grid stacked below the title. Two columns
          on the smallest phones, more as width allows — never overlapping. */}
      <div className="mt-3 grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-2">
        {subScores.map(s => <ConfidenceFactor key={s.label} sub={s} colors={colors} />)}
      </div>

      {/* Details toggle: its own full-width row, clearly separated. */}
      <button
        onClick={() => setExpanded(e => !e)}
        data-tid="results.confidence.toggle"
        aria-expanded={expanded}
        className="mt-3 w-full flex items-center justify-center gap-1 rounded-lg border border-gray-200 bg-white/60 py-1.5 text-xs font-medium text-gray-600 hover:bg-white hover:text-gray-800 transition-colors"
      >
        {expanded ? t('toggle.less') : t('toggle.details')}
      </button>

      {expanded && (
        <div className="mt-3 space-y-4 border-t border-gray-200 pt-3">
          {/* Methodology — why the score is what it is (feature-detected). */}
          {methodology && (
            <div className="rounded-lg bg-white/70 border border-gray-200 p-3">
              <p className="flex items-center gap-1.5 text-xs font-semibold text-gray-700">
                <Info size={13} className="shrink-0 text-gray-500" aria-hidden="true" />
                {t('confidence.methodology')}
              </p>
              {methodology.summary && <p className="mt-1.5 text-xs text-gray-600 leading-relaxed">{methodology.summary}</p>}
              {methodology.formula && (
                <p className="mt-1.5 text-[11px] text-gray-500 break-words">
                  <span className="font-semibold">{t('confidence.formula')}:</span> <code className="text-[10px]">{methodology.formula}</code>
                </p>
              )}
              {methodology.grades && typeof methodology.grades === 'object' && (
                <p className="mt-1 text-[11px] text-gray-500">
                  <span className="font-semibold">{t('confidence.thresholds')}:</span>{' '}
                  {['green', 'amber', 'red'].filter(g => methodology.grades[g]).map(g => (
                    <span key={g} className="mr-2 inline-block whitespace-nowrap">
                      {t(`confidence.grade.${g}`, { defaultValue: g })} — {methodology.grades[g]}
                    </span>
                  ))}
                </p>
              )}
            </div>
          )}

          {isMulti ? (
            <>
              {/* Cumulative overall factors */}
              <div>
                <p className="text-xs font-semibold text-gray-700 mb-2">{t('confidence.overall')}</p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {subScores.map(s => <ConfidenceFactorDetail key={s.label} sub={s} colors={colors} />)}
                </div>
              </div>
              {/* Per-destination breakdown */}
              <div>
                <p className="text-xs font-semibold text-gray-700 mb-2">{t('confidence.perDestination')}</p>
                <div className="space-y-3">
                  {perDest.map((dest, i) => {
                    const dc = confidenceColors(dest.grade)
                    const dsubs = Object.values(dest.sub_scores || {})
                    return (
                      <div key={dest.destination || i} className="rounded-lg border border-gray-200 bg-white/60 p-3">
                        <div className="flex items-center gap-2 mb-2">
                          <div className={`w-9 h-9 rounded-full border-2 ${dc.border} bg-white flex items-center justify-center shrink-0`}>
                            <span className={`text-sm font-bold ${dc.score}`}>{dest.total}</span>
                          </div>
                          <div className="min-w-0 flex items-center gap-2 flex-wrap">
                            <p className="text-xs font-semibold text-gray-800">{dest.destination}</p>
                            <span className={`text-[10px] font-semibold uppercase tracking-wide rounded-full px-1.5 py-0.5 ${dc.badge}`}>
                              {t(`confidence.grade.${dest.grade}`, { defaultValue: dest.grade })}
                            </span>
                          </div>
                        </div>
                        {dsubs.length > 0 && (
                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                            {dsubs.map(s => <ConfidenceFactorDetail key={s.label} sub={s} colors={dc} />)}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              </div>
            </>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {subScores.map(s => <ConfidenceFactorDetail key={s.label} sub={s} colors={colors} />)}
            </div>
          )}

          {/* Destinations we could not rate (feature-detected). */}
          {unknown.length > 0 && (
            <p className="text-[11px] text-gray-500 italic">
              {t('confidence.unknownDestinations', { list: unknown.join(', ') })}
            </p>
          )}

          {/* Second "Hide details" control at the foot of the expanded panel, so a
              user who has read to the end can collapse it without scrolling back
              up to the top toggle. */}
          <button
            type="button"
            onClick={collapse}
            data-tid="results.confidence.hide"
            className="w-full flex items-center justify-center gap-1 rounded-lg border border-gray-200 bg-white/60 py-1.5 text-xs font-medium text-gray-600 hover:bg-white hover:text-gray-800 transition-colors"
          >
            {t('toggle.hideDetails')}
          </button>
        </div>
      )}
    </div>
  )
}

// ─── Pricing Advisor ──────────────────────────────────────────────────────────

function PricingSparkline({ trendData, daysUntilDeparture }) {
  const { t } = useTranslation('results')
  if (!trendData?.length) return null
  const sorted = [...trendData].sort((a, b) => b.days_before - a.days_before)
  const W = 180, H = 44, PAD = 6
  const maxDB = sorted[0]?.days_before || 90
  const prices = sorted.map(d => d.relative_price)
  const minP = Math.min(...prices), maxP = Math.max(...prices)
  const range = maxP - minP || 0.1
  const px = d => PAD + (1 - d.days_before / maxDB) * (W - 2 * PAD)
  const py = p => H - PAD - ((p - minP) / range) * (H - 2 * PAD)
  const pathD = sorted.map((d, i) => `${i === 0 ? 'M' : 'L'} ${px(d).toFixed(1)} ${py(d.relative_price).toFixed(1)}`).join(' ')

  const nowPoint = sorted.reduce((best, d) =>
    Math.abs(d.days_before - daysUntilDeparture) < Math.abs(best.days_before - daysUntilDeparture) ? d : best
  , sorted[sorted.length - 1])
  const nowX = px(nowPoint)
  const nowY = py(nowPoint.relative_price)

  return (
    <svg width={W} height={H + 14} className="overflow-visible" role="img" aria-label={t('pricing.chartAria')}>
      <path d={pathD} fill="none" stroke="rgb(var(--c-sky-500))" strokeWidth="1.5" strokeLinecap="round" />
      <circle cx={nowX} cy={nowY} r="5" fill="rgb(var(--c-sky-500))" opacity="0.25" />
      <circle cx={nowX} cy={nowY} r="3" fill="rgb(var(--c-sky-500))" />
      <text x={nowX} y={H + 13} textAnchor="middle" fontSize="8" fill="rgb(var(--c-slate-400))">{t('pricing.now')}</text>
      <text x={PAD} y={H + 13} textAnchor="start" fontSize="8" fill="rgb(var(--c-slate-400))">{t('pricing.days90')}</text>
    </svg>
  )
}

export function PricingAdvisorBanner({ data, departureDate }) {
  const { t } = useTranslation('results')
  const [expanded, setExpanded] = useState(false)
  if (!data?.trend_data?.length) return null

  const statusColors = {
    above_average: { bg: 'bg-red-50', border: 'border-red-200', badge: 'bg-red-100 text-red-700' },
    below_average: { bg: 'bg-green-50', border: 'border-green-200', badge: 'bg-green-100 text-green-700' },
    average:       { bg: 'bg-gray-50', border: 'border-gray-200', badge: 'bg-gray-100 text-gray-700' },
  }
  const c = statusColors[data.price_status] || statusColors.average
  const recColors = data.recommendation === 'book_now'
    ? 'bg-green-100 text-green-800'
    : 'bg-amber-100 text-amber-800'

  // `data.route` is "Origin → Destination" — the date comes from the search.
  const daysToDeparture = daysUntil(departureDate)

  return (
    <div className={`rounded-xl border ${c.bg} ${c.border} px-4 py-3 mb-4`}>
      <div className="flex items-start gap-4 flex-wrap">
        {/* Sparkline: the model's sketch of the usual shape, never measured
            prices, so the caption under it says so (open decision 12). */}
        <div className="shrink-0 w-[180px] max-w-full">
          <PricingSparkline trendData={data.trend_data} daysUntilDeparture={daysToDeparture} />
          <p className="text-[11px] leading-snug text-gray-500 mt-1" data-testid="pricing-chart-caption">{t('pricing.chartCaption')}</p>
        </div>
        {/* Text: wraps under the chart on a phone instead of squeezing beside it */}
        <div className="flex-1 min-w-[14rem]">
          <div className="flex items-center gap-2 flex-wrap mb-1">
            {/* Our own words for the model's verdict, and only for a verdict it
                gave: a missing or unknown price_status (no fare to judge) shows
                nothing. Its free-text label could quote a figure ("15% above
                the 90-day average") nobody measured, so it is never shown. */}
            {statusColors[data.price_status] && (
              <span className={`text-xs font-medium px-2 py-0.5 rounded-full ${c.badge}`} data-testid="pricing-status">
                {t(`pricing.status.${data.price_status}`)}
              </span>
            )}
            {/* A tip only when the model gave one of the two we know: any other value is no tip */}
            {(data.recommendation === 'book_now' || data.recommendation === 'wait') && (
              <span className={`text-xs font-semibold px-2 py-0.5 rounded-full ${recColors}`}>
                {data.recommendation === 'book_now' ? `✓ ${t('pricing.bookNow')}` : `⏳ ${t('pricing.considerWaiting')}`}
              </span>
            )}
            <span className="text-xs text-gray-400">{t('pricing.confidence', { level: enumLabel('level', data.confidence) })}</span>
          </div>
          {expanded && (
            <>
              <p className="text-xs text-gray-700 mb-1">{data.recommendation_detail}</p>
              {data.optimal_booking_window && (
                <p className="text-xs text-gray-500">{t('pricing.bestWindow', { window: data.optimal_booking_window })}</p>
              )}
            </>
          )}
          <button onClick={() => setExpanded(e => !e)} data-tid="results.pricing.toggle" className="text-xs text-gray-400 hover:text-gray-600 mt-1">
            {expanded ? t('toggle.less') : t('toggle.why')}
          </button>
        </div>
      </div>
      <TypicalFares fares={data.typical_fares} />
      <p className="text-xs text-gray-400 mt-2 border-t border-gray-200 pt-2">
        {/* The app's own sentence only: the model's free-text disclaimer is not shown */}
        📊 {t('pricing.estimate')}
      </p>
    </div>
  )
}

// ─── Emergency Card Section ───────────────────────────────────────────────────

function printEmergencyCard(data, destination) {
  const win = window.open('', '_blank', 'width=820,height=700')
  if (!win) return
  win.document.write(buildEmergencyCardHtml({ data, destination }))
  win.document.close()
}

function EmergencyCityCard({ card }) {
  const { t } = useTranslation('results')
  const numbers = card.emergency_numbers || {}
  const phrases = card.local_phrases || []
  const laws = card.local_laws || []
  const hospitals = card.hospitals || []
  const embassy = card.embassy

  // Per-number verification now lives only in the section header badge (item 2),
  // so the emergency card no longer renders per-number chips.
  const numButtons = [
    { key: 'police', label: t('emergency.police'), value: numbers.police, color: 'bg-blue-100 text-blue-800' },
    { key: 'ambulance', label: t('emergency.ambulance'), value: numbers.ambulance, color: 'bg-red-100 text-red-800' },
    { key: 'fire', label: t('emergency.fire'), value: numbers.fire, color: 'bg-orange-100 text-orange-800' },
    { key: 'tourist_police', label: t('emergency.touristPolice'), value: numbers.tourist_police, color: 'bg-purple-100 text-purple-800' },
  ]

  return (
    <div className="space-y-4">
      {/* Emergency numbers */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        {numButtons.map(({ key, label, value, color }) => {
          return (
            <div key={key} data-testid={`emergency-number-${key}`} className={`${color} rounded-lg px-3 py-2 text-center min-w-0 flex flex-col items-center`}>
              <p className="text-xs font-medium opacity-70">{label}</p>
              <p className="text-xl font-bold break-words max-w-full">{value || '—'}</p>
            </div>
          )
        })}
      </div>

      {/* Embassy */}
      {embassy && (
        <div className="bg-white border border-gray-200 rounded-lg p-3">
          <p className="text-sm font-semibold text-gray-800 mb-1">🏛️ {embassy.name}</p>
          <p className="text-xs text-gray-600">{embassy.address}</p>
          {embassy.phone_unverified
            ? <p className="text-xs mt-1">📞 <PhoneUnverified /></p>
            : <p className="text-xs text-gray-600 mt-1">📞 {embassy.phone} · {t('emergency.afterHours', { value: embassy.emergency_after_hours || '—' })}</p>}
          <p className="text-xs text-gray-500 mt-0.5">{embassy.hours}</p>
          {embassy.website && <a href={embassy.website} target="_blank" rel="noopener noreferrer" data-tid="results.emergency.embassy-site"
            className="text-xs text-teal-600 hover:underline mt-0.5 block">🌐 {embassy.website}</a>}
        </div>
      )}
      {!embassy && card.home_country_note && (
        <p className="text-xs text-gray-500 italic">🏠 {card.home_country_note}</p>
      )}

      {/* Hospitals */}
      {hospitals.length > 0 && (
        <div>
          <p className="text-sm font-semibold text-gray-700 mb-2">🏥 {t('emergency.hospitals')}</p>
          <div className="space-y-2">
            {hospitals.map((h, i) => (
              <div key={i} className="bg-white border border-gray-200 rounded-lg p-3">
                <p className="text-sm font-medium text-gray-800">{h.name}</p>
                {h.phone_unverified
                  ? <p className="text-xs text-gray-600">{h.address}{h.address ? ' · ' : ''}<PhoneUnverified /></p>
                  : <p className="text-xs text-gray-600">📞 {h.phone} · {h.address}</p>}
                {h.notes && <p className="text-xs text-gray-500 italic mt-0.5">{h.notes}</p>}
              </div>
            ))}
          </div>
        </div>
      )}

      <EmergencyOfficial card={card} />

      {/* Phrases */}
      {phrases.length > 0 && (
        <div>
          <p className="text-sm font-semibold text-gray-700 mb-2">💬 {t('emergency.phrases')}</p>
          <div className="overflow-x-auto rounded-lg border border-gray-200">
            <table className="w-full text-xs">
              <thead className="bg-gray-50">
                <tr>
                  <th className="text-left px-3 py-2 font-medium text-gray-600">{t('emergency.english')}</th>
                  <th className="text-left px-3 py-2 font-medium text-gray-600">{t('emergency.local')}</th>
                  <th className="text-left px-3 py-2 font-medium text-gray-600">{t('emergency.phonetic')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {phrases.map((p, i) => (
                  <tr key={i} className="bg-white">
                    <td className="px-3 py-2 text-gray-800">{p.english}</td>
                    <td className="px-3 py-2 text-gray-700">{p.local}</td>
                    <td className="px-3 py-2 text-gray-500 italic">{p.phonetic}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Local laws */}
      {laws.length > 0 && (
        <div>
          <p className="text-sm font-semibold text-gray-700 mb-2">⚖️ {t('emergency.laws')}</p>
          <div className="space-y-2">
            {laws.map((l, i) => (
              <div key={i} className={`rounded-lg px-3 py-2 border ${
                l.severity === 'critical' ? 'bg-red-50 border-red-200' :
                l.severity === 'warning' ? 'bg-amber-50 border-amber-200' :
                'bg-gray-50 border-gray-200'
              }`}>
                <p className={`text-sm font-semibold ${l.severity === 'critical' ? 'text-red-800' : l.severity === 'warning' ? 'text-amber-800' : 'text-gray-800'}`}>
                  {l.severity === 'critical' && '🚨 '}{l.law}
                </p>
                <p className="text-xs text-gray-700 mt-0.5">{l.detail}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export function EmergencyCardSection({ data, status }) {
  const { t } = useTranslation('sections')
  if (!data?.emergency_numbers && !data?.cities && status === 'waiting') return null
  if (!data) return <div className="p-4 text-sm text-gray-500">{t('emergency.unavailable')}</div>

  // Multi-city trips carry a per-stop `cities` array; single-city stays flat.
  const cities = Array.isArray(data.cities) && data.cities.length ? data.cities : null
  const isEnhancing = data._static_only
  const destination = data.destination || ''

  return (
    <div className="p-4 space-y-4">
      <VerificationConflictBanner verification={data.verification} />
      {/* Subtitle / print row */}
      <div className="flex items-center justify-between flex-wrap gap-2">
        <p className="text-xs text-gray-500">{isEnhancing ? t('emergency.loadingEmbassy') : t('emergency.printableOffline')}</p>
        <button data-tid="emergency.print" onClick={() => printEmergencyCard(data, destination)}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-white border border-gray-200 rounded-lg hover:bg-gray-50 transition-colors">
          🖨️ {t('emergency.printCard')}
        </button>
      </div>

      {/* Disclaimer */}
      <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
        ⚠️ {t('emergency.disclaimer')}
      </p>

      {cities ? (
        cities.map((c, i) => (
          <div key={i} className="border border-gray-200 rounded-xl p-3 space-y-3">
            <p className="text-sm font-bold text-gray-800 border-b border-gray-100 pb-2">📍 {c.city}</p>
            <EmergencyCityCard card={c} />
          </div>
        ))
      ) : (
        <EmergencyCityCard card={data} />
      )}
    </div>
  )
}

// ─── Packing List Section ─────────────────────────────────────────────────────

// General baggage (carry-on / checked) guidance for the route and airline(s).
// Feature-detected: renders only when the backend sent a baggage object.
// Explicitly labelled as general guidance to confirm with the airline.
export function BaggageGuidance({ baggage }) {
  const { t } = useTranslation('sections')
  if (!baggage || typeof baggage !== 'object') return null
  const carryOn = typeof baggage.carry_on === 'string' ? baggage.carry_on.trim() : ''
  const checked = typeof baggage.checked === 'string' ? baggage.checked.trim() : ''
  const notes = Array.isArray(baggage.notes) ? baggage.notes.filter(n => typeof n === 'string' && n.trim()) : []
  const airlines = Array.isArray(baggage.airlines) ? baggage.airlines.filter(a => typeof a === 'string' && a.trim()) : []
  // Verifiable trust links (feature-detected: older backend omits `sources`).
  // Only render real external http(s) links the backend provided — never fabricate.
  const sources = Array.isArray(baggage.sources)
    ? baggage.sources.filter(s =>
        s && typeof s === 'object' &&
        typeof s.url === 'string' && /^https?:\/\//i.test(s.url.trim()) &&
        typeof s.label === 'string' && s.label.trim())
    : []
  if (!carryOn && !checked && !notes.length && !sources.length) return null
  return (
    <section aria-labelledby="packing-baggage-heading" className="rounded-xl border border-sky-100 bg-gradient-to-br from-sky-50 to-indigo-50 p-3.5">
      <div className="flex items-center gap-2 mb-1">
        <span className="w-6 h-6 shrink-0 rounded-lg bg-sky-100 flex items-center justify-center"><Plane size={13} className="text-sky-700" aria-hidden="true" /></span>
        <h3 id="packing-baggage-heading" className="text-sm font-semibold text-gray-800">{t('packing.baggage.title')}</h3>
      </div>
      <p className="text-[11px] text-gray-500 mb-2.5">{t('packing.baggage.disclaimer')}</p>
      <div className="grid gap-2.5 sm:grid-cols-2">
        {carryOn && (
          <div className="rounded-lg bg-white/70 border border-sky-100 px-3 py-2">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-sky-600">{t('packing.baggage.carryOn')}</p>
            <p className="text-xs text-gray-600 leading-snug mt-0.5">{carryOn}</p>
          </div>
        )}
        {checked && (
          <div className="rounded-lg bg-white/70 border border-sky-100 px-3 py-2">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-indigo-600">{t('packing.baggage.checked')}</p>
            <p className="text-xs text-gray-600 leading-snug mt-0.5">{checked}</p>
          </div>
        )}
      </div>
      {notes.length > 0 && (
        <ul className="mt-2.5 space-y-1">
          {notes.map((n, i) => (
            <li key={i} className="flex items-start gap-1.5 text-xs text-gray-600"><Info size={12} className="mt-0.5 shrink-0 text-sky-500" aria-hidden="true" /><span>{n}</span></li>
          ))}
        </ul>
      )}
      {airlines.length > 0 && (
        <p className="mt-2.5 text-[11px] text-gray-500">{t('packing.baggage.airlines', { airlines: airlines.join(', ') })}</p>
      )}
      {sources.length > 0 && (
        <div className="mt-2.5 border-t border-sky-100 pt-2.5">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-sky-600 mb-1.5">{t('packing.baggage.sourcesTitle')}</p>
          <ul className="space-y-1">
            {sources.map((s, i) => (
              <li key={i}>
                <a href={s.url} target="_blank" rel="noopener noreferrer" data-tid="packing.baggage.source"
                  className="inline-flex items-center gap-1.5 text-xs text-teal-700 hover:underline">
                  <span className={`text-[9px] font-semibold uppercase tracking-wide rounded px-1 py-0.5 shrink-0 ${
                    s.kind === 'authority' ? 'bg-indigo-100 text-indigo-700' : 'bg-sky-100 text-sky-700'
                  }`}>
                    {s.kind === 'authority' ? t('packing.baggage.sourceAuthority') : t('packing.baggage.sourceAirline')}
                  </span>
                  <span>{s.label}</span>
                  <ExternalLink size={11} className="shrink-0 text-gray-400" aria-hidden="true" />
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

export function PackingListSection({ data, status, selections, onSavePacking }) {
  const { t } = useTranslation('sections')
  const lsKey = 'packing_checked'
  const isSavedToPlan = !!selections?.packing_list

  // Hooks must run unconditionally — the empty-state return comes after them.
  const [checkedItems, setCheckedItems] = useState(() => {
    // Plan is source of truth if available, else localStorage
    if (selections?.packing_list?.checked_items) return selections.packing_list.checked_items
    try { return JSON.parse(localStorage.getItem(lsKey) || '{}') }
    catch { return {} }
  })
  const [customItems, setCustomItems] = useState(() => {
    return selections?.packing_list?.custom_items || {}
  })
  const [customInputs, setCustomInputs] = useState({})
  // Suggested items the user has removed, keyed `${cat}::${item}` (plan is source
  // of truth if saved, else localStorage). Removed items are hidden and drop out
  // of the counts; custom items are removed from custom_items outright.
  const rmKey = 'packing_removed'
  const [removedItems, setRemovedItems] = useState(() => {
    if (selections?.packing_list?.removed_items) return selections.packing_list.removed_items
    try { return JSON.parse(localStorage.getItem(rmKey) || '{}') }
    catch { return {} }
  })

  if (!data?.categories?.length) return (
    <div className="p-4 text-sm text-gray-500">{t('packing.unavailable')}</div>
  )

  const suggestedVisibleCount = (removed) => data.categories.reduce((n, cat) =>
    n + (cat.items || []).filter(it => !removed[`${cat.name}::${it.item}`]).length, 0)

  const buildPlanState = (checked, custom, removed = removedItems) => ({
    categories: data.categories,
    luggage_note: data.luggage_note,
    checked_items: checked,
    custom_items: custom,
    removed_items: removed,
    total_items: suggestedVisibleCount(removed) + Object.values(custom).flat().length,
    checked_count: Object.entries(checked).filter(([k, v]) => v && !removed[k]).length,
  })

  const toggleItem = (catName, item) => {
    const key = `${catName}::${item}`
    setCheckedItems(prev => {
      const next = { ...prev, [key]: !prev[key] }
      try { localStorage.setItem(lsKey, JSON.stringify(next)) } catch {}
      if (isSavedToPlan) onSavePacking(buildPlanState(next, customItems))
      return next
    })
  }

  const addCustomItem = (catName) => {
    const val = customInputs[catName]?.trim()
    if (!val) return
    setCustomItems(prev => {
      const next = { ...prev, [catName]: [...(prev[catName] || []), val] }
      if (isSavedToPlan) onSavePacking(buildPlanState(checkedItems, next))
      return next
    })
    setCustomInputs(prev => ({ ...prev, [catName]: '' }))
  }

  // Remove an item from the list: a suggested item is marked removed (hidden,
  // reversible only by re-running the search); a custom item is deleted outright.
  const removeItem = (catName, item, isCustom) => {
    if (isCustom) {
      setCustomItems(prev => {
        const next = { ...prev, [catName]: (prev[catName] || []).filter(i => i !== item) }
        if (isSavedToPlan) onSavePacking(buildPlanState(checkedItems, next))
        return next
      })
      return
    }
    setRemovedItems(prev => {
      const next = { ...prev, [`${catName}::${item}`]: true }
      try { localStorage.setItem(rmKey, JSON.stringify(next)) } catch {}
      if (isSavedToPlan) onSavePacking(buildPlanState(checkedItems, customItems, next))
      return next
    })
  }

  const totalItems = suggestedVisibleCount(removedItems) + Object.values(customItems).flat().length
  const checkedCount = Object.entries(checkedItems).filter(([k, v]) => v && !removedItems[k]).length

  return (
    <div className="p-4 space-y-4">
      <BaggageGuidance baggage={data.baggage} />
      {data.luggage_note && (
        <p className="text-xs text-gray-500 bg-gray-50 border border-gray-200 rounded-lg px-3 py-2">
          🧳 {data.luggage_note}
        </p>
      )}
      <div className="flex items-center justify-between">
        <p className="text-xs text-gray-500">{t('packing.itemsPacked', { checked: checkedCount, total: totalItems })}</p>
        {isSavedToPlan ? (
          <button
            type="button"
            data-tid="packing.remove"
            onClick={() => onSavePacking(null)}
            className="flex items-center gap-1 text-xs text-teal-700 bg-teal-50 border border-teal-200 px-2.5 py-1 rounded-full hover:bg-red-50 hover:text-red-600 hover:border-red-200 transition-colors"
          >
            <Check size={11} /> {t('packing.savedRemove')}
          </button>
        ) : (
          <button
            type="button"
            data-tid="packing.save"
            onClick={() => onSavePacking(buildPlanState(checkedItems, customItems))}
            className="flex items-center gap-1 text-xs text-teal-700 bg-teal-50 border border-teal-200 px-2.5 py-1 rounded-full hover:bg-teal-100 transition-colors"
          >
            <Bookmark size={11} /> {t('packing.save')}
          </button>
        )}
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {data.categories.map(cat => (
          <div key={cat.name} className="bg-white border border-gray-200 rounded-xl p-3">
            <div className="flex items-center gap-2 mb-2">
              <span className="text-base">{cat.icon}</span>
              <span className="text-sm font-semibold text-gray-800">{cat.name}</span>
            </div>
            {cat.weather_note && (
              <p className="text-xs text-sky-700 bg-sky-50 rounded px-2 py-1 mb-2">{cat.weather_note}</p>
            )}
            <div className="space-y-1.5">
              {[...(cat.items || []).filter(it => !removedItems[`${cat.name}::${it.item}`]),
                ...(customItems[cat.name] || []).map(i => ({ item: i, essential: false, note: null, _custom: true }))].map((item, idx) => {
                const key = `${cat.name}::${item.item}`
                const isChecked = checkedItems[key]
                return (
                  <div key={idx} className="flex items-start gap-2 group">
                    <label className="flex items-start gap-2 cursor-pointer flex-1 min-w-0">
                      <input type="checkbox" data-tid="packing.item" checked={!!isChecked} onChange={() => toggleItem(cat.name, item.item)}
                        className="mt-0.5 w-4 h-4 rounded border-gray-300 text-teal-600 focus:ring-teal-400 shrink-0" />
                      <div className={`flex-1 min-w-0 ${isChecked ? 'opacity-50 line-through' : ''}`}>
                        <span className={`text-sm text-gray-700 ${item.essential ? 'font-medium' : ''}`}>{item.item}</span>
                        {item.essential && <span className="ml-1 text-xs text-red-500">*</span>}
                        {item.note && <p className="text-xs text-gray-400 mt-0.5">{item.note}</p>}
                      </div>
                    </label>
                    <button type="button" data-tid="packing.item-remove" aria-label={t('packing.removeItem', { item: item.item })}
                      onClick={() => removeItem(cat.name, item.item, item._custom)}
                      className="mt-0.5 shrink-0 text-gray-300 hover:text-red-500 focus:text-red-500 focus:outline-none transition-colors">
                      <X size={14} />
                    </button>
                  </div>
                )
              })}
            </div>
            <div className="flex gap-1.5 mt-2">
              <input type="text" data-tid="packing.add-input" value={customInputs[cat.name] || ''} placeholder={t('packing.addItem')}
                onChange={e => setCustomInputs(p => ({ ...p, [cat.name]: e.target.value }))}
                onKeyDown={e => e.key === 'Enter' && addCustomItem(cat.name)}
                className="flex-1 text-xs px-2 py-1 border border-gray-200 rounded focus:outline-none focus:ring-1 focus:ring-teal-400" />
              <button type="button" data-tid="packing.add" onClick={() => addCustomItem(cat.name)}
                className="text-xs px-2 py-1 bg-teal-50 text-teal-700 border border-teal-200 rounded hover:bg-teal-100 transition-colors">+</button>
            </div>
          </div>
        ))}
      </div>
      <p className="text-xs text-gray-400">{t('packing.essentialLegend')}</p>
    </div>
  )
}

// Build a client-side fallback itinerary from activities + hotels data
export function buildClientItinerary(activities, hotels, searchData) {
  if (!searchData) return null
  const tc = (k, o) => i18n.t(`sections:clientItinerary.${k}`, o)
  const dep = new Date(searchData.departure_date)
  const ret = searchData.return_date ? new Date(searchData.return_date) : null
  const nights = ret ? Math.round((ret - dep) / 86400000) : 7
  const actList = (activities?.results || []).filter(a => !a.error)
  const hotelName = hotels?.results?.[0]?.name || tc('yourHotel')
  const dest = searchData.destination || tc('yourDestination')

  const themes = [
    tc('themeArrival'),
    ...Array.from({ length: Math.max(0, nights - 1) }, (_, i) => tc('themeDay', { n: i + 2 })),
    tc('themeDeparture'),
  ]

  const days = []
  let actIdx = 0
  let totalCost = 0

  for (let dayNum = 1; dayNum <= nights + 1; dayNum++) {
    const dateStr = new Date(dep.getTime() + (dayNum - 1) * 86400000).toISOString().slice(0, 10)
    const isFirst = dayNum === 1
    const isLast  = dayNum === nights + 1
    const theme   = themes[Math.min(dayNum - 1, themes.length - 1)]

    let slots = []
    if (isFirst) {
      slots = [
        { time_of_day: 'morning',   activity: tc('arrive', { dest, hotel: hotelName }), location: dest, duration_hours: 3, notes: tc('arriveNote'), estimated_cost_usd: 30 },
        { time_of_day: 'afternoon', activity: tc('checkIn', { hotel: hotelName }), location: dest, duration_hours: 3, notes: tc('checkInNote'), estimated_cost_usd: 20 },
        { time_of_day: 'evening',   activity: tc('welcomeDinner'), location: dest, duration_hours: 2, notes: tc('welcomeNote'), estimated_cost_usd: 40 },
      ]
    } else if (isLast) {
      slots = [
        { time_of_day: 'morning',   activity: tc('finalBreakfast'), location: dest, duration_hours: 2, notes: tc('finalNote'), estimated_cost_usd: 25 },
        { time_of_day: 'afternoon', activity: tc('checkOut', { hotel: hotelName }), location: dest, duration_hours: 3, notes: tc('checkOutNote'), estimated_cost_usd: 25 },
        { time_of_day: 'evening',   activity: tc('departureFlight'), location: tc('airport'), duration_hours: 3, notes: tc('safeTravels'), estimated_cost_usd: 0 },
      ]
    } else {
      slots = ['morning', 'afternoon', 'evening'].map(tod => {
        if (actIdx < actList.length) {
          const a = actList[actIdx++]
          return { time_of_day: tod, activity: a.name || tc('localExploration'), location: a.location || dest, duration_hours: a.duration_hours || 2, notes: a.description || '', estimated_cost_usd: Number(a.price_usd) || 25 }
        }
        return { time_of_day: tod, activity: tc('freeTime', { dest }), location: dest, duration_hours: 3, notes: tc('freeNote'), estimated_cost_usd: 30 }
      })
    }

    const dailyCost = slots.reduce((s, sl) => s + (sl.estimated_cost_usd || 0), 0)
    totalCost += dailyCost
    const city = cityForDay(dayNum, searchData)
    days.push({ day_number: dayNum, date: dateStr, theme, slots, daily_estimated_cost_usd: dailyCost, ...(city ? { city } : {}) })
  }

  // Places from an imported link go in the same way the server puts them in
  return ensureMustInclude({ days, total_estimated_cost_usd: Math.round(totalCost), source: 'template' }, searchData)
}

// ─── My Plan Drawer ───────────────────────────────────────────────────────────

// ─── Trip Stress-Test (Trip Optimization) ────────────────────────────────────
// Lives in components/results/TripOptimization.jsx; re-exported for callers/tests.
export { StressTestSection }

export function MyPlanDrawer({ isOpen, onClose, selections, planName, onPlanNameChange, onRemoveSelection, onViewPlan, token, searchData, screenSearchData, results, loadedPlanId, onLoadPlan, onClearLoadedPlan, onClearSelections }) {
  const { t } = useTranslation('sections')
  const { t: tj } = useTranslation('journey')
  const journey = useJourney()
  const [savedTripId, setSavedTripId] = useState(null)
  const [saving, setSaving]         = useState(false)
  const [saveMsg, setSaveMsg]       = useState('')
  const [savedPlans, setSavedPlans] = useState([])
  // Saved plans keep their stops are kept as airport codes: look their cities up, so the money ledger can place a hotel by its city
  useAirportCities(savedPlans.flatMap((p) => p?.search_data?.destinations || []))
  const [loadingPlans, setLoadingPlans] = useState(false)
  const [deletingId, setDeletingId] = useState(null)
  const [sharingId, setSharingId] = useState(null)
  const { config: clientConfig } = useClientConfig()
  const sharingV2 = sharingEnabled(clientConfig)
  const [shareDialogPlan, setShareDialogPlan] = useState(null)
  const [shareMsg, setShareMsg] = useState(null)  // { id, url } | { id, error }
  const [isDragOver, setIsDragOver] = useState(false)
  const [isDragOverSaved, setIsDragOverSaved] = useState(false)
  const alertsV2 = useAlertsV2()
  const [suggestPlanId, setSuggestPlanId] = useState(null)

  const selectedCount = countSelections(selections) + Object.values(selections.itinerary_notes).filter(Boolean).length
  const estimatedCost = computePlanCost(selections, searchData)
  const budget = planBudgetStatus(selections, searchData)

  const loadPlans = async () => {
    if (!token) return
    setLoadingPlans(true)
    try {
      const res = await fetch('/api/plans', { headers: { Authorization: `Bearer ${token}` } })
      if (res.ok) setSavedPlans(await res.json())
    } finally { setLoadingPlans(false) }
  }

  useEffect(() => { if (isOpen) loadPlans() }, [isOpen])
  // Loading another plan supersedes the trip saved earlier
  useEffect(() => { if (loadedPlanId) setSavedTripId(null) }, [loadedPlanId])

  // The on-screen itinerary belongs to the plan being built from these
  // results — never to a loaded saved plan, which may be a different trip
  // and carries its own snapshot
  const liveItinerary = loadedPlanId ? null : results?.itinerary

  // Full itinerary snapshot travels with the plan so the public share card
  // can render the complete day-by-day schedule
  // Saved plans keep the items, not this search's live link evidence
  const selectionsForSave = () => {
    const days = liveItinerary?.days
    const saved = stripLinkEvidence(selections)
    if (!days?.length) return saved
    // source / price_basis travel with the snapshot: they tell every later
    // reader (plan view, share page, print, apps) that a template's slot
    // costs are fillers and not to be shown as costs
    const basis = {}
    if (liveItinerary.source) basis.source = liveItinerary.source
    if (liveItinerary.price_basis) basis.price_basis = liveItinerary.price_basis
    return { ...saved, itinerary: { days, total_estimated_cost_usd: liveItinerary.total_estimated_cost_usd, ...basis } }
  }

  // After a save: remember the trip id for "Open trip" and send the offline
  // snapshot, fire-and-forget (an older backend answers 404; ignored)
  const afterSave = async (res, isUpdate) => {
    let id = isUpdate ? loadedPlanId : null
    if (!isUpdate) { try { id = (await res.json())?.id ?? null } catch { id = null } }
    if (!id || !journey.tripsApi) return id
    // An update only snapshots when the on-screen search is the loaded plan's trip
    if (isUpdate && !searchMatchesPlan(screenSearchData, { search_data: searchData })) return id
    // Omit empty sections: the server treats null as "clear that section"
    const snapshot = Object.fromEntries(Object.entries(snapshotFromResults(results)).filter(([, v]) => v))
    if (hasSnapshotData(snapshot)) {
      try { Promise.resolve(putSnapshot(token, id, snapshot)).catch(() => {}) } catch { /* ignored */ }
    }
    return id
  }

  const save = async () => {
    if (!token) { setSaveMsg('loginToSave'); return }
    setSaving(true); setSaveMsg('')
    try {
      const isUpdate = !!loadedPlanId
      const url = isUpdate ? `/api/plans/${loadedPlanId}` : '/api/plans'
      const method = isUpdate ? 'PUT' : 'POST'
      const sel = selectionsForSave()
      const body = isUpdate
        ? JSON.stringify({ name: planName, selections: sel })
        : JSON.stringify({ name: planName, search_data: searchData, selections: sel })
      const res = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body,
      })
      if (res.ok) {
        setSaveMsg(isUpdate ? 'updated' : 'saved')
        track('plan_saved', 'results', { is_update: isUpdate })
        loadPlans()
        const tripId = await afterSave(res, isUpdate)
        setSavedTripId(journey.enabled ? tripId : null)
        if (alertsV2.on && tripId != null) setSuggestPlanId(tripId)
        setTimeout(() => { setSaveMsg(''); setSavedTripId(null) }, journey.enabled ? 8000 : 3000)
      } else setSaveMsg(await saveFailure(res))
    } catch { setSaveMsg('failed') }
    finally { setSaving(false) }
  }

  const deletePlan = async (id) => {
    if (!token) return
    setDeletingId(id)
    try {
      await fetch(`/api/plans/${id}`, { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } })
      setSavedPlans(p => p.filter(x => x.id !== id))
    } finally { setDeletingId(null) }
  }

  const sharePlan = async (id) => {
    if (!token) return
    setSharingId(id)
    try {
      const res = await fetch(`/api/plans/${id}/share`, { method: 'POST', headers: { Authorization: `Bearer ${token}` } })
      if (!res.ok) throw new Error()
      const { share_token } = await res.json()
      const url = `${window.location.origin}/share/${share_token}`
      try { await navigator.clipboard.writeText(url) } catch { /* clipboard can be unavailable */ }
      setShareMsg({ id, url })
      track('plan_shared', 'results', {})
      setTimeout(() => setShareMsg(m => (m?.id === id ? null : m)), 6000)
    } catch {
      setShareMsg({ id, error: true })
      setTimeout(() => setShareMsg(m => (m?.id === id ? null : m)), 4000)
    } finally { setSharingId(null) }
  }

  const saveAndClear = async () => {
    if (!token) { setSaveMsg('loginToSave'); return }
    setSaving(true); setSaveMsg('')
    try {
      const isUpdate = !!loadedPlanId
      const url = isUpdate ? `/api/plans/${loadedPlanId}` : '/api/plans'
      const method = isUpdate ? 'PUT' : 'POST'
      const sel = selectionsForSave()
      const body = isUpdate
        ? JSON.stringify({ name: planName, selections: sel })
        : JSON.stringify({ name: planName, search_data: searchData, selections: sel })
      const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }, body })
      if (res.ok) {
        setSaveMsg(isUpdate ? 'sentBack' : 'saved')
        loadPlans()
        onClearLoadedPlan()
        onClearSelections()
        onPlanNameChange(t('drawer.defaultPlanName'))
        setTimeout(() => setSaveMsg(''), 3000)
      } else setSaveMsg(await saveFailure(res))
    } catch { setSaveMsg('failed') }
    finally { setSaving(false) }
  }

  const handleCurrentPlanDragStart = (e) => {
    e.dataTransfer.setData('application/x-current-plan', JSON.stringify({ name: planName, selections: selectionsForSave() }))
    e.dataTransfer.effectAllowed = 'move'
  }

  return (
    <>
      {alertsV2.on && suggestPlanId != null && <WatchSuggestions planId={suggestPlanId} onDone={() => setSuggestPlanId(null)} />}
      {/* Backdrop */}
      {isOpen && <div className="fixed inset-0 bg-black/30 z-40" onClick={onClose} />}

      {/* Drawer */}
      <div className={`fixed top-0 right-0 h-full w-full max-w-sm bg-white shadow-2xl z-50 flex flex-col transform transition-transform duration-300 ${isOpen ? 'translate-x-0' : 'translate-x-full'}`}>
        {/* Header */}
        <div className="px-4 py-3 bg-gradient-to-r from-teal-700 to-teal-800 text-white shrink-0">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Bookmark size={18} />
              <h2 className="font-semibold">{t('drawer.title')}</h2>
              {selectedCount > 0 && <span className="bg-white/30 text-white text-xs font-bold px-2 py-0.5 rounded-full">{selectedCount}</span>}
              {loadedPlanId && <span className="bg-amber-200 text-amber-900 text-[10px] font-medium px-1.5 py-0.5 rounded">{t('drawer.editingSaved')}</span>}
            </div>
            <div className="flex items-center gap-3">
              {estimatedCost > 0 && (
                <div className="text-right">
                  <p className="font-bold text-sm">${fmtNumber(estimatedCost, { maximumFractionDigits: 0 })}</p>
                </div>
              )}
              <button data-tid="drawer.close" onClick={onClose} className="text-white/80 hover:text-white"><X size={18} /></button>
            </div>
          </div>
          {budget && (
            <div className={`mt-1.5 text-xs font-medium px-2.5 py-1 rounded-md inline-flex items-center gap-1.5 ${budgetTone(budget.status, true)}`}>
              <DollarSign size={11} />
              {budget.label}
              {searchData?.budget_usd && <span className="text-white/50 ml-1">{t('drawer.budgetOf', { amount: `$${fmtNumber(searchData.budget_usd)}` })}</span>}
            </div>
          )}
          {searchData?.import_source && (
            <InspiredBy source={searchData.import_source} className="mt-1.5 text-xs text-white/85 [&_a]:text-white" />
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {/* Plan name — draggable handle for sending current plan to saved */}
          <div
            draggable={selectedCount > 0}
            onDragStart={selectedCount > 0 ? handleCurrentPlanDragStart : undefined}
            className={selectedCount > 0 ? 'cursor-grab active:cursor-grabbing' : ''}
          >
            <label className="block text-xs font-semibold text-gray-500 uppercase tracking-wide mb-1">
              {t('drawer.planName')} {selectedCount > 0 && <span className="text-gray-300 font-normal normal-case">{t('drawer.dragToSend')}</span>}
            </label>
            <input type="text" data-tid="drawer.plan-name" placeholder={t('drawer.defaultPlanName')} value={planName} onChange={e => onPlanNameChange(e.target.value)}
              className="w-full px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-teal-400" />
            {selectedCount > 0 && (
              <p className="text-xs text-gray-400 mt-1 flex items-center gap-1">
                <Info size={10} /> {t('drawer.dragTip')}
              </p>
            )}
          </div>

          <CompletenessMeter selections={selections} searchData={searchData} surface="drawer"
            visaChecked={!!results?.visa && !results.visa.error} />
          <CostBreakdown selections={selections} searchData={searchData} />
          <TripTrustSummary selections={selections} sections={results} />
          {selectionsHaveTravel(selections) && (
            <CarbonFootprint mode="plan" compact searchData={searchData} selections={selections}
              itinerary={liveItinerary || selections?.itinerary} />
          )}
          <PlanExport planName={planName} planId={loadedPlanId} searchData={searchData} selections={selections} itinerary={liveItinerary} source="results" />
          <WatchTripButton plan={loadedPlanId ? { id: loadedPlanId, name: planName, search_data: searchData, selections } : null} showHint savedNote source="my_plan" />

          {/* Selected flight */}
          {selections.flight && (
            <div className="border border-sky-200 bg-sky-50 rounded-xl p-3">
              <div className="flex items-center justify-between mb-1">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-sky-700 uppercase tracking-wide"><Plane size={11}/> {t('drawer.flight')}</div>
                <button data-tid="drawer.remove.flight" onClick={() => onRemoveSelection('flight')} className="text-gray-400 hover:text-red-500"><X size={13}/></button>
              </div>
              {selections.flight.outbound ? (
                <>
                  <p className="text-xs text-gray-500 mb-0.5">{t('drawer.outbound')} <span className="font-medium text-gray-700">{selections.flight.outbound.airline}</span>{selections.flight.outbound.flight_number && <span className="text-gray-400 ml-1">{selections.flight.outbound.flight_number}</span>} · {selections.flight.outbound.origin} → {selections.flight.outbound.destination}</p>
                  {selections.flight.return && <p className="text-xs text-gray-500 mb-0.5">{t('drawer.return')} <span className="font-medium text-gray-700">{selections.flight.return.airline}</span>{selections.flight.return.flight_number && <span className="text-gray-400 ml-1">{selections.flight.return.flight_number}</span>} · {selections.flight.return.origin} → {selections.flight.return.destination}</p>}
                  <p className="text-xs font-semibold text-sky-700 mt-1">{t(selections.flight.trip_type === 'round_trip' ? 'drawer.priceRound' : 'drawer.priceOneWay', { price: selections.flight.price_usd > 0 ? `$${fmtNumber(selections.flight.price_usd)}` : '—' })}{selections.flight.price_usd > 0 && <span className="font-normal text-gray-600"> · {fareUnitLabel(selections.flight, travellersOf(searchData))}</span>}</p>
                </>
              ) : (
                <>
                  <p className="text-sm font-medium">{selections.flight.airline}{selections.flight.flight_number && <span className="text-xs text-gray-400 ml-1">{selections.flight.flight_number}</span>}</p>
                  <p className="text-xs text-gray-500">{selections.flight.origin} → {selections.flight.destination}{selections.flight.price_usd > 0 && <> · ${fmtNumber(selections.flight.price_usd)} · {fareUnitLabel(selections.flight, travellersOf(searchData))}</>}</p>
                </>
              )}
              {selections.flight.booking_url && (
                <a data-tid="drawer.book-flight" href={selections.flight.booking_url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-sky-600 hover:text-sky-800 font-medium mt-1.5"><ExternalLink size={10} /> {t('drawer.bookFlight')}</a>
              )}
              <div className="mt-1.5">
                <WatchFareButton variant="inline" trip={tripFromSearch(searchData)} source="my_plan"
                  price={cheapestFlightPrice(results?.flights)} insights={results?.flights?.price_insights} />
              </div>
            </div>
          )}

          {/* Selected multi-city flights (one per leg) */}
          {(selections.flights || []).length > 0 && (
            <div className="border border-sky-200 bg-sky-50 rounded-xl p-3">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-sky-700 uppercase tracking-wide mb-1.5"><Plane size={11}/> {t('drawer.flightsLegs', { count: selections.flights.length })}</div>
              <div className="space-y-2">
                {selections.flights.map((f, i) => (
                  <div key={i} className="flex items-start justify-between gap-2 border-t border-sky-100 pt-1.5 first:border-t-0 first:pt-0">
                    <div className="min-w-0">
                      <p className="text-xs text-gray-500">
                        <span className="font-semibold text-sky-700">{t('drawer.leg', { n: (f.leg_index ?? i) + 1 })}</span>{' '}
                        <span className="font-medium text-gray-700">{f.outbound?.airline || f.airline}</span>
                        {(f.outbound?.flight_number || f.flight_number) && <span className="text-gray-400 ml-1">{f.outbound?.flight_number || f.flight_number}</span>}
                      </p>
                      <p className="text-[11px] text-gray-500">{(f.leg_from || f.outbound?.origin || '').split(',')[0]} → {(f.leg_to || f.outbound?.destination || '').split(',')[0]}{f.leg_date ? ` · ${f.leg_date}` : ''}{f.price_usd > 0 && <> · <span className="font-semibold text-sky-700">${fmtNumber(Number(f.price_usd))}</span> · {fareUnitLabel(f, travellersOf(searchData))}</>}</p>
                    </div>
                    <button data-tid="drawer.remove.flights" onClick={() => onRemoveSelection('flights', f)} className="text-gray-400 hover:text-red-500 shrink-0"><X size={13}/></button>
                  </div>
                ))}
              </div>
              <p className="text-xs font-semibold text-sky-700 mt-2">{t('drawer.totalFlights', { amount: `$${fmtNumber(faresForParty(selections.flights, travellersOf(searchData)))}` })} <span className="font-normal text-gray-600">{partyUnitLabel(travellersOf(searchData))}</span></p>
            </div>
          )}

          {/* Selected hotel */}
          {selections.hotel && (
            <div className="border border-purple-200 bg-purple-50 rounded-xl p-3">
              <div className="flex items-center justify-between mb-1">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-purple-700 uppercase tracking-wide"><Hotel size={11}/> {t('drawer.hotel')}</div>
                <button data-tid="drawer.remove.hotel" onClick={() => onRemoveSelection('hotel')} className="text-gray-400 hover:text-red-500"><X size={13}/></button>
              </div>
              <p className="text-sm font-medium">{selections.hotel.name}</p>
              <div className="flex items-center gap-2 mt-0.5">
                {selections.hotel.star_rating > 0 && <div className="flex">{[...Array(Math.round(selections.hotel.star_rating))].map((_, j) => <Star key={j} size={9} className="text-yellow-400 fill-yellow-400" />)}</div>}
                {selections.hotel.review_score && <span className="text-xs text-gray-400">{selections.hotel.review_score}/10</span>}
              </div>
              <p className="text-xs text-gray-500 mt-0.5">{t(selections.hotel.total_price_usd ? 'drawer.hotelLineTotal' : 'drawer.hotelLine', { location: selections.hotel.location || '', price: `$${fmtNumber(selections.hotel.price_per_night_usd ?? 0)}`, total: `$${fmtNumber(selections.hotel.total_price_usd ?? 0)}` })}</p>
              {selections.hotel.booking_url && (
                <a data-tid="drawer.book-hotel" href={selections.hotel.booking_url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-purple-600 hover:text-purple-800 font-medium mt-1.5"><ExternalLink size={10} /> {t('drawer.viewBook')}</a>
              )}
              <div className="mt-1.5"><WatchHotelButton hotel={selections.hotel} searchData={searchData} source="my_plan" /></div>
            </div>
          )}

          {/* Selected activities */}
          {selections.activities.length > 0 && (
            <div className="border border-green-200 bg-green-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-green-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><MapPin size={11}/> {t('drawer.activities', { count: selections.activities.length })}</div>
              <div className="space-y-2">
                {selections.activities.map((a, i) => (
                  <div key={i} className="flex items-start justify-between border-b border-green-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <p className="text-xs font-medium text-gray-800">{a.name}</p>
                      <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-500">
                        {a.price_usd != null && <span>${a.price_usd}</span>}
                        {a.duration_hours && <span>{t('drawer.hoursShort', { h: a.duration_hours })}</span>}
                        {a.location && <span className="truncate">{a.location}</span>}
                      </div>
                      {a.booking_url && (
                        <a data-tid="drawer.book-activity" href={a.booking_url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-green-600 hover:text-green-800 font-medium mt-0.5"><ExternalLink size={9} /> {t('drawer.book')}</a>
                      )}
                      <div className="mt-0.5"><WatchActivityButton activity={a} source="my_plan" /></div>
                    </div>
                    <button data-tid="drawer.remove.activities" onClick={() => onRemoveSelection('activities', a)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Selected places */}
          {(selections.places_to_see?.length > 0) && (
            <div className="border border-lime-200 bg-lime-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-lime-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><MapIcon size={11}/> {t('drawer.places', { count: selections.places_to_see.length })}</div>
              <div className="space-y-2">
                {selections.places_to_see.map((place, i) => (
                  <div key={i} className="flex items-start justify-between border-b border-lime-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <p className="text-xs font-medium text-gray-800">{place.name}</p>
                      <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-500">
                        {place.category && <span>{place.category}</span>}
                        {place.neighbourhood && <span className="truncate">{place.neighbourhood}</span>}
                        {place.admission_fee_usd === 0 && <span className="text-green-600">{t('drawer.free')}</span>}
                      </div>
                      {place.info_url && (
                        <a data-tid="drawer.place-details" href={place.info_url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-lime-600 hover:text-lime-800 font-medium mt-0.5"><ExternalLink size={9} /> {t('drawer.details')}</a>
                      )}
                    </div>
                    <button data-tid="drawer.remove.places_to_see" onClick={() => onRemoveSelection('places_to_see', place)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Selected shopping */}
          {(selections.shopping?.length > 0) && (
            <div className="border border-rose-200 bg-rose-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-rose-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><ShoppingBag size={11}/> {t('drawer.shopping', { count: selections.shopping.length })}</div>
              <div className="space-y-2">
                {selections.shopping.map((item, i) => (
                  <div key={i} className="flex items-start justify-between border-b border-rose-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <p className="text-xs font-medium text-gray-800">{item.name}</p>
                      <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-500">
                        {item.category && <span className="truncate">{item.category}</span>}
                        {item.price_note && <span className="truncate">{item.price_note}</span>}
                      </div>
                      {item.info_url && (
                        <a data-tid="drawer.shop-details" href={item.info_url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-rose-600 hover:text-rose-800 font-medium mt-0.5"><ExternalLink size={9} /> {t('drawer.details')}</a>
                      )}
                    </div>
                    <button data-tid="drawer.remove.shopping" onClick={() => onRemoveSelection('shopping', item)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Selected gastronomy */}
          {(selections.gastronomy?.length > 0) && (
            <div className="border border-orange-200 bg-orange-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-orange-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><Utensils size={11}/> {t('drawer.gastronomy', { count: selections.gastronomy.length })}</div>
              <div className="space-y-2">
                {selections.gastronomy.map((item, i) => (
                  <div key={i} className="flex items-start justify-between border-b border-orange-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <p className="text-xs font-medium text-gray-800">{item.name}</p>
                      <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-500">
                        {item.cuisine && <span className="truncate">{item.cuisine}</span>}
                        {(item.price_tier || item.price_note) && <span className="truncate">{item.price_tier || item.price_note}</span>}
                      </div>
                      {item.info_url && (
                        <a data-tid="drawer.gastro-details" href={item.info_url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-orange-600 hover:text-orange-800 font-medium mt-0.5"><ExternalLink size={9} /> {t('drawer.details')}</a>
                      )}
                    </div>
                    <button data-tid="drawer.remove.gastronomy" onClick={() => onRemoveSelection('gastronomy', item)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Selected walking tours */}
          {(selections.walking_tours?.length > 0) && (
            <div className="border border-teal-200 bg-teal-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-teal-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><Footprints size={11}/> {t('drawer.walkingTours', { count: selections.walking_tours.length })}</div>
              <div className="space-y-2">
                {selections.walking_tours.map((tour, i) => (
                  <WalkingTourPlanRow key={tour.url || i} tour={tour}
                    onRemove={wt => onRemoveSelection('walking_tours', wt)} />
                ))}
              </div>
            </div>
          )}

          {/* Selected SIM */}
          {selections.sim && (
            <div className="border border-pink-200 bg-pink-50 rounded-xl p-3">
              <div className="flex items-center justify-between mb-1">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-pink-700 uppercase tracking-wide"><Smartphone size={11}/> {t('drawer.sim')}</div>
                <button data-tid="drawer.remove.sim" onClick={() => onRemoveSelection('sim')} className="text-gray-400 hover:text-red-500"><X size={13}/></button>
              </div>
              <p className="text-sm font-medium">{selections.sim.provider}</p>
              <p className="text-xs text-gray-500">{selections.sim.plan_name} · ${selections.sim.price_usd}</p>
              <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-500">
                {selections.sim.data_gb && <span>{t('drawer.simGb', { n: selections.sim.data_gb })}</span>}
                {selections.sim.validity_days && <span>{t('drawer.simDays', { count: selections.sim.validity_days })}</span>}
                {selections.sim.network_quality?.speed && <span className="flex items-center gap-0.5"><Wifi size={9}/>{selections.sim.network_quality.speed}</span>}
              </div>
              {selections.sim.url && (
                <a data-tid="drawer.sim-link" href={selections.sim.url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-pink-600 hover:text-pink-800 font-medium mt-1.5"><ExternalLink size={10} /> {t('drawer.getPlan')}</a>
              )}
            </div>
          )}

          {/* Selected transport */}
          {selections.getting_around?.length > 0 && (
            <div className="border border-cyan-200 bg-cyan-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-cyan-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><Bus size={11}/> {t('drawer.gettingAround', { count: selections.getting_around.length })}</div>
              <div className="space-y-2">
                {selections.getting_around.map((opt, i) => (
                  <div key={i} className="flex items-start justify-between border-b border-cyan-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <p className="text-xs font-medium text-gray-800">{opt.name}</p>
                      <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-500">
                        {opt.type && <span className="capitalize">{opt.type.replace(/_/g, ' ')}</span>}
                        {opt.scope && <span className="capitalize">{opt.scope.replace(/_/g, ' ')}</span>}
                      </div>
                      {opt.price_info && <p className="text-xs text-gray-500 mt-0.5">{opt.price_info}</p>}
                      {opt.booking_url && (
                        <a data-tid="drawer.transport-info" href={opt.booking_url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-cyan-600 hover:text-cyan-800 font-medium mt-0.5"><ExternalLink size={9} /> {t('drawer.moreInfo')}</a>
                      )}
                    </div>
                    <button data-tid="drawer.remove.getting_around" onClick={() => onRemoveSelection('getting_around', opt)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Selected intercity transport (how to get there) */}
          {selections.transport?.length > 0 && (
            <div className="border border-cyan-200 bg-cyan-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-cyan-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><TrainFront size={11}/> {t('drawer.transport', { count: selections.transport.length })}</div>
              <div className="space-y-2">
                {selections.transport.map((opt, i) => (
                  <div key={i} className="flex items-start justify-between border-b border-cyan-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <p className="text-xs font-medium text-gray-800">{opt.summary || opt.mode}</p>
                      <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-500">
                        <span>{opt.from} → {opt.to}</span>
                        {opt.duration && <span>{opt.duration}</span>}
                      </div>
                    </div>
                    <button data-tid="drawer.remove.transport" onClick={() => onRemoveSelection('transport', opt)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Selected travel insurance */}
          {selections.insurance?.length > 0 && (
            <div className="border border-emerald-200 bg-emerald-50 rounded-xl p-3" data-testid="drawer-insurance">
              <div className="text-xs font-semibold text-emerald-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><Shield size={11}/> {t('drawer.insurance', { count: selections.insurance.length })}</div>
              <div className="space-y-2">
                {selections.insurance.map((plan, i) => {
                  const planLink = [plan.booking_url, plan.info_url].find(u => typeof u === 'string' && /^https?:\/\//i.test(u.trim()))
                  return (
                  <div key={i} className="flex items-start justify-between border-b border-emerald-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <p className="text-xs font-medium text-gray-800 break-words">{plan.name}</p>
                      <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-500">
                        {plan.provider && <span className="break-words">{plan.provider}</span>}
                        {plan.plan_type && <span className="capitalize">{String(plan.plan_type).replace(/_/g, ' ')}</span>}
                      </div>
                      {plan.price_info && <p className="text-xs text-gray-500 mt-0.5 break-words">{plan.price_info}</p>}
                      {planLink && (
                        <a data-tid="drawer.insurance-info" href={planLink} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-emerald-600 hover:text-emerald-800 font-medium mt-0.5"><ExternalLink size={9} /> {t('drawer.moreInfo')}</a>
                      )}
                    </div>
                    <button data-tid="drawer.remove.insurance" onClick={() => onRemoveSelection('insurance', plan)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                  )
                })}
              </div>
            </div>
          )}

          {/* Selected place facts */}
          {selections.place_facts?.length > 0 && (
            <div className="border border-orange-200 bg-orange-50 rounded-xl p-3" data-testid="drawer-place-facts">
              <div className="text-xs font-semibold text-orange-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><BookOpen size={11}/> {t('drawer.placeFacts', { count: selections.place_facts.length })}</div>
              <div className="space-y-2">
                {selections.place_facts.map((fact) => (
                  <div key={fact.id} className="flex items-start justify-between border-b border-orange-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <SelectedFact fact={fact} />
                    </div>
                    <button data-tid="drawer.remove.place_facts" aria-label={t('drawer.removeFact')} onClick={() => onRemoveSelection('place_facts', fact)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Selected layover details */}
          {selections.layovers?.length > 0 && (
            <div className="border border-teal-200 bg-teal-50 rounded-xl p-3" data-testid="drawer-layovers">
              <div className="text-xs font-semibold text-teal-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><Info size={11}/> {t('drawer.layovers', { count: selections.layovers.length })}</div>
              <div className="space-y-2">
                {selections.layovers.map((lo) => (
                  <div key={layoverKey(lo)} className="flex items-start justify-between border-b border-teal-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <p className="text-xs font-medium text-gray-800">{lo.title}</p>
                      {lo.summary && <p className="text-xs text-gray-500 mt-0.5 line-clamp-2">{lo.summary}</p>}
                      {(lo.bullets || []).length > 0 && (
                        <ul className="text-[11px] text-gray-500 space-y-0.5 list-disc pl-4 mt-1">
                          {lo.bullets.slice(0, 3).map((b, i) => <li key={i}>{b}</li>)}
                        </ul>
                      )}
                      {(lo.sources || []).filter(s => /^https?:\/\//i.test(s?.url || '')).map((s, i) => (
                        <a key={i} data-tid="drawer.layover-source" href={s.url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-teal-600 hover:text-teal-800 font-medium mt-0.5"><ExternalLink size={9} /> {s.title || s.publisher || t('drawer.source')}</a>
                      ))}
                    </div>
                    <button data-tid="drawer.remove.layovers" aria-label={t('drawer.removeLayover')} onClick={() => onRemoveSelection('layovers', lo)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Selected tips */}
          {selections.tips?.length > 0 && (
            <div className="border border-amber-200 bg-amber-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-amber-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><Lightbulb size={11}/> {t('drawer.tips', { count: selections.tips.length })}</div>
              <div className="space-y-2">
                {selections.tips.map((tip, i) => (
                  <div key={i} className="flex items-start justify-between border-b border-amber-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <div className="flex items-center gap-1.5">
                        <p className="text-xs font-medium text-gray-800">{tip.title}</p>
                        {tip.severity && <span className={`px-1 py-0.5 rounded text-[10px] font-medium ${tip.severity === 'danger' ? 'bg-red-100 text-red-700' : tip.severity === 'warning' ? 'bg-yellow-100 text-yellow-700' : 'bg-blue-100 text-blue-700'}`}>{t(`drawer.severity.${tip.severity}`, { defaultValue: tip.severity })}</span>}
                      </div>
                      {tip.body && <p className="text-xs text-gray-500 mt-0.5 line-clamp-2">{tip.body}</p>}
                      {tip.source_url && (
                        <a data-tid="drawer.tip-source" href={tip.source_url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs text-amber-600 hover:text-amber-800 font-medium mt-0.5"><ExternalLink size={9} /> {t('drawer.source')}</a>
                      )}
                    </div>
                    <button data-tid="drawer.remove.tips" onClick={() => onRemoveSelection('tips', tip)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Selected events */}
          {selections.events?.length > 0 && (
            <div className="border border-fuchsia-200 bg-fuchsia-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-fuchsia-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><PartyPopper size={11}/> {t('drawer.events', { count: selections.events.length })}</div>
              <div className="space-y-2">
                {selections.events.map((ev, i) => (
                  <div key={i} className="flex items-start justify-between border-b border-fuchsia-100 last:border-0 pb-1.5 last:pb-0">
                    <div className="flex-1 min-w-0 mr-2">
                      <p className="text-xs font-medium text-gray-800">{ev.name}</p>
                      <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-500">
                        {ev.category && <span className="capitalize">{ev.category}</span>}
                        {formatEventDates(ev.start_date, ev.end_date) && <span>{formatEventDates(ev.start_date, ev.end_date)}</span>}
                        {ev.price && <span>{ev.price}</span>}
                      </div>
                      {ev.location && <p className="text-xs text-gray-500 mt-0.5">{ev.location}</p>}
                    </div>
                    <button data-tid="drawer.remove.events" onClick={() => onRemoveSelection('events', ev)} className="text-gray-400 hover:text-red-500 shrink-0 mt-0.5"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Itinerary notes */}
          {Object.entries(selections.itinerary_notes).filter(([,v]) => v).length > 0 && (
            <div className="border border-teal-200 bg-teal-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-teal-700 uppercase tracking-wide mb-2 flex items-center gap-1.5"><PenLine size={11}/> {t('drawer.notes')}</div>
              <div className="space-y-1.5">
                {Object.entries(selections.itinerary_notes).filter(([,v]) => v).map(([k, v]) => (
                  <div key={k}><p className="text-xs text-teal-600 font-medium capitalize">{k.replace('-', ' – ')}</p><p className="text-xs text-gray-700">{v}</p></div>
                ))}
              </div>
            </div>
          )}

          {/* Selected itinerary slots */}
          {(selections.itinerary_slots?.length > 0) && (
            <div className="border border-teal-200 bg-teal-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-teal-700 uppercase tracking-wide mb-2 flex items-center gap-1.5">
                <Calendar size={11}/> {t('drawer.itinerarySlots', { count: selections.itinerary_slots.length })}
              </div>
              <div className="space-y-1.5">
                {selections.itinerary_slots.map((slot, i) => (
                  <div key={i} className="flex items-start justify-between">
                    <div className="flex-1 min-w-0 mr-2">
                      <p className="text-xs font-medium text-gray-800 truncate">{slot.activity}</p>
                      <p className="text-xs text-teal-500">{timeRange(slot) ? slotWhen(slot) : t('drawer.daySlot', { day: slot.day_number, tod: t(`drawer.tod.${slot.time_of_day}`, { defaultValue: slot.time_of_day }) })}</p>
                    </div>
                    <button data-tid="drawer.remove.itinerary_slots" onClick={() => onRemoveSelection('itinerary_slots', slot)} className="text-gray-400 hover:text-red-500 shrink-0"><X size={12}/></button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {selections.packing_list && (
            <div className="border border-teal-200 bg-teal-50/60 rounded-xl p-3">
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm font-semibold text-teal-800 flex items-center gap-1.5">
                  <ShoppingBag size={14} /> {t('packing.title')}
                </span>
                <button
                  data-tid="drawer.remove.packing_list"
                  onClick={() => onRemoveSelection('packing_list')}
                  className="text-teal-400 hover:text-red-500 transition-colors"
                >
                  <X size={13} />
                </button>
              </div>
              <div className="flex items-center justify-between text-xs text-teal-700 mb-1.5">
                <span>{t('packing.itemsPacked', { checked: selections.packing_list.checked_count ?? 0, total: selections.packing_list.total_items ?? 0 })}</span>
                <span className="text-teal-500">{Math.round(((selections.packing_list.checked_count ?? 0) / Math.max(1, selections.packing_list.total_items ?? 1)) * 100)}%</span>
              </div>
              <div className="h-1.5 bg-teal-200 rounded-full overflow-hidden mb-2">
                <div
                  className="h-full bg-teal-600 rounded-full transition-all duration-300"
                  style={{ width: `${Math.round(((selections.packing_list.checked_count ?? 0) / Math.max(1, selections.packing_list.total_items ?? 1)) * 100)}%` }}
                />
              </div>
              <div className="flex flex-wrap gap-1">
                {(selections.packing_list.categories || []).map(cat => (
                  <span key={cat.name} className="text-[10px] bg-teal-100 text-teal-700 px-1.5 py-0.5 rounded-full">
                    {cat.icon} {cat.name}
                  </span>
                ))}
              </div>
            </div>
          )}

          {selectedCount === 0 && (
            <div
              className={`border-2 border-dashed rounded-xl py-8 px-4 text-center transition-all ${isDragOver ? 'border-teal-400 bg-teal-50 scale-[1.02]' : 'border-gray-200 text-gray-400'}`}
              onDragOver={(e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; setIsDragOver(true) }}
              onDragLeave={() => setIsDragOver(false)}
              onDrop={(e) => {
                e.preventDefault(); setIsDragOver(false)
                try {
                  const plan = JSON.parse(e.dataTransfer.getData('application/json'))
                  if (plan?.selections) onLoadPlan(plan)
                } catch {}
              }}
            >
              <Bookmark size={32} className={`mx-auto mb-2 ${isDragOver ? 'text-teal-400 opacity-80' : 'opacity-30'}`} />
              {isDragOver
                ? <p className="text-sm text-teal-600 font-medium">{t('drawer.dropLoad')}</p>
                : <>
                    <p className="text-sm">{t('drawer.selectLine1')}<br/>{t('drawer.selectLine2')}</p>
                    <p className="text-xs mt-2 text-gray-300">{t('drawer.orDrag')}</p>
                  </>
              }
            </div>
          )}

          {/* Save buttons */}
          <div className="flex gap-2">
            {loadedPlanId && (
              <button data-tid="drawer.new" onClick={() => { onClearLoadedPlan(); onPlanNameChange(t('drawer.defaultPlanName')) }}
                className="px-3 py-2.5 border border-gray-300 text-gray-600 font-medium rounded-xl text-sm hover:bg-gray-50 transition-all shrink-0">
                {t('drawer.new')}
              </button>
            )}
            <button data-tid="drawer.save" onClick={save} disabled={saving || selectedCount === 0}
              className="flex-1 flex items-center justify-center gap-2 py-2.5 bg-teal-700 text-white font-semibold rounded-xl hover:bg-teal-800 disabled:opacity-50 text-sm transition-all">
              {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
              {saving ? t('drawer.saving') : loadedPlanId ? t('drawer.update') : t('drawer.savePlan')}
            </button>
          </div>
          {selectedCount > 0 && (
            <button data-tid="drawer.archive" onClick={saveAndClear} disabled={saving}
              className="w-full flex items-center justify-center gap-2 py-2 border border-slate-300 text-slate-600 font-medium rounded-xl text-xs hover:bg-slate-50 hover:border-slate-400 transition-all disabled:opacity-50">
              <Bookmark size={12} /> {t('drawer.archive')}
            </button>
          )}
          {saveMsg && (
            <p className={`text-sm text-center font-medium ${saveMsg === 'failed' || isPlanLimit(saveMsg) ? 'text-red-600' : 'text-green-600'}`}>
              {isPlanLimit(saveMsg) ? t(`errors:${saveMsg}`) : t(`drawer.msg.${saveMsg}`)}
              {journey.enabled && savedTripId && saveMsg !== 'failed' && !isPlanLimit(saveMsg) && (
                <>{' '}<Link data-tid="drawer.open-trip" to={tripPath(savedTripId)} className="underline text-teal-700">{tj('saved.openTrip')}</Link></>
              )}
            </p>
          )}

          {/* Saved plans — drop zone for current plan */}
          <div
            onDragOver={(e) => {
              if (e.dataTransfer.types.includes('application/x-current-plan')) {
                e.preventDefault(); e.dataTransfer.dropEffect = 'move'; setIsDragOverSaved(true)
              }
            }}
            onDragLeave={() => setIsDragOverSaved(false)}
            onDrop={(e) => {
              if (e.dataTransfer.types.includes('application/x-current-plan')) {
                e.preventDefault(); setIsDragOverSaved(false); saveAndClear()
              }
            }}
          >
            <h3 className={`text-xs font-semibold uppercase tracking-wide mb-2 px-2 py-1.5 rounded-lg transition-all ${isDragOverSaved ? 'bg-teal-100 text-teal-700 border-2 border-dashed border-teal-400' : 'text-gray-500'}`}>
              {isDragOverSaved ? t('drawer.dropHere') : t('drawer.savedPlans')}
            </h3>
            {isOpen && <PlanInvites token={token} onAccepted={loadPlans} className="mb-2" />}
            {loadingPlans && <div className="text-xs text-gray-400 text-center py-2">{t('drawer.loading')}</div>}
            {savedPlans.length === 0 && !loadingPlans && !isDragOverSaved && (
              <p className="text-xs text-gray-300 text-center py-2">{t('drawer.noSaved')}</p>
            )}
            <div className="space-y-2">
              {savedPlans.map(plan => {
                const planCost = computePlanCost(plan.selections, plan.search_data)
                const planBudget = planBudgetStatus(plan.selections, plan.search_data)
                const isLoaded = loadedPlanId === plan.id
                return (
                  <div key={plan.id}
                    draggable
                    onDragStart={(e) => { e.dataTransfer.setData('application/json', JSON.stringify(plan)); e.dataTransfer.effectAllowed = 'copy' }}
                    className={`border rounded-lg px-3 py-2 cursor-grab active:cursor-grabbing transition-all ${isLoaded ? 'border-teal-400 bg-teal-50 ring-1 ring-teal-300' : 'border-gray-200 bg-gray-50 hover:border-gray-300'}`}
                  >
                    <div className="flex items-center justify-between">
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium text-gray-800 truncate flex items-center gap-1">
                          {plan.search_data?.import_source && <Link2 size={12} className="shrink-0 text-amber-600" aria-label={t('drawer.fromLink')} />}
                          <span className="truncate">{plan.name}</span>
                        </p>
                        <div className="flex items-center gap-2 mt-0.5">
                          <p className="text-xs text-gray-400">{plan.created_at ? fmtDate(plan.created_at.slice(0, 10), { dateStyle: 'medium', timeZone: 'UTC' }) : ''}</p>
                          {planCost > 0 && <span className="text-xs font-medium text-teal-600">${fmtNumber(planCost, { maximumFractionDigits: 0 })}</span>}
                          {planBudget && (
                            <span className={`text-[10px] font-medium px-1.5 py-0.5 rounded-full ${budgetTone(planBudget.status)}`}>
                              {planBudget.label}
                            </span>
                          )}
                        </div>
                      </div>
                      <button data-tid="drawer.delete-plan" onClick={() => deletePlan(plan.id)} disabled={deletingId === plan.id}
                        className="ml-2 text-gray-400 hover:text-red-500 transition-colors shrink-0">
                        {deletingId === plan.id ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />}
                      </button>
                    </div>
                    <div className="flex gap-1.5 mt-1.5">
                      <button data-tid="drawer.load-plan" onClick={() => onLoadPlan(plan)}
                        className={`flex-1 flex items-center justify-center gap-1.5 py-1 rounded-md text-xs font-medium transition-colors ${isLoaded ? 'bg-teal-700 text-white' : 'bg-white border border-gray-300 text-gray-700 hover:bg-teal-50 hover:border-teal-400 hover:text-teal-700'}`}>
                        {isLoaded ? <><Check size={11} /> {t('drawer.loaded')}</> : <><RefreshCw size={11} /> {t('drawer.load')}</>}
                      </button>
                      <WatchFareButton variant="card" label={t('drawer.watch')} trip={tripFromPlan(plan)} source="saved_plan" />
                      <button data-tid="drawer.view-plan" onClick={() => onViewPlan(plan)}
                        className="flex-1 flex items-center justify-center gap-1.5 py-1 bg-white border border-gray-300 rounded-md text-xs font-medium text-gray-700 hover:bg-teal-50 hover:border-teal-400 hover:text-teal-700 transition-colors">
                        <Eye size={11} /> {t('drawer.view')}
                      </button>
                      {sharingV2 ? (
                        <button data-tid="drawer.share-link" onClick={() => setShareDialogPlan(plan)}
                          title={t('drawer.shareTitle')}
                          className="flex-1 flex items-center justify-center gap-1.5 py-1 bg-white border border-gray-300 rounded-md text-xs font-medium text-gray-700 hover:bg-violet-50 hover:border-violet-400 hover:text-violet-700 transition-colors">
                          <Share2 size={11} /> {t('drawer.share')}
                        </button>
                      ) : (
                      <button data-tid="drawer.share-plan" onClick={() => sharePlan(plan.id)} disabled={sharingId === plan.id}
                        title={t('drawer.shareTitle')}
                        className="flex-1 flex items-center justify-center gap-1.5 py-1 bg-white border border-gray-300 rounded-md text-xs font-medium text-gray-700 hover:bg-violet-50 hover:border-violet-400 hover:text-violet-700 transition-colors">
                        {sharingId === plan.id ? <Loader2 size={11} className="animate-spin" /> : <Share2 size={11} />} {t('drawer.share')}
                      </button>
                      )}
                    </div>
                    <WatchTripButton plan={plan} source="saved_plan" className="mt-1.5" />
                    <PublishIdeaButton kind="plan" planId={plan.id} tid="drawer.publish-idea" className="mt-1.5 min-h-[44px] w-full rounded-md border border-gray-300 bg-white px-2 text-xs font-medium text-gray-700 hover:bg-teal-50" />
                    {shareMsg?.id === plan.id && (
                      shareMsg.error
                        ? <p className="text-[11px] text-red-500 mt-1">{t('drawer.shareError')}</p>
                        : <p className="text-[11px] text-violet-600 mt-1 break-all">🔗 {t('drawer.linkCopied', { url: shareMsg.url })}</p>
                    )}
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </div>
      {sharingV2 && shareDialogPlan && (
        <ShareDialog kind="plan" planId={shareDialogPlan.id} onClose={() => setShareDialogPlan(null)} />
      )}
    </>
  )
}

// Date-only ISO string -> localized day, pinned to UTC so it never shifts
const fmtDay = (d) => (d ? fmtDate(`${String(d).slice(0, 10)}T12:00:00Z`, { dateStyle: 'medium', timeZone: 'UTC' }) : '')

// ─── Search Panel ─────────────────────────────────────────────────────────────

function SearchPanel({ searchData, isOpen, onToggle, onUpdateSearch }) {
  const { t } = useTranslation('sections')
  const today = new Date().toISOString().split('T')[0]
  // Item 6: display city names, not IATA codes.
  const cityNameFn = useAirportCities([searchData.origin, searchData.destination, ...(searchData.destinations || [])].filter(Boolean))
  const nm = cityNameFn || ((v) => v)
  const [form, setForm] = useState({
    ...searchData,
    budget_usd: searchData.budget_usd ?? '',
    return_date: searchData.return_date ?? '',  // one-way searches carry null
    adults: searchData.adults ?? Math.max(1, searchData.num_travelers ?? 1),
    seniors: searchData.seniors ?? 0,
    children: searchData.children ?? 0,
    infants: searchData.infants ?? 0,
    accessibility_needs: searchData.accessibility_needs ?? [],
    serendipity: searchData.serendipity ?? 0.5,
    // A search from before trip types existed: no return date = one way
    trip_type: tripTypeForSearch(searchData),
  })
  // Intermediate stops (multi-city): the journey-ordered `destinations` list
  // carries the final destination last, so everything before it is a stop on
  // the way. Edited here as {city, nights(string)} rows, mirroring SearchPage.
  const [stops, setStops] = useState(() => {
    const journey = searchData.destinations || []
    return journey.slice(0, -1).map((city, i) => ({
      city,
      nights: searchData.destination_nights?.[i] != null ? String(searchData.destination_nights[i]) : '',
    }))
  })
  const { t: tSearch } = useTranslation('search')
  const { config: cfg } = useClientConfig()
  const tripOptionsOn = featureOn(cfg, 'trip_type')
  const carbonDialOn = featureOn(cfg, 'carbon_appetite')
  const oneWay = tripOptionsOn && form.trip_type === 'one_way'
  const INTEREST_LIST = ['food','history','adventure','culture','nature','shopping','nightlife','wellness','art','family']
  const toggle = (id) => setForm(f => ({ ...f, interests: f.interests.includes(id) ? f.interests.filter(i=>i!==id) : [...f.interests, id] }))
  const inputClass = "w-full px-2.5 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-teal-400 text-sm bg-white"
  const handleSubmit = (e) => {
    e.preventDefault()
    const num_travelers = Math.max(1, (form.adults || 0) + (form.seniors || 0) + (form.children || 0) + (form.infants || 0))
    // Journey order: stops along the way first, the To city (final
    // destination) last — rebuilt from the stops editor, mirroring SearchPage.
    const cleanStops = stops.map(s => ({ city: (s.city || '').trim(), nights: s.nights })).filter(s => s.city)
    const parseNights = (v) => {
      const n = parseInt(v, 10)
      return Number.isFinite(n) && n > 0 ? n : null
    }
    const destinations = cleanStops.length ? [...cleanStops.map(s => s.city), form.destination] : null
    const destination_nights = cleanStops.length ? [...cleanStops.map(s => parseNights(s.nights)), null] : null
    onUpdateSearch({ ...form, ...tripOptionsPayload(form), num_travelers, destinations, destination_nights, return_date: apiReturnDate(form.return_date), budget_usd: form.budget_usd ? parseFloat(form.budget_usd) : null })
  }

  return (
    <div className="bg-white border-b border-gray-200">
      <button data-tid="searchPanel.toggle" onClick={onToggle} className="w-full flex items-center justify-between px-4 py-2.5 hover:bg-gray-50 transition-colors text-sm min-w-0">
        <div className="flex items-center gap-2 text-gray-700 font-medium min-w-0 flex-1">
          <RefreshCw size={14} className="text-teal-500 shrink-0" />
          <span className="shrink-0">{t('searchPanel.title')}</span>
          <span className="text-gray-400 font-normal text-xs truncate hidden sm:inline">
            {nm(searchData.origin)} {searchData.trip_type === 'one_way' ? '→' : '⇄'} {nm(searchData.destination)} · {fmtDay(searchData.departure_date)}{searchData.trip_type === 'one_way' ? ` · ${tSearch('tripOptions.tripType.oneWay')}` : ''} · {t('searchPanel.travelersCount', { count: searchData.num_travelers })}
          </span>
        </div>
        {isOpen ? <ChevronUp size={16} className="text-gray-400 shrink-0" /> : <ChevronDown size={16} className="text-gray-400 shrink-0" />}
      </button>

      {isOpen && (
        <form onSubmit={handleSubmit} className="px-4 pb-4 space-y-3 border-t border-gray-100">
          {tripOptionsOn && <TripTypeToggle tidPrefix="searchPanel" className="pt-3" value={form.trip_type} onChange={v => setForm(f => ({ ...f, trip_type: v }))} />}
          <div className={`grid grid-cols-2 md:grid-cols-4 gap-3${tripOptionsOn ? '' : ' pt-3'}`}>
            <AirportSearch label={t('searchPanel.from')} value={form.origin} onChange={v=>setForm(f=>({...f,origin:v}))} placeholder={t('searchPanel.originPh')} required />
            <AirportSearch label={t('searchPanel.to')} value={form.destination} onChange={v=>setForm(f=>({...f,destination:v}))} placeholder={t('searchPanel.destPh')} required />
            <div><label className="block text-xs font-medium text-gray-600 mb-1">{t('searchPanel.departure')}</label><input type="date" data-tid="searchPanel.departure" value={form.departure_date} min={today} onChange={e=>setForm(f=>({...f,departure_date:e.target.value}))} className={inputClass} /></div>
            <div>
              <label htmlFor="searchPanel-return" className="block text-xs font-medium text-gray-600 mb-1">{oneWay ? tSearch('tripOptions.tripType.tripEnds') : t('searchPanel.return')}</label>
              <input id="searchPanel-return" type="date" data-tid="searchPanel.return" value={form.return_date} min={form.departure_date} required={tripOptionsOn && !oneWay}
                aria-describedby={oneWay ? 'searchPanel-return-hint' : undefined}
                onChange={e=>setForm(f=>({...f,return_date:e.target.value}))} className={inputClass} />
              {oneWay && <p id="searchPanel-return-hint" className="mt-1 text-[11px] leading-snug text-gray-500">{tSearch('tripOptions.tripType.tripEndsHint')}</p>}
            </div>
          </div>
          {/* Intermediate stops — visited on the way to the To city (multi-city) */}
          <div className="space-y-2">
            {stops.map((stop, i) => (
              <div key={i} className="flex items-end gap-2">
                <div className="flex-1">
                  <AirportSearch label={tSearch('stops.label', { n: i + 1 })} value={stop.city}
                    onChange={v => setStops(s => s.map((x, j) => (j === i ? { ...x, city: v } : x)))}
                    placeholder={tSearch('stops.placeholder')} required />
                </div>
                <div className="w-24">
                  <label className="block text-xs font-medium text-gray-600 mb-1">{tSearch('stops.nights')} <span className="text-gray-400">{tSearch('stops.optional')}</span></label>
                  <input data-tid="searchPanel.stop-nights" type="number" min="1" max="30" value={stop.nights}
                    onChange={e => setStops(s => s.map((x, j) => (j === i ? { ...x, nights: e.target.value } : x)))}
                    placeholder={tSearch('stops.auto')} className={inputClass} />
                </div>
                <button type="button" title={tSearch('stops.remove')} data-tid="searchPanel.stop-remove"
                  onClick={() => setStops(s => s.filter((_, j) => j !== i))}
                  className="mb-1 p-2 rounded-lg border border-gray-200 text-gray-400 hover:text-red-500 hover:border-red-200 transition-colors">
                  <X size={14} />
                </button>
              </div>
            ))}
            {stops.length < 3 && (
              <button type="button" data-tid="searchPanel.stop-add"
                onClick={() => setStops(s => [...s, { city: '', nights: '' }])}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-teal-600 hover:text-teal-800 transition-colors">
                <Plus size={13} /> {tSearch('stops.add')}
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div>
              <NationalitySearch
                label={t('searchPanel.nationality')}
                value={form.nationality}
                onChange={v => setForm(f => ({ ...f, nationality: v }))}
                placeholder={t('searchPanel.nationalityPh')}
              />
            </div>
            <div><label className="block text-xs font-medium text-gray-600 mb-1">{t('searchPanel.budget')}</label><input type="number" data-tid="searchPanel.budget" value={form.budget_usd} min="0" step="1" onChange={e=>setForm(f=>({...f,budget_usd:e.target.value}))} placeholder={t('searchPanel.optional')} className={inputClass} /></div>
            <div className="col-span-2">
              <label className="block text-xs font-medium text-gray-600 mb-1">{t('searchPanel.travelers')}</label>
              <TravelerPanel form={form} setForm={setForm} />
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <TagInput label={t('searchPanel.permits')} value={form.residence_permits} onChange={v=>setForm(f=>({...f,residence_permits:v}))} placeholder={t('searchPanel.permitsPh')} />
            <TagInput label={t('searchPanel.visas')} value={form.existing_visas} onChange={v=>setForm(f=>({...f,existing_visas:v}))} placeholder={t('searchPanel.visasPh')} />
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1">{t('searchPanel.interests')}</label>
            <div className="flex flex-wrap gap-1.5">
              {INTEREST_LIST.map(id => (
                <button key={id} type="button" data-tid={`searchPanel.interest.${id}`} onClick={()=>toggle(id)}
                  className={`px-2.5 py-1 rounded-full text-xs font-medium border transition-all ${form.interests.includes(id)?'bg-teal-700 border-teal-600 text-white':'bg-white border-gray-200 text-gray-600 hover:border-teal-300'}`}>
                  {INTEREST_LABELS[id] || id}
                </button>
              ))}
            </div>
          </div>
          {/* Serendipity / Discovery-style dial */}
          <div className="max-w-md">
            <div className="flex items-center justify-between mb-1">
              <label htmlFor="searchPanel-serendipity" className="block text-xs font-medium text-gray-600">{tSearch('dial.label')}</label>
              <span className="text-xs font-semibold text-teal-600">
                {form.serendipity < 0.33 ? tSearch('dial.classics') : form.serendipity > 0.66 ? tSearch('dial.gems') : tSearch('dial.balanced')}
              </span>
            </div>
            <input id="searchPanel-serendipity" data-tid="searchPanel.serendipity" type="range" min="0" max="1" step="0.05"
              value={form.serendipity ?? 0.5}
              onChange={e => setForm(f => ({ ...f, serendipity: parseFloat(e.target.value) }))}
              className="w-full accent-teal-600 cursor-pointer" aria-label={tSearch('dial.aria')} />
            <div className="flex justify-between text-[11px] text-gray-400 mt-0.5">
              <span>{tSearch('dial.iconic')}</span>
              <span>{tSearch('dial.offBeaten')}</span>
            </div>
          </div>
          {carbonDialOn && (
            <div className="max-w-md">
              <CarbonAppetiteSlider tidPrefix="searchPanel" labelClass="block text-xs font-medium text-gray-600"
                value={form.carbon_appetite} onChange={v => setForm(f => ({ ...f, carbon_appetite: v }))} />
            </div>
          )}
          {/* Trip pace: how full each day's itinerary is (optional) */}
          <div>
            <label className="block text-xs font-medium text-gray-600 mb-1" id="searchPanel-pace-label">{tSearch('pace.label')}</label>
            <div role="radiogroup" aria-labelledby="searchPanel-pace-label" className="flex flex-wrap gap-1.5">
              {PACE_VALUES.map((value) => {
                const selected = normalizePace(form.pace) === value
                return (
                  <button key={value} type="button" role="radio" aria-checked={selected}
                    data-tid={`searchPanel.pace-${value}`}
                    onClick={() => setForm(f => ({ ...f, pace: value }))}
                    className={`px-2.5 py-1 rounded-full text-xs font-medium border transition-all ${selected ? 'bg-teal-700 border-teal-600 text-white' : 'bg-white border-gray-200 text-gray-600 hover:border-teal-300'}`}>
                    {tSearch(`pace.${value}`)}
                  </button>
                )
              })}
            </div>
            <p className="mt-1 text-[11px] text-gray-400">{tSearch('pace.hint')}</p>
          </div>
          <button type="submit" data-tid="searchPanel.update" className="flex items-center gap-2 px-5 py-2 bg-teal-700 text-white text-sm font-semibold rounded-lg hover:bg-teal-800 transition-colors">
            <RefreshCw size={14} /> {t('searchPanel.update')}
          </button>
        </form>
      )}
    </div>
  )
}

export { SearchPanel }

// ─── Layover Optimizer ──────────────────────────────────────────────────────

function LayoverModal({ info, onClose }) {
  const { t } = useTranslation('sections')
  if (!info) return null
  const { city, airport, duration_hours, status, data, message } = info
  const label = city || airport
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm" onClick={onClose}>
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-lg mx-4 overflow-hidden" onClick={e => e.stopPropagation()}>
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100 bg-gradient-to-r from-teal-50 to-white">
          <h3 className="font-bold text-lg text-gray-800 flex items-center gap-2">
            ✈️ {t('layover.title', { hours: duration_hours, place: label })}
          </h3>
          <button data-tid="layover.close" onClick={onClose} className="text-gray-400 hover:text-gray-600 transition-colors"><X size={18} /></button>
        </div>
        <div className="px-6 py-5 max-h-[70vh] overflow-y-auto space-y-4">
          {status === 'loading' && (
            <div className="flex items-center gap-3 text-gray-500 text-sm py-6 justify-center">
              <Loader2 size={18} className="animate-spin text-teal-500" /> {t('layover.planning')}
            </div>
          )}
          {status === 'error' && (
            <p className="text-sm text-red-600">{message || t('layover.error')}</p>
          )}
          {status === 'done' && data && (
            <>
              <div className={`flex items-start gap-2.5 rounded-xl p-3 border ${data.feasible_to_exit ? 'bg-green-50 border-green-200' : 'bg-amber-50 border-amber-200'}`}>
                <span className="text-lg">{data.feasible_to_exit ? '🏙️' : '🛋️'}</span>
                <div>
                  <p className={`text-sm font-semibold ${data.feasible_to_exit ? 'text-green-800' : 'text-amber-800'}`}>
                    {data.feasible_to_exit ? t('layover.canLeave') : t('layover.stayAirside')}
                  </p>
                  {data.verdict_summary && <p className="text-xs text-gray-600 mt-0.5">{data.verdict_summary}</p>}
                  {data.feasible_to_exit && data.usable_city_hours > 0 && (
                    <p className="text-xs text-gray-500 mt-0.5">{t('layover.usableHours', { hours: data.usable_city_hours })}</p>
                  )}
                </div>
              </div>

              {data.transit_visa && (
                <div className="flex items-start gap-2 text-sm">
                  <Shield size={14} className={`mt-0.5 shrink-0 ${data.transit_visa.required ? 'text-amber-500' : 'text-green-500'}`} />
                  <p className="text-gray-700">
                    <span className="font-semibold">{data.transit_visa.required ? t('layover.visaRequired') : t('layover.visaNotNeeded')}{' '}</span>
                    {data.transit_visa.notes}
                  </p>
                </div>
              )}

              {(data.plan || []).length > 0 && (
                <div>
                  <p className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-2">{t('layover.miniPlan')}</p>
                  <div className="space-y-2">
                    {data.plan.map((step, i) => (
                      <div key={i} className="flex items-start gap-2.5 border border-gray-100 rounded-lg p-2.5">
                        <span className="shrink-0 px-2 py-0.5 rounded-full bg-teal-50 text-teal-700 text-xs font-semibold">{step.time_slot}</span>
                        <p className="text-sm text-gray-700 flex-1">{step.activity}</p>
                        {step.cost_usd != null && <span className="text-xs text-gray-400 shrink-0">${step.cost_usd}</span>}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {data.buffer_advice && (
                <div className="flex items-start gap-2 bg-sky-50 border border-sky-100 rounded-lg p-2.5 text-xs text-sky-800">
                  <Clock size={13} className="mt-0.5 shrink-0" />{data.buffer_advice}
                </div>
              )}
              {data.airside_alternative && (
                <p className="text-xs text-gray-500"><span className="font-semibold">{t('layover.stayIn')}</span> {data.airside_alternative}</p>
              )}
              {(data.notes || []).length > 0 && (
                <ul className="text-xs text-gray-500 space-y-1 list-disc pl-4">
                  {data.notes.map((n, i) => <li key={i}>{n}</li>)}
                </ul>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}

// Layover Details v3: the personalized mini-itinerary. SELECTS, ORDERS and
// PHRASES among the airport-specific sourced items + the user's taste/duration
// — planning, not new facts, so NO badge.
function LayoverPlan({ plan, t }) {
  if (!plan) return null
  const steps = Array.isArray(plan.steps) ? plan.steps : []
  if (!plan.headline && steps.length === 0) return null
  return (
    <div data-tid="layover-details.plan" className="rounded-xl border border-teal-100 bg-teal-50/40 p-3 space-y-2.5">
      {plan.headline && <p className="text-sm font-bold text-gray-800">{plan.headline}</p>}
      {steps.length > 0 && (
        <ol className="space-y-2">
          {steps.map((s, i) => (
            <li key={i} className="flex gap-2.5">
              <span className="shrink-0 flex items-center justify-center w-5 h-5 rounded-full bg-teal-700 text-white text-[11px] font-bold mt-0.5" aria-hidden="true">{i + 1}</span>
              <div className="min-w-0">
                {s?.title && <p className="text-sm font-semibold text-gray-800">{s.title}</p>}
                {s?.detail && <p className="text-xs text-gray-600 mt-0.5">{s.detail}</p>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}

// Transit & entry rules (v3) — authoritative, from the visa agent + official
// entry rules. Shown prominently: feasibility (derived from the rules + the
// layover length) + each rule with its source link and a small TEXTUAL
// "Official" marker (never a badge/chip). Rendered only when real rules exist.
function LayoverTransit({ transit, t }) {
  const rules = Array.isArray(transit?.rules) ? transit.rules : []
  if (rules.length === 0) return null
  const sources = Array.isArray(transit.sources) ? transit.sources : []
  const feas = transit.can_leave_airport
  const feasLabel = feas === true
    ? t('layoverDetails.canLeave')
    : feas === false
      ? t('layoverDetails.airsideOnly')
      : t('layoverDetails.transitUnknown')
  const feasClasses = feas === true
    ? 'bg-green-50 text-green-700 border-green-200'
    : feas === false
      ? 'bg-gray-50 text-gray-600 border-gray-200'
      : 'bg-amber-50 text-amber-700 border-amber-200'
  return (
    <div data-tid="layover-details.transit" className="rounded-xl border border-indigo-100 bg-indigo-50/40 p-3 space-y-2">
      <p className="text-sm font-semibold text-gray-800 flex items-center gap-1.5">
        <Info size={14} className="text-indigo-600" aria-hidden="true" /> {t('layoverDetails.transitHeading')}
      </p>
      <div className="flex items-center gap-2 flex-wrap">
        <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-semibold ${feasClasses}`}>
          {feas === true ? <MapPin size={11} aria-hidden="true" /> : <Info size={11} aria-hidden="true" />}
          {feasLabel}
        </span>
        {transit.nationality && (
          <span className="text-[11px] text-gray-500">{t('layoverDetails.transitFor', { nationality: transit.nationality })}</span>
        )}
      </div>
      <ul className="space-y-1.5">
        {rules.map((r, i) => {
          const src = typeof r.source === 'number' ? sources[r.source] : null
          const hasLink = src?.url && /^https?:\/\//i.test(src.url)
          return (
            <li key={i} className="text-xs text-gray-700">
              <span>{r.text}</span>
              {hasLink && (
                <a data-tid="layover-details.transit-source" href={src.url} target="_blank" rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 ml-1.5 text-indigo-700 hover:text-indigo-900 font-medium align-baseline">
                  <ExternalLink size={9} aria-hidden="true" />
                  <span>{src.publisher || src.title || t('layoverDetails.source')}{src.as_of ? ` · ${src.as_of}` : ''}</span>
                </a>
              )}
              {src?.official && (
                <span className="ml-1.5 text-[10px] font-semibold uppercase tracking-wide text-indigo-600">· {t('layoverDetails.official')}</span>
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

// One expandable, interactive section of airport-specific items. In v3.1 these
// are AI-knowledge items with NO source (covered by the modal's AI-generated
// disclaimer), so no per-item source link renders. The source link is kept
// conditional purely for backward-compat with an older v3 backend that still
// sends item.source. Backend omits empty sections entirely; this also guards
// against an empty items list.
function LayoverSection({ section, sources, t }) {
  const items = Array.isArray(section.items) ? section.items : []
  const [open, setOpen] = useState(true)
  if (items.length === 0) return null
  return (
    <div className="border border-gray-100 rounded-xl overflow-hidden" data-tid="layover-details.section">
      <button type="button" data-tid="layover-details.section-toggle" aria-expanded={open}
        aria-label={t('layoverDetails.toggleSection', { title: section.title })}
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between px-3 py-2.5 text-left hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500">
        <span className="text-sm font-semibold text-gray-800">{section.title}</span>
        <span className="flex items-center gap-2">
          <span className="text-[11px] text-gray-400">{items.length}</span>
          <ChevronDown size={16} aria-hidden="true" className={`text-gray-400 transition-transform ${open ? 'rotate-180' : ''}`} />
        </span>
      </button>
      {open && (
        <ul className="px-3 pb-3 space-y-2.5">
          {items.map((it, i) => {
            const src = typeof it.source === 'number' ? sources[it.source] : null
            const hasLink = src?.url && /^https?:\/\//i.test(src.url)
            return (
              <li key={i} className="border-t border-gray-50 pt-2 first:border-0 first:pt-0" data-tid="layover-details.item">
                <div className="flex items-start justify-between gap-2">
                  <p className="text-sm font-medium text-gray-800">{it.name}</p>
                  <div className="flex items-center gap-1 shrink-0">
                    {it.hours && <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-gray-100 text-gray-600 whitespace-nowrap">{it.hours}</span>}
                    {it.cost && <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-gray-100 text-gray-600 whitespace-nowrap">{it.cost}</span>}
                  </div>
                </div>
                {it.location && <p className="text-xs text-gray-500 mt-0.5">{it.location}</p>}
                {it.detail && <p className="text-xs text-gray-600 mt-0.5">{it.detail}</p>}
                {hasLink && (
                  <a data-tid="layover-details.item-source" href={src.url} target="_blank" rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 mt-1 text-[11px] text-teal-700 hover:text-teal-900 font-medium">
                    <ExternalLink size={9} aria-hidden="true" />
                    <span>{src.publisher || src.title || t('layoverDetails.source')}</span>
                  </a>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

// Layover Details v3.1: airport-specific info for a flight's layover airport.
// Section content is AI-knowledge (independently reviewed, no web scrape),
// carries no source links, and is covered by the AI-generated disclaimer; only
// the transit block is sourced (visa agent). Each section is an expandable list
// of items; empty sections are hidden. No badge.
export function LayoverDetailsModal({ info, onClose, onRetry, onAddToPlan }) {
  const { t } = useTranslation('results')
  if (!info) return null
  const { label, status, data, message } = info
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm" onClick={onClose}>
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-lg mx-4 overflow-hidden" onClick={e => e.stopPropagation()} role="dialog" aria-modal="true" aria-label={t('layoverDetails.title')}>
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100 bg-gradient-to-r from-teal-50 to-white">
          <h3 className="font-bold text-lg text-gray-800 flex items-center gap-2">
            <Info size={18} className="text-teal-600" aria-hidden="true" /> {t('layoverDetails.heading', { place: label })}
          </h3>
          <button data-tid="layover-details.close" aria-label={t('layoverDetails.close')} onClick={onClose} className="text-gray-400 hover:text-gray-600 transition-colors"><X size={18} /></button>
        </div>
        <div className="px-6 py-5 max-h-[65vh] overflow-y-auto space-y-4" aria-live="polite">
          {status === 'loading' && (
            <div className="space-y-3" role="status" aria-label={t('layoverDetails.loading')}>
              <div className="flex items-center gap-3 text-gray-500 text-sm">
                <Loader2 size={18} className="animate-spin text-teal-500" aria-hidden="true" /> {t('layoverDetails.loading')}
              </div>
              <div className="h-3 bg-gray-100 rounded animate-pulse w-3/4" />
              <div className="h-3 bg-gray-100 rounded animate-pulse w-full" />
              <div className="h-3 bg-gray-100 rounded animate-pulse w-5/6" />
            </div>
          )}
          {status === 'error' && (
            <div className="space-y-3">
              <p className="text-sm text-red-600">{message || t('layoverDetails.error')}</p>
              <button type="button" data-tid="layover-details.retry" onClick={onRetry}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-gray-200 text-sm text-gray-700 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500">
                <RefreshCw size={13} aria-hidden="true" /> {t('layoverDetails.retry')}
              </button>
            </div>
          )}
          {status === 'done' && data && (
            <>
              <LayoverPlan plan={data.plan} t={t} />
              <LayoverTransit transit={data.transit} t={t} />
              {(data.sections || []).map((s) => (
                <LayoverSection key={s.key} section={s} sources={data.sources || []} t={t} />
              ))}
              {(data.sources || []).length > 0 && (
                <div>
                  <p className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-2">{t('layoverDetails.sources')}</p>
                  <ul className="space-y-1.5">
                    {data.sources.filter(src => /^https?:\/\//i.test(src?.url || '')).map((src, i) => (
                      <li key={i}>
                        <a data-tid="layover-details.source" href={src.url} target="_blank" rel="noopener noreferrer"
                          className="inline-flex items-start gap-1 text-xs text-teal-700 hover:text-teal-900 font-medium">
                          <ExternalLink size={11} className="mt-0.5 shrink-0" aria-hidden="true" />
                          <span>{src.title || src.publisher || src.url}{src.as_of ? ` · ${src.as_of}` : ''}</span>
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </div>
        <div className="px-6 py-3 border-t border-gray-100 bg-gray-50 space-y-2.5">
          {status === 'done' && data && (
            <p data-tid="layover-details.ai-disclaimer" className="text-[11px] leading-snug text-gray-500 flex items-start gap-1.5">
              <Info size={12} className="mt-px shrink-0 text-gray-400" aria-hidden="true" />
              <span>{t('layoverDetails.aiDisclaimer')}</span>
            </p>
          )}
          <div className="flex items-center justify-end gap-2">
            <button type="button" data-tid="layover-details.close-btn" onClick={onClose}
              className="px-3 py-2 rounded-lg text-sm font-medium text-gray-600 hover:bg-gray-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-gray-400">
              {t('layoverDetails.close')}
            </button>
            <button type="button" data-tid="layover-details.add-to-plan" onClick={onAddToPlan} disabled={status !== 'done' || !data}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-semibold text-white bg-teal-700 hover:bg-teal-800 disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500">
              <Plus size={14} aria-hidden="true" /> {t('layoverDetails.addToPlan')}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── Trip Remix ───────────────────────────────────────────────────────────────

function RemixBar({ searchData, onRemix }) {
  const { t } = useTranslation('sections')
  return (
    <div className="bg-white rounded-xl shadow-md border border-gray-100 ring-1 ring-black/5 p-4">
      <div className="flex items-center gap-2 mb-3">
        <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-violet-500 to-fuchsia-500 flex items-center justify-center">
          <Wand2 size={14} className="text-white" />
        </div>
        <div>
          <h3 className="text-sm font-bold text-gray-800">{t('remix.title')}</h3>
          <p className="text-xs text-gray-500">{t('remix.blurb')}</p>
        </div>
      </div>
      <div className="flex gap-2 flex-wrap">
        {REMIX_PRESETS.map((preset) => {
          const disabled = applyRemix(searchData, preset.id) === searchData
          return (
            <button
              key={preset.id}
              data-tid={`remix.preset.${preset.id}`}
              onClick={() => onRemix(preset)}
              disabled={disabled}
              title={disabled ? t('remix.notApplicable') : preset.description}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border transition-all ${
                disabled
                  ? 'bg-gray-50 text-gray-300 border-gray-100 cursor-not-allowed'
                  : 'bg-violet-50 text-violet-700 border-violet-200 hover:bg-violet-100 hover:border-violet-300'
              }`}
            >
              <span>{preset.emoji}</span>{preset.label}
            </button>
          )
        })}
      </div>
    </div>
  )
}

function RemixComparisonBanner({ remixInfo, results, onDismiss }) {
  const { t } = useTranslation('sections')
  const rows = diffMetrics(remixInfo.before, snapshotMetrics(results))
  return (
    <div className="bg-violet-50 border border-violet-200 rounded-xl p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <Wand2 size={15} className="text-violet-600 shrink-0" />
          <p className="text-sm font-semibold text-violet-900">
            {t('remix.banner', { label: REMIX_PRESETS.find((p) => p.id === remixInfo.id)?.label ?? remixInfo.label })}
          </p>
        </div>
        <button data-tid="remix.dismiss" onClick={onDismiss} title={t('remix.dismiss')} className="text-violet-400 hover:text-violet-700 shrink-0">
          <X size={15} />
        </button>
      </div>
      {rows.length > 0 ? (
        <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-2">
          {rows.map((row) => (
            <div key={row.key} className="bg-white rounded-lg border border-violet-100 px-3 py-2">
              <p className="text-[11px] text-gray-500">{row.label}</p>
              <p className="text-sm font-bold text-gray-800">
                {formatMetricValue(row.after, row.kind)}
                <span className="ml-1 text-[11px] font-medium text-gray-400 line-through">{formatMetricValue(row.before, row.kind)}</span>
              </p>
              {row.direction !== 'same' && (
                <p className={`flex items-center gap-0.5 text-[11px] font-semibold ${row.improved ? 'text-green-600' : 'text-red-500'}`}>
                  {row.direction === 'down' ? <ArrowDown size={11} /> : <ArrowUp size={11} />}
                  {formatMetricValue(Math.abs(row.delta), row.kind)}
                </p>
              )}
            </div>
          ))}
        </div>
      ) : (
        <p className="mt-2 text-xs text-violet-700">{t('remix.notEnough')}</p>
      )}
    </div>
  )
}

// ─── Main ResultsPage ─────────────────────────────────────────────────────────

export default function ResultsPage() {
  const { t } = useTranslation('sections')
  const { user, token, logout } = useAuth()
  const navigate = useNavigate()
  const { pendingSearchData, clearPendingSearch, showResults, clearSearchResults, pendingPlan, clearPendingPlan } = useSearchData()

  // The workspace (3-tab) view is the only Results view now — no classic
  // cards/timeline fallback and no feature flag.
  const [workspaceTab, setWorkspaceTab] = useState(() => {
    try {
      const saved = window.localStorage.getItem('tp_workspace_tab')
      if (WORKSPACE_TAB_IDS.includes(saved)) return saved
    } catch { /* ignore */ }
    return 'discover'
  })
  const selectWorkspaceTab = (id) => {
    setWorkspaceTab(id)
    try { window.localStorage.setItem('tp_workspace_tab', id) } catch { /* ignore */ }
  }

  const [searchData, setSearchData] = useState(null)
  // Item 6: show real city names ("New York"), not IATA codes ("NYC"), everywhere
  // a code would otherwise appear. `nm(v)` turns a code into its city, else returns v.
  const cityNameFn = useAirportCities([searchData?.origin, searchData?.destination, ...(searchData?.destinations || [])].filter(Boolean))
  const nm = cityNameFn || ((v) => v)
  const { config: pageConfig } = useClientConfig()
  // Layover Details icon shows only when the backend advertises the route
  // (feature-detect; an older backend omits the flag → icon hidden).
  const layoverDetailsEnabled = featureOn(pageConfig, 'layover_details')
  // Item 7: true until the user edits the plan name, so a late catchy name
  // from the backend only replaces an untouched auto-generated one.
  const planNameAutoRef = useRef(true)
  const [statuses,   setStatuses]   = useState(() => Object.fromEntries(AGENT_ORDER.map(a => [a, 'waiting'])))
  // What the itinerary review is doing right now (the stream's agent_status
  // for stress_test: phase, round, max_rounds, high); null before its first
  // round, after it ends and on an older backend.
  const [reviewProgress, setReviewProgress] = useState(null)
  // A preliminary Trip Optimization snapshot streamed mid-review
  // (stress_test_partial): same shape as the final stress_test, shown as a
  // live preview in the Trip Optimization card until the final audit lands.
  const [stressPreview, setStressPreview] = useState(null)
  const [results,    setResults]    = useState({})
  // Place facts status: null until the (optional) section arrives
  const [factsStatus, setFactsStatus] = useState(null)
  const [transportStatus, setTransportStatus] = useState(null)
  const [isDone,     setIsDone]     = useState(false)
  // "Your travel plan is ready" shows as a toast that auto-dismisses ~3s after all
  // results have loaded (or when the user dismisses it), rather than staying forever.
  const [readyToastVisible, setReadyToastVisible] = useState(false)
  useEffect(() => {
    if (!isDone) { setReadyToastVisible(false); return undefined }
    setReadyToastVisible(true)
    const timer = setTimeout(() => setReadyToastVisible(false), 3000)
    return () => clearTimeout(timer)
  }, [isDone])
  const [error,      setError]      = useState(null)
  const [streamWarning, setStreamWarning] = useState(null)
  const [isSearchPanelOpen, setIsSearchPanelOpen] = useState(false)
  const [isPlanOpen, setIsPlanOpen] = useState(false)
  // The Trip co-pilot drawer + launcher are global (CoPilotProvider in App).
  // Results registers its live trip context so the co-pilot reasons about *this*
  // trip; inline "ask the co-pilot" pills still work via the shared CoPilotContext.
  const registerCoPilot = useRegisterCoPilot()
  // Every section accordion starts collapsed; a section is open only once the
  // user has explicitly expanded it (collapsedSections[agent] === false).
  const [collapsedSections, setCollapsedSections] = useState({})
  const toggleSection = (agent) => setCollapsedSections(prev => ({ ...prev, [agent]: prev[agent] === false }))
  const [planName,   setPlanName]   = useState(() => i18n.t('sections:drawer.defaultPlanName'))
  const [selections, setSelections] = useState({
    flight: null, flights: [], hotel: null, activities: [], places_to_see: [], shopping: [], gastronomy: [], walking_tours: [], sim: null, tips: [], getting_around: [], transport: [], events: [], insurance: [], layovers: [],
    itinerary_notes: {}, itinerary_edits: {}, itinerary_slots: [], itinerary_layout: null,
  })
  // Selections as they were just before "Add all to My Plan" (for Undo)
  const [packageUndo, setPackageUndo] = useState(null)
  // Previous itinerary layouts (newest last, max 20) for the Undo button
  const [layoutUndo, setLayoutUndoState] = useState([])
  const undoRef = useRef([])
  const setLayoutUndo = (stack) => { undoRef.current = stack; setLayoutUndoState(stack) }
  const [viewingPlan, setViewingPlan] = useState(null)  // plan object when modal is open
  const [loadedPlanId, setLoadedPlanId] = useState(null)
  // Trip details (dates, budget) of a saved plan loaded into the drawer — it
  // may be a different trip from the results on screen
  const [loadedPlanSearchData, setLoadedPlanSearchData] = useState(null)
  // An opened plan keeps its own stops as airport codes: look their cities up for the money ledger
  useAirportCities(loadedPlanSearchData?.destinations || [])
  const [isFlightFilterOpen, setIsFlightFilterOpen] = useState(false)
  const [isFlightFilterLoading, setIsFlightFilterLoading] = useState(false)
  const [activeFlightFilterCount, setActiveFlightFilterCount] = useState(0)
  const [isHotelFilterOpen, setIsHotelFilterOpen] = useState(false)
  const [isHotelFilterLoading, setIsHotelFilterLoading] = useState(false)
  const [activeHotelFilterCount, setActiveHotelFilterCount] = useState(0)
  const [isActivityFilterOpen, setIsActivityFilterOpen] = useState(false)
  const [isActivityFilterLoading, setIsActivityFilterLoading] = useState(false)
  const [activeActivityFilterCount, setActiveActivityFilterCount] = useState(0)
  const [filterErrors, setFilterErrors] = useState({})  // { flights|hotels|activities: message }
  const [confidenceData, setConfidenceData] = useState(null)
  const [pricingData, setPricingData] = useState(null)
  // Fare calendar: offered only with live flight data (SerpAPI) on the backend
  const [serpapiConfigured, setSerpapiConfigured] = useState(false)
  const [isFareCalendarOpen, setIsFareCalendarOpen] = useState(false)
  useEffect(() => {
    let active = true
    getSerpapiConfigured().then(ok => { if (active) setSerpapiConfigured(ok) })
    return () => { active = false }
  }, [])
  const [remixInfo, setRemixInfo] = useState(null)  // { label, before } while comparing a remixed run
  const [layoverInfo, setLayoverInfo] = useState(null)  // { city, airport, duration_hours, status, data }
  // Layover Details modal (source-grounded info): { airport, label, leg, body, status, data, message }
  const [layoverDetails, setLayoverDetails] = useState(null)
  // Layover Details v2 pre-fetch: a map airport_code -> { city, country,
  // buckets: { <bucket>: <LayoverDetails-with-plan> } } streamed during the
  // search (SLA < 2s on open: the modal reads this, no network). Reset per run.
  const [layoverPrefetch, setLayoverPrefetch] = useState(null)
  // Health Check re-run against the edited itinerary: { data, forLayoutFingerprint }.
  // Kept apart from results.stress_test, which stays the original audit.
  const [recheck, setRecheck] = useState(null)
  const [recheckRun, setRecheckRun] = useState({ running: false, error: null })
  const recheckSeq = useRef(0) // drops responses that land after a clear
  const clearRecheck = () => {
    recheckSeq.current += 1
    setRecheck(null)
    setRecheckRun({ running: false, error: null })
  }
  // Budget planner: until the user moves a slider or edits the total
  // ("touched"), the allocation follows the defaults for the loaded results
  // and nothing on the page is capped; the panel still shows counts.
  const [budgetEdit, setBudgetEdit] = useState(null) // the user's allocation once touched
  const [budgetShowOnlyFits, setBudgetShowOnlyFits] = useState(false)
  const budgetTrackTimer = useRef(null)
  useEffect(() => () => clearTimeout(budgetTrackTimer.current), [])
  const resetBudgetPlanner = () => {
    clearTimeout(budgetTrackTimer.current)
    setBudgetEdit(null)
    setBudgetShowOnlyFits(false)
  }
  const prevCountRef = useRef(0)

  useEffect(() => {
    const count = countSelections(selections)
    if (prevCountRef.current === 0 && count > 0 && !loadedPlanId) {
      // Local fallback uses the CITY name (never an airport code); then ask the
      // backend for a catchy, code-free name and apply it if still untouched.
      const city = nm(searchData?.destination) || searchData?.destination
      setPlanName(generatePlanName(city, searchData?.interests, searchData?.departure_date))
      planNameAutoRef.current = true
      if (searchData && featureOn(pageConfig, 'plan_namer')) {
        generatePlanNameRemote({
          destination: city,
          destinations: (searchData.destinations || []).map(nm),
          interests: searchData.interests,
          departure_date: searchData.departure_date,
          return_date: searchData.return_date,
          trip_type: searchData.trip_type,
        }).then((name) => { if (name && planNameAutoRef.current) setPlanName(name) })
      }
    }
    prevCountRef.current = count
  }, [selections, searchData, loadedPlanId])


  const handleLoadPlan = (plan) => {
    setSelections({ ...EMPTY_SELECTIONS, ...(plan.selections || {}) })
    planNameAutoRef.current = false
    setPlanName(plan.name)
    // a plan shared to view only is saved as a copy of one's own
    setLoadedPlanId(plan.access === 'viewer' ? null : plan.id)
    setLoadedPlanSearchData(plan.search_data || null)
    setPackageUndo(null)
    setLayoutUndo([])
    clearRecheck()
  }

  // Itinerary editing: every action computes the next layout from the ORIGINAL
  // itinerary, records the previous one for Undo, and updates selections once.
  const layoutRef = useRef(null)
  useEffect(() => { layoutRef.current = selections.itinerary_layout }, [selections.itinerary_layout])
  const commitLayout = (next, { undoable = true } = {}) => {
    if (loadedPlanId) return false // selections belong to a saved plan, not this itinerary
    const prev = layoutRef.current
    if (next === prev) return false
    layoutRef.current = next
    if (undoable) setLayoutUndo([...undoRef.current.slice(-19), prev])
    setSelections(s => {
      const arranged = arrangeItinerary(results.itinerary, next, s.itinerary_edits)
      return {
        ...s,
        itinerary_layout: next,
        itinerary_slots: syncPlannedSlotTimes(
          syncPlannedSlots(s.itinerary_slots, arranged),
          scheduleDays(arranged.days, s.itinerary_edits),
        ),
      }
    })
    return true
  }
  const handleMoveSlot = (key, day, tod, method) => {
    const it = results.itinerary
    const swap = !!moveTargets(it, layoutRef.current, key).find(t => t.day_number === day && t.time_of_day === tod)?.swapWith
    if (commitLayout(moveSlot(it, layoutRef.current, key, day, tod))) track('itinerary_slot_moved', 'results', { method, swap })
  }
  const handleRemoveSlot = (key) => {
    if (commitLayout(removeSlot(results.itinerary, layoutRef.current, key))) track('itinerary_slot_removed', 'results', {})
  }
  const handleRestoreSlot = (key) => { commitLayout(restoreSlot(results.itinerary, layoutRef.current, key)) }
  const handleResetLayout = () => {
    clearRecheck()
    if (commitLayout(null)) track('itinerary_layout_reset', 'results', {})
  }
  const handleUndoLayout = () => {
    const stack = undoRef.current
    if (!stack.length || loadedPlanId) return
    const prev = stack[stack.length - 1]
    setLayoutUndo(stack.slice(0, -1))
    commitLayout(prev, { undoable: false })
  }


  // Keep the global Trip co-pilot aware of the trip the user is currently
  // viewing: the search, the live sections, the current My Plan selections, the
  // section open on screen (so answers are about what they're reading), and a
  // callback that applies a co-pilot `plan_action` to the SAME selections the
  // My Plan drawer reads (so "add X to my plan" through the co-pilot surfaces
  // exactly as tapping Add does).
  const lastOpenedSection = useMemo(() => {
    const open = Object.keys(collapsedSections).filter((k) => collapsedSections[k] === false)
    return open.length ? open[open.length - 1] : null
  }, [collapsedSections])
  const applyCoPilotPlanAction = useCallback((event) => {
    setSelections(s => applyPlanActionToSelections(s, event))
  }, [])
  useEffect(() => {
    registerCoPilot({
      searchData,
      selections,
      results,
      activeSection: lastOpenedSection,
      applyPlanAction: applyCoPilotPlanAction,
    })
  }, [registerCoPilot, searchData, selections, results, lastOpenedSection, applyCoPilotPlanAction])

  const arrangedItinerary = useMemo(
    () => arrangeItinerary(results.itinerary, selections.itinerary_layout, selections.itinerary_edits),
    [results.itinerary, selections.itinerary_layout, selections.itinerary_edits],
  )
  // City, travellers and itinerary day for activity "Watch price" buttons
  const activityTrip = useMemo(() => ({ searchData, itinerary: arrangedItinerary }), [searchData, arrangedItinerary])
  // Fingerprint of the itinerary as edited now; only needed to judge an
  // existing re-check result or error.
  const currentRecheckFingerprint = useMemo(
    () => (recheck || recheckRun.error ? recheckFingerprint(results.itinerary, selections) : null),
    [recheck, recheckRun.error, results.itinerary, selections.itinerary_layout, selections.itinerary_edits],
  )
  const recheckStale = !!recheck && recheck.forLayoutFingerprint !== currentRecheckFingerprint
  // An error belongs to the attempt that failed: hide it once the plan changes.
  const recheckError = recheckRun.error && recheckRun.forFingerprint === currentRecheckFingerprint ? recheckRun.error : null
  const handleRecheck = async () => {
    if (recheckRun.running || !results.itinerary) return
    const seq = ++recheckSeq.current
    const forLayoutFingerprint = recheckFingerprint(results.itinerary, selections)
    const payload = { ...buildStressTestPayload(searchData, affordable, selections), ...(loadedPlanId ? { plan_id: loadedPlanId } : {}) }
    setRecheckRun({ running: true, error: null })
    track('health_recheck_run', 'results', {})
    try {
      const data = await recheckStressTest(payload, token)
      if (seq !== recheckSeq.current) return
      if (!data || typeof data !== 'object' || data.error) {
        setRecheckRun({ running: false, error: recheckErrorMessage(null), forFingerprint: forLayoutFingerprint })
        return
      }
      setRecheck({ data, forLayoutFingerprint })
      setRecheckRun({ running: false, error: null })
    } catch (err) {
      if (seq !== recheckSeq.current) return
      setRecheckRun({ running: false, error: recheckErrorMessage(err), forFingerprint: forLayoutFingerprint })
    }
  }
  // With a budget, whatever alone costs more than the whole trip budget is
  // left out of the default view (utils/budgetFit.js, <WithinBudget>). The
  // helpers that count or pick for the traveller read the same lists: the
  // Budget planner, carbon and the health check keep a list in which nothing
  // fits as it is; the best-value package never picks from one.
  const affordable = useMemo(() => resultsWithinBudget(results, searchData, { keepWhenAllOver: true }), [results, searchData])
  const pickable = useMemo(() => resultsWithinBudget(results, searchData), [results, searchData])
  const defaultBudget = useMemo(
    () => defaultAllocation(searchData, { flights: affordable.flights, hotels: affordable.hotels }),
    [searchData, affordable.flights, affordable.hotels],
  )
  const budgetTouched = !!budgetEdit
  const budgetAllocation = budgetEdit || defaultBudget
  const budgetFit = useMemo(
    () => (budgetAllocation ? fitResults(affordable, budgetAllocation, searchData) : null),
    [budgetAllocation, affordable, searchData],
  )
  const trackBudgetChange = (key) => {
    clearTimeout(budgetTrackTimer.current)
    budgetTrackTimer.current = setTimeout(() => track('budget_planner_changed', 'results', { key }), 1000)
  }
  const handleBudgetChange = (key, value) => {
    const base = budgetEdit || defaultBudget
    if (!base) return
    const total = base.flights + base.stay + base.activities + base.other
    setBudgetEdit(reallocate(base, key, value, total))
    trackBudgetChange(key)
  }
  const handleBudgetTotalChange = (total) => {
    const base = budgetEdit || defaultBudget
    if (!base) return
    setBudgetEdit(withTotal(base, total))
    trackBudgetChange('total')
  }
  const handleFindCheaperHotels = (maxNightly) => {
    track('budget_planner_cheaper_hotels', 'results', {})
    handleApplyHotelFilters({ max_price_per_night_usd: maxNightly })
  }
  // Re-plan the trip with the budget the user adjusted here: start a fresh
  // search (resetting selections, exactly like Remix/fare-calendar re-plan) with
  // the adjusted total budget. The planner's total == budget_usd, so a new
  // search re-runs every agent against the new figure.
  // Item 4: every Studio section records its pending edit here as the user
  // changes it, so ANY "Re-plan trip" button re-runs with the UNION of all
  // pending changes (carbon appetite/targets, selected optimizations, trip
  // type, and the adjusted budget), not just the section that was clicked.
  const pendingReplanRef = useRef({})
  const recordReplan = useCallback((patch) => {
    pendingReplanRef.current = { ...pendingReplanRef.current, ...cleanReplanPatch(patch) }
  }, [])
  const runReplan = (patch) => {
    if (!searchData) return
    const clean = { ...pendingReplanRef.current, ...cleanReplanPatch(patch) }
    let sd = mergeReplanPatch(searchData, clean)
    const a = budgetEdit || null
    if (a) sd = { ...sd, budget_usd: a.flights + a.stay + a.activities + a.other }
    const payload = { keys: Object.keys(clean).join(','), optimizations: clean.optimizations?.length || 0 }
    if (a) payload.budget = 1
    track('replan_with', 'results', payload)
    setRemixInfo(null)
    runSearch(sd)
    pendingReplanRef.current = {}
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }
  const handleBudgetReplan = () => {
    const a = budgetEdit || defaultBudget
    if (!a) return
    runReplan({})
  }
  // Generic re-plan (CONTRACTS C1/C7), shared by the Carbon planner and Trip
  // Optimization: merge a patch of C1 request fields (carbon_target_kg,
  // carbon_targets, carbon_appetite, optimizations, trip_type) into the
  // current search and start a fresh search exactly like the budget re-plan.
  // Unknown keys and invalid values are dropped (utils/replan.js); an empty
  // patch does nothing. Callers gate their button on features.carbon_replan /
  // features.optimization_replan.
  const handleReplanWith = (patch) => {
    // Merge this section's patch with everything else pending (item 4).
    const clean = { ...pendingReplanRef.current, ...cleanReplanPatch(patch) }
    if (!searchData || (!Object.keys(clean).length && !budgetEdit)) return
    runReplan(patch)
  }
  // Cards react once the planner is in use: touched, or "Show only what fits" on
  const budgetCards = budgetFit && (budgetTouched || budgetShowOnlyFits)
  const showAllBudget = () => setBudgetShowOnlyFits(false)
  const hotelBudget = budgetCards ? { over: budgetFit.hotels.over, hideOver: budgetShowOnlyFits, onShowAll: showAllBudget } : null
  const flightBudget = budgetCards ? { over: budgetFit.flights.over, hideOver: budgetShowOnlyFits, onShowAll: showAllBudget } : null
  const activityBudget = budgetCards ? { picked: budgetFit.activities.picked, over: budgetFit.activities.over, hideOver: budgetShowOnlyFits, onShowAll: showAllBudget } : null

  // The package's reasons are translated text: rebuild them when the language changes
  const uiLanguage = i18n.language
  // Builds incrementally: returns null until a flight/hotel exists, then
  // refines as more results stream in (no longer gated on the stream finishing).
  const bestValue = useMemo(
    () => buildBestValuePackage(pickable, searchData, budgetTouched && budgetFit ? { caps: capsFromFit(budgetFit) } : undefined),
    [pickable, searchData, budgetTouched, budgetFit, uiLanguage],
  )
  const handleApplyPackage = () => {
    if (!bestValue) return
    setPackageUndo(selections)
    setSelections(s => applyPackage(s, bestValue))
    track('best_value_package_applied', 'results', { items: countSelections(bestValue.selections) })
  }
  const handleUndoPackage = () => {
    if (!packageUndo) return
    setSelections(packageUndo)
    setPackageUndo(null)
    track('best_value_package_undone', 'results', {})
  }

  const hasStarted = useRef(false)
  const cleanupWorker = useRef(null)
  // Selections to pre-populate after a search re-run (used by load-plan)
  const pendingSelections = useRef(null)

  const runSearch = (sd, preloadSelections = null) => {
    setStatuses(Object.fromEntries(AGENT_ORDER.map(a => [a, 'waiting'])))
    setReviewProgress(null)
    setStressPreview(null)
    setResults({})
    setFactsStatus(null)
    setTransportStatus(null)
    setIsDone(false)
    setError(null)
    setLoadedPlanId(null)
    setLoadedPlanSearchData(null)
    setPackageUndo(null)
    setLayoutUndo([])
    clearRecheck()
    resetBudgetPlanner()
    setActiveFlightFilterCount(0)
    setActiveHotelFilterCount(0)
    setActiveActivityFilterCount(0)
    setFilterErrors({})
    setConfidenceData(null)
    setPricingData(null)
    setLayoverPrefetch(null)
    setIsFareCalendarOpen(false)
    hasStarted.current = false
    pendingSelections.current = preloadSelections

    if (preloadSelections) {
      setSelections(preloadSelections)
    } else {
      setSelections({ flight: null, flights: [], hotel: null, activities: [], places_to_see: [], shopping: [], gastronomy: [], walking_tours: [], sim: null, tips: [], getting_around: [], transport: [], events: [], insurance: [], layovers: [], itinerary_notes: {}, itinerary_edits: {}, itinerary_slots: [], itinerary_layout: null })
    }

    // Small delay so state resets before the effect re-fires
    setTimeout(() => {
      setSearchData({ ...sd })
      hasStarted.current = false
    }, 50)
  }

  useEffect(() => {
    if (pendingSearchData) {
      showResults()
      setRemixInfo(null)
      runSearch(pendingSearchData)
      clearPendingSearch()
    }
  }, [pendingSearchData])

  // "Open in planner" from a trip: load the saved plan once its search is on screen
  const pendingPlanLoaded = useRef(null)
  useEffect(() => {
    if (!pendingPlan || pendingPlanLoaded.current === pendingPlan) return
    if (!searchMatchesPlan(searchData, pendingPlan)) return
    pendingPlanLoaded.current = pendingPlan
    handleLoadPlan(pendingPlan)
    clearPendingPlan()
  }, [pendingPlan, searchData])

  const handleLayover = async (lv) => {
    const info = { city: lv.city, airport: lv.airport, duration_hours: lv.duration_hours, status: 'loading', data: null }
    setLayoverInfo(info)
    track('layover_optimizer_opened', 'results', { city: info.city || info.airport, hours: info.duration_hours })
    try {
      // Through the shared AI client so the auth token + locale ride along:
      // with ALLOW_ANONYMOUS_AI=false (production) a bare, token-less fetch was
      // answered 401 "Please sign in to use the AI planner" for every user.
      const data = await fetchLayover({
        city: info.city || info.airport,
        airport: info.airport,
        duration_hours: info.duration_hours,
        nationality: searchData.nationality,
        interests: searchData.interests || [],
      }, token)
      if (data.error) throw new Error(data.error)
      setLayoverInfo(prev => prev && { ...prev, status: 'done', data })
    } catch (e) {
      // Show the server's message (rate-limit, sign-in, …) when there is one.
      const message = axiosErrorDetail(e).detail || undefined
      setLayoverInfo(prev => prev && { ...prev, status: 'error', message })
    }
  }

  // Layover Details: honest, source-grounded info for a flight's layover
  // airport. The request body is derived from the layover + leg the flight
  // already carries; dedup key is airport + leg (origin→destination).
  const loadLayoverDetails = async (ctx) => {
    const body = {
      airport_code: ctx.airport,
      city: ctx.city || undefined,
      airline: ctx.airline || undefined,
      layover_minutes: ctx.layover_minutes || undefined,
      // v2: optional personalization context for the on-demand fallback. An
      // older backend ignores unknown fields; taste is applied server-side.
      interests: Array.isArray(searchData?.interests) && searchData.interests.length ? searchData.interests : undefined,
      // v3: nationality/permits/visas let the fallback run the visa agent for
      // the airport's country so the transit rules still show on a cache miss.
      nationality: searchData?.nationality || undefined,
      residence_permits: Array.isArray(searchData?.residence_permits) && searchData.residence_permits.length ? searchData.residence_permits : undefined,
      existing_visas: Array.isArray(searchData?.existing_visas) && searchData.existing_visas.length ? searchData.existing_visas : undefined,
    }
    setLayoverDetails({ ...ctx, status: 'loading', data: null, message: null })
    try {
      const data = await fetchLayoverDetails(body, token)
      if (data?.error) {
        // Backend error text is human-readable (e.g. the AI-limit message).
        setLayoverDetails(prev => prev && { ...prev, status: 'error', message: data.error })
        return
      }
      setLayoverDetails(prev => prev && { ...prev, status: 'done', data })
    } catch (e) {
      // An older backend has no /layover/details route → honest error state.
      setLayoverDetails(prev => prev && { ...prev, status: 'error', message: axiosErrorDetail(e) })
    }
  }

  const handleLayoverDetails = (lv, leg, direction) => {
    const label = lv.city || lv.airport
    // leg_key must match the Android canonical shape exactly so the same
    // flight+layover dedupes across devices: "<dir>|<origin>-<destination>".
    const dir = direction === 'return' ? 'ret' : 'out'
    const legKey = `${dir}|${leg?.origin || ''}-${leg?.destination || ''}`
    const bucket = layoverBucket(lv.duration_hours)
    const ctx = {
      airport: lv.airport,
      city: lv.city || null,
      label,
      leg_key: legKey,
      airline: leg?.airline || null,
      layover_minutes: lv.duration_hours ? Math.round(lv.duration_hours * 60) : null,
      bucket,
    }
    track('layover_details_opened', 'results', { airport: ctx.airport, bucket })
    // Instant path (SLA < 2s): read the pre-fetched LayoverDetails for this
    // (airport, duration-bucket) out of the already-loaded search results and
    // render immediately with NO network call. Only on a miss (older saved
    // results, a cache gap) fall back to the on-demand endpoint.
    const prefetched = pickPrefetchedLayover(layoverPrefetch, ctx.airport, lv.duration_hours)
    if (prefetched) {
      setLayoverDetails({ ...ctx, status: 'done', data: prefetched, message: null })
      return
    }
    loadLayoverDetails(ctx)
  }

  const handleAddLayoverToPlan = (ctx, data) => {
    // Stored shape is byte-identical to the Android client (the canonical):
    // { airport_code, leg_key, title, summary, bullets, sources }. No `id`.
    // The plan is re-derived on open, never stored (see layoverPlanSelection).
    handleSelect('layovers', layoverPlanSelection(ctx, data))
    track('layover_details_added_to_plan', 'results', { airport: ctx.airport })
  }

  // Re-plan on a date picked in the fare calendar: a full new search, which
  // resets selections exactly like Remix does.
  const handleFareReplan = ({ departure_date, return_date, offset }) => {
    track('fare_calendar_replan', 'results', { offset })
    setRemixInfo(null)
    runSearch({ ...searchData, departure_date, return_date })
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const handleRemix = (preset) => {
    const remixed = applyRemix(searchData, preset.id)
    if (remixed === searchData) return
    track('remix_applied', 'results', { preset: preset.id })
    setRemixInfo({ id: preset.id, label: preset.label, before: snapshotMetrics(results) })
    runSearch(remixed)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  // Kick off SSE whenever searchData changes (with hasStarted guard)
  useEffect(() => {
    if (!searchData || hasStarted.current) return
    hasStarted.current = true

    setStatuses(s => ({ ...s, flights:'loading', weather:'loading', hotels:'loading', activities:'loading', places_to_see:'loading', shopping:'loading', gastronomy:'loading', walking_tours:'loading', events:'loading', visa:'loading', sim:'loading', tips:'loading', emergency_card:'loading', getting_around:'loading', forex:'loading', insurance:'loading', itinerary:'waiting', stress_test:'waiting', packing_list:'waiting' }))

    if (cleanupWorker.current) cleanupWorker.current()

    let interrupts = 0
    const onEvent = (type, data, source) => {
        if (type === 'confidence') {
          setConfidenceData(data)
          return
        }
        if (type === 'pricing_advisor') {
          setPricingData(data)
          return
        }
        if (type === 'agent_status') {
          // Only the itinerary review reports its rounds; every other status
          // event is a plain "searching", which the section states cover.
          if (data?.agent === 'stress_test' && typeof data.phase === 'string') {
            setReviewProgress({ phase: data.phase, round: data.round, max_rounds: data.max_rounds, high: data.high })
          }
          return
        }
        // Preliminary Trip Optimization snapshot (same shape as the final
        // stress_test): stream it into the card as a live preview. Unknown to
        // older SPAs, which drop it; an older backend never sends it.
        if (type === 'stress_test_partial') {
          if (data && typeof data === 'object' && !data.error) setStressPreview(data)
          return
        }
        // The final audit replaces the preview and ends the review progress.
        if (type === 'stress_test') { setReviewProgress(null); setStressPreview(null) }
        // AI paused (monthly spend cap, billing off): one plain banner, not N failures
        if (data?.error_code === 'ai_limit' || data?.error_code === 'ai_billing') setError(data.error)
        if (type === 'facts') {
          // Optional section (older backends never send it): crawler facts
          // first (`source: crawler`), then the AI-completed version. An AI
          // error never replaces facts already shown.
          startTransition(() => {
            setResults(r => (data?.error && hasPlaceFacts(r.facts)) ? r : { ...r, facts: data })
          })
          setFactsStatus(prev => (source === 'crawler' && prev !== 'done') ? 'enhancing' : 'done')
          return
        }
        if (type === 'transport') {
          // Optional section (older backends never send it): a Phase-0 station
          // skeleton first (source: static), then the AI/live options. An AI
          // error never replaces options already shown.
          startTransition(() => {
            setResults(r => (data?.error && hasTransport(r.transport)) ? r : { ...r, transport: data })
          })
          setTransportStatus(prev => (source === 'static' && prev !== 'done') ? 'enhancing' : 'done')
          return
        }
        if (type === 'layover_details') {
          // Pre-fetched during the search so opening the modal is instant (no
          // network). `data.airports` = [{airport_code, city, country, buckets:
          // {bucket: LayoverDetails}}]. Re-streamed after enrichment simply
          // overwrites the matching airports. Optional (older backends omit it).
          const list = Array.isArray(data?.airports) ? data.airports : []
          if (list.length) {
            setLayoverPrefetch(prev => {
              const next = { ...(prev || {}) }
              for (const a of list) {
                if (a?.airport_code) next[a.airport_code] = a
              }
              return next
            })
          }
          return
        }
        if (!AGENT_ORDER.includes(type)) return
        // Flights legs and weather days are already journey-ordered by the
        // backend; every other city-tagged list gets sorted client-side too.
        const ordered = (type === 'flights' || type === 'weather')
          ? data
          : orderSectionByCity(data, searchData.destinations)
        startTransition(() => {
          setResults(r => {
            if (source === 'ai' && ordered?.error && r[type] && !r[type]?.error) return r
            return { ...r, [type]: ordered }
          })
        })
        setStatuses(prev => {
          const isStatic = source === 'static'
          // Static results show immediately but with 'enhancing' status;
          // AI results always mark as 'done'
          const next = { ...prev, [type]: isStatic ? 'enhancing' : 'done' }
          // Itinerary starts as soon as its two inputs (activities+hotels) are ready
          if ((next.activities === 'done' || next.activities === 'enhancing') &&
              (next.hotels === 'done' || next.hotels === 'enhancing') &&
              next.itinerary === 'waiting') {
            next.itinerary = 'loading'
          }
          // Stress test audits the finished itinerary, so it starts right after
          if (next.itinerary === 'done' && next.stress_test === 'waiting') {
            next.stress_test = 'loading'
          }
          return next
        })
      }
    const finalize = () => {
        setIsDone(true)
        setReviewProgress(null)
        setFactsStatus(prev => (prev ? 'done' : prev))
        setTransportStatus(prev => (prev ? 'done' : prev))
        // If itinerary never arrived, generate client-side fallback so section always renders
        setResults(prev => {
          // A section still awaiting link enrichment must not show "Checking…" forever
          const settled = clearPendingVerification(prev)
          if (settled.itinerary?.days?.length) return settled
          const fallback = buildClientItinerary(settled.activities, settled.hotels, searchData)
          return fallback ? { ...settled, itinerary: fallback } : settled
        })
        // Terminalize every section: anything still waiting/loading/enhancing
        // when the stream ends must not spin forever.
        setStatuses(prev => {
          const next = { ...prev }
          for (const key of Object.keys(next)) {
            if (next[key] === 'waiting' || next[key] === 'loading' || next[key] === 'enhancing') next[key] = 'done'
          }
          return next
        })
        // Place facts kept from the crawler when the AI pass sent nothing
        setFactsStatus(prev => (prev === 'enhancing' ? 'done' : prev))
      }
    const startStream = () => {
      cleanupWorker.current = streamSearch(
        searchData,
        onEvent,
        finalize,
        (err) => { setError(err.message || t('page.searchError')); finalize() },
        token,
        () => {
          // Stream severed before the server finished (instance rollout,
          // proxy drop). Retry once — already-received sections are kept and
          // simply overwritten as fresh events arrive.
          interrupts += 1
          if (interrupts <= 1) {
            setReviewProgress(null)
            startStream()
          } else {
            setStreamWarning(t('page.interrupted'))
            finalize()
          }
        },
      )
    }
    startStream()
  }, [searchData])

  // Item 3: Undo buffer for the last bulk itinerary add. Declared before the
  // early return below so hook order stays stable across renders.
  const [lastItinAdd, setLastItinAdd] = useState([])

  if (!searchData) return null

  const completedCount = Object.values(statuses).filter(s => s === 'done' || s === 'enhancing').length
  // Ground-only searches skip the flights agent, so it never completes — drop
  // it from the progress denominator (it is not announced or streamed). Default
  // and flight-included searches keep the full count.
  const flightsWanted = wantsFlights(searchData?.transport_modes)
  const expectedTotal = flightsWanted ? AGENT_ORDER.length : AGENT_ORDER.length - 1
  const selectedCount  = (selections.flight ? 1 : 0) + (selections.flights?.length || 0) + (selections.hotel ? 1 : 0) + selections.activities.length + (selections.places_to_see?.length || 0) + (selections.shopping?.length || 0) + (selections.walking_tours?.length || 0) + (selections.sim ? 1 : 0) + (selections.getting_around?.length || 0) + (selections.transport?.length || 0) + (selections.events?.length || 0) + (selections.insurance?.length || 0) + (selections.itinerary_slots?.length || 0) + (selections.place_facts?.length || 0) + (selections.layovers?.length || 0)

  const handleSelect = (type, value) => {
    if (type === 'activities') {
      setSelections(s => {
        const already = s.activities.some(a => a.name === value.name)
        return { ...s, activities: already ? s.activities.filter(a => a.name !== value.name) : [...s.activities, value] }
      })
    } else if (type === 'tips') {
      setSelections(s => {
        const already = s.tips.some(t => t.title === value.title)
        return { ...s, tips: already ? s.tips.filter(t => t.title !== value.title) : [...s.tips, value] }
      })
    } else if (type === 'place_facts') {
      setSelections(s => {
        const list = s.place_facts || []
        const already = list.some(f => f.id === value.id)
        return { ...s, place_facts: already ? list.filter(f => f.id !== value.id) : [...list, value] }
      })
    } else if (type === 'layovers') {
      // Dedup by airport_code + leg_key (matches Android); re-adding replaces.
      setSelections(s => {
        const list = s.layovers || []
        const rest = list.filter(l => layoverKey(l) !== layoverKey(value))
        return { ...s, layovers: [...rest, value] }
      })
    } else if (type === 'getting_around') {
      setSelections(s => {
        const already = s.getting_around.some(a => a.name === value.name)
        return { ...s, getting_around: already ? s.getting_around.filter(a => a.name !== value.name) : [...s.getting_around, value] }
      })
    } else if (type === 'transport') {
      const k = (x) => `${x.from}|${x.to}|${x.mode}|${x.summary}`
      setSelections(s => {
        const list = s.transport || []
        const already = list.some(a => k(a) === k(value))
        return { ...s, transport: already ? list.filter(a => k(a) !== k(value)) : [...list, value] }
      })
    } else if (type === 'insurance') {
      const key = (x) => `${x.provider || ''}|${x.name || ''}`
      setSelections(s => {
        const list = s.insurance || []
        const already = list.some(p => key(p) === key(value))
        return { ...s, insurance: already ? list.filter(p => key(p) !== key(value)) : [...list, value] }
      })
    } else if (type === 'events') {
      setSelections(s => {
        const already = (s.events || []).some(e => e.name === value.name)
        return { ...s, events: already ? (s.events || []).filter(e => e.name !== value.name) : [...(s.events || []), value] }
      })
    } else if (type === 'places_to_see') {
      setSelections(s => {
        const already = (s.places_to_see || []).some(p => p.name === value.name)
        return { ...s, places_to_see: already ? (s.places_to_see || []).filter(p => p.name !== value.name) : [...(s.places_to_see || []), value] }
      })
    } else if (type === 'shopping') {
      const key = (x) => `${x.kind || ''}|${x.name}`
      setSelections(s => {
        const already = (s.shopping || []).some(p => key(p) === key(value))
        return { ...s, shopping: already ? (s.shopping || []).filter(p => key(p) !== key(value)) : [...(s.shopping || []), value] }
      })
    } else if (type === 'gastronomy') {
      const key = (x) => `${x.kind || ''}|${x.name}`
      setSelections(s => {
        const already = (s.gastronomy || []).some(p => key(p) === key(value))
        return { ...s, gastronomy: already ? (s.gastronomy || []).filter(p => key(p) !== key(value)) : [...(s.gastronomy || []), value] }
      })
    } else if (type === 'walking_tours') {
      setSelections(s => {
        const already = (s.walking_tours || []).some(t => t.url === value.url)
        return { ...s, walking_tours: already ? (s.walking_tours || []).filter(t => t.url !== value.url) : [...(s.walking_tours || []), value] }
      })
    } else if (type === 'flights') {
      // Multi-city: one flight per leg — clicking again deselects, picking
      // another flight on the same leg replaces it
      setSelections(s => {
        const list = s.flights || []
        const same = list.find(f => sameFlight(f, value))
        const rest = list.filter(f => f.leg_index !== value.leg_index)
        return { ...s, flights: same ? rest : [...rest, value].sort((a, b) => (a.leg_index ?? 0) - (b.leg_index ?? 0)) }
      })
    } else {
      setSelections(s => ({ ...s, [type]: value }))
    }
  }

  const handleNoteChange = (key, text) => setSelections(s => ({ ...s, itinerary_notes: { ...s.itinerary_notes, [key]: text } }))

  const handleSlotEdit = (key, field, value) => setSelections(s => ({
    ...s,
    itinerary_edits: {
      ...s.itinerary_edits,
      [key]: { ...(s.itinerary_edits[key] || {}), [field]: value },
    },
  }))

  const handleRemoveSelection = (type, value) => {
    if (type === 'activities') {
      setSelections(s => ({ ...s, activities: s.activities.filter(a => a.name !== value.name) }))
    } else if (type === 'getting_around') {
      setSelections(s => ({ ...s, getting_around: s.getting_around.filter(a => a.name !== value.name) }))
    } else if (type === 'insurance') {
      const key = (x) => `${x.provider || ''}|${x.name || ''}`
      setSelections(s => ({ ...s, insurance: (s.insurance || []).filter(p => key(p) !== key(value)) }))
    } else if (type === 'tips') {
      setSelections(s => ({ ...s, tips: s.tips.filter(t => t.title !== value.title) }))
    } else if (type === 'place_facts') {
      setSelections(s => ({ ...s, place_facts: (s.place_facts || []).filter(f => f.id !== value.id) }))
    } else if (type === 'transport') {
      const k = (x) => `${x.from}|${x.to}|${x.mode}|${x.summary}`
      setSelections(s => ({ ...s, transport: (s.transport || []).filter(a => k(a) !== k(value)) }))
    } else if (type === 'layovers') {
      setSelections(s => ({ ...s, layovers: (s.layovers || []).filter(l => layoverKey(l) !== layoverKey(value)) }))
    } else if (type === 'places_to_see') {
      setSelections(s => ({ ...s, places_to_see: (s.places_to_see || []).filter(p => p.name !== value.name) }))
    } else if (type === 'shopping') {
      setSelections(s => ({ ...s, shopping: (s.shopping || []).filter(p => `${p.kind || ''}|${p.name}` !== `${value.kind || ''}|${value.name}`) }))
    } else if (type === 'gastronomy') {
      setSelections(s => ({ ...s, gastronomy: (s.gastronomy || []).filter(p => `${p.kind || ''}|${p.name}` !== `${value.kind || ''}|${value.name}`) }))
    } else if (type === 'walking_tours') {
      setSelections(s => ({ ...s, walking_tours: (s.walking_tours || []).filter(t => t.url !== value.url) }))
    } else if (type === 'events') {
      setSelections(s => ({ ...s, events: (s.events || []).filter(e => e.name !== value.name) }))
    } else if (type === 'itinerary_slots') {
      setSelections(s => ({ ...s, itinerary_slots: (s.itinerary_slots || []).filter(sl => sl.key !== value.key) }))
    } else if (type === 'flights') {
      setSelections(s => ({ ...s, flights: (s.flights || []).filter(f => !sameFlight(f, value)) }))
    } else {
      setSelections(s => ({ ...s, [type]: null }))
    }
  }

  const handleSlotPlan = (key, slotObj) => {
    setSelections(s => {
      const slots = s.itinerary_slots || []
      const exists = slots.some(sl => sl.key === key)
      return {
        ...s,
        itinerary_slots: exists ? slots.filter(sl => sl.key !== key) : [...slots, slotObj]
      }
    })
  }

  // Item 3: add the whole itinerary or a single day to My Plan (like Best Value
  // Package), deduped by slot key, with Undo of the last bulk add.
  // (lastItinAdd is declared above the `if (!searchData)` early return.)
  const addItinerarySlots = (slots) => setSelections(s => {
    const { next, addedKeys } = mergeSlots(s.itinerary_slots, slots)
    if (addedKeys.length) { setLastItinAdd(addedKeys); track('itinerary_add_to_plan', 'results', { added: addedKeys.length }) }
    return { ...s, itinerary_slots: next }
  })
  const undoItineraryAdd = () => setSelections(s => ({ ...s, itinerary_slots: removeSlotsByKey(s.itinerary_slots, lastItinAdd) }))
  const itineraryPlanProps = {
    onAddItineraryAll: addItinerarySlots,
    onAddItineraryDay: (_i, slots) => addItinerarySlots(slots),
    onUndoItineraryAll: undoItineraryAdd,
    selectedSlotKeys: new Set((selections.itinerary_slots || []).map(sl => sl.key)),
  }

  const handleApplyFlightFilters = async (filters) => {
    const filterCount = Object.keys(filters).length
    const prevFilterCount = activeFlightFilterCount
    setActiveFlightFilterCount(filterCount)
    setFilterErrors(e => ({ ...e, flights: null }))
    setIsFlightFilterLoading(true)
    setStatuses(s => ({ ...s, flights: 'loading' }))
    setIsFlightFilterOpen(false)
    setCollapsedSections(prev => ({ ...prev, flights: false }))
    try {
      const data = await searchFlightsFiltered(searchData, filters, token)
      setResults(r => ({ ...r, flights: data }))
      setStatuses(s => ({ ...s, flights: 'done' }))
    } catch (err) {
      setActiveFlightFilterCount(prevFilterCount)  // results on screen are still the old ones
      setFilterErrors(e => ({ ...e, flights: axiosErrorDetail(err).detail || t('page.filterError') }))
      setStatuses(s => ({ ...s, flights: 'done' }))
    } finally {
      setIsFlightFilterLoading(false)
    }
  }

  const handleApplyHotelFilters = async (filters) => {
    const filterCount = Object.keys(filters).length
    const prevFilterCount = activeHotelFilterCount
    setActiveHotelFilterCount(filterCount)
    setFilterErrors(e => ({ ...e, hotels: null }))
    setIsHotelFilterLoading(true)
    setStatuses(s => ({ ...s, hotels: 'loading' }))
    setIsHotelFilterOpen(false)
    setCollapsedSections(prev => ({ ...prev, hotels: false }))
    try {
      const data = await searchHotelsFiltered(searchData, filters, token)
      setResults(r => ({ ...r, hotels: data }))
      setStatuses(s => ({ ...s, hotels: 'done' }))
    } catch (err) {
      setActiveHotelFilterCount(prevFilterCount)  // results on screen are still the old ones
      setFilterErrors(e => ({ ...e, hotels: axiosErrorDetail(err).detail || t('page.filterError') }))
      setStatuses(s => ({ ...s, hotels: 'done' }))
    } finally {
      setIsHotelFilterLoading(false)
    }
  }

  const handleApplyActivityFilters = async (filters) => {
    const filterCount = Object.keys(filters).length
    const prevFilterCount = activeActivityFilterCount
    setActiveActivityFilterCount(filterCount)
    setFilterErrors(e => ({ ...e, activities: null }))
    setIsActivityFilterLoading(true)
    setStatuses(s => ({ ...s, activities: 'loading' }))
    setIsActivityFilterOpen(false)
    setCollapsedSections(prev => ({ ...prev, activities: false }))
    try {
      const data = await searchActivitiesFiltered(searchData, filters, token)
      setResults(r => ({ ...r, activities: data }))
      setStatuses(s => ({ ...s, activities: 'done' }))
    } catch (err) {
      setActiveActivityFilterCount(prevFilterCount)  // results on screen are still the old ones
      setFilterErrors(e => ({ ...e, activities: axiosErrorDetail(err).detail || t('page.filterError') }))
      setStatuses(s => ({ ...s, activities: 'done' }))
    } finally {
      setIsActivityFilterLoading(false)
    }
  }

  const sectionProps = { selections, onSelect: handleSelect }
  // Single-city trips, signed in (the endpoint needs auth), live fares configured
  const canShowFareCalendar = serpapiConfigured && !!token && !(searchData?.destinations?.length > 1) && flightsWanted

  const renderSectionCard = (agent, extraStyle = {}) => {
    const status = statuses[agent]
    if (status === 'waiting') return null
    // Insurance is additive: an older backend (independent SPA/backend deploy)
    // never streams an `insurance` event. Only show the card once its data has
    // actually arrived, so we never render an empty/invented section.
    if (agent === 'insurance' && !results.insurance) return null
    const data = results[agent]
    const renderers = {
      flights:        (d = data) => <FlightsSection    data={d} {...sectionProps} pricingData={pricingData} departureDate={searchData.departure_date} onLayover={handleLayover} onLayoverDetails={layoverDetailsEnabled ? handleLayoverDetails : undefined} budget={flightBudget} travellers={travellersOf(searchData)}
        fareCalendar={canShowFareCalendar && isFareCalendarOpen ? <FareCalendarStrip searchData={searchData} token={token} onReplan={handleFareReplan} /> : null} />,
      weather:        () => <WeatherSection    data={data} />,
      hotels:         (d = data) => <HotelsSection     data={d} {...sectionProps} budget={hotelBudget} searchData={searchData} />,
      activities:     (d = data) => <ActivitiesSection   data={d} {...sectionProps} weatherData={results.weather} budget={activityBudget} destination={searchData?.destination} />,
      places_to_see:  (d = data) => <PlacesToSeeSection  data={d} {...sectionProps} weatherData={results.weather} destination={searchData?.destination} />,
      shopping:       (d = data) => <ShoppingSection     data={d} {...sectionProps} destination={searchData?.destination} />,
      gastronomy:     (d = data) => <GastronomySection   data={d} {...sectionProps} destination={searchData?.destination} />,
      walking_tours:  () => <WalkingToursSection data={data} {...sectionProps} />,
      events:         (d = data) => <EventsSection data={d} {...sectionProps} destination={searchData?.destination} />,
      visa:           () => <VisaSection         data={data} />,
      sim:            () => <SimSection        data={data} {...sectionProps} />,
      tips:           () => <TipsSection       data={data} {...sectionProps} />,
      emergency_card: () => <EmergencyCardSection data={data} status={status} />,
      getting_around: () => <GettingAroundSection data={data} {...sectionProps} />,
      forex:          () => <ForexSection data={data} />,
      insurance:      () => <InsuranceSection data={data} {...sectionProps} destination={searchData?.destination} />,
      itinerary:      () => <><HolidayNotice className="m-4 mb-0" holidays={data?.public_holidays || results.events?.public_holidays} /><ItinerarySection  data={data} selections={selections} onNoteChange={handleNoteChange} onSlotEdit={handleSlotEdit} onSlotPlan={handleSlotPlan} {...itineraryPlanProps}
        {...(loadedPlanId ? {
          editingDisabledReason: t('page.editingOff'),
        } : {
          onMoveSlot: handleMoveSlot, onRemoveSlot: handleRemoveSlot, onRestoreSlot: handleRestoreSlot,
          onUndoLayout: handleUndoLayout, onResetLayout: handleResetLayout, canUndo: layoutUndo.length > 0,
        })} /></>,
      stress_test:    () => <StressTestSection data={data} layoutMoved={layoutChangeCount(results.itinerary, selections.itinerary_layout) > 0}
        recheck={recheck ? { data: recheck.data, stale: recheckStale } : null}
        rechecking={recheckRun.running} recheckError={recheckError} onRecheck={handleRecheck}
        onReplan={handleReplanWith} onPendingChange={recordReplan} />,
      packing_list:   () => <PackingListSection data={data} status={status} selections={selections} onSavePacking={(state) => setSelections(s => ({ ...s, packing_list: state }))} />,
    }
    const isOpen = collapsedSections[agent] === false
    const filterAction = (() => {
      const ready = status === 'done' || status === 'enhancing'
      if (agent === 'flights' && ready) return (
        <div className="flex items-center gap-1">
          {activeFlightFilterCount > 0 && (
            <button
              data-tid="page.clear-flight-filters"
              onClick={e => { e.stopPropagation(); handleApplyFlightFilters({}) }}
              title={t('page.clearFlightFilters')}
              className="w-5 h-5 flex items-center justify-center rounded-full bg-white/30 hover:bg-white/50 text-white text-xs font-bold leading-none">
              ×
            </button>
          )}
          <WatchFareButton variant="header" trip={tripFromSearch(searchData)} source="flights_header"
            price={cheapestFlightPrice(data)} insights={data?.price_insights} />
          {canShowFareCalendar && (
            <button data-tid="page.fare-calendar" onClick={e => {
              e.stopPropagation()
              if (!isFareCalendarOpen) setCollapsedSections(prev => ({ ...prev, flights: false }))
              setIsFareCalendarOpen(v => !v)
            }}
              aria-pressed={isFareCalendarOpen}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold backdrop-blur-sm transition-all border border-white/20 ${isFareCalendarOpen ? 'bg-white/40' : 'bg-white/20 hover:bg-white/30'}`}>
              <CalendarDays size={12} /><span>{t('page.fareCalendar')}</span>
            </button>
          )}
          <button data-tid="page.flight-filters" onClick={e => { e.stopPropagation(); setIsFlightFilterOpen(true) }}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold bg-white/20 hover:bg-white/30 backdrop-blur-sm transition-all border border-white/20">
            <SlidersHorizontal size={12} /><span>{t('page.filters')}</span>
            {activeFlightFilterCount > 0 && <span className="flex items-center justify-center w-4 h-4 rounded-full bg-white text-sky-600 text-[10px] font-bold">{activeFlightFilterCount}</span>}
          </button>
        </div>
      )
      if (agent === 'hotels' && ready) return (
        <div className="flex items-center gap-1">
          {activeHotelFilterCount > 0 && (
            <button
              data-tid="page.clear-hotel-filters"
              onClick={e => { e.stopPropagation(); handleApplyHotelFilters({}) }}
              title={t('page.clearHotelFilters')}
              className="w-5 h-5 flex items-center justify-center rounded-full bg-white/30 hover:bg-white/50 text-white text-xs font-bold leading-none">
              ×
            </button>
          )}
          <button data-tid="page.hotel-filters" onClick={e => { e.stopPropagation(); setIsHotelFilterOpen(true) }}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold bg-white/20 hover:bg-white/30 backdrop-blur-sm transition-all border border-white/20">
            <SlidersHorizontal size={12} /><span>{t('page.filters')}</span>
            {activeHotelFilterCount > 0 && <span className="flex items-center justify-center w-4 h-4 rounded-full bg-white text-violet-600 text-[10px] font-bold">{activeHotelFilterCount}</span>}
          </button>
        </div>
      )
      if (agent === 'activities' && ready) return (
        <div className="flex items-center gap-1">
          {activeActivityFilterCount > 0 && (
            <button
              data-tid="page.clear-activity-filters"
              onClick={e => { e.stopPropagation(); handleApplyActivityFilters({}) }}
              title={t('page.clearActivityFilters')}
              className="w-5 h-5 flex items-center justify-center rounded-full bg-white/30 hover:bg-white/50 text-white text-xs font-bold leading-none">
              ×
            </button>
          )}
          <button data-tid="page.activity-filters" onClick={e => { e.stopPropagation(); setIsActivityFilterOpen(true) }}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold bg-white/20 hover:bg-white/30 backdrop-blur-sm transition-all border border-white/20">
            <SlidersHorizontal size={12} /><span>{t('page.filters')}</span>
            {activeActivityFilterCount > 0 && <span className="flex items-center justify-center w-4 h-4 rounded-full bg-white text-emerald-600 text-[10px] font-bold">{activeActivityFilterCount}</span>}
          </button>
        </div>
      )
      return null
    })()
    return (
      <div key={agent} id={`section-${agent}`} className="bg-white rounded-xl shadow-md border border-gray-100 ring-1 ring-black/5 overflow-hidden transition-all duration-500" style={{ animation: 'fadeSlideIn 0.5s ease-out forwards', scrollMarginTop: '12rem', ...extraStyle }}>
        <SectionHeader agent={agent} status={status} isOpen={isOpen} onToggle={() => toggleSection(agent)} actions={filterAction} verification={results[agent]?.verification} />
        {isOpen && (
          <div id={sectionBodyId(agent)}>
            {filterErrors[agent] && (
              <p role="alert" className="mx-4 mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">{filterErrors[agent]}</p>
            )}
            {status === 'loading' && agent === 'stress_test' && <ReviewProgress progress={reviewProgress} className="px-4 pt-4" />}
            {status === 'loading' ? <Skeleton agent={agent} /> : data ? <WithinBudget section={agent} data={data} searchData={searchData} selections={selections}>{(d) => renderers[agent](d)}</WithinBudget> : <div className="p-4 text-sm text-gray-500">{t('page.noResults')}</div>}
            <div className="px-4 pb-4">
              <SectionFooter onCollapse={() => toggleSection(agent)} onScrollTop={() => scrollSectionToTop(agent)} tidPrefix={`section.${agent}`} />
            </div>
          </div>
        )}
      </div>
    )
  }

  // Place facts: its own card after Tips, only when the backend sent facts
  const renderFactsCard = () => {
    if (!factsStatus || !hasPlaceFacts(results.facts)) return null
    const isOpen = collapsedSections.facts === false
    return (
      <div key="facts" id="section-facts" className="bg-white rounded-xl shadow-md border border-gray-100 ring-1 ring-black/5 overflow-hidden transition-all duration-500" style={{ animation: 'fadeSlideIn 0.5s ease-out forwards', scrollMarginTop: '12rem' }}>
        <SectionHeader agent="facts" status={factsStatus} isOpen={isOpen} onToggle={() => toggleSection('facts')} verification={results.facts?.verification} />
        {isOpen && (
          <div id={sectionBodyId('facts')}>
            <PlaceFactsSection data={results.facts} {...sectionProps} />
            <div className="px-4 pb-4">
              <SectionFooter onCollapse={() => toggleSection('facts')} onScrollTop={() => scrollSectionToTop('facts')} tidPrefix="section.facts" />
            </div>
          </div>
        )}
      </div>
    )
  }

  // Transport ("how to get there"): its own card next to flights, only when the
  // multimodal flag is on AND the backend sent a transport section (a ground
  // mode was selected). Additive — absent on a default search.
  const renderTransportCard = () => {
    if (!featureOn(pageConfig, 'multimodal_transport')) return null
    if (!transportStatus || !hasTransport(results.transport)) return null
    const isOpen = collapsedSections.transport === false
    return (
      <div key="transport" id="section-transport" className="bg-white rounded-xl shadow-md border border-gray-100 ring-1 ring-black/5 overflow-hidden transition-all duration-500" style={{ animation: 'fadeSlideIn 0.5s ease-out forwards', scrollMarginTop: '12rem' }}>
        <SectionHeader agent="transport" status={transportStatus} isOpen={isOpen} onToggle={() => toggleSection('transport')} />
        {isOpen && (
          <div id={sectionBodyId('transport')}>
            <TransportSection data={results.transport} {...sectionProps} />
            <div className="px-4 pb-4">
              <SectionFooter onCollapse={() => toggleSection('transport')} onScrollTop={() => scrollSectionToTop('transport')} tidPrefix="section.transport" />
            </div>
          </div>
        )}
      </div>
    )
  }

  // Workspace v2: render one tab's section cards, reusing renderSectionCard so
  // all state/handlers are shared with the classic layout. Keeps the same
  // special case (place-facts after tips).
  const renderWorkspaceGroup = (tabId) => {
    // Itinerary Studio: split-screen timeline + map, with the Trip Optimize
    // (stress-test) card inside it.
    if (tabId === 'itinerary') {
      // The studio leads; the best-value bundle, budget planner and trip carbon
      // footprint (formerly the Deals & Budget tab) close it out, each as a
      // collapsible card matching the agent section accordions (closed by
      // default). They are no longer gated on the stream finishing: each is on
      // screen as soon as it has something to show and fills in incrementally,
      // mirroring the Logistics & Wallet sections.
      const extras = []
      // Best Value: appears once a flight/hotel exists, then refines.
      if (bestValue) extras.push(
        <CollapsibleCard key="best-value" id="best_value" title={t('plan:best.title')} Icon={Package} color="teal"
          tid="results.best_value.toggle" isOpen={collapsedSections.best_value === false} onToggle={() => toggleSection('best_value')}>
          <BestValuePackage embedded pkg={bestValue} selections={selections} onSelect={handleSelect}
            searchData={searchData} onApply={handleApplyPackage} onUndo={handleUndoPackage} canUndo={!!packageUndo}
            disabledReason={loadedPlanSearchData ? t('page.packageDisabled') : null} />
        </CollapsibleCard>)
      // Budget Planner: only when a budget is set (unchanged precondition).
      if (budgetAllocation && budgetFit) extras.push(
        <CollapsibleCard key="budget-planner" id="budget_planner" title={t('plan:budget.title')} Icon={Wallet} color="cyan"
          tid="results.budget_planner.toggle" isOpen={collapsedSections.budget_planner === false} onToggle={() => toggleSection('budget_planner')}>
          <BudgetPlanner embedded allocation={budgetAllocation} fit={budgetFit}
            onChange={handleBudgetChange} onTotalChange={handleBudgetTotalChange}
            onReset={() => { clearTimeout(budgetTrackTimer.current); setBudgetEdit(null) }}
            showOnlyFits={budgetShowOnlyFits} onShowOnlyFitsChange={setBudgetShowOnlyFits}
            onFindCheaperHotels={handleFindCheaperHotels} findingCheaperHotels={isHotelFilterLoading}
            onReplan={handleBudgetReplan} />
        </CollapsibleCard>)
      // Carbon: always on screen; its fetch is gated until flights+hotels are
      // ready (ResultsPage passes `ready`) so the stream doesn't trigger a
      // refetch storm. The body mounts only when the card is expanded.
      extras.push(
        <CollapsibleCard key="carbon" id="carbon" title={t('results:carbon.title')} Icon={Leaf} color="emerald"
          tid="results.carbon.toggle" isOpen={collapsedSections.carbon === false} onToggle={() => toggleSection('carbon')}>
          <CarbonFootprint embedded mode="results" searchData={searchData} results={affordable}
            ready={['done', 'enhancing'].includes(statuses.flights) && ['done', 'enhancing'].includes(statuses.hotels)}
            onReplan={handleReplanWith} onPendingChange={recordReplan} />
        </CollapsibleCard>)
      // Trip Optimization (stress test): a persistent header card that is always
      // on screen while the review runs and fills incrementally — the live
      // preliminary snapshot (stress_test_partial) shows under the review
      // progress until the final audit lands, which replaces it with the full
      // card. Closed by default; the body mounts only when expanded.
      const stressSlot = results.stress_test
        ? renderSectionCard('stress_test')
        : (!isDone ? (() => {
            const isOpen = collapsedSections.stress_test === false
            return (
              <div key="stress_test" id="section-stress_test" className="bg-white rounded-xl shadow-md border border-gray-100 ring-1 ring-black/5 overflow-hidden transition-all duration-500" style={{ animation: 'fadeSlideIn 0.5s ease-out forwards', scrollMarginTop: '12rem' }}>
                <SectionHeader agent="stress_test" status="loading" isOpen={isOpen} onToggle={() => toggleSection('stress_test')} />
                {isOpen && (
                  <div id={sectionBodyId('stress_test')}>
                    <ReviewProgress progress={reviewProgress} className="px-4 pt-4" />
                    {stressPreview && (
                      <StressTestSection data={stressPreview} onReplan={handleReplanWith} onPendingChange={recordReplan} />
                    )}
                    <div className="px-4 pb-4">
                      <SectionFooter onCollapse={() => toggleSection('stress_test')} onScrollTop={() => scrollSectionToTop('stress_test')} tidPrefix="section.stress_test" />
                    </div>
                  </div>
                )}
              </div>
            )
          })() : null)
      return [
        <ItineraryStudio key="itinerary-studio" itineraryData={arrangedItinerary}
          weatherData={results.weather} searchData={searchData}
          itineraryEdits={selections.itinerary_edits}
          onAddItinerarySlot={(slot) => handleSlotPlan(slot.key, slot)}
          {...itineraryPlanProps}
          stressTest={stressSlot} />,
        ...extras,
      ]
    }
    const cards = (WORKSPACE_GROUPS[tabId] || []).flatMap((agent) => {
      // Ground-only search: no flights card (the agent was skipped), but the
      // transport card still leads the Discover tab in its place.
      if (agent === 'flights' && !flightsWanted) return [renderTransportCard()]
      const card = renderSectionCard(agent)
      if (agent === 'tips') return [card, renderFactsCard()]
      if (agent === 'flights') return [card, renderTransportCard()]
      return [card]
    })
    // Discover: the trip-level Travel Ease score and Remix controls lead the tab.
    if (tabId === 'discover') {
      const lead = []
      if (confidenceData) lead.push(<ConfidenceBanner key="confidence" data={confidenceData} />)
      if (isDone && remixInfo) lead.push(<RemixComparisonBanner key="remix-compare" remixInfo={remixInfo} results={results} onDismiss={() => setRemixInfo(null)} />)
      if (isDone) lead.push(<RemixBar key="remix-bar" searchData={searchData} onRemix={handleRemix} />)
      cards.unshift(...lead)
    }
    // Logistics & Wallet: a traffic-light summary strip above the full sections.
    if (tabId === 'wallet') {
      cards.unshift(<WalletSummary key="wallet-summary" visa={results.visa} forex={results.forex}
        sim={results.sim} emergency={results.emergency_card} />)
    }
    return cards
  }
  // Badge = how many of a tab's sections already have results (done/enhancing),
  // so a returning user can see where content has landed at a glance.
  const workspaceTabs = WORKSPACE_TAB_IDS.map((id) => {
    const ready = (WORKSPACE_GROUPS[id] || []).filter(
      (a) => results[a] || statuses[a] === 'done' || statuses[a] === 'enhancing'
    ).length
    return { id, label: t(`page.ws.${id}`), badge: ready || undefined }
  })

  const completionToast = readyToastVisible && (
    <div
      data-tid="results.ready-toast"
      role="status"
      aria-live="polite"
      className="fixed left-1/2 top-20 z-40 flex max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-2 rounded-xl border border-green-200 bg-green-50 px-4 py-3 text-sm font-medium text-green-800 shadow-lg transition-opacity duration-300"
    >
      <CheckCircle2 size={16} className="shrink-0 text-green-600" />
      <span className="min-w-0">{t('page.ready')}</span>
      <button
        type="button"
        data-tid="results.ready-toast.dismiss"
        onClick={() => setReadyToastVisible(false)}
        aria-label={t('page.dismiss')}
        className="shrink-0 rounded-md p-0.5 text-green-700 hover:bg-green-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-green-400"
      >
        <X size={14} aria-hidden="true" />
      </button>
    </div>
  )

  return (
    <ActivityTripContext.Provider value={activityTrip}>
    <ItemPhotoProvider token={token} ready={isDone} enabled={featureOn(pageConfig, 'item_images')}>
    <div className="min-h-screen bg-gray-50">
      {/* Sticky header: top bar + badges */}
      <div className="sticky top-14 z-30">
        {/* Top bar */}
        <div className="bg-gradient-to-r from-teal-700 to-teal-800 text-white shadow-md">
          <div className="max-w-6xl mx-auto px-4 py-3">
            <div className="flex items-center justify-between gap-2 sm:gap-4">
              <button data-tid="page.new-search" onClick={() => {
                if (!isDone && completedCount > 0) {
                  if (!window.confirm(t('page.leaveConfirm'))) return
                }
                clearSearchResults()
              }} className="flex min-h-[44px] items-center gap-1 sm:gap-1.5 text-slate-200 hover:text-white text-xs sm:text-sm shrink-0 -ml-1 px-1">
                <ArrowLeft size={14}/><span className="hidden xs:inline">{t('page.newSearch')}</span><span className="xs:hidden">{t('page.back')}</span>
              </button>
              <div className="text-center min-w-0 flex-1">
                <p className="font-semibold text-xs sm:text-sm truncate">
                  {nm(searchData.origin)} → {searchData.destinations?.length > 1 ? searchData.destinations.map(nm).join(' → ') : nm(searchData.destination)}
                </p>
                <p className="text-slate-300 text-[10px] sm:text-xs hidden sm:block">{fmtDay(searchData.departure_date)}{searchData.return_date ? ` – ${fmtDay(searchData.return_date)}` : ''} · {t('searchPanel.travelersCount', { count: searchData.num_travelers })}</p>
                {searchData.budget_usd > 0 && (
                  <p className="text-slate-300 text-[10px] hidden md:block">{t('page.budget', { amount: `$${fmtNumber(searchData.budget_usd)}` })}</p>
                )}
              </div>
              <div className="flex items-center gap-2 sm:gap-3 shrink-0">
                {isDone ? <span className="flex items-center gap-1 text-green-300 text-xs sm:text-sm"><CheckCircle2 size={13}/><span className="hidden sm:inline"> {t('page.done')}</span></span> : <span className="text-blue-200 text-xs sm:text-sm">{completedCount}/{expectedTotal}</span>}
              </div>
            </div>
          </div>
        </div>

        {/* Search panel */}
        <SearchPanel searchData={searchData} isOpen={isSearchPanelOpen} onToggle={() => setIsSearchPanelOpen(v=>!v)} onUpdateSearch={(sd) => {
          setIsSearchPanelOpen(false); setRemixInfo(null); runSearch(sd)
          if (token) saveRecentSearch(token, toRecentSearch(sd)).catch(err => console.warn('Could not save recent search', err))
        }} />

      </div>

      {/* Animated destination summary */}
      {!isDone && completedCount < expectedTotal && (
        <div className="bg-gradient-to-r from-teal-50 via-sky-50 to-violet-50 border-b border-gray-100">
          <div className="max-w-6xl mx-auto px-4 py-4 flex items-center gap-4">
            <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-teal-500 to-sky-500 flex items-center justify-center shadow-md">
              <Globe size={24} className="text-white" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-gray-800">{t('page.planning', { dest: searchData.destinations?.length > 1 ? searchData.destinations.map(nm).join(' → ') : nm(searchData.destination) })}</h2>
              <p className="text-sm text-gray-500">
                {completedCount === 0 ? t('page.gettingReady')
                 : completedCount < 4 ? t('page.foundSoFar', { count: completedCount })
                 : t('page.almostThere', { done: completedCount, total: expectedTotal })}
              </p>
            </div>
          </div>
        </div>
      )}

      {error && (
        <div className="max-w-6xl mx-auto px-4 py-3">
          <div className="bg-red-50 border border-red-200 rounded-xl p-3 text-red-700 text-sm flex items-center gap-2">
            <AlertCircle size={15}/>{error}
          </div>
        </div>
      )}

      {streamWarning && !error && (
        <div className="max-w-6xl mx-auto px-4 py-3">
          <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 text-amber-800 text-sm flex items-center gap-2">
            <AlertTriangle size={15}/>{streamWarning}
          </div>
        </div>
      )}

      {/* Results */}
      <div className="max-w-6xl mx-auto px-4 py-5 pb-24">
        {completionToast}

        {searchData.must_include?.length > 0 && (
          <div className="mb-5">
            <LinkPlanBanner key={JSON.stringify(searchData.import_source || {}) + searchData.must_include.length}
              searchData={searchData}
              itinerary={statuses.itinerary === 'done' && results.itinerary?.days?.length ? arrangedItinerary : null}
              failed={statuses.itinerary === 'error' || (isDone && !results.itinerary?.days?.length) || !!results.itinerary?.error} />
          </div>
        )}

        {/* The workspace (3-tab) view is the only Results view. */}
        <div className="space-y-5">
          <RightNowCard itinerary={arrangedItinerary} searchData={searchData} />
          <WorkspaceTabs tabs={workspaceTabs} value={workspaceTab} onChange={selectWorkspaceTab} ariaLabel={t('page.ws.nav')} />
          <div role="tabpanel" id={`workspace-panel-${workspaceTab}`} aria-labelledby={`workspace-tab-${workspaceTab}`} className="space-y-5">
            {renderWorkspaceGroup(workspaceTab)}
          </div>
        </div>
      </div>

      {/* Floating plan button */}
      <button data-tid="page.my-plan" onClick={() => setIsPlanOpen(true)}
        className="fixed fab-level right-6 z-50 flex items-center gap-2 px-4 py-3 bg-teal-700 text-white font-semibold rounded-full shadow-xl hover:shadow-2xl hover:bg-teal-800 transition-all">
        <Bookmark size={16} />
        <span className="text-sm">{t('drawer.title')}</span>
        {selectedCount > 0 && (
          <span className="bg-white text-teal-700 text-xs font-bold w-5 h-5 rounded-full flex items-center justify-center">{selectedCount}</span>
        )}
        {computePlanCost(selections, loadedPlanSearchData || searchData) > 0 && (
          <span className="text-teal-100 text-xs font-medium">${fmtNumber(computePlanCost(selections, loadedPlanSearchData || searchData), { maximumFractionDigits: 0 })}</span>
        )}
      </button>

      {/* My Plan Drawer */}
      <MyPlanDrawer
        isOpen={isPlanOpen}
        onClose={() => setIsPlanOpen(false)}
        selections={selections}
        planName={planName}
        onPlanNameChange={(v) => { planNameAutoRef.current = false; setPlanName(v) }}
        onRemoveSelection={handleRemoveSelection}
        onViewPlan={(plan) => setViewingPlan(plan)}
        token={token}
        searchData={loadedPlanSearchData || searchData}
        screenSearchData={searchData}
        results={results}
        loadedPlanId={loadedPlanId}
        onLoadPlan={handleLoadPlan}
        onClearLoadedPlan={() => { setLoadedPlanId(null); setLoadedPlanSearchData(null) }}
        onClearSelections={() => { setSelections({ ...EMPTY_SELECTIONS }); setPackageUndo(null); setLayoutUndo([]); clearRecheck() }}
      />

      {layoverInfo && <LayoverModal info={layoverInfo} onClose={() => setLayoverInfo(null)} />}
      {layoverDetails && (
        <LayoverDetailsModal
          info={layoverDetails}
          onRetry={() => loadLayoverDetails(layoverDetails)}
          onAddToPlan={() => { handleAddLayoverToPlan(layoverDetails, layoverDetails.data); setLayoverDetails(null) }}
          onClose={() => setLayoverDetails(null)}
        />
      )}

      {viewingPlan && (
        <PlanViewModal
          plan={viewingPlan}
          token={token}
          onClose={() => setViewingPlan(null)}
          onSaved={(updated) => {
            // Update the plan in the drawer's list if it's open
            setViewingPlan(updated)
          }}
          onDeleted={() => setViewingPlan(null)}
        />
      )}

      {/* Flight Filter Modal */}
      <FlightFilterModal
        isOpen={isFlightFilterOpen}
        onClose={() => setIsFlightFilterOpen(false)}
        onApply={handleApplyFlightFilters}
        currentResults={results.flights}
        isLoading={isFlightFilterLoading}
      />

      {/* Hotel Filter Modal */}
      <HotelFilterModal
        isOpen={isHotelFilterOpen}
        onClose={() => setIsHotelFilterOpen(false)}
        onApply={handleApplyHotelFilters}
        currentResults={results.hotels}
        isLoading={isHotelFilterLoading}
      />

      {/* Activity Filter Modal */}
      <ActivityFilterModal
        isOpen={isActivityFilterOpen}
        onClose={() => setIsActivityFilterOpen(false)}
        onApply={handleApplyActivityFilters}
        currentResults={results.activities}
        isLoading={isActivityFilterLoading}
        searchData={searchData}
      />
    </div>
    </ItemPhotoProvider>
    </ActivityTripContext.Provider>
  )
}
