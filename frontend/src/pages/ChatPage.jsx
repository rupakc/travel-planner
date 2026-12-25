import React, { useState, useRef, useEffect, useCallback, useMemo, useContext } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useAuth } from '../context/AuthContext'
import { fmtDate as fmtLocaleDate, fmtNumber } from '../i18n/format'
import {
  Send, Square, Plane, User, Trash2, Hotel, MapPin, Shield,
  Smartphone, Lightbulb, Calendar, CheckCircle2, Loader2, Clock,
  Star, AlertTriangle, Info, AlertCircle, ExternalLink,
  DollarSign, Zap, X, Check, Copy, Plus, Bookmark, Save, Eye,
  ChevronDown, ChevronUp, PenLine, Bus, RefreshCw, Wifi, Share2, Link2
} from 'lucide-react'
import { MapContainer, TileLayer, Marker, Popup, Polyline, useMap } from 'react-leaflet'
import { useMapTiles } from '../hooks/useMapTiles'
import { useAirportCities } from '../hooks/useAirportCities'
import { tileLayerKey, tileLayerProps } from '../utils/mapTiles'
import { withoutPlaceholderCosts } from '../utils/itineraryLayout'
import { saveFailure, isPlanLimit } from '../utils/planSave'
import '../components/mapLook.css'
import L from 'leaflet'
import markerIconUrl from 'leaflet/dist/images/marker-icon.png'
import markerIcon2xUrl from 'leaflet/dist/images/marker-icon-2x.png'
import markerShadowUrl from 'leaflet/dist/images/marker-shadow.png'
import WithinBudget from '../components/WithinBudget'
import PlanViewModal from '../components/PlanViewModal'
import PlanInvites from '../components/PlanInvites'
import { MarkdownContent } from '../components/MarkdownContent'
import ShareDialog from '../components/share/ShareDialog'
import PublishIdeaButton from '../components/social/PublishIdeaButton'
import { sharingEnabled } from '../utils/share'
import { useClientConfig } from '../hooks/useClientConfig'
import WatchFareButton from '../components/alerts/WatchFareButton'
import WatchActivityButton from '../components/alerts/WatchActivityButton'
import { ActivityTripContext } from '../components/alerts/activityTripContext'
import { messageTrip } from '../utils/activityWatch'
import WatchHotelButton from '../components/alerts/WatchHotelButton'
import WatchTripButton from '../components/alerts/WatchTripButton'
import { QuickWatchHotel, QuickWatchActivity, QuickWatchFare } from '../components/alerts2/QuickWatchFor'
import WatchSuggestions from '../components/alerts2/WatchSuggestions'
import { useAlertsV2 } from '../hooks/useAlertsV2'
import { tripFromPlan, tripFromSearch } from '../utils/fareWatch'
import TripMap from '../components/TripMap'
import CostBreakdown from '../components/CostBreakdown'
import { fareUnitLabel, travellersOf } from '../utils/fareLabel'
import CarbonFootprint from '../components/CarbonFootprint'
import { selectionsHaveTravel } from '../utils/carbon'
import PlanExport from '../components/PlanExport'
import { enumLabel } from '../utils/enumLabel'
import { generatePlanName, computePlanCost, planBudgetStatus, budgetTone, countSelections, EMPTY_SELECTIONS, layoverKey, applyPlanAction as applyPlanActionToSelections } from '../utils/planHelpers'
import { localeField, workerError } from '../services/api'
import { buildApiHistory } from '../utils/chatHistory'
import CoPilotChips from '../components/workspace/CoPilotChips'
import { COPILOT_CAPABILITIES, buildPageContext } from '../utils/coPilot'
import { track } from '../utils/analytics'
import { stripLinkEvidence } from '../utils/verification'
import { chatImportLink } from '../utils/linkImport'
import { safeUrl } from '../utils/planPrint'
import { snapshotFromResults } from '../utils/tripSnapshot'
import { putSnapshot, notifyTripsChanged } from '../services/tripsApi'
import { tripPath } from '../journey/paths'
import { useJourney } from '../hooks/useJourney'
import CompletenessMeter from '../components/trips/CompletenessMeter'

// Fix Leaflet default icon (only once, even if TripMap.jsx also does this)
delete L.Icon.Default.prototype._getIconUrl
L.Icon.Default.mergeOptions({ iconUrl: markerIconUrl, iconRetinaUrl: markerIcon2xUrl, shadowUrl: markerShadowUrl })

// ─── Agent config (reused from ResultsPage) ─────────────────────────────────

const AGENT_CONFIG = {
  flights:        { icon: Plane,      color: 'sky'     },
  hotels:         { icon: Hotel,      color: 'violet'  },
  activities:     { icon: MapPin,     color: 'emerald' },
  visa:           { icon: Shield,     color: 'orange'  },
  sim:            { icon: Smartphone, color: 'rose'    },
  tips:           { icon: Lightbulb,  color: 'amber'   },
  getting_around: { icon: Bus,        color: 'cyan'    },
  forex:          { icon: DollarSign, color: 'emerald' },
  itinerary:      { icon: Calendar,   color: 'teal'    },
}

// Section labels live in the chat catalogue: t(`agent.${section}`)
const CHAT_COLORS = {
  sky:     { bg: 'bg-sky-50',     border: 'border-sky-100',     text: 'text-sky-800' },
  violet:  { bg: 'bg-violet-50',  border: 'border-violet-100',  text: 'text-violet-800' },
  emerald: { bg: 'bg-emerald-50', border: 'border-emerald-100', text: 'text-emerald-800' },
  orange:  { bg: 'bg-orange-50',  border: 'border-orange-100',  text: 'text-orange-800' },
  rose:    { bg: 'bg-rose-50',    border: 'border-rose-100',    text: 'text-rose-800' },
  amber:   { bg: 'bg-amber-50',   border: 'border-amber-100',   text: 'text-amber-800' },
  cyan:    { bg: 'bg-cyan-50',    border: 'border-cyan-100',    text: 'text-cyan-800' },
  teal:    { bg: 'bg-teal-50',    border: 'border-teal-100',    text: 'text-teal-800' },
}

// ─── Chat streaming function ─────────────────────────────────────────────────

function streamChat(messages, onEvent, onDone, onError, token, selections, searchResults, sessionContext, extra = {}) {
  const worker = new Worker(
    new URL('../workers/chatWorker.js', import.meta.url),
    { type: 'module' }
  )

  worker.onmessage = ({ data }) => {
    if (data.type === '__error') {
      onError(workerError(data, token))
      worker.terminate()
    } else if (data.type === '__stream_end') {
      onDone()
      worker.terminate()
    } else {
      onEvent(data)
    }
  }

  worker.onerror = (e) => {
    onError(new Error(e.message || 'Worker error'))
    worker.terminate()
  }

  // Co-pilot v2 additive fields (page_context, client_capabilities, action);
  // older backends ignore them, so the full chat stays backward-compatible.
  worker.postMessage({
    url: '/api/chat',
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({
      messages, selections: selections || {}, search_results: searchResults || {},
      session_context: sessionContext || {},
      ...(extra.pageContext ? { page_context: extra.pageContext } : {}),
      ...(extra.clientCapabilities ? { client_capabilities: extra.clientCapabilities } : {}),
      ...(extra.action ? { action: extra.action } : {}),
      ...localeField(),
    }),
  })

  return () => worker.terminate()
}

// ─── Section renderers (compact for chat) ────────────────────────────────────

