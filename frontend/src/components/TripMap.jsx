import { useEffect, useMemo } from 'react'
import { useTranslation } from 'react-i18next'
import { MapContainer, TileLayer, Marker, Popup, Polyline, ZoomControl, useMap } from 'react-leaflet'
import L from 'leaflet'
import { Navigation as NavigationIcon } from 'lucide-react'
import { haversineKm } from '../utils/geo'
import { useMapTiles } from '../hooks/useMapTiles'
import { tileLayerKey, tileLayerProps } from '../utils/mapTiles'
import './mapLook.css'

import markerIconUrl from 'leaflet/dist/images/marker-icon.png'
import markerIcon2xUrl from 'leaflet/dist/images/marker-icon-2x.png'
import markerShadowUrl from 'leaflet/dist/images/marker-shadow.png'

delete L.Icon.Default.prototype._getIconUrl
L.Icon.Default.mergeOptions({
  iconUrl: markerIconUrl,
  iconRetinaUrl: markerIcon2xUrl,
  shadowUrl: markerShadowUrl,
})

// Zoom used when there is a single point (no bounds to fit).
export const SINGLE_POINT_ZOOM = 13
// Cap on the fit-bounds zoom so a tight cluster of points (one compact
// destination) never zooms in uncomfortably far.
export const MAX_FIT_ZOOM = 15
// Pins stand 40 px above their point, so the top edge gets more room than the
// rest; the bottom-right keeps clear of the zoom buttons.
export const FIT_OPTIONS = Object.freeze({
  paddingTopLeft: [36, 52],
  paddingBottomRight: [56, 28],
  maxZoom: MAX_FIT_ZOOM,
})

// Pure decision for how to frame a set of [lat, lng] positions:
//   empty  → leave the map where it is
//   single → centre on the one point at a sensible default zoom
//   bounds → fit every point (and, since the route polyline reuses the same
//            positions, the whole route) into view
export function mapViewForPositions(positions) {
  if (!positions || positions.length === 0) return { kind: 'empty' }
  if (positions.length === 1) return { kind: 'single', center: positions[0] }
  return { kind: 'bounds', bounds: positions }
}

function FitBounds({ positions }) {
  const map = useMap()
  // A stable signature of the point set. Keying the effect to it means the map
  // frames every marker on mount and RE-FITS whenever the set of points
  // changes (e.g. switching days or destinations / adding stopovers), yet never
  // snaps back while the user pans or zooms within an unchanged set.
  const sig = positions.map((p) => `${p[0]},${p[1]}`).join('|')
  useEffect(() => {
    const view = mapViewForPositions(positions)
    if (view.kind === 'empty') return
    if (view.kind === 'single') {
      map.setView(view.center, SINGLE_POINT_ZOOM)
      return
    }
    map.fitBounds(L.latLngBounds(view.bounds), FIT_OPTIONS)
  }, [sig, map])
  return null
}

function nearestNeighborOrder(stops) {
  if (stops.length <= 2) return stops
  const visited = new Array(stops.length).fill(false)
  const result = [stops[0]]
  visited[0] = true
  let cur = 0
  for (let i = 1; i < stops.length; i++) {
    let best = -1
    let minD = Infinity
    for (let j = 0; j < stops.length; j++) {
      if (!visited[j]) {
        const d = haversineKm(stops[cur].lat, stops[cur].lng, stops[j].lat, stops[j].lng)
        if (d < minD) { minD = d; best = j }
      }
    }
    if (best === -1) break
    visited[best] = true
    result.push(stops[best])
    cur = best
  }
  return result
}

// Pin colours, Google style: red for the first (or only) city, then one
// family per further city of a multi-city trip. Fill -600, outline -800, from
// the theme tokens only (no literal colours).
export const PIN_FAMILIES = ['red', 'violet', 'emerald', 'orange', 'pink']

// Google-like teardrop, 28 x 40, the point at the bottom centre.
const PIN_PATH = 'M14 1C6.8 1 1 6.6 1 13.6c0 9.4 11.2 23.5 12.1 24.6a1.2 1.2 0 0 0 1.8 0C15.8 37.1 27 23 27 13.6 27 6.6 21.2 1 14 1z'

const escapeHtml = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])

/**
 * The numbered teardrop pin. Places from the traveller's imported link get an
 * amber outline. The number colour follows the theme (`--c-white`).
 */
export function makePinIcon(num, family = PIN_FAMILIES[0], fromLink = false) {
  const fam = PIN_FAMILIES.includes(family) ? family : PIN_FAMILIES[0]
  const stroke = fromLink ? 'rgb(var(--c-amber-500))' : `rgb(var(--c-${fam}-800))`
  const strokeWidth = fromLink ? 2.5 : 1.2
  const label = escapeHtml(num)
  const small = label.length > 2 ? ' tp-pin-num--sm' : ''
  return L.divIcon({
    html: `<div class="tp-pin" data-pin="${fam}${fromLink ? ' link' : ''}">`
      + '<svg width="28" height="40" viewBox="0 0 28 40" aria-hidden="true" focusable="false">'
      + `<path d="${PIN_PATH}" style="fill:rgb(var(--c-${fam}-600));stroke:${stroke};stroke-width:${strokeWidth}"/></svg>`
      + `<span class="tp-pin-num${small}" style="color:rgb(var(--c-white))" aria-hidden="true">${label}</span></div>`,
    className: 'tp-pin-icon',
    iconSize: [28, 40],
    iconAnchor: [14, 39],
    popupAnchor: [0, -36],
  })
}

