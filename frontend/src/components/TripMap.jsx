import { useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { MapContainer, TileLayer, Marker, Popup, Polyline, useMap } from 'react-leaflet'
import L from 'leaflet'
import { haversineKm } from '../utils/geo'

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
    map.fitBounds(L.latLngBounds(view.bounds), { padding: [40, 40], maxZoom: MAX_FIT_ZOOM })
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

// Places from the traveller's imported link wear an amber ring
function makeNumberedIcon(num, color = 'rgb(var(--c-teal-600))', fromLink = false) {
  const ring = fromLink ? 'border:2px solid rgb(var(--c-white));box-shadow:0 0 0 3px rgb(var(--c-amber-500)),0 1px 4px rgba(0,0,0,.35)' : 'border:2px solid rgb(var(--c-white));box-shadow:0 1px 4px rgba(0,0,0,.35)'
  return L.divIcon({
    html: `<div style="background:${color};color:rgb(var(--c-white));width:22px;height:22px;border-radius:50%;
           display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:700;
           ${ring}">${num}</div>`,
    className: '',
    iconSize: [22, 22],
    iconAnchor: [11, 11],
    popupAnchor: [0, -14],
  })
}

const CITY_COLORS = ['teal-600', 'indigo-500', 'amber-500', 'red-500', 'violet-500'].map((c) => `rgb(var(--c-${c}))`)

export default function TripMap({ days }) {
  const { t } = useTranslation('itinerary')
  if (!days?.length) return null

  const tod = (v) => t(`time.${v}`, { defaultValue: v })
  const cityList = [...new Set(days.map(d => d.city).filter(Boolean))]
  const cityColor = Object.fromEntries(
    cityList.map((c, i) => [c, CITY_COLORS[i % CITY_COLORS.length]])
  )

  const allStops = []
  days.forEach(day => {
    const dayStops = (day.slots || [])
      .filter(
        s =>
          s.lat != null &&
          s.lng != null &&
          s.lat >= -90 && s.lat <= 90 &&
          s.lng >= -180 && s.lng <= 180
      )
      .map(s => ({
        lat: s.lat,
        lng: s.lng,
        activity: s.activity,
        location: s.location,
        time: s.time_of_day,
        day: day.day_number,
        city: day.city || s.city || null,
        fromLink: !!s.from_link,
      }))
    allStops.push(...nearestNeighborOrder(dayStops))
  })

  if (allStops.length === 0) return null

  const positions = allStops.map(s => [s.lat, s.lng])
  const initialCenter = positions[0]

  return (
    <div className="rounded-xl overflow-hidden border border-gray-200 mt-3" style={{ height: 300 }}>
      <MapContainer
        center={initialCenter}
        zoom={12}
        style={{ height: '100%', width: '100%' }}
        scrollWheelZoom={false}
      >
        <TileLayer
          attribution='&copy; <a data-tid="trip.map-attribution" href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <FitBounds positions={positions} />
        <Polyline
          positions={positions}
          color="rgb(var(--c-teal-600))"
          weight={2}
          opacity={0.55}
          dashArray="7 5"
        />
        {allStops.map((stop, i) => {
          const color = stop.city ? (cityColor[stop.city] || CITY_COLORS[0]) : CITY_COLORS[0]
          return (
            <Marker key={i} position={[stop.lat, stop.lng]} icon={makeNumberedIcon(i + 1, color, stop.fromLink)}>
              <Popup>
                <div style={{ fontSize: 12, lineHeight: 1.4 }}>
                  <p style={{ fontWeight: 600, margin: 0 }}>{stop.activity}</p>
                  {stop.location && (
                    <p style={{ color: 'rgb(var(--c-gray-500))', margin: '2px 0 0' }}>{stop.location}</p>
                  )}
                  {stop.fromLink && <p style={{ color: 'rgb(var(--c-amber-700))', margin: '2px 0 0', fontWeight: 600 }}>{t('map.fromLink')}</p>}
                  <p style={{ color: 'rgb(var(--c-teal-600))', margin: '2px 0 0' }}>
                    {stop.city
                      ? t('map.dayLineCity', { day: stop.day, city: stop.city, time: tod(stop.time) })
                      : t('map.dayLine', { day: stop.day, time: tod(stop.time) })}
                  </p>
                </div>
              </Popup>
            </Marker>
          )
        })}
      </MapContainer>
    </div>
  )
}