function ChatFlightsSection({ data, selections, onSelect, isExpanded, onToggleExpand }) {
  const { t } = useTranslation('chat')
  if (!data?.results?.length) return <p className="text-xs text-gray-500">{t('flights.none')}</p>
  const LIMIT = 5
  const selected = selections.flight
  const items = data.results
  const visible = isExpanded ? items : items.slice(0, LIMIT)
  const hidden = items.length - LIMIT
  return (
    <div className="space-y-2">
      {data.knowledge_estimate && (
        <p className="text-[10px] text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1 mb-2 flex items-center gap-1">
          <AlertTriangle size={10} /> {t('estimates.warning')}
        </p>
      )}
      {visible.map((f, i) => {
        const isSelected = selected?.price_usd === f.price_usd && selected?.outbound?.airline === f.outbound?.airline
        return (
          <div key={i} onClick={() => onSelect('flight', isSelected ? null : f)} data-tid="chat.flight-select"
            className={`border rounded-lg p-2.5 cursor-pointer text-xs transition-all ${isSelected ? 'border-sky-400 bg-sky-50 ring-1 ring-sky-300' : 'border-gray-200 hover:shadow-sm'}`}>
            <div className="flex justify-between items-center">
              <span className="font-medium text-gray-900">{f.outbound?.airline || f.airline || '—'}{f.outbound?.flight_number ? ` ${f.outbound.flight_number}` : ''}</span>
              <span className="font-bold text-sky-700">{f.price_usd ? `$${fmtNumber(f.price_usd)}` : '—'}</span>
            </div>
            {f.outbound && <p className="text-gray-500">{f.outbound.origin} → {f.outbound.destination}{f.return ? ` ${t('flights.roundTripNote')}` : ''}</p>}
            <div className="flex items-center gap-2 mt-1">
              {f.booking_url && <a href={f.booking_url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-book" onClick={e => e.stopPropagation()} className="text-sky-600 hover:text-sky-800 font-medium flex items-center gap-0.5"><ExternalLink size={9} /> {t('action.book')}</a>}
              {isSelected && <span className="text-sky-700 font-semibold flex items-center gap-0.5"><Check size={9} /> {t('action.inPlan')}</span>}
            </div>
          </div>
        )
      })}
      {!isExpanded && hidden > 0 && (
        <button onClick={onToggleExpand} data-tid="chat.list-more" className="w-full text-xs text-sky-600 hover:text-sky-800 font-medium py-1.5 border border-dashed border-sky-200 rounded-lg hover:bg-sky-50 transition-all">
          {t('list.showMore', { n: hidden })}
        </button>
      )}
      {isExpanded && items.length > LIMIT && (
        <button onClick={onToggleExpand} data-tid="chat.list-less" className="w-full text-xs text-gray-400 hover:text-gray-600 font-medium py-1">{t('list.showLess')}</button>
      )}
    </div>
  )
}

/** `messages` with `params` (a search_context event) kept on the assistant
 * message at `idx`: its hotel cards date their stay from their own search. */
export function withSearchContext(messages, idx, params) {
  if (!messages[idx]) return messages
  const updated = [...messages]
  updated[idx] = { ...updated[idx], searchContext: params }
  return updated
}

export function ChatHotelsSection({ data, selections, onSelect, isExpanded, onToggleExpand, searchContext = null }) {
  const { t } = useTranslation('chat')
  if (!data?.results?.length) return <p className="text-xs text-gray-500">{t('hotels.none')}</p>
  const LIMIT = 5
  const selected = selections.hotel
  const items = data.results
  const visible = isExpanded ? items : items.slice(0, LIMIT)
  const hidden = items.length - LIMIT
  return (
    <div className="space-y-2">
      {data.knowledge_estimate && (
        <p className="text-[10px] text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1 mb-2 flex items-center gap-1">
          <AlertTriangle size={10} /> {t('estimates.warning')}
        </p>
      )}
      {visible.map((h, i) => {
        const isSelected = selected?.name === h.name
        return (
          <div key={i} className={`border rounded-lg p-2.5 text-xs transition-all ${isSelected ? 'border-violet-400 bg-violet-50 ring-1 ring-violet-300' : 'border-gray-200 hover:shadow-sm'}`}>
            <div className="flex justify-between items-start">
              <div className="flex-1 min-w-0 mr-2">
                <p className="font-medium text-gray-900 truncate">{h.name}</p>
                <p className="text-gray-500">{h.location}</p>
                <div className="flex flex-wrap items-center gap-1 mt-0.5">
                  {h.star_rating > 0 && <div className="flex">{[...Array(Math.round(h.star_rating))].map((_, j) => <Star key={j} size={8} className="text-yellow-400 fill-yellow-400" />)}</div>}
                  {h.booking_url && <a href={h.booking_url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-book" className="text-violet-600 hover:text-violet-800 font-medium flex items-center gap-0.5 ml-1"><ExternalLink size={9} /> {t('action.book')}</a>}
                  <span className="ml-1"><WatchHotelButton hotel={h} searchData={searchContext} variant="compact" source="chat" /></span>
                </div>
              </div>
              <div className="text-right shrink-0">
                <p className="font-bold text-violet-700">${fmtNumber(h.price_per_night_usd)}<span className="font-normal text-gray-400">{t('hotels.perNightShort')}</span></p>
                <button onClick={() => onSelect('hotel', isSelected ? null : h)} data-tid="chat.hotel-select"
                  className={`mt-1 px-2 py-0.5 rounded-full text-[10px] font-semibold ${isSelected ? 'bg-violet-600 text-white' : 'bg-gray-100 text-gray-500 hover:bg-violet-100'}`}>
                  {isSelected ? <><Check size={8}/> {t('action.added')}</> : <><Plus size={8}/> {t('action.add')}</>}
                </button>
              </div>
            </div>
          </div>
        )
      })}
      {!isExpanded && hidden > 0 && (
        <button onClick={onToggleExpand} data-tid="chat.list-more" className="w-full text-xs text-violet-600 hover:text-violet-800 font-medium py-1.5 border border-dashed border-violet-200 rounded-lg hover:bg-violet-50 transition-all">
          {t('list.showMore', { n: hidden })}
        </button>
      )}
      {isExpanded && items.length > LIMIT && (
        <button onClick={onToggleExpand} data-tid="chat.list-less" className="w-full text-xs text-gray-400 hover:text-gray-600 font-medium py-1">{t('list.showLess')}</button>
      )}
    </div>
  )
}

function ChatActivitiesSection({ data, selections, onSelect, isExpanded, onToggleExpand }) {
  const { t } = useTranslation('chat')
  if (!data?.results?.length) return <p className="text-xs text-gray-500">{t('activities.none')}</p>
  const LIMIT = 8
  const items = data.results
  const visible = isExpanded ? items : items.slice(0, LIMIT)
  const hidden = items.length - LIMIT
  return (
    <div className="space-y-1.5">
      {visible.map((a, i) => {
        const isSelected = selections.activities.some(x => x.name === a.name)
        return (
          <div key={i} className={`flex items-center justify-between border rounded-lg p-2 text-xs ${isSelected ? 'border-emerald-400 bg-emerald-50' : 'border-gray-200'}`}>
            <div className="flex-1 min-w-0 mr-2">
              <p className="font-medium text-gray-900 truncate">{a.name}</p>
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-gray-500">
                {a.price_usd != null && <span>${a.price_usd}</span>}
                {a.duration_hours && <span>{t('units.hoursShort', { value: a.duration_hours })}</span>}
                {a.booking_url && <a href={a.booking_url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-book" onClick={e => e.stopPropagation()} className="text-emerald-600 hover:text-emerald-800 font-medium flex items-center gap-0.5"><ExternalLink size={8} /> {t('action.book')}</a>}
                <WatchActivityButton activity={a} variant="compact" source="chat_activity" />
              </div>
            </div>
            <button onClick={() => onSelect('activities', a)} data-tid="chat.activity-select"
              className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${isSelected ? 'bg-emerald-600 text-white' : 'bg-gray-100 text-gray-500 hover:bg-emerald-100'}`}>
              {isSelected ? <><Check size={8}/> {t('action.added')}</> : <><Plus size={8}/> {t('action.add')}</>}
            </button>
          </div>
        )
      })}
      {!isExpanded && hidden > 0 && (
        <button onClick={onToggleExpand} data-tid="chat.list-more" className="w-full text-xs text-emerald-600 hover:text-emerald-800 font-medium py-1.5 border border-dashed border-emerald-200 rounded-lg hover:bg-emerald-50 transition-all">
          {t('list.showMore', { n: hidden })}
        </button>
      )}
      {isExpanded && items.length > LIMIT && (
        <button onClick={onToggleExpand} data-tid="chat.list-less" className="w-full text-xs text-gray-400 hover:text-gray-600 font-medium py-1">{t('list.showLess')}</button>
      )}
    </div>
  )
}

function ChatSimSection({ data, selections, onSelect, isExpanded, onToggleExpand }) {
  const { t } = useTranslation('chat')
  if (!data?.plans?.length) return <p className="text-xs text-gray-500">{t('sim.none')}</p>
  const LIMIT = 5
  const selected = selections.sim
  const items = data.plans
  const visible = isExpanded ? items : items.slice(0, LIMIT)
  const hidden = items.length - LIMIT
  return (
    <div className="space-y-1.5">
      {visible.map((p, i) => {
        const isSelected = selected?.provider === p.provider && selected?.plan_name === p.plan_name
        return (
          <div key={i} className={`flex items-center justify-between border rounded-lg p-2 text-xs ${isSelected ? 'border-rose-400 bg-rose-50' : 'border-gray-200'}`}>
            <div className="flex-1 min-w-0 mr-2">
              <p className="font-medium text-gray-900">{p.provider} — {p.plan_name}</p>
              <div className="flex items-center gap-2 text-gray-500">
                <span className="font-bold text-rose-700">${p.price_usd}</span>
                {p.data_gb && <span>{p.data_gb}GB</span>}
                {p.validity_days && <span>{t('units.daysShort', { value: p.validity_days })}</span>}
                {p.network_quality?.speed && <span className="flex items-center gap-0.5"><Wifi size={8}/>{p.network_quality.speed}</span>}
                {p.network_quality?.coverage_rating && <span className={`px-1 py-0.5 rounded-full text-[9px] font-medium ${p.network_quality.coverage_rating === 'excellent' ? 'bg-green-100 text-green-700' : p.network_quality.coverage_rating === 'good' ? 'bg-blue-100 text-blue-700' : p.network_quality.coverage_rating === 'moderate' ? 'bg-yellow-100 text-yellow-700' : 'bg-red-100 text-red-700'}`}>{enumLabel('coverage', p.network_quality.coverage_rating)}</span>}
                {p.url && <a href={p.url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-get" className="text-rose-600 hover:text-rose-800 font-medium flex items-center gap-0.5"><ExternalLink size={8} /> {t('action.get')}</a>}
              </div>
            </div>
            <button onClick={() => onSelect('sim', isSelected ? null : p)} data-tid="chat.sim-select"
              className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${isSelected ? 'bg-rose-600 text-white' : 'bg-gray-100 text-gray-500 hover:bg-rose-100'}`}>
              {isSelected ? <><Check size={8}/> {t('action.added')}</> : <><Plus size={8}/> {t('action.add')}</>}
            </button>
          </div>
        )
      })}
      {!isExpanded && hidden > 0 && (
        <button onClick={onToggleExpand} data-tid="chat.list-more" className="w-full text-xs text-rose-600 hover:text-rose-800 font-medium py-1.5 border border-dashed border-rose-200 rounded-lg hover:bg-rose-50 transition-all">
          {t('list.showMore', { n: hidden })}
        </button>
      )}
      {isExpanded && items.length > LIMIT && (
        <button onClick={onToggleExpand} data-tid="chat.list-less" className="w-full text-xs text-gray-400 hover:text-gray-600 font-medium py-1">{t('list.showLess')}</button>
      )}
    </div>
  )
}

function ChatVisaSection({ data }) {
  const { t } = useTranslation('chat')
  const req = data?.requirement
  if (!req) return <p className="text-xs text-gray-500">{t('visa.none')}</p>
  const typeColors = { 'visa-free':'bg-green-100 text-green-800','visa-on-arrival':'bg-blue-100 text-blue-800','e-visa':'bg-yellow-100 text-yellow-800','visa-required':'bg-red-100 text-red-800' }
  return (
    <div className="text-xs space-y-1.5">
      <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-bold ${typeColors[req.visa_type] || 'bg-gray-100 text-gray-700'}`}>{req.visa_type && t(`visa.type.${req.visa_type}`, { defaultValue: req.visa_type.replace(/-/g, ' ') }).toUpperCase()}</span>
      <div className="flex gap-3 text-gray-600">
        {req.max_stay_days && <span>{t('visa.maxStay', { days: req.max_stay_days })}</span>}
        {req.fee_usd != null && <span>{t('visa.fee', { fee: req.fee_usd === 0 ? t('visa.free') : `$${req.fee_usd}` })}</span>}
        {req.processing_time && <span>{req.processing_time}</span>}
      </div>
      {req.requirements?.length > 0 && <ul className="list-disc list-inside text-gray-600 space-y-0.5">{req.requirements.slice(0, 5).map((r, i) => <li key={i}>{r}</li>)}</ul>}
      {req.official_url && <a href={req.official_url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-officialSource" className="flex items-center gap-1 text-orange-600 hover:text-orange-800 font-medium"><ExternalLink size={9} /> {t('action.officialSource')}</a>}
    </div>
  )
}

function ChatTipsSection({ data, selections, onSelect, isExpanded, onToggleExpand }) {
  const { t } = useTranslation('chat')
  if (!data?.tips?.length) return <p className="text-xs text-gray-500">{t('tips.none')}</p>
  const LIMIT = 8
  const sc = { danger: 'bg-red-50 border-red-200 text-red-800', warning: 'bg-yellow-50 border-yellow-200 text-yellow-800', info: 'bg-blue-50 border-blue-200 text-blue-800' }
  const selectedTips = selections.tips || []
  const items = data.tips
  const visible = isExpanded ? items : items.slice(0, LIMIT)
  const hidden = items.length - LIMIT
  return (
    <div className="space-y-1.5">
      {visible.map((tip, i) => {
        const isSelected = selectedTips.some(t => t.title === tip.title)
        return (
          <div key={i} className={`flex items-center justify-between gap-2 p-2 rounded-lg border text-xs ${sc[tip.severity] || sc.info}`}>
            <div className="flex-1 min-w-0">
              <p className="font-semibold text-gray-900">{tip.title}</p>
              <p className="mt-0.5">{tip.body?.slice(0, 120)}{tip.body?.length > 120 ? '...' : ''}</p>
              {tip.source_url && <a href={tip.source_url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-source" className="text-teal-600 hover:text-teal-800 font-medium flex items-center gap-0.5 mt-1"><ExternalLink size={8} /> {t('action.source')}</a>}
            </div>
            <button onClick={() => onSelect('tips', tip)} data-tid="chat.tip-select"
              className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${isSelected ? 'bg-amber-500 text-white' : 'bg-gray-100 text-gray-500 hover:bg-amber-100'}`}>
              {isSelected ? <><Check size={8}/> {t('action.added')}</> : <><Plus size={8}/> {t('action.add')}</>}
            </button>
          </div>
        )
      })}
      {!isExpanded && hidden > 0 && (
        <button onClick={onToggleExpand} data-tid="chat.list-more" className="w-full text-xs text-amber-600 hover:text-amber-800 font-medium py-1.5 border border-dashed border-amber-200 rounded-lg hover:bg-amber-50 transition-all">
          {t('list.showMore', { n: hidden })}
        </button>
      )}
      {isExpanded && items.length > LIMIT && (
        <button onClick={onToggleExpand} data-tid="chat.list-less" className="w-full text-xs text-gray-400 hover:text-gray-600 font-medium py-1">{t('list.showLess')}</button>
      )}
    </div>
  )
}