// Google's blue route over a white casing; straight lines between stops in
// visiting order (not a road route), drawn under the pins.
export const ROUTE_CASING = Object.freeze({
  color: 'rgb(var(--c-white))', weight: 8, opacity: 0.95, lineCap: 'round', lineJoin: 'round',
  className: 'tp-route-casing', interactive: false,
})
export const ROUTE_LINE = Object.freeze({
  color: 'rgb(var(--c-blue-500))', weight: 4.5, opacity: 1, lineCap: 'round', lineJoin: 'round',
  className: 'tp-route', interactive: false,
})

/** Google Maps directions to a point (Google's documented Maps URL scheme). */
export function directionsUrl(lat, lng) {
  return `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(`${lat},${lng}`)}`
}

const validCoord = (s) => {
  const lat = Number(s?.lat)
  const lng = Number(s?.lng)
  return s?.lat != null && s?.lng != null && s.lat !== '' && s.lng !== '' && Number.isFinite(lat) && Number.isFinite(lng)
    && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180
}

/** Every mappable stop, day by day, each day in nearest-neighbour order. */
export function tripStops(days) {
  const out = []
  ;(days || []).forEach((day) => {
    const dayStops = (day?.slots || [])
      .filter(validCoord)
      .map((s) => ({
        lat: Number(s.lat),
        lng: Number(s.lng),
        activity: s.activity,
        location: s.location,
        time: s.time_of_day,
        day: day.day_number,
        city: day.city || s.city || null,
        fromLink: !!s.from_link,
      }))
    out.push(...nearestNeighborOrder(dayStops))
  })
  return out
}

function PinMarker({ stop, index, icon, t, tod }) {
  const n = index + 1
  const name = stop.activity || stop.location || ''
  const label = t('tripMap.pinLabel', { n, name })
  return (
    <Marker
      position={[stop.lat, stop.lng]}
      icon={icon}
      title={label}
      keyboard
      riseOnHover
      eventHandlers={{ add: (e) => e.target.getElement()?.setAttribute('aria-label', label) }}
    >
      <Popup className="tp-gcard-popup" closeButton>
        <div className="tp-gcard">
          <p className="tp-gcard-title">{stop.activity}</p>
          {stop.location && <p className="tp-gcard-sub">{stop.location}</p>}
          {stop.fromLink && <p className="tp-gcard-link">{t('map.fromLink')}</p>}
          <p className="tp-gcard-meta">
            {stop.city
              ? t('map.dayLineCity', { day: stop.day, city: stop.city, time: tod(stop.time) })
              : t('map.dayLine', { day: stop.day, time: tod(stop.time) })}
          </p>
          <a className="tp-gcard-action" href={directionsUrl(stop.lat, stop.lng)} target="_blank"
            rel="noopener noreferrer" data-tid="trip.map-directions">
            <NavigationIcon size={14} aria-hidden="true" />
            {t('tripMap.directions')}
          </a>
        </div>
      </Popup>
    </Marker>
  )
}

export default function TripMap({ days }) {
  const { t } = useTranslation('itinerary')
  const { tiles, ready } = useMapTiles()
  const allStops = useMemo(() => tripStops(days), [days])
  // Pins depend only on where the stops are, their city and link flag: keyed
  // to that, a parent re-render with an equal itinerary keeps the same icons
  // (no re-drop animation, no marker DOM churn).
  const pinSig = allStops.map((s) => `${s.lat},${s.lng},${s.city || ''},${s.fromLink ? 1 : 0}`).join('|')
  const icons = useMemo(() => {
    const cities = [...new Set(allStops.map((s) => s.city).filter(Boolean))]
    const family = Object.fromEntries(cities.map((c, i) => [c, PIN_FAMILIES[i % PIN_FAMILIES.length]]))
    return allStops.map((s, i) => makePinIcon(i + 1, (s.city && family[s.city]) || PIN_FAMILIES[0], s.fromLink))
  }, [pinSig])

  if (!days?.length || allStops.length === 0) return null

  const tod = (v) => t(`time.${v}`, { defaultValue: v })
  const positions = allStops.map((s) => [s.lat, s.lng])

  return (
    <div className="rounded-xl overflow-hidden border border-gray-200 mt-3 h-[300px] md:h-[380px] shadow-sm"
      role="region" aria-label={t('tripMap.aria')} data-tid="trip.map">
      <MapContainer
        center={positions[0]}
        zoom={12}
        className="tp-gmap"
        style={{ height: '100%', width: '100%' }}
        scrollWheelZoom={false}
        zoomControl={false}
      >
        {ready && <TileLayer key={tileLayerKey(tiles)} {...tileLayerProps(tiles, 'trip.map-attribution')} />}
        <ZoomControl position="bottomright" zoomInTitle={t('tripMap.zoomIn')} zoomOutTitle={t('tripMap.zoomOut')} />
        <FitBounds positions={positions} />
        {/* Options as props too: className and interactive only apply when Leaflet creates the path. */}
        {positions.length > 1 && <Polyline positions={positions} {...ROUTE_CASING} pathOptions={ROUTE_CASING} />}
        {positions.length > 1 && <Polyline positions={positions} {...ROUTE_LINE} pathOptions={ROUTE_LINE} />}
        {allStops.map((stop, i) => (
          <PinMarker key={`${i}|${stop.lat},${stop.lng}`} stop={stop} index={i} icon={icons[i]} t={t} tod={tod} />
        ))}
      </MapContainer>
    </div>
  )
}