function ChatGettingAroundSection({ data, selections, onSelect, isExpanded, onToggleExpand }) {
  const { t } = useTranslation('chat')
  if (!data?.options?.length) return <p className="text-xs text-gray-500">{t('transport.none')}</p>
  const LIMIT = 8
  const selectedTransport = selections?.getting_around || []
  const items = data.options
  const visible = isExpanded ? items : items.slice(0, LIMIT)
  const hidden = items.length - LIMIT
  return (
    <div className="space-y-1.5">
      {visible.map((opt, i) => {
        const isSelected = selectedTransport.some(a => a.name === opt.name)
        return (
        <div key={i} className={`border rounded-lg p-2 text-xs transition-all ${isSelected ? 'border-cyan-400 ring-1 ring-cyan-300 bg-cyan-50' : 'border-gray-200'}`}>
          <div className="flex items-center justify-between gap-1.5">
            <div className="flex items-center gap-1.5 min-w-0">
              <span className="font-medium text-gray-900">{opt.name}</span>
              <span className={`px-1 py-0.5 rounded text-[10px] font-medium shrink-0 ${opt.scope === 'intra_city' ? 'bg-cyan-100 text-cyan-700' : 'bg-indigo-100 text-indigo-700'}`}>{opt.type?.replace(/_/g, ' ')}</span>
            </div>
            <button type="button" onClick={() => onSelect('getting_around', opt)} data-tid="chat.transport-select"
              className={`flex items-center gap-0.5 px-2 py-0.5 rounded-full text-[10px] font-semibold transition-all shrink-0 ${isSelected ? 'bg-cyan-600 text-white' : 'bg-gray-100 text-gray-500 hover:bg-cyan-100 hover:text-cyan-700'}`}>
              {isSelected ? <><Check size={8}/> {t('action.added')}</> : <><Plus size={8}/> {t('action.add')}</>}
            </button>
          </div>
          {opt.price_info && <p className="text-gray-500 mt-0.5">{opt.price_info}</p>}
          {opt.tips && <p className="text-gray-400 italic mt-0.5">{opt.tips.slice(0, 100)}{opt.tips.length > 100 ? '...' : ''}</p>}
          {opt.booking_url && <a href={opt.booking_url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-info" className="text-cyan-600 hover:text-cyan-800 font-medium flex items-center gap-0.5 mt-0.5"><ExternalLink size={8} /> {t('action.info')}</a>}
        </div>
        )
      })}
      {!isExpanded && hidden > 0 && (
        <button onClick={onToggleExpand} data-tid="chat.list-more" className="w-full text-xs text-cyan-600 hover:text-cyan-800 font-medium py-1.5 border border-dashed border-cyan-200 rounded-lg hover:bg-cyan-50 transition-all">
          {t('list.showMore', { n: hidden })}
        </button>
      )}
      {isExpanded && items.length > LIMIT && (
        <button onClick={onToggleExpand} data-tid="chat.list-less" className="w-full text-xs text-gray-400 hover:text-gray-600 font-medium py-1">{t('list.showLess')}</button>
      )}
    </div>
  )
}

function ChatForexSection({ data }) {
  const { t } = useTranslation('chat')
  if (!data || data.error || (!data?.local_currency && !data?.exchange_rates?.length)) return <p className="text-xs text-gray-500">{t('forex.none')}</p>
  const isHome = (rate) => rate.from_currency !== 'USD' && rate.from_currency !== 'EUR'
  return (
    <div className="space-y-2">
      {data.local_currency && (
        <div className="bg-emerald-50 border border-emerald-200 rounded-lg p-2">
          <p className="text-xs font-bold text-emerald-800 flex items-center gap-1">
            <DollarSign size={11} /> {data.local_currency.name} ({data.local_currency.code}) {data.local_currency.symbol}
          </p>
          {data.exchange_rates?.map((rate, i) => (
            <div key={i} className={`flex items-baseline gap-2 mt-1 ${isHome(rate) ? 'bg-amber-50 rounded px-1 py-0.5' : ''}`}>
              {isHome(rate) && <span className="text-[9px] font-semibold text-amber-600">{t('forex.your')}</span>}
              {rate.rate != null
                ? <span className={`text-sm font-bold ${isHome(rate) ? 'text-amber-700' : 'text-emerald-700'}`}>{rate.rate}</span>
                : <span className="text-[10px] text-gray-400 flex items-center gap-0.5"><Loader2 size={9} className="animate-spin" /> {t('forex.loading')}</span>
              }
              <span className="text-[11px] text-gray-500">{rate.description}</span>
            </div>
          ))}
        </div>
      )}
      {data.exchange_locations?.length > 0 && (
        <div className="space-y-1">
          {data.exchange_locations.slice(0, 4).map((loc, i) => (
            <div key={i} className="border border-gray-200 rounded-lg p-2 text-xs">
              <div className="flex items-center gap-1.5">
                <span className="font-medium text-gray-900">{loc.name}</span>
                {loc.rating && <span className={`px-1 py-0.5 rounded text-[10px] font-medium ${
                  loc.rating === 'excellent' ? 'bg-emerald-100 text-emerald-700' :
                  loc.rating === 'good' ? 'bg-blue-100 text-blue-700' : 'bg-gray-100 text-gray-600'
                }`}>{t(`enum.${loc.rating}`, { defaultValue: loc.rating })}</span>}
              </div>
              {loc.description && <p className="text-gray-500 mt-0.5">{loc.description.slice(0, 120)}{loc.description.length > 120 ? '...' : ''}</p>}
              {loc.fees && <p className="text-gray-400 mt-0.5">{t('forex.fees', { fees: loc.fees })}</p>}
            </div>
          ))}
        </div>
      )}
      <div className="grid grid-cols-2 gap-2">
        {data.card_acceptance && (
          <div className="bg-sky-50 border border-sky-100 rounded-lg p-2 text-xs">
            <p className="font-semibold text-sky-800 mb-1">{t('forex.cards')}</p>
            {data.card_acceptance.visa_mastercard && <p className="text-gray-600">{data.card_acceptance.visa_mastercard.slice(0, 80)}</p>}
          </div>
        )}
        {data.cash_advice && (
          <div className="bg-amber-50 border border-amber-100 rounded-lg p-2 text-xs">
            <p className="font-semibold text-amber-800 mb-1">{t('forex.cash')}</p>
            {data.cash_advice.cash_dependency && <span className={`inline-block px-1 py-0.5 rounded text-[10px] font-medium ${
              data.cash_advice.cash_dependency === 'high' ? 'bg-red-100 text-red-700' :
              data.cash_advice.cash_dependency === 'medium' ? 'bg-yellow-100 text-yellow-700' : 'bg-green-100 text-green-700'
            }`}>{t('forex.dependency', { level: t(`enum.${data.cash_advice.cash_dependency}`, { defaultValue: data.cash_advice.cash_dependency }) })}</span>}
          </div>
        )}
      </div>
      {data.tipping && (
        <p className={`text-xs rounded-lg p-2 border ${data.tipping.expected ? 'bg-amber-50 border-amber-200' : 'bg-green-50 border-green-200'}`}>
          <span className="font-semibold">{data.tipping.expected ? t('forex.tippingExpected') : t('forex.tippingNotExpected')}</span>
          {data.tipping.description && <span className="text-gray-600"> — {data.tipping.description.slice(0, 100)}</span>}
        </p>
      )}
    </div>
  )
}

function ChatItinerarySection({ data, selections, onSelect }) {
  const { t } = useTranslation('chat')
  if (!data?.days?.length) return <p className="text-xs text-gray-500">{t('itinerary.none')}</p>
  const selectedSlots = selections?.itinerary_slots || []
  // A template plan's filler costs are never shown or added to My Plan as costs
  const shown = withoutPlaceholderCosts(data)
  return (
    <div className="space-y-2">
      {shown.days.map(day => (
        <div key={day.day_number} className="border border-gray-200 rounded-lg overflow-hidden">
          <div className={`${day.city ? 'bg-indigo-700' : 'bg-teal-700'} text-white px-3 py-1.5 text-xs font-semibold flex justify-between`}>
            <span>
              {t('itinerary.day', { n: day.day_number })}{day.date && ` — ${day.date}`}
              {day.city && (
                <span className="ml-2 bg-white/20 px-1.5 py-0.5 rounded text-[10px] font-medium">
                  {day.city}
                </span>
              )}
            </span>
            {day.theme && <span className="font-normal opacity-80">{day.theme}</span>}
          </div>
          <div className="divide-y divide-gray-100">
            {day.slots?.map((slot, j) => {
              const key = `${day.day_number}-${slot.time_of_day}`
              const isSelected = selectedSlots.some(s => s.key === key)
              const slotObj = { key, day_number: day.day_number, time_of_day: slot.time_of_day, activity: slot.activity, location: slot.location || '', estimated_cost_usd: slot.estimated_cost_usd }
              return (
                <div key={j} className="px-3 py-1.5 text-xs flex items-center gap-2">
                  <span className="text-gray-400 capitalize w-16 shrink-0">{t(`itinerary.timeOfDay.${slot.time_of_day}`, { defaultValue: slot.time_of_day })}</span>
                  <div className="flex-1 min-w-0">
                    <p className="font-medium text-gray-900">{slot.activity}</p>
                    {slot.location && <p className="text-gray-500">{slot.location}</p>}
                  </div>
                  {slot.estimated_cost_usd != null && <span className="text-gray-400 shrink-0">${slot.estimated_cost_usd}</span>}
                  <button onClick={() => onSelect('itinerary_slots', slotObj)} data-tid="chat.slot-select"
                    className={`px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0 ${isSelected ? 'bg-teal-700 text-white' : 'bg-gray-100 text-gray-500 hover:bg-teal-100'}`}>
                    {isSelected ? <><Check size={8}/> {t('action.added')}</> : <><Plus size={8}/> {t('action.add')}</>}
                  </button>
                </div>
              )
            })}
          </div>
        </div>
      ))}
      <TripMap days={data.days} />
    </div>
  )
}

// ─── Section wrapper with collapsible header ─────────────────────────────────

function ChatSection({ section, data, status, selections, onSelect, searchContext = null }) {
  const { t } = useTranslation('chat')
  const [open, setOpen] = useState(true)
  const [isExpanded, setIsExpanded] = useState(false)
  const cfg = AGENT_CONFIG[section]
  if (!cfg) return null
  const Icon = cfg.icon
  const cc = CHAT_COLORS[cfg.color] || CHAT_COLORS.teal
  const toggleExpand = () => setIsExpanded(v => !v)

  const renderers = {
    flights:        (d = data) => <ChatFlightsSection data={d} selections={selections} onSelect={onSelect} isExpanded={isExpanded} onToggleExpand={toggleExpand} />,
    hotels:         (d = data) => <ChatHotelsSection data={d} selections={selections} onSelect={onSelect} isExpanded={isExpanded} onToggleExpand={toggleExpand} searchContext={searchContext} />,
    activities:     (d = data) => <ChatActivitiesSection data={d} selections={selections} onSelect={onSelect} isExpanded={isExpanded} onToggleExpand={toggleExpand} />,
    visa:           () => <ChatVisaSection data={data} />,
    sim:            () => <ChatSimSection data={data} selections={selections} onSelect={onSelect} isExpanded={isExpanded} onToggleExpand={toggleExpand} />,
    tips:           () => <ChatTipsSection data={data} selections={selections} onSelect={onSelect} isExpanded={isExpanded} onToggleExpand={toggleExpand} />,
    getting_around: () => <ChatGettingAroundSection data={data} selections={selections} onSelect={onSelect} isExpanded={isExpanded} onToggleExpand={toggleExpand} />,
    forex:          () => <ChatForexSection data={data} />,
    itinerary:      () => <ChatItinerarySection data={data} selections={selections} onSelect={onSelect} />,
  }

  return (
    <div className="border border-gray-200 rounded-xl overflow-hidden mb-2">
      <button onClick={() => setOpen(v => !v)} data-tid="chat.section-toggle"
        className={`flex items-center gap-2 px-3 py-2 w-full text-left bg-gray-50 border-b border-gray-200 text-slate-700 hover:bg-gray-100 font-semibold text-xs`}>
        <Icon size={13} className={cc.text} />
        <span className="flex-1">{t(`agent.${section}`)}</span>
        {status === 'generating' && <Loader2 size={10} className="animate-spin text-teal-500" />}
        {status === 'enhancing' && <Loader2 size={10} className="animate-spin text-amber-500" />}
        {status === 'done' && <CheckCircle2 size={10} className="text-green-600" />}
        {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>
      {open && (
        <div className="p-3">
          {data ? (renderers[section] ? <WithinBudget section={section} data={data} searchData={searchContext} selections={selections} className="pb-2">{(d) => renderers[section](d)}</WithinBudget> : <pre className="text-xs">{JSON.stringify(data, null, 2)}</pre>) : (
            <div className="flex items-center gap-2 text-xs text-gray-400 py-2">
              <Loader2 size={13} className="animate-spin shrink-0" />
              <span>{t('section.building')}</span>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// ─── Planning message with streamed sections ─────────────────────────────────

function PlanningMessage({ sections, sectionStatuses, selections, onSelect, itineraryGenerating, searchContext = null }) {
  const { t } = useTranslation('chat')
  const sectionOrder = ['flights', 'hotels', 'activities', 'visa', 'sim', 'tips', 'getting_around', 'forex', 'itinerary']
  // Include itinerary immediately once the backend signals it has started generating
  const arrived = sectionOrder.filter(s => sections[s] || (s === 'itinerary' && itineraryGenerating))
  const searching = sectionOrder.filter(s => !sections[s] && sectionStatuses[s] === 'loading' && s !== 'itinerary')
  const total = 9
  const doneCount = Object.values(sectionStatuses).filter(s => s === 'done' || s === 'enhancing').length

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 mb-3">
        <div className="flex-1 bg-gray-200 rounded-full h-1 overflow-hidden">
          <div className="bg-gradient-to-r from-teal-400 to-sky-400 h-full rounded-full transition-all duration-500" style={{ width: `${(doneCount / total) * 100}%` }} />
        </div>
        <span className="text-[10px] text-gray-400 shrink-0">{doneCount}/{total}</span>
      </div>
      {arrived.map(section => {
        const isLoading = !sections[section] && section === 'itinerary' && itineraryGenerating
        const status = isLoading ? 'generating' : (sectionStatuses[section] || 'done')
        return (
          <ChatSection key={section} section={section} data={sections[section]} status={status} selections={selections} onSelect={onSelect} searchContext={searchContext} />
        )
      })}
      {searching.map(section => {
        const cfg = AGENT_CONFIG[section]
        return (
          <div key={section} className="flex items-center gap-2 px-3 py-2 border border-dashed border-gray-200 rounded-lg text-xs text-gray-400">
            <span className="w-3 h-3 border-2 border-teal-300 border-t-transparent rounded-full animate-spin" />
            {t('section.searching', { what: (cfg ? t(`agent.${section}`) : section.replace(/_/g, ' ')).toLowerCase() })}
          </div>
        )
      })}
    </div>
  )
}

// ─── My Plan Drawer (compact version for chat) ──────────────────────────────

export function ChatPlanDrawer({ isOpen, onClose, selections, searchContext, planName, onPlanNameChange, onRemoveSelection, token, loadedPlanId, onLoadPlan, onClearLoadedPlan, onClearSelections, sectionResults, onOpenTrip }) {
  const { t } = useTranslation('chat')
  const { t: tj } = useTranslation('journey')
  const { enabled: journeyOn, tripsApi } = useJourney()
  const [savedTripId, setSavedTripId] = useState(null)
  const [saving, setSaving] = useState(false)
  const [saveMsg, setSaveMsg] = useState('')
  const [savedPlans, setSavedPlans] = useState([])
  // Saved plans keep their stops are kept as airport codes: look their cities up, so the money ledger can place a hotel by its city
  useAirportCities([...(searchContext?.destinations || []), ...savedPlans.flatMap((p) => p?.search_data?.destinations || [])])
  const [loadingPlans, setLoadingPlans] = useState(false)
  const [deletingId, setDeletingId] = useState(null)
  const [sharingId, setSharingId] = useState(null)
  const { config: clientConfig } = useClientConfig()
  const sharingV2 = sharingEnabled(clientConfig)
  const [shareDialogPlan, setShareDialogPlan] = useState(null)
  const [shareMsg, setShareMsg] = useState(null)  // { id, url } | { id, error }
  const [viewingPlan, setViewingPlan] = useState(null)
  const [isDragOver, setIsDragOver] = useState(false)
  const [isDragOverSaved, setIsDragOverSaved] = useState(false)
  const alertsV2 = useAlertsV2()
  const [suggestPlanId, setSuggestPlanId] = useState(null)

  const selectedCount = countSelections(selections)
  const estimatedCost = computePlanCost(selections, searchContext)
  const budget = planBudgetStatus(selections, searchContext)

  const loadPlans = async () => {
    if (!token) return
    setLoadingPlans(true)
    try {
      const res = await fetch('/api/plans', { headers: { Authorization: `Bearer ${token}` } })
      if (res.ok) setSavedPlans(await res.json())
    } finally { setLoadingPlans(false) }
  }

  useEffect(() => { if (isOpen) loadPlans() }, [isOpen])
  // Loading another plan supersedes the trip saved earlier.
  useEffect(() => { if (loadedPlanId) setSavedTripId(null) }, [loadedPlanId])

  // Freeze the chat's section results into the trip (journey backend only);
  // nothing to send when the chat has none. Never fails the save.
  const saveTripSnapshot = async (res, planId) => {
    let id = planId
    if (!id) { try { id = (await res.json())?.id } catch { id = null } }
    if (!id) return null
    if (!tripsApi) return id
    setSavedTripId(id)
    // Omit sections the chat lacks: the server may treat null as "clear".
    const snap = Object.fromEntries(Object.entries(snapshotFromResults(sectionResults)).filter(([, v]) => v))
    if (Object.keys(snap).length) {
      // Fire and forget: the plan is saved; the snapshot is optional.
      try { Promise.resolve(putSnapshot(token, id, snap)).catch(() => {}) } catch { /* ignore */ }
    }
    notifyTripsChanged()
    return id
  }

  const save = async () => {
    if (!token) { setSaveMsg('login'); return }
    setSaving(true); setSaveMsg('')
    try {
      const isUpdate = !!loadedPlanId
      const url = isUpdate ? `/api/plans/${loadedPlanId}` : '/api/plans'
      const method = isUpdate ? 'PUT' : 'POST'
      const saved = stripLinkEvidence(selections)
      const body = isUpdate
        ? JSON.stringify({ name: planName, selections: saved })
        : JSON.stringify({ name: planName, search_data: {}, selections: saved })
      const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }, body })
      if (res.ok) { const savedId = await saveTripSnapshot(res, isUpdate ? loadedPlanId : null); if (alertsV2.on && savedId != null) setSuggestPlanId(savedId); setSaveMsg(isUpdate ? 'updated' : 'saved'); loadPlans(); setTimeout(() => setSaveMsg(''), 3000) }
      else setSaveMsg(await saveFailure(res))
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
      setTimeout(() => setShareMsg(m => (m?.id === id ? null : m)), 6000)
    } catch {
      setShareMsg({ id, error: true })
      setTimeout(() => setShareMsg(m => (m?.id === id ? null : m)), 4000)
    } finally { setSharingId(null) }
  }

  const saveAndClear = async () => {
    if (!token) { setSaveMsg('login'); return }
    setSaving(true); setSaveMsg('')
    try {
      const isUpdate = !!loadedPlanId
      const url = isUpdate ? `/api/plans/${loadedPlanId}` : '/api/plans'
      const method = isUpdate ? 'PUT' : 'POST'
      const saved = stripLinkEvidence(selections)
      const body = isUpdate
        ? JSON.stringify({ name: planName, selections: saved })
        : JSON.stringify({ name: planName, search_data: {}, selections: saved })
      const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }, body })
      if (res.ok) {
        await saveTripSnapshot(res, isUpdate ? loadedPlanId : null)
        setSaveMsg(isUpdate ? 'sentBack' : 'planSaved')
        loadPlans()
        onClearLoadedPlan()
        onClearSelections()
        onPlanNameChange(t('plan.defaultName'))
        setTimeout(() => setSaveMsg(''), 3000)
      } else setSaveMsg(await saveFailure(res))
    } catch { setSaveMsg('failed') }
    finally { setSaving(false) }
  }

  const handleCurrentPlanDragStart = (e) => {
    e.dataTransfer.setData('application/x-current-plan', JSON.stringify({ name: planName, selections }))
    e.dataTransfer.effectAllowed = 'move'
  }

  return (
    <>
      {alertsV2.on && suggestPlanId != null && <WatchSuggestions planId={suggestPlanId} onDone={() => setSuggestPlanId(null)} />}
      {isOpen && <div className="fixed inset-0 bg-black/30 z-40" onClick={onClose} />}
      <div className={`fixed top-0 right-0 h-full w-full max-w-sm bg-white shadow-2xl z-50 flex flex-col transform transition-transform duration-300 ${isOpen ? 'translate-x-0' : 'translate-x-full'}`}>
        <div className="px-4 py-3 bg-gradient-to-r from-slate-500 to-slate-600 text-white shrink-0">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Bookmark size={18} />
              <h2 className="font-semibold">{t('drawer.title')}</h2>
              {selectedCount > 0 && <span className="bg-white/30 text-white text-xs font-bold px-2 py-0.5 rounded-full">{selectedCount}</span>}
              {loadedPlanId && <span className="bg-amber-400/30 text-amber-100 text-[10px] font-medium px-1.5 py-0.5 rounded">{t('drawer.editingSaved')}</span>}
            </div>
            <div className="flex items-center gap-3">
              {estimatedCost > 0 && <p className="font-bold text-sm">${fmtNumber(estimatedCost, { maximumFractionDigits: 0 })}</p>}
              <button onClick={onClose} data-tid="chat.drawer-close" aria-label={t('action.close')} className="flex h-11 w-11 -mr-2 items-center justify-center text-white/80 hover:text-white"><X size={18} /></button>
            </div>
          </div>
          {budget && (
            <div className={`mt-1.5 text-xs font-medium px-2.5 py-1 rounded-md inline-flex items-center gap-1.5 ${budgetTone(budget.status, true)}`}>
              <DollarSign size={11} />
              {budget.label}
            </div>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          <div
            draggable={selectedCount > 0}
            onDragStart={selectedCount > 0 ? handleCurrentPlanDragStart : undefined}
            className={selectedCount > 0 ? 'cursor-grab active:cursor-grabbing' : ''}
          >
            <label className="block text-xs font-semibold text-gray-500 uppercase tracking-wide mb-1">
              {t('drawer.planName')} {selectedCount > 0 && <span className="text-gray-300 font-normal normal-case">{t('drawer.dragToSaved')}</span>}
            </label>
            <input type="text" data-tid="chat.plan-name" value={planName} onChange={e => onPlanNameChange(e.target.value)}
              className="w-full min-h-[44px] px-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-teal-400" />
          </div>

          <CostBreakdown selections={selections} searchData={searchContext} />
          {selectionsHaveTravel(selections) && (
            <CarbonFootprint mode="plan" compact searchData={searchContext} selections={selections}
              itinerary={selections?.itinerary} />
          )}
          <CompletenessMeter selections={selections} searchData={searchContext} surface="drawer" />
          {journeyOn && (loadedPlanId || savedTripId) && onOpenTrip && (
            <button type="button" data-tid="chat.open-trip" onClick={() => onOpenTrip(loadedPlanId || savedTripId)}
              className="w-full px-3 py-2 text-sm font-semibold rounded-lg bg-teal-700 hover:bg-teal-800 text-white">{tj('openTrip')}</button>
          )}
          <PlanExport planName={planName} planId={loadedPlanId} searchData={searchContext} selections={selections} source="chat" />
          <WatchTripButton plan={loadedPlanId ? { id: loadedPlanId, name: planName, search_data: searchContext, selections } : null} showHint savedNote source="chat_plan" />

          {selections.flight && (
            <div className="border border-sky-200 bg-sky-50 rounded-xl p-3">
              <div className="flex items-center justify-between mb-1">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-sky-700 uppercase"><Plane size={11} /> {t('drawer.flight')}</div>
                <button onClick={() => onRemoveSelection('flight')} data-tid="chat.remove-flight" aria-label={t('action.remove')} className="text-gray-400 hover:text-red-500"><X size={13} /></button>
              </div>
              {selections.flight.outbound ? (
                <>
                  <p className="text-xs text-gray-500 mb-0.5">{t('drawer.outbound')} <span className="font-medium text-gray-700">{selections.flight.outbound.airline}</span>{selections.flight.outbound.flight_number && <span className="text-gray-400 ml-1">{selections.flight.outbound.flight_number}</span>} · {selections.flight.outbound.origin} → {selections.flight.outbound.destination}</p>
                  {selections.flight.return && <p className="text-xs text-gray-500 mb-0.5">{t('drawer.return')} <span className="font-medium text-gray-700">{selections.flight.return.airline}</span>{selections.flight.return.flight_number && <span className="text-gray-400 ml-1">{selections.flight.return.flight_number}</span>} · {selections.flight.return.origin} → {selections.flight.return.destination}</p>}
                  <p className="text-xs font-semibold text-sky-700 mt-1">{selections.flight.price_usd > 0 ? `$${fmtNumber(selections.flight.price_usd)}` : '—'} {selections.flight.trip_type === 'round_trip' ? t('drawer.roundTrip') : t('drawer.oneWay')}{selections.flight.price_usd > 0 && <span className="font-normal text-gray-600"> · {fareUnitLabel(selections.flight, travellersOf(searchContext))}</span>}</p>
                </>
              ) : (
                <>
                  <p className="text-sm font-medium">{selections.flight.outbound?.airline || selections.flight.airline}</p>
                  {selections.flight.price_usd > 0 && <p className="text-xs text-gray-500">${fmtNumber(selections.flight.price_usd)} · {fareUnitLabel(selections.flight, travellersOf(searchContext))}</p>}
                </>
              )}
              {selections.flight.booking_url && <a href={selections.flight.booking_url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-book" className="flex items-center gap-1 text-xs text-sky-600 hover:text-sky-800 font-medium mt-1"><ExternalLink size={10} /> {t('action.book')}</a>}
              <div className="mt-1.5">
                <WatchFareButton variant="inline" trip={tripFromSearch(searchContext)} source="chat_plan" />
                <QuickWatchFare trip={tripFromSearch(searchContext)} planId={loadedPlanId ?? null} surface="chat" />
              </div>
            </div>
          )}

          {selections.hotel && (
            <div className="border border-violet-200 bg-violet-50 rounded-xl p-3">
              <div className="flex items-center justify-between mb-1">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-violet-700 uppercase"><Hotel size={11} /> {t('drawer.hotel')}</div>
                <button onClick={() => onRemoveSelection('hotel')} data-tid="chat.remove-hotel" aria-label={t('action.remove')} className="text-gray-400 hover:text-red-500"><X size={13} /></button>
              </div>
              <p className="text-sm font-medium">{selections.hotel.name}</p>
              <p className="text-xs text-gray-500">{selections.hotel.total_price_usd
                ? t('drawer.hotelLineTotal', { price: `$${fmtNumber(selections.hotel.price_per_night_usd)}`, total: `$${fmtNumber(selections.hotel.total_price_usd)}` })
                : t('drawer.hotelLine', { price: `$${fmtNumber(selections.hotel.price_per_night_usd)}` })}</p>
              {selections.hotel.booking_url && <a href={selections.hotel.booking_url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-book" className="flex items-center gap-1 text-xs text-violet-600 hover:text-violet-800 font-medium mt-1"><ExternalLink size={10} /> {t('action.book')}</a>}
              <div className="mt-1.5"><WatchHotelButton hotel={selections.hotel} searchData={searchContext} source="chat_plan" /></div>
              <div className="mt-1.5"><QuickWatchHotel hotel={selections.hotel} searchData={searchContext} planId={loadedPlanId ?? null} surface="chat" /></div>
            </div>
          )}

          {selections.activities.length > 0 && (
            <div className="border border-emerald-200 bg-emerald-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-emerald-700 uppercase mb-2"><MapPin size={11} className="inline" /> {t('drawer.activitiesCount', { n: selections.activities.length })}</div>
              {selections.activities.map((a, i) => (
                <div key={i} className="flex items-center justify-between text-xs py-1 border-b border-emerald-100 last:border-0">
                  <div className="flex-1 min-w-0 mr-2">
                    <p className="font-medium text-gray-800 truncate">{a.name}</p>
                    <div className="flex items-center gap-2 text-gray-500">
                      {a.price_usd != null && <span>${a.price_usd}</span>}
                      {a.duration_hours && <span>{t('units.hoursShort', { value: a.duration_hours })}</span>}
                    </div>
                    {a.booking_url && <a href={a.booking_url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-book" className="text-emerald-600 text-[10px]"><ExternalLink size={8} className="inline" /> {t('action.book')}</a>}
                    <div><WatchActivityButton activity={a} variant="compact" source="chat_plan" /></div>
                    <div><QuickWatchActivity activity={a} planId={loadedPlanId ?? null} surface="chat" /></div>
                  </div>
                  <button onClick={() => onRemoveSelection('activities', a)} data-tid="chat.remove-activity" aria-label={t('action.remove')} className="text-gray-400 hover:text-red-500 shrink-0"><X size={12} /></button>
                </div>
              ))}
            </div>
          )}

          {selections.sim && (
            <div className="border border-rose-200 bg-rose-50 rounded-xl p-3">
              <div className="flex items-center justify-between mb-1">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-rose-700 uppercase"><Smartphone size={11} /> {t('drawer.sim')}</div>
                <button onClick={() => onRemoveSelection('sim')} data-tid="chat.remove-sim" aria-label={t('action.remove')} className="text-gray-400 hover:text-red-500"><X size={13} /></button>
              </div>
              <p className="text-sm font-medium">{selections.sim.provider}</p>
              <p className="text-xs text-gray-500">{selections.sim.plan_name} · ${selections.sim.price_usd}</p>
              {selections.sim.url && <a href={selections.sim.url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-get" className="flex items-center gap-1 text-xs text-rose-600 hover:text-rose-800 font-medium mt-1"><ExternalLink size={10} /> {t('action.get')}</a>}
            </div>
          )}

          {selections.getting_around?.length > 0 && (
            <div className="border border-cyan-200 bg-cyan-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-cyan-700 uppercase mb-2"><Bus size={11} className="inline" /> {t('drawer.gettingAroundCount', { n: selections.getting_around.length })}</div>
              {selections.getting_around.map((opt, i) => (
                <div key={i} className="flex items-start justify-between text-xs py-1 border-b border-cyan-100 last:border-0">
                  <div className="flex-1 min-w-0 mr-2">
                    <p className="font-medium text-gray-800 truncate">{opt.name}</p>
                    <div className="flex items-center gap-2 mt-0.5 text-gray-500">
                      {opt.type && <span className="capitalize">{opt.type.replace(/_/g, ' ')}</span>}
                      {opt.scope && <span className="capitalize">{opt.scope.replace(/_/g, ' ')}</span>}
                    </div>
                    {opt.booking_url && <a href={opt.booking_url} target="_blank" rel="noopener noreferrer" data-tid="chat.link-info" className="text-cyan-600 text-[10px]"><ExternalLink size={8} className="inline" /> {t('action.info')}</a>}
                  </div>
                  <button onClick={() => onRemoveSelection('getting_around', opt)} data-tid="chat.remove-transport" aria-label={t('action.remove')} className="text-gray-400 hover:text-red-500 shrink-0"><X size={12} /></button>
                </div>
              ))}
            </div>
          )}

          {selections.layovers?.length > 0 && (
            <div className="border border-teal-200 bg-teal-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-teal-700 uppercase mb-2"><Info size={11} className="inline" /> {t('drawer.layoversCount', { n: selections.layovers.length })}</div>
              {selections.layovers.map((lo) => (
                <div key={layoverKey(lo)} className="flex items-start justify-between text-xs py-1 border-b border-teal-100 last:border-0">
                  <div className="flex-1 min-w-0 mr-2">
                    <p className="font-medium text-gray-800 truncate">{lo.title}</p>
                    {lo.summary && <p className="text-gray-500 mt-0.5 line-clamp-2">{lo.summary}</p>}
                    {(lo.sources || []).filter(s => /^https?:\/\//i.test(s?.url || '')).map((s, i) => (
                      <a key={i} href={s.url} target="_blank" rel="noopener noreferrer" data-tid="chat.layover-source" className="text-teal-600 text-[10px] block"><ExternalLink size={8} className="inline" /> {s.title || s.publisher || t('action.info')}</a>
                    ))}
                  </div>
                  <button onClick={() => onRemoveSelection('layovers', lo)} data-tid="chat.remove-layover" aria-label={t('action.remove')} className="text-gray-400 hover:text-red-500 shrink-0"><X size={12} /></button>
                </div>
              ))}
            </div>
          )}

          {selections.tips?.length > 0 && (
            <div className="border border-amber-200 bg-amber-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-amber-700 uppercase mb-2"><Lightbulb size={11} className="inline" /> {t('drawer.tipsCount', { n: selections.tips.length })}</div>
              {selections.tips.map((tip, i) => (
                <div key={i} className="flex items-center justify-between text-xs py-1 border-b border-amber-100 last:border-0">
                  <p className="font-medium text-gray-800 truncate flex-1 mr-2">{tip.title}</p>
                  <button onClick={() => onRemoveSelection('tips', tip)} data-tid="chat.remove-tip" aria-label={t('action.remove')} className="text-gray-400 hover:text-red-500 shrink-0"><X size={12} /></button>
                </div>
              ))}
            </div>
          )}

          {selections.itinerary_slots?.length > 0 && (
            <div className="border border-teal-200 bg-teal-50 rounded-xl p-3">
              <div className="text-xs font-semibold text-teal-700 uppercase mb-2 flex items-center gap-1.5"><Calendar size={11} /> {t('drawer.itinerarySlots', { count: selections.itinerary_slots.length })}</div>
              {selections.itinerary_slots.map((slot, i) => (
                <div key={i} className="flex items-start justify-between text-xs py-1 border-b border-teal-100 last:border-0">
                  <div className="flex-1 min-w-0 mr-2">
                    <p className="font-medium text-gray-800 truncate">{slot.activity}</p>
                    <p className="text-teal-500">{t('drawer.slotLine', { day: slot.day_number, time: t(`itinerary.timeOfDay.${slot.time_of_day}`, { defaultValue: slot.time_of_day }) })}</p>
                  </div>
                  <button onClick={() => onRemoveSelection('itinerary_slots', slot)} data-tid="chat.remove-slot" aria-label={t('action.remove')} className="text-gray-400 hover:text-red-500 shrink-0"><X size={12} /></button>
                </div>
              ))}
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
                ? <p className="text-sm text-teal-600 font-medium">{t('drawer.dropToLoad')}</p>
                : <>
                    <p className="text-sm whitespace-pre-line">{t('drawer.selectItems')}</p>
                    <p className="text-xs mt-2 text-gray-300">{t('drawer.dragSavedHere')}</p>
                  </>
              }
            </div>
          )}

          <div className="flex gap-2">
            {loadedPlanId && (
              <button onClick={() => { onClearLoadedPlan(); onPlanNameChange(t('plan.defaultName')) }} data-tid="chat.plan-new"
                className="px-3 py-2.5 border border-gray-300 text-gray-600 font-medium rounded-xl text-sm hover:bg-gray-50 transition-all shrink-0">
                {t('drawer.new')}
              </button>
            )}
            <button onClick={save} data-tid="chat.plan-save" disabled={saving || selectedCount === 0}
              className="flex-1 flex min-h-[44px] items-center justify-center gap-2 py-2.5 bg-teal-700 text-white font-semibold rounded-xl hover:bg-teal-800 disabled:opacity-50 text-sm transition-all">
              {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
              {saving ? t('drawer.saving') : loadedPlanId ? t('drawer.update') : t('drawer.save')}
            </button>
          </div>
          {selectedCount > 0 && (
            <button onClick={saveAndClear} data-tid="chat.plan-save-send" disabled={saving}
              className="w-full flex min-h-[44px] items-center justify-center gap-2 py-2 border border-slate-300 text-slate-600 font-medium rounded-xl text-xs hover:bg-slate-50 hover:border-slate-400 transition-all disabled:opacity-50">
              <Bookmark size={12} /> {t('drawer.saveSend')}
            </button>
          )}
          {saveMsg && <p className={`text-sm text-center font-medium ${saveMsg === 'failed' || isPlanLimit(saveMsg) ? 'text-red-600' : 'text-green-600'}`}>{isPlanLimit(saveMsg) ? t(`errors:${saveMsg}`) : t(`drawer.msg.${saveMsg}`)}</p>}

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
              {isDragOverSaved ? t('drawer.dropToSave') : t('drawer.savedPlans')}
            </h3>
            {isOpen && <PlanInvites token={token} onAccepted={loadPlans} className="mb-2" />}
            {loadingPlans && <p className="text-xs text-gray-400 text-center py-2">{t('drawer.loading')}</p>}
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
                        <p className="text-sm font-medium text-gray-800 truncate">{plan.name}</p>
                        <div className="flex items-center gap-2 mt-0.5">
                          <p className="text-xs text-gray-400">{plan.created_at?.slice(0, 10)}</p>
                          {planCost > 0 && <span className="text-xs font-medium text-teal-600">${fmtNumber(planCost, { maximumFractionDigits: 0 })}</span>}
                          {planBudget && (
                            <span className={`text-[10px] font-medium px-1.5 py-0.5 rounded-full ${budgetTone(planBudget.status)}`}>
                              {planBudget.label}
                            </span>
                          )}
                        </div>
                      </div>
                      <button onClick={() => deletePlan(plan.id)} disabled={deletingId === plan.id} data-tid="chat.plan-delete" aria-label={t('drawer.deletePlan')}
                        className="ml-2 text-gray-400 hover:text-red-500 transition-colors shrink-0">
                        {deletingId === plan.id ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />}
                      </button>
                    </div>
                    <div className="flex gap-1.5 mt-1.5">
                      <button onClick={() => onLoadPlan(plan)} data-tid="chat.plan-load"
                        className={`flex-1 flex items-center justify-center gap-1.5 py-1 rounded-md text-xs font-medium transition-colors ${isLoaded ? 'bg-teal-700 text-white' : 'bg-white border border-gray-300 text-gray-700 hover:bg-teal-50 hover:border-teal-400 hover:text-teal-700'}`}>
                        {isLoaded ? <><Check size={11} /> {t('drawer.loaded')}</> : <><RefreshCw size={11} /> {t('drawer.load')}</>}
                      </button>
                      <WatchFareButton variant="card" label={t('drawer.watch')} trip={tripFromPlan(plan)} source="saved_plan" />
                      <button onClick={() => setViewingPlan(plan)} data-tid="chat.plan-view"
                        className="flex-1 flex items-center justify-center gap-1.5 py-1 bg-white border border-gray-300 rounded-md text-xs font-medium text-gray-700 hover:bg-teal-50 hover:border-teal-400 hover:text-teal-700 transition-colors">
                        <Eye size={11} /> {t('drawer.view')}
                      </button>
                      {sharingV2 ? (
                        <button onClick={() => setShareDialogPlan(plan)} data-tid="chat.plan-share-link"
                          title={t('drawer.shareTitle')}
                          className="flex-1 flex items-center justify-center gap-1.5 py-1 bg-white border border-gray-300 rounded-md text-xs font-medium text-gray-700 hover:bg-violet-50 hover:border-violet-400 hover:text-violet-700 transition-colors">
                          <Share2 size={11} /> {t('drawer.share')}
                        </button>
                      ) : (
                      <button onClick={() => sharePlan(plan.id)} disabled={sharingId === plan.id} data-tid="chat.plan-share"
                        title={t('drawer.shareTitle')}
                        className="flex-1 flex items-center justify-center gap-1.5 py-1 bg-white border border-gray-300 rounded-md text-xs font-medium text-gray-700 hover:bg-violet-50 hover:border-violet-400 hover:text-violet-700 transition-colors">
                        {sharingId === plan.id ? <Loader2 size={11} className="animate-spin" /> : <Share2 size={11} />} {t('drawer.share')}
                      </button>
                      )}
                    </div>
                    <WatchTripButton plan={plan} source="saved_plan" className="mt-1.5" />
                    <PublishIdeaButton kind="plan" planId={plan.id} tid="chat.publish-idea" className="mt-1.5 min-h-[44px] w-full rounded-md border border-gray-300 bg-white px-2 text-xs font-medium text-gray-700 hover:bg-teal-50" />
                    {shareMsg?.id === plan.id && (
                      shareMsg.error
                        ? <p className="text-[11px] text-red-500 mt-1">{t('drawer.shareFailed')}</p>
                        : <p className="text-[11px] text-violet-600 mt-1 break-all">{t('drawer.linkCopied', { url: shareMsg.url })}</p>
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
      {viewingPlan && (
        <PlanViewModal
          plan={viewingPlan}
          token={token}
          onClose={() => setViewingPlan(null)}
          onSaved={(updated) => setViewingPlan(updated)}
          onDeleted={() => setViewingPlan(null)}
        />
      )}
    </>
  )
}

// ─── Suggestions ─────────────────────────────────────────────────────────────

// Starter prompts: text comes from the chat catalogue (suggestion.<n>)
const SUGGESTIONS = [1, 2, 3, 4]

// ─── Suggestion chips after planning ────────────────────────────────────────

function SuggestionsBar({ chips, onSelect }) {
  if (!chips?.length) return null
  return (
    <div className="flex flex-wrap gap-1.5 mt-2 pt-2 border-t border-gray-100">
      {chips.map((chip, i) => (
        <button key={i} onClick={() => onSelect(chip)} data-tid="chat.suggestion-chip"
          className="px-3 py-1 text-xs font-medium text-teal-700 bg-teal-50 border border-teal-200 rounded-full hover:bg-teal-100 hover:border-teal-300 transition-all active:scale-95">
          {chip}
        </button>
      ))}
    </div>
  )
}

// ─── Follow-up question chips ────────────────────────────────────────────────

function parseFollowUps(text) {
  if (!text) return { body: text, followUps: [] }
  const lines = text.split('\n')
  const followUps = []
  let cutAt = lines.length
  for (let i = lines.length - 1; i >= 0; i--) {
    const trimmed = lines[i].trim()
    if (trimmed === '') continue
    if (trimmed.startsWith('— ') || trimmed.startsWith('– ') || trimmed.startsWith('- ')) {
      followUps.unshift(trimmed.replace(/^[—–-]\s+/, ''))
      cutAt = i
    } else {
      break
    }
  }
  const body = lines.slice(0, cutAt).join('\n').trimEnd()
  return { body, followUps }
}

function FollowUpChips({ chips, onSelect }) {
  if (!chips?.length) return null
  return (
    <div className="flex flex-wrap gap-1.5 mt-2">
      {chips.map((chip, i) => (
        <button key={i} onClick={() => onSelect(chip)} data-tid="chat.followup-chip"
          className="px-3 py-1.5 text-xs font-medium text-indigo-700 bg-indigo-50 border border-indigo-200 rounded-full hover:bg-indigo-100 hover:border-indigo-400 transition-all active:scale-95 text-left">
          {chip}
        </button>
      ))}
    </div>
  )
}

// ─── Real-time budget tracker ────────────────────────────────────────────────

function BudgetTracker({ selections, searchContext }) {
  const { t } = useTranslation('chat')
  const budget = searchContext?.budget_usd
  if (!budget || budget <= 0) return null
  const cost = computePlanCost(selections, searchContext)
  if (cost <= 0) return null
  const budgetStatus = planBudgetStatus(selections, searchContext)
  const pct = Math.min((cost / budget) * 100, 100)
  const barColor = budgetStatus?.status === 'over' ? 'bg-red-500' : pct >= 80 ? 'bg-amber-400' : 'bg-emerald-400'
  const textColor = budgetStatus?.status === 'over' ? 'text-red-700' : pct >= 80 ? 'text-amber-700' : 'text-emerald-700'
  return (
    <div className="mb-2 bg-white border border-gray-200 rounded-xl px-3 py-2 shadow-sm">
      <div className="flex items-center justify-between text-xs mb-1.5">
        <span className="text-gray-500 font-medium">{t('budget.planCost')}</span>
        <span className={`font-bold ${textColor}`}>
          ${fmtNumber(cost, { maximumFractionDigits: 0 })}
          <span className="text-gray-400 font-normal">{' / '}${fmtNumber(budget, { maximumFractionDigits: 0 })}</span>
        </span>
      </div>
      <div className="w-full bg-gray-100 rounded-full h-1.5 overflow-hidden">
        <div className={`h-full rounded-full transition-all duration-500 ${barColor}`} style={{ width: `${pct}%` }} />
      </div>
      {budgetStatus?.status === 'over' && (
        <p className="text-[10px] text-red-600 mt-1">{budgetStatus.label}</p>
      )}
      {budgetStatus?.status === 'unknown' && (
        <p className="text-[10px] text-gray-600 mt-1">{budgetStatus.label}</p>
      )}
    </div>
  )
}

// ─── Message actions (copy + retry) ─────────────────────────────────────────

function MessageActions({ content, onRetry, isError }) {
  const { t } = useTranslation('chat')
  const [copied, setCopied] = useState(false)
  const handleCopy = async () => {
    await navigator.clipboard.writeText(content)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  return (
    <div className="flex gap-1.5 mt-1 opacity-0 group-hover:opacity-100 transition-opacity">
      <button onClick={handleCopy} data-tid="chat.copy"
        className="flex items-center gap-1 text-[10px] text-gray-400 hover:text-gray-600 px-1.5 py-0.5 rounded hover:bg-gray-100">
        {copied ? <Check size={10} /> : <Copy size={10} />}
        {copied ? t('action.copied') : t('action.copy')}
      </button>
      {isError && onRetry && (
        <button onClick={onRetry} data-tid="chat.retry"
          className="flex items-center gap-1 text-[10px] text-red-400 hover:text-red-600 px-1.5 py-0.5 rounded hover:bg-red-50">
          <RefreshCw size={10} /> {t('action.retry')}
        </button>
      )}
    </div>
  )
}

// ─── Main ChatPage ───────────────────────────────────────────────────────────

// Rendered as the co-pilot's full-screen expanded view (owned by CoPilotProvider),
// never as its own route. `embedded` makes it fill the overlay (the overlay, not a
// NavBar, provides the top chrome); `seed` ({ prompt, nonce }) sends a one-off
// prompt once per nonce when the co-pilot hands off a conversation.
export default function ChatPage({ embedded = false, seed = null } = {}) {
  const { t } = useTranslation('chat')
  const { user, token } = useAuth()
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const [isPlanOpen, setIsPlanOpen] = useState(false)
  // Latest good section_result per section across the conversation.
  const sectionResults = useMemo(() => {
    const out = {}
    for (const m of messages) {
      for (const [k, v] of Object.entries(m.sections || {})) if (v && !v.error) out[k] = v
    }
    return out
  }, [messages])
  const [planName, setPlanName] = useState(() => t('plan.defaultName'))
  const [loadedPlanId, setLoadedPlanId] = useState(null)
  // Trip details (dates, budget) of a saved plan loaded into the drawer —
  // needed to date its hotel stay and price hotel nights
  const [loadedPlanSearchData, setLoadedPlanSearchData] = useState(null)
  const [selections, setSelections] = useState({
    flight: null, hotel: null, activities: [], sim: null, tips: [], getting_around: [],
    itinerary_notes: {}, itinerary_edits: {}, itinerary_slots: [],
  })
  const [sessionContext, setSessionContext] = useState({})
  const [lastSearchContext, setLastSearchContext] = useState(null)
  const prevCountRef = useRef(0)
  const stopRef = useRef(null)
  const messagesEndRef = useRef(null)
  const inputRef = useRef(null)

  const navigate = useNavigate()

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [])

  useEffect(() => { scrollToBottom() }, [messages, scrollToBottom])
  useEffect(() => { inputRef.current?.focus() }, [])

  // Restore chat history from localStorage on mount
  useEffect(() => {
    const key = `chat_history_${user?.username || 'guest'}`
    try {
      const raw = localStorage.getItem(key)
      if (!raw) return
      const parsed = JSON.parse(raw)
      if (parsed?.messages?.length > 0) {
        setMessages(parsed.messages)
        if (parsed.sessionContext) setSessionContext(parsed.sessionContext)
        if (parsed.lastSearchContext) setLastSearchContext(parsed.lastSearchContext)
      }
    } catch { localStorage.removeItem(`chat_history_${user?.username || 'guest'}`) }
  }, [user?.username])

  // Save chat history to localStorage on change
  useEffect(() => {
    if (isStreaming || messages.length === 0) return
    const key = `chat_history_${user?.username || 'guest'}`
    const serializable = {
      messages: messages.slice(-50).map(m => ({
        role: m.role, content: m.content,
        sections: m.sections || {}, sectionStatuses: m.sectionStatuses || {},
        suggestions: m.suggestions || [], planning: m.planning || false,
        planningDone: m.planningDone || false, error: m.error || false,
        comprehensiveItinerary: m.comprehensiveItinerary || null,
        tripMap: m.tripMap || null,
        planDestination: m.planDestination || null, tripContext: m.tripContext || null,
        searchContext: m.searchContext || null,
      })),
      sessionContext,
      lastSearchContext,
    }
    try {
      localStorage.setItem(key, JSON.stringify(serializable))
    } catch (e) {
      if (e.name === 'QuotaExceededError') {
        try { localStorage.setItem(key, JSON.stringify({ ...serializable, messages: serializable.messages.slice(-20) })) }
        catch {}
      }
    }
  }, [messages, sessionContext, lastSearchContext, user?.username, isStreaming])

  useEffect(() => {
    const count = countSelections(selections)
    if (prevCountRef.current === 0 && count > 0 && !loadedPlanId) {
      setPlanName(generatePlanName(null, [], null))
    }
    prevCountRef.current = count
  }, [selections, loadedPlanId])

  const planTrip = loadedPlanSearchData || lastSearchContext
  // City and travellers for activity "Watch price" buttons (chat has no dated itinerary here)
  const activityTrip = useMemo(
    () => ({ searchData: planTrip || (sessionContext?.destination ? sessionContext : null), itinerary: null }),
    [planTrip, sessionContext],
  )

  const handleLoadPlan = (plan) => {
    setSelections({ ...EMPTY_SELECTIONS, ...(plan.selections || {}) })
    setPlanName(plan.name)
    // a plan shared to view only is saved as a copy of one's own
    setLoadedPlanId(plan.access === 'viewer' ? null : plan.id)
    setLoadedPlanSearchData(plan.search_data || null)
  }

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
    } else if (type === 'getting_around') {
      setSelections(s => {
        const already = s.getting_around.some(a => a.name === value.name)
        return { ...s, getting_around: already ? s.getting_around.filter(a => a.name !== value.name) : [...s.getting_around, value] }
      })
    } else if (type === 'itinerary_slots') {
      setSelections(s => {
        const already = (s.itinerary_slots || []).some(sl => sl.key === value.key)
        return { ...s, itinerary_slots: already ? s.itinerary_slots.filter(sl => sl.key !== value.key) : [...(s.itinerary_slots || []), value] }
      })
    } else {
      setSelections(s => ({ ...s, [type]: value }))
    }
  }

  const handleRemoveSelection = (type, value) => {
    if (type === 'activities') setSelections(s => ({ ...s, activities: s.activities.filter(a => a.name !== value.name) }))
    else if (type === 'tips') setSelections(s => ({ ...s, tips: s.tips.filter(t => t.title !== value.title) }))
    else if (type === 'getting_around') setSelections(s => ({ ...s, getting_around: s.getting_around.filter(a => a.name !== value.name) }))
    else if (type === 'itinerary_slots') setSelections(s => ({ ...s, itinerary_slots: (s.itinerary_slots || []).filter(sl => sl.key !== value.key) }))
    else if (type === 'layovers') setSelections(s => ({ ...s, layovers: (s.layovers || []).filter(l => layoverKey(l) !== layoverKey(value)) }))
    else setSelections(s => ({ ...s, [type]: null }))
  }

  const getLatestSearchResults = useCallback(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].sections && Object.keys(messages[i].sections).length > 0) {
        return messages[i].sections
      }
    }
    return {}
  }, [messages])

  const applyPlanAction = useCallback((event) => {
    setSelections(s => applyPlanActionToSelections(s, event))
  }, [])

  const sendMessage = useCallback((text, opts = {}) => {
    const action = opts.action || null
    if ((!text || !text.trim()) && !action) return
    if (isStreaming) return
    track('chat_message_sent', 'chat')
    // An action chip round-trip carries no new user text — keep the history.
    const newMessages = text && text.trim()
      ? [...messages, { role: 'user', content: text.trim() }]
      : [...messages]
    setMessages(newMessages)
    setInput('')
    setIsStreaming(true)

    const assistantIdx = newMessages.length
    setMessages(prev => [...prev, { role: 'assistant', content: '', streaming: true, sections: {}, sectionStatuses: {} }])

    // Send the full session history, with planning-only turns converted to
    // text so the model has complete context (empty messages are rejected).
    const historyForApi = buildApiHistory(newMessages)

    let fullText = ''
    let sections = {}
    let sectionStatuses = {}
    let isPlanning = false
    let planActionsReceived = false
    let structuredReceived = false
    let errorReceived = false

    const cleanup = streamChat(
      historyForApi,
      (event) => {
        if (event.type === 'planning_start') {
          isPlanning = true
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], planning: true, planDestination: event.destination || null }
            return updated
          })
        } else if (event.type === 'itinerary_generating') {
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], itineraryGenerating: true }
            return updated
          })
        } else if (event.type === 'trip_map') {
          structuredReceived = true
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], tripMap: event }
            return updated
          })
        } else if (event.type === 'comprehensive_itinerary') {
          structuredReceived = true
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = {
              ...updated[assistantIdx],
              comprehensiveItinerary: event.data,
              streaming: false,
            }
            return updated
          })
        } else if (event.type === 'agent_status') {
          sectionStatuses = { ...sectionStatuses, [event.agent]: event.status }
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], planning: true, sectionStatuses: { ...sectionStatuses } }
            return updated
          })
        } else if (event.type === 'section_result') {
          const isStatic = event.source === 'static'
          const hasError = event.data?.error
          const existingIsGood = sections[event.section] && !sections[event.section]?.error
          structuredReceived = true
          if (!(hasError && existingIsGood)) {
            sections = { ...sections, [event.section]: event.data }
          }
          sectionStatuses = { ...sectionStatuses, [event.section]: isStatic ? 'enhancing' : 'done' }
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], sections: { ...sections }, sectionStatuses: { ...sectionStatuses } }
            return updated
          })
        } else if (event.type === 'plan_clear') {
          setSelections({ ...EMPTY_SELECTIONS })
        } else if (event.type === 'plan_action') {
          planActionsReceived = true
          applyPlanAction(event)
        } else if (event.type === 'import_link') {
          const url = safeUrl(event.url)
          if (url) {
            setMessages(prev => {
              const updated = [...prev]
              updated[assistantIdx] = { ...updated[assistantIdx], importLink: url }
              return updated
            })
          }
        } else if (event.type === 'plan_ready') {
          if (planActionsReceived) setIsPlanOpen(true)
        } else if (event.type === 'session_context_update') {
          setSessionContext(event.context)
          // The trip this message's sections belong to (activity watch buttons)
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], tripContext: event.context || null }
            return updated
          })
        } else if (event.type === 'search_context') {
          setLastSearchContext(event.params)
          setMessages(prev => withSearchContext(prev, assistantIdx, event.params))
        } else if (event.type === 'suggestions') {
          setMessages(prev => {
            const updated = [...prev]
            const cur = updated[assistantIdx] || {}
            // New clients prefer the typed `chips` event; ignore `suggestions`
            // once chips arrived this turn (frozen §5.2 dedup).
            if (cur.copilotChips?.length) return updated
            updated[assistantIdx] = { ...cur, suggestions: event.chips }
            return updated
          })
        } else if (event.type === 'chips') {
          structuredReceived = true
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], copilotChips: event.chips, suggestions: undefined }
            return updated
          })
        } else if (event.type === 'tool_proposed') {
          structuredReceived = true
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], toolRunning: event.tool }
            return updated
          })
        } else if (event.type === 'tool_result') {
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], toolRunning: null, toolOk: event.ok }
            return updated
          })
        } else if (event.type === 'confirm_required') {
          // The confirm_token travels on the matching `chips` action chip; this
          // event is informational for progress. No state change needed.
        } else if (event.type === 'planning_done') {
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], streaming: false, planningDone: true }
            return updated
          })
          setIsStreaming(false)
          stopRef.current = null
          inputRef.current?.focus()
        } else if (event.type === 'delta') {
          fullText += event.text
          setMessages(prev => {
            const updated = [...prev]
            updated[assistantIdx] = { ...updated[assistantIdx], content: fullText }
            return updated
          })
        } else if (event.type === 'message' || event.type === 'result') {
          if (event.text && !fullText) {
            fullText = event.text
            setMessages(prev => {
              const updated = [...prev]
              updated[assistantIdx] = { ...updated[assistantIdx], content: fullText }
              return updated
            })
          }
        } else if (event.type === 'error') {
          errorReceived = true
          setMessages(prev => {
            const updated = [...prev]
            const cur = updated[assistantIdx] || {}
            const hasContent = cur.content && cur.content.trim()
            updated[assistantIdx] = {
              ...cur,
              content: hasContent ? cur.content : t('error.generic'),
              streaming: false,
              error: true,
            }
            return updated
          })
        } else if (event.type === 'done') {
          // Convert the advisor's trailing "— question" lines into tappable chips
          if (fullText) {
            const lines = fullText.split('\n')
            const chips = []
            while (lines.length && /^\s*[—–-]\s+\S/.test(lines[lines.length - 1])) {
              chips.unshift(lines.pop().replace(/^\s*[—–-]\s+/, '').trim())
            }
            if (chips.length >= 2) {
              const trimmed = lines.join('\n').trimEnd()
              setMessages(prev => {
                const updated = [...prev]
                const msg = updated[assistantIdx]
                updated[assistantIdx] = {
                  ...msg,
                  content: trimmed,
                  suggestions: msg.suggestions?.length ? msg.suggestions : chips,
                }
                return updated
              })
            }
          }
          setMessages(prev => {
            const updated = [...prev]
            const cur = updated[assistantIdx] || {}
            const isEmpty = !(cur.content && cur.content.trim()) && !structuredReceived && !planActionsReceived && !errorReceived
            updated[assistantIdx] = {
              ...cur,
              content: isEmpty ? t('error.noResponse') : cur.content,
              streaming: false,
              error: cur.error || isEmpty,
            }
            return updated
          })
          setIsStreaming(false)
          stopRef.current = null
          inputRef.current?.focus()
        }
      },
      () => {
        // Stream ended (possibly without a done event, e.g. server crash) —
        // never leave the user staring at an empty bubble.
        setMessages(prev => {
          const updated = [...prev]
          const cur = updated[assistantIdx]
          if (cur) {
            const isEmpty = !(cur.content && cur.content.trim()) && !structuredReceived && !planActionsReceived && !errorReceived
            updated[assistantIdx] = {
              ...cur,
              content: isEmpty ? t('error.noResponse') : cur.content,
              streaming: false,
              error: cur.error || isEmpty,
            }
          }
          return updated
        })
        setIsStreaming(false)
        stopRef.current = null
        inputRef.current?.focus()
      },
      (error) => {
        setMessages(prev => {
          const updated = [...prev]
          updated[assistantIdx] = { role: 'assistant', content: t('error.withMessage', { message: error.message }), error: true }
          return updated
        })
        setIsStreaming(false)
        stopRef.current = null
        inputRef.current?.focus()
      },
      token,
      selections,
      getLatestSearchResults(),
      sessionContext,
      {
        pageContext: buildPageContext({
          page: 'chat',
          surface: 'fullscreen',
          searchData: planTrip || (sessionContext?.destination ? sessionContext : null),
          signedIn: !!token,
        }),
        clientCapabilities: COPILOT_CAPABILITIES,
        action,
      },
    )
    stopRef.current = cleanup
  }, [messages, isStreaming, token, sessionContext, selections, planTrip, getLatestSearchResults, t])

  // Co-pilot hand-off: when the co-pilot's drawer expands into this full view it
  // passes a one-off `seed` ({ prompt, nonce }); send it once per nonce. The nonce
  // guard stops the prompt being re-sent on unrelated re-renders.
  const seedNonceRef = useRef(null)
  useEffect(() => {
    if (seed && seed.prompt && seed.nonce !== seedNonceRef.current) {
      seedNonceRef.current = seed.nonce
      sendMessage(seed.prompt)
    }
  }, [seed, sendMessage])

  const handleStop = () => {
    if (stopRef.current) {
      stopRef.current()
      stopRef.current = null
      setIsStreaming(false)
      setMessages(prev => prev.map(m => m.streaming ? { ...m, streaming: false, stopped: true } : m))
    }
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(input) }
  }

  const clearChat = () => {
    if (isStreaming) return
    setMessages([])
    setSessionContext({})
    setLastSearchContext(null)
    localStorage.removeItem(`chat_history_${user?.username || 'guest'}`)
    inputRef.current?.focus()
  }

  const isEmpty = messages.length === 0
  const selectedCount = countSelections(selections)

  return (
    <ActivityTripContext.Provider value={activityTrip}>
    <div className={`flex flex-col bg-gradient-to-br from-sky-50 via-white to-teal-50 ${embedded ? 'h-full' : 'h-[calc(100vh-3.5rem)]'}`}>
      <div className="flex-1 overflow-y-auto">
        {isEmpty ? (
          <div className="flex flex-col items-center justify-center h-full px-4">
            <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-teal-500 to-teal-700 flex items-center justify-center mb-5 shadow-lg">
              <Plane className="text-white" size={28} />
            </div>
            <h2 className="font-display text-2xl font-bold text-slate-800 mb-2">{t('page.title')}</h2>
            <p className="text-slate-500 mb-8 text-center max-w-md">
              {t('page.intro')}
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 max-w-xl w-full">
              {SUGGESTIONS.map((n) => (
                <button key={n} onClick={() => sendMessage(t(`suggestion.${n}`))} data-tid={`chat.starter-${n}`}
                  className="text-left px-4 py-3 rounded-xl border border-gray-200 bg-white hover:border-teal-300 hover:bg-teal-50/80 hover:-translate-y-0.5 transition-all duration-150 shadow-sm hover:shadow-md">
                  {t(`suggestion.${n}`)}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="max-w-3xl mx-auto px-4 py-6 space-y-6">
            {messages.map((msg, i) => (
              <React.Fragment key={i}>
                {(() => {
                  const isAssistant = msg.role === 'assistant'
                  const { body, followUps } = isAssistant && !msg.streaming
                    ? parseFollowUps(msg.content)
                    : { body: msg.content, followUps: [] }
                  const displayMsg = (isAssistant && followUps.length > 0)
                    ? { ...msg, content: body }
                    : msg
                  return (
                    <>
                      <ChatBubble
                        message={displayMsg}
                        userName={user?.name}
                        selections={selections}
                        onSelect={handleSelect}
                        onRetry={msg.error ? () => {
                          const prevUser = messages.slice(0, i).filter(m => m.role === 'user').at(-1)
                          if (prevUser) sendMessage(prevUser.content)
                        } : undefined}
                      />
                      {isAssistant && !msg.streaming && (
                        <div className="flex justify-start ml-11 flex-col gap-1.5">
                          {/* Co-pilot v2 typed chips (question + action); prefer
                              them over the legacy follow-up/suggestion chips. */}
                          {msg.copilotChips?.length > 0 ? (
                            <CoPilotChips
                              chips={msg.copilotChips}
                              disabled={isStreaming}
                              onQuestion={(prompt) => sendMessage(prompt)}
                              onAction={(chip) => sendMessage('', { action: { tool: chip.tool, args: chip.args || {}, confirm_token: chip.confirm_token } })}
                            />
                          ) : (
                            <>
                              {followUps.length > 0 && (
                                <FollowUpChips chips={followUps} onSelect={(chip) => sendMessage(chip)} />
                              )}
                              {msg.suggestions?.length > 0 && (
                                <SuggestionsBar chips={msg.suggestions} onSelect={(chip) => sendMessage(chip)} />
                              )}
                            </>
                          )}
                          {msg.importLink && (
                            <button type="button" data-tid="chat.import-link" onClick={() => { track('import_from_chat', 'chat', {}); navigate(chatImportLink(msg.importLink)) }}
                              className="self-start inline-flex items-center gap-2 rounded-xl bg-amber-400 px-4 py-2 text-sm font-semibold text-amber-950 shadow-sm hover:bg-amber-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-600">
                              <Link2 size={15} /> {t('page.planFromLink')}
                            </button>
                          )}
                        </div>
                      )}
                    </>
                  )
                })()}
              </React.Fragment>
            ))}
            <div ref={messagesEndRef} />
          </div>
        )}
      </div>

      <div className="border-t border-gray-100 bg-white/90 backdrop-blur-md px-4 py-3">
        <div className="max-w-3xl mx-auto">
          <BudgetTracker selections={selections} searchContext={planTrip} />
          {messages.length > 0 && !isStreaming && (
            <div className="flex justify-end mb-2">
              <button onClick={clearChat} data-tid="chat.clear" className="flex items-center gap-1.5 text-xs text-slate-400 hover:text-red-500"><Trash2 size={12} /> {t('page.clear')}</button>
            </div>
          )}
          <div className="flex items-end gap-2">
            <div className="flex-1 relative">
              <textarea ref={inputRef} value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={handleKeyDown}
                placeholder={t('page.placeholder')} data-tid="chat.input" rows={1} disabled={isStreaming}
                className="w-full resize-none px-4 py-3 pr-12 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-teal-400 text-sm bg-white max-h-36 overflow-y-auto"
                style={{ minHeight: '48px' }}
                onInput={(e) => { e.target.style.height = 'auto'; e.target.style.height = Math.min(e.target.scrollHeight, 144) + 'px' }} />
            </div>
            {isStreaming ? (
              <button onClick={handleStop} data-tid="chat.stop" className="flex-shrink-0 w-11 h-11 flex items-center justify-center rounded-xl bg-red-500 hover:bg-red-600 text-white shadow-sm" title={t('page.stop')} aria-label={t('page.stop')}>
                <Square size={16} fill="white" />
              </button>
            ) : (
              <button onClick={() => sendMessage(input)} data-tid="chat.send" disabled={!input.trim()}
                className="flex-shrink-0 w-11 h-11 flex items-center justify-center rounded-xl bg-teal-700 hover:bg-teal-800 disabled:bg-gray-200 disabled:text-gray-400 text-white shadow-sm" title={t('page.send')} aria-label={t('page.send')}>
                <Send size={16} />
              </button>
            )}
          </div>
          <p className="text-[11px] text-slate-400 mt-2 text-center">{t('page.disclaimer')}</p>
        </div>
      </div>

      {/* My Plan floating button */}
      {(() => { const cost = computePlanCost(selections, planTrip); return (
      <button onClick={() => setIsPlanOpen(true)} data-tid="chat.open-plan"
        className="fixed bottom-20 sm:bottom-6 right-6 z-40 flex min-h-[44px] items-center gap-2 px-3 py-2.5 bg-teal-700 text-white font-semibold rounded-2xl shadow-xl hover:shadow-2xl hover:bg-teal-800 ring-1 ring-teal-500/20 active:scale-95 transition-transform">
        <Bookmark size={14} />
        <span className="text-xs">{t('drawer.title')}</span>
        {cost > 0 && <span className="text-[10px] font-bold opacity-80">${fmtNumber(cost, { maximumFractionDigits: 0 })}</span>}
        {selectedCount > 0 && <span className="bg-white text-teal-700 text-[10px] font-bold w-4 h-4 rounded-full flex items-center justify-center">{selectedCount}</span>}
      </button>
      )})()}

      <ChatPlanDrawer
        isOpen={isPlanOpen}
        onClose={() => setIsPlanOpen(false)}
        selections={selections}
        searchContext={planTrip}
        planName={planName}
        onPlanNameChange={setPlanName}
        onRemoveSelection={handleRemoveSelection}
        token={token}
        loadedPlanId={loadedPlanId}
        onLoadPlan={handleLoadPlan}
        onClearLoadedPlan={() => { setLoadedPlanId(null); setLoadedPlanSearchData(null) }}
        onClearSelections={() => setSelections({ ...EMPTY_SELECTIONS })}
        sectionResults={sectionResults}
        onOpenTrip={(id) => { setIsPlanOpen(false); navigate(tripPath(id)) }}
      />
    </div>
    </ActivityTripContext.Provider>
  )
}

// ─── Trip Plan View helpers ───────────────────────────────────────────────────

function FitBoundsUpdatable({ positions }) {
  const map = useMap()
  const prevCount = useRef(0)
  useEffect(() => {
    if (positions.length > 0 && positions.length !== prevCount.current) {
      prevCount.current = positions.length
      if (positions.length >= 2) map.fitBounds(positions, { padding: [30, 30] })
      else map.setView(positions[0], 10)
    }
  }, [positions, map])
  return null
}

// ─── City color palette ───────────────────────────────────────────────────────
const CITY_PALETTE = [
  { border: 'border-l-sky-500',     bg: 'bg-sky-50',     badge: 'bg-sky-100 text-sky-800',       dot: 'bg-sky-500'     },
  { border: 'border-l-violet-500',  bg: 'bg-violet-50',  badge: 'bg-violet-100 text-violet-800', dot: 'bg-violet-500'  },
  { border: 'border-l-emerald-500', bg: 'bg-emerald-50', badge: 'bg-emerald-100 text-emerald-800', dot: 'bg-emerald-500' },
  { border: 'border-l-amber-500',   bg: 'bg-amber-50',   badge: 'bg-amber-100 text-amber-800',   dot: 'bg-amber-500'   },
  { border: 'border-l-rose-500',    bg: 'bg-rose-50',    badge: 'bg-rose-100 text-rose-800',     dot: 'bg-rose-500'    },
  { border: 'border-l-indigo-500',  bg: 'bg-indigo-50',  badge: 'bg-indigo-100 text-indigo-800', dot: 'bg-indigo-500'  },
]

const SLOT_ICONS = { morning: '☀️', afternoon: '🌤️', evening: '🌙' }

const PALETTE_HEX = ['sky-500', 'violet-500', 'emerald-500', 'amber-500', 'rose-500', 'indigo-500'].map((c) => `rgb(var(--c-${c}))`)

function makeNumberedIcon(num, color) {
  return L.divIcon({
    className: '',
    html: `<div style="width:22px;height:22px;border-radius:50%;background:${color};border:2.5px solid white;box-shadow:0 2px 8px rgba(0,0,0,0.35);display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:800;color:white;font-family:system-ui,sans-serif">${num}</div>`,
    iconSize: [22, 22], iconAnchor: [11, 11], popupAnchor: [0, -13],
  })
}

function makeOriginIcon() {
  return L.divIcon({
    className: '',
    html: `<div style="width:18px;height:18px;border-radius:50%;background:rgb(var(--c-slate-500));border:2.5px solid white;box-shadow:0 1px 5px rgba(0,0,0,0.3)"></div>`,
    iconSize: [18, 18], iconAnchor: [9, 9], popupAnchor: [0, -10],
  })
}

function makeSmallDotIcon(color) {
  return L.divIcon({
    className: '',
    html: `<div style="width:9px;height:9px;border-radius:50%;background:${color};border:1.5px solid white;box-shadow:0 1px 3px rgba(0,0,0,0.25);opacity:0.9"></div>`,
    iconSize: [9, 9], iconAnchor: [4, 4], popupAnchor: [0, -6],
  })
}

function fmtDate(d) {
  if (!d) return ''
  try {
    const [y, m, day] = d.split('-').map(Number)
    return fmtLocaleDate(new Date(y, m - 1, day), { weekday: 'short', month: 'short', day: 'numeric' })
  } catch { return d }
}

function transportModeIcon(mode) {
  const m = (mode || '').toLowerCase()
  if (m.includes('train') || m.includes('rail') || m.includes('eurostar') || m.includes('tgv') || m.includes('shinkansen')) return '🚆'
  if (m.includes('bus') || m.includes('coach')) return '🚌'
  if (m.includes('ferry') || m.includes('boat') || m.includes('ship')) return '⛴️'
  if (m.includes('car') || m.includes('drive') || m.includes('taxi')) return '🚗'
  return '✈️'
}

function DayCardSkeleton() {
  return (
    <div className="border-l-4 border-l-gray-200 bg-white rounded-r-xl border border-l-0 border-gray-100 shadow-sm overflow-hidden animate-pulse">
      <div className="px-4 py-3 bg-gray-50 flex items-center gap-3">
        <div className="w-10 h-4 bg-gray-200 rounded" />
        <div className="w-16 h-3.5 bg-gray-200 rounded" />
        <div className="w-24 h-5 bg-gray-200 rounded-full" />
        <div className="flex-1" />
        <div className="w-14 h-5 bg-gray-200 rounded-full" />
      </div>
      <div className="px-4 py-3.5 space-y-3">
        <div className="h-14 bg-violet-50 rounded-xl" />
        <div className="space-y-3">
          {[0,1,2].map(i => (
            <div key={i} className="flex gap-3 items-start">
              <div className="w-6 h-6 rounded-full bg-gray-100 shrink-0" />
              <div className="flex-1 space-y-1.5">
                <div className="w-5/6 h-4 bg-gray-100 rounded" />
                <div className="w-3/6 h-3 bg-gray-100 rounded" />
              </div>
            </div>
          ))}
        </div>
        <div className="flex gap-2">
          <div className="w-28 h-7 bg-gray-100 rounded-xl" />
          <div className="w-24 h-7 bg-gray-100 rounded-xl" />
        </div>
      </div>
    </div>
  )
}

// The label under a chat plan's total. The server stamps a plan written under
// the cost definition of chat-itinerary.md (per person, activities and meals
// only); a plan from before it, restored from this browser or saved in a plan,
// has no stamp and keeps the short label: we do not know what it covers.
export const chatCostLabelKey = (summary) => (summary?.cost_covers === 'person_activities_meals' ? 'trip.estCovers' : 'trip.estPerPerson')

function TripPlanView({ tripMap, itinerary, generating }) {
  const { t } = useTranslation('chat')
  const { tiles: mapTiles, ready: mapTilesReady } = useMapTiles()
  const [allOpen, setAllOpen] = useState(true)
  const days = itinerary?.days || []
  const summary = itinerary?.trip_summary
  const intercity = itinerary?.intercity_travel || []
  const hasError = itinerary?.error

  // Merge city coords: static CITY_COORDS + LLM-provided trip_summary.cities[].lat/lng
  const llmCityMap = {}
  if (Array.isArray(summary?.cities)) {
    summary.cities.forEach(c => {
      const key = (c.name || c.city || '').toLowerCase()
      if (key && c.lat && c.lng) llmCityMap[key] = c
    })
  }
  const cities = (tripMap?.cities || []).map(c => {
    const llm = llmCityMap[c.city?.toLowerCase()]
    return { ...c, lat: c.lat ?? llm?.lat ?? null, lng: c.lng ?? llm?.lng ?? null }
  })
  const originLat = tripMap?.origin_lat ?? summary?.origin_lat ?? null
  const originLng = tripMap?.origin_lng ?? summary?.origin_lng ?? null

  // City color index
  const cityIndex = {}
  cities.forEach((c, i) => { cityIndex[c.city?.toLowerCase()] = i })
  const getCityPalette = (name) => CITY_PALETTE[(cityIndex[name?.toLowerCase()] ?? 0) % CITY_PALETTE.length]
  const getCityHex    = (name) => PALETTE_HEX[(cityIndex[name?.toLowerCase()] ?? 0) % PALETTE_HEX.length]

  // Destination-city polyline (no origin — avoids intercontinental zoom-out)
  const destCityPoints = cities.filter(c => c.lat && c.lng).map(c => [c.lat, c.lng])

  // Origin used only for the decorative departure pin
  const originPoint = originLat && originLng ? [originLat, originLng] : null

  // All map points for fit-bounds (route + place pins)
  const placePins = []
  days.forEach(day => {
    const hex = getCityHex(day.city)
    ;(day.places_to_see || []).forEach(p => {
      if (p.lat && p.lng) placePins.push({ name: p.name, why: p.why, city: day.city, lat: p.lat, lng: p.lng, hex })
    })
    ;['morning', 'afternoon', 'evening'].forEach(tod => {
      const slot = day[tod]
      if (slot?.lat && slot?.lng && slot?.place) {
        placePins.push({ name: slot.place, city: day.city, lat: slot.lat, lng: slot.lng, hex })
      }
    })
  })

  // Bounds fit uses only destination-side points so we never zoom out to show origin country
  const destPoints = [...destCityPoints, ...placePins.map(p => [p.lat, p.lng])]


  const numDays = days.length
  const nonTravelDays = days.filter(d => !d.is_travel_day).length

  return (
    <div className="space-y-3 -mx-1">

      {/* ── Map ─────────────────────────────────────────────────────────── */}
      {destCityPoints.length > 0 && (
        <div className="rounded-xl overflow-hidden border border-gray-200 mt-3 relative">
          <MapContainer
            center={destCityPoints[0]}
            zoom={12}
            className="tp-gmap"
            style={{ height: '300px', width: '100%' }}
            scrollWheelZoom={false}
            zoomControl={true}
          >
            {/* Same English-labelled, Google-Maps-like tiles as every other map (/api/config `map`) */}
            {mapTilesReady && <TileLayer key={tileLayerKey(mapTiles)} {...tileLayerProps(mapTiles, 'chat.map-attribution')} />}
            <FitBoundsUpdatable positions={destPoints.length >= 2 ? destPoints : destCityPoints} />

            {/* Destination-city route polyline */}
            {destCityPoints.length >= 2 && (
              <Polyline positions={destCityPoints} color="rgb(var(--c-teal-600))" weight={2} opacity={0.55} dashArray="7 5" />
            )}

            {/* Origin departure pin (decorative only — not included in bounds) */}
            {originPoint && (
              <Marker position={originPoint} icon={makeOriginIcon()}>
                <Popup><strong>{tripMap?.origin || t('trip.origin')}</strong><br/><span style={{color:'rgb(var(--c-slate-500))',fontSize:'11px'}}>{t('trip.departureCity')}</span></Popup>
              </Marker>
            )}

            {/* Destination markers — numbered, color-coded */}
            {cities.filter(c => c.lat && c.lng).map((c, i) => (
              <Marker key={`city-${i}`} position={[c.lat, c.lng]} icon={makeNumberedIcon(i + 1, PALETTE_HEX[i % PALETTE_HEX.length])}>
                <Popup>
                  <strong>{c.city}</strong>
                  {c.nights && <><br/><span style={{color:'rgb(var(--c-slate-500))',fontSize:'11px'}}>{t('trip.nights', { count: Number(c.nights) })}</span></>}
                </Popup>
              </Marker>
            ))}

            {/* Activity place pins — small dots */}
            {placePins.map((p, i) => (
              <Marker key={`place-${i}`} position={[p.lat, p.lng]} icon={makeSmallDotIcon(p.hex)}>
                <Popup>
                  <strong style={{fontSize:'12px'}}>{p.name}</strong><br/>
                  {p.why && <span style={{color:'rgb(var(--c-gray-600))',fontSize:'11px'}}>{p.why}</span>}
                  {p.why && <br/>}
                  <span style={{color:'rgb(var(--c-slate-500))',fontSize:'11px'}}>{p.city}</span>
                </Popup>
              </Marker>
            ))}
          </MapContainer>

          {/* Map loading overlay while itinerary generates */}
          {generating && (
            <div className="absolute inset-0 bg-white/60 backdrop-blur-[1px] flex items-center justify-center pointer-events-none z-[999]">
              <div className="flex items-center gap-2 bg-white/90 border border-gray-200 rounded-full px-3 py-1.5 shadow text-xs text-teal-700 font-medium">
                <Loader2 size={12} className="animate-spin" /> {t('trip.plotting')}
              </div>
            </div>
          )}
        </div>
      )}

      {/* ── Trip summary bar ─────────────────────────────────────────────── */}
      <div className="bg-gradient-to-br from-slate-800 via-slate-800 to-slate-700 text-white rounded-xl px-4 py-4">
        <div className="flex flex-wrap items-start gap-x-4 gap-y-1.5">
          <div className="flex-1 min-w-0">
            <p className="font-bold text-base leading-snug truncate">
              {tripMap?.origin && `${tripMap.origin} → `}{cities.map(c => c.city).join(' → ')}
            </p>
            <p className="text-slate-400 text-xs mt-1">
              {tripMap?.departure_date && fmtDate(tripMap.departure_date)}
              {tripMap?.return_date && ` – ${fmtDate(tripMap.return_date)}`}
              {summary?.total_nights > 0 && ` · ${t('trip.nights', { count: summary.total_nights })}`}
              {numDays > 0 && ` · ${t('trip.fullDays', { count: nonTravelDays })}`}
              {tripMap?.num_travelers > 1 && ` · ${t('trip.travelers', { count: tripMap.num_travelers })}`}
            </p>
          </div>
          {summary?.total_cost_usd > 0 && (
            <div className="text-right shrink-0 max-w-[45%] sm:max-w-[14rem]">
              <p className="font-extrabold text-teal-300 text-xl">${fmtNumber(summary.total_cost_usd)}</p>
              {/* What the figure covers is said only for a plan the server stamped as
                  written under that definition; an older or restored plan keeps the short label */}
              <p className="text-slate-400 text-[10px] leading-snug mt-0.5">{t(chatCostLabelKey(summary))}</p>
            </div>
          )}
        </div>
        {cities.length > 1 && (
          <div className="flex flex-wrap gap-x-4 gap-y-1.5 mt-3 pt-3 border-t border-slate-700">
            {cities.map((c, i) => (
              <span key={i} className="flex items-center gap-1.5 text-xs">
                <span className="w-5 h-5 rounded-full flex items-center justify-center text-white font-black text-[10px]"
                  style={{ background: PALETTE_HEX[i % PALETTE_HEX.length], minWidth: '20px' }}>
                  {i + 1}
                </span>
                <span className="text-slate-200 font-medium">{c.city}</span>
              </span>
            ))}
          </div>
        )}
      </div>

      {/* ── Intercity transport ──────────────────────────────────────────── */}
      {intercity.length > 0 && (
        <div>
          <p className="text-xs font-bold text-gray-400 uppercase tracking-wider mb-2 px-0.5">{t('trip.gettingThere')}</p>
          <div className="flex gap-2.5 overflow-x-auto pb-1 -mx-0.5 px-0.5">
            {intercity.map((leg, i) => (
              <div key={i} className="shrink-0 bg-white border border-gray-200 rounded-xl p-3.5 min-w-[190px] shadow-sm">
                <p className="text-xs font-bold text-gray-700 mb-2">
                  {leg.from} <span className="text-gray-300 mx-1">→</span> {leg.to}
                </p>
                {(leg.options || []).slice(0, 2).map((opt, j) => (
                  <div key={j} className="flex items-center gap-2 text-sm text-gray-700 mb-1.5 last:mb-0">
                    <span className="shrink-0 text-base">{transportModeIcon(opt.mode)}</span>
                    <span className="font-medium truncate flex-1 text-xs">{opt.mode}</span>
                    {opt.duration && <span className="text-gray-400 shrink-0 text-xs">{opt.duration}</span>}
                    {opt.price_usd > 0 && <span className="text-teal-600 font-bold shrink-0 text-xs">${opt.price_usd}</span>}
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Error state ──────────────────────────────────────────────────── */}
      {hasError && (
        <div className="flex items-center gap-2 text-sm text-red-600 bg-red-50 border border-red-200 rounded-xl px-3 py-2.5">
          <AlertCircle size={14} className="shrink-0" />
          <span>{t('trip.buildFailed')}</span>
        </div>
      )}

      {/* ── Skeleton loading cards ────────────────────────────────────────── */}
      {generating && [1, 2, 3].map(n => <DayCardSkeleton key={n} />)}

      {/* ── Day cards header with expand/collapse ────────────────────────── */}
      {days.length > 0 && (
        <div className="flex items-center justify-between px-0.5">
          <p className="text-[10px] font-bold text-gray-400 uppercase tracking-wider">
            {t('trip.daysItinerary', { n: numDays })}
          </p>
          <button
            onClick={() => setAllOpen(v => !v)}
            data-tid="chat.days-toggle"
            className="text-[10px] text-gray-400 hover:text-gray-600 flex items-center gap-1"
          >
            {allOpen ? <><ChevronUp size={10} /> {t('trip.collapseAll')}</> : <><ChevronDown size={10} /> {t('trip.expandAll')}</>}
          </button>
        </div>
      )}

      {/* ── Day cards ────────────────────────────────────────────────────── */}
      {days.map(day => (
        <DayCard
          key={day.day_number}
          day={day}
          palette={getCityPalette(day.city)}
          isTravel={day.is_travel_day}
          forceOpen={allOpen}
        />
      ))}
    </div>
  )
}

const TIER_BADGE = {
  budget:      'bg-green-100 text-green-700 border-green-200',
  'mid-range': 'bg-blue-100 text-blue-700 border-blue-200',
  premium:     'bg-violet-100 text-violet-700 border-violet-200',
  luxury:      'bg-amber-100 text-amber-700 border-amber-200',
}

const MORE_PLACE_ICONS = {
  museum: '🏛️', landmark: '🗺️', park: '🌿', garden: '🌸',
  market: '🛍️', beach: '🏖️', temple: '⛩️', gallery: '🖼️',
  castle: '🏰', palace: '🏯', church: '⛪', viewpoint: '🔭',
  waterfall: '💧', mountain: '⛰️', island: '🏝️', village: '🏘️',
  ruins: '🏺', fort: '🏰', lake: '🌊', cave: '🕳️', default: '📍',
}

function DayCard({ day, palette, isTravel, forceOpen }) {
  const { t } = useTranslation('chat')
  const [open, setOpen] = useState(true)
  useEffect(() => { setOpen(forceOpen) }, [forceOpen])

  const travelBorder = 'border-l-amber-400'

  return (
    <div className={`border-l-4 ${isTravel ? travelBorder : palette.border} rounded-r-xl border border-l-0 border-gray-100 shadow-sm overflow-hidden bg-white`}>

      {/* Header */}
      <button
        onClick={() => setOpen(v => !v)}
        data-tid="chat.day-toggle"
        className={`w-full flex items-center gap-3 px-4 py-3 text-left ${isTravel ? 'bg-amber-50' : palette.bg} hover:brightness-[0.96] transition-all`}
      >
        <div className="flex-1 flex items-center gap-2 flex-wrap min-w-0">
          <span className="text-sm font-black text-gray-800 shrink-0">{t('itinerary.day', { n: day.day_number })}</span>
          {day.date && <span className="text-xs text-gray-400 shrink-0">{fmtDate(day.date)}</span>}
          <span className={`text-xs font-semibold px-2.5 py-1 rounded-full shrink-0 ${isTravel ? 'bg-amber-100 text-amber-700' : palette.badge}`}>
            {isTravel ? t('trip.travelDay') : `${day.city}${day.country && !isTravel ? `, ${day.country}` : ''}`}
          </span>
          {day.theme && (
            <span className="text-xs text-gray-400 italic truncate hidden sm:inline">{day.theme}</span>
          )}
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {day.daily_cost_usd > 0 && (
            <span className="text-xs font-bold text-teal-700 bg-teal-50 border border-teal-100 px-2 py-0.5 rounded-full">
              ${day.daily_cost_usd}
            </span>
          )}
          {open ? <ChevronUp size={13} className="text-gray-400" /> : <ChevronDown size={13} className="text-gray-400" />}
        </div>
      </button>

      {/* Body */}
      {open && (
        <div className="px-4 py-3.5 space-y-3.5">

          {/* Hotel */}
          {day.hotel && (
            <div className="rounded-xl bg-gradient-to-r from-violet-50 to-purple-50 border border-violet-100 p-3">
              <div className="flex items-start gap-3">
                <div className="w-9 h-9 rounded-lg bg-violet-100 flex items-center justify-center shrink-0">
                  <Hotel size={16} className="text-violet-600" />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-1.5 flex-wrap mb-0.5">
                    <span className="font-bold text-sm text-violet-900">{day.hotel.name}</span>
                    {day.hotel.stars > 0 && (
                      <span className="text-amber-400 text-sm">{'★'.repeat(Math.min(5, Math.round(day.hotel.stars)))}</span>
                    )}
                    {day.hotel.tier && (
                      <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded-full border ${TIER_BADGE[day.hotel.tier] || 'bg-gray-100 text-gray-600 border-gray-200'}`}>
                        {day.hotel.tier}
                      </span>
                    )}
                  </div>
                  {day.hotel.neighbourhood && (
                    <p className="text-xs font-medium text-violet-600 mt-0.5">{day.hotel.neighbourhood}</p>
                  )}
                  {day.hotel.highlight && (
                    <p className="text-xs text-gray-500 mt-1 italic">"{day.hotel.highlight}"</p>
                  )}
                </div>
                {day.hotel.price_per_night_usd > 0 && (
                  <div className="text-right shrink-0">
                    <p className="text-base font-extrabold text-violet-700">${day.hotel.price_per_night_usd}</p>
                    <p className="text-[10px] text-violet-400">{t('trip.perNight')}</p>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Timeline */}
          <div className="space-y-3">
            {['morning', 'afternoon', 'evening'].map(tod => {
              const slot = day[tod]
              if (!slot?.activity) return null
              return (
                <div key={tod} className="flex gap-3 items-start">
                  <span className="shrink-0 text-base w-5 text-center leading-5 mt-0.5">{SLOT_ICONS[tod]}</span>
                  <div className="flex-1 min-w-0 pb-2.5 border-b border-gray-50 last:border-0">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="font-semibold text-sm text-gray-800 leading-snug">{slot.activity}</p>
                        {slot.place && slot.place !== slot.activity && (
                          <p className="text-xs text-gray-400 mt-0.5">{slot.place}</p>
                        )}
                      </div>
                      {slot.cost_usd > 0 && (
                        <span className="shrink-0 text-xs font-semibold text-teal-600 bg-teal-50 border border-teal-100 px-2 py-0.5 rounded-full whitespace-nowrap">${slot.cost_usd}</span>
                      )}
                    </div>
                  </div>
                </div>
              )
            })}
          </div>

          {/* Must See */}
          {day.places_to_see?.length > 0 && (
            <div>
              <p className="text-[10px] font-black text-gray-400 uppercase tracking-widest mb-2">{t('trip.mustSee')}</p>
              <div className="flex flex-wrap gap-1.5">
                {day.places_to_see.map((p, i) => (
                  <div key={i} title={p.why || p.name}
                    className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-xl px-2.5 py-1.5 cursor-default hover:bg-slate-100 hover:border-slate-300 hover:shadow-sm transition-all">
                    <span className="text-sm">{MORE_PLACE_ICONS[p.category?.toLowerCase()] || MORE_PLACE_ICONS.default}</span>
                    <span className="text-xs font-semibold text-gray-700">{p.name}</span>
                    {p.entry_usd === 0
                      ? <span className="text-[10px] text-green-600 font-bold">{t('visa.free')}</span>
                      : p.entry_usd > 0
                        ? <span className="text-[10px] text-teal-600 font-semibold">${p.entry_usd}</span>
                        : null}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Dining */}
          {day.dining?.length > 0 && (
            <div>
              <p className="text-[10px] font-black text-gray-400 uppercase tracking-widest mb-2">{t('trip.dining')}</p>
              <div className="flex flex-wrap gap-1.5">
                {day.dining.map((r, i) => (
                  <div key={i} className="flex items-center gap-1.5 bg-orange-50 border border-orange-200 rounded-xl px-2.5 py-1.5 hover:bg-orange-100 transition-colors cursor-default">
                    <span className="text-sm">🍽️</span>
                    <span className="text-xs font-bold text-gray-800">{r.name}</span>
                    {r.cuisine && <>
                      <span className="text-[10px] text-gray-300">·</span>
                      <span className="text-xs text-gray-500">{r.cuisine}</span>
                    </>}
                    {r.price_range && <span className="text-xs font-bold text-orange-500 ml-0.5">{r.price_range}</span>}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

// ─── Chat Bubble ─────────────────────────────────────────────────────────────

/** Activity rows take their trip (city, travellers) from their own message. */
function MessageTrip({ message, children }) {
  const pageTrip = useContext(ActivityTripContext)
  const value = useMemo(() => messageTrip(message, pageTrip), [message, pageTrip])
  return <ActivityTripContext.Provider value={value}>{children}</ActivityTripContext.Provider>
}

export function ChatBubble({ message, userName, selections, onSelect, onRetry }) {
  const { t } = useTranslation('chat')
  const isUser = message.role === 'user'
  const isError = message.error
  const hasSections = message.planning || message.tripMap || Object.keys(message.sections || {}).length > 0

  return (
    <div className={`flex gap-3 ${isUser ? 'justify-end' : 'justify-start'}`}>
      {!isUser && (
        <div className="flex-shrink-0 w-8 h-8 rounded-lg bg-gradient-to-br from-teal-500 to-teal-700 shadow-sm flex items-center justify-center mt-0.5">
          <Plane className="text-white" size={16} />
        </div>
      )}
      <div className={`group max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
        isUser ? 'bg-gradient-to-br from-teal-600 to-teal-700 text-white rounded-br-sm shadow-md'
        : isError ? 'bg-red-50 text-red-700 border border-red-200 rounded-bl-sm'
        : 'bg-white text-slate-700 shadow-sm border border-gray-100 rounded-bl-sm'
      }`}>
        {isUser ? (
          <p className="whitespace-pre-wrap">{message.content}</p>
        ) : hasSections ? (
          <div>
            {/* New comprehensive plan view */}
            {message.tripMap && (
              <TripPlanView
                tripMap={message.tripMap}
                itinerary={message.comprehensiveItinerary}
                generating={message.itineraryGenerating && !message.comprehensiveItinerary}
              />
            )}
            {/* Fallback: old section cards (for partial/non-itinerary planning responses) */}
            {!message.tripMap && Object.keys(message.sections || {}).length > 0 && (
              <MessageTrip message={message}>
              <PlanningMessage
                sections={message.sections}
                sectionStatuses={message.sectionStatuses || {}}
                selections={selections}
                onSelect={onSelect}
                itineraryGenerating={message.itineraryGenerating}
                searchContext={message.searchContext || message.tripContext || null}
              />
              </MessageTrip>
            )}
            {!message.tripMap && message.planning && !message.planningDone && Object.keys(message.sections || {}).length === 0 && (
              <div className="flex items-center gap-2 text-sm text-teal-700 mb-2">
                <Loader2 size={14} className="animate-spin" /> {t('bubble.planning')}
              </div>
            )}
            {message.content && <div className="mt-3"><MarkdownContent text={message.content} /></div>}
          </div>
        ) : (
          <MarkdownContent text={message.content} />
        )}
        {message.streaming && !hasSections && (
          <span className="inline-block w-1.5 h-4 bg-teal-500 rounded-sm ml-0.5 animate-pulse align-text-bottom" />
        )}
        {!isUser && !message.streaming && message.content && (
          <MessageActions content={message.content} onRetry={onRetry} isError={isError} />
        )}
      </div>
      {isUser && (
        <div className="flex-shrink-0 w-8 h-8 rounded-lg bg-slate-200 flex items-center justify-center mt-0.5">
          <User className="text-slate-500" size={16} />
        </div>
      )}
    </div>
  )
}

// ─── Markdown renderer (shared with the Trip co-pilot drawer) ─────────────────
// MarkdownContent/MarkdownTable/InlineMarkdown live in ../components/MarkdownContent
