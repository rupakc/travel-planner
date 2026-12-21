// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import TripMap, {
  mapViewForPositions, SINGLE_POINT_ZOOM, FIT_OPTIONS, MAX_FIT_ZOOM, makePinIcon, PIN_FAMILIES,
  ROUTE_CASING, ROUTE_LINE, directionsUrl, tripStops,
} from './TripMap'

const cfg = vi.hoisted(() => ({ value: {}, loaded: true }))
// jsdom has no SVG/canvas renderer for Leaflet paths, so polylines are stubbed
// to their props; the headless-browser check covers the drawn route.
vi.mock('react-leaflet', async (orig) => ({
  ...(await orig()),
  Polyline: ({ positions, pathOptions }) => (
    <i data-route={pathOptions.className} data-color={pathOptions.color} data-weight={pathOptions.weight}
      data-dash={pathOptions.dashArray ?? ''} data-points={positions.length} />
  ),
}))
vi.mock('../hooks/useClientConfig', () => ({ useClientConfig: () => ({ config: cfg.value, loaded: cfg.loaded }) }))

globalThis.IS_REACT_ACT_ENVIRONMENT = true

describe('mapViewForPositions', () => {
  it('leaves the map alone when there are no points', () => {
    expect(mapViewForPositions([])).toEqual({ kind: 'empty' })
    expect(mapViewForPositions(undefined)).toEqual({ kind: 'empty' })
  })

  it('centres on the one point at a sensible default zoom', () => {
    const p = [35.68, 139.76]
    expect(mapViewForPositions([p])).toEqual({ kind: 'single', center: p })
    expect(SINGLE_POINT_ZOOM).toBeGreaterThan(0)
  })

  it('fits bounds over every point across destinations/stopovers', () => {
    const pts = [
      [35.68, 139.76], // Tokyo
      [34.69, 135.50], // Osaka (stopover)
      [43.06, 141.35], // Sapporo (stopover)
    ]
    const view = mapViewForPositions(pts)
    expect(view.kind).toBe('bounds')
    // The whole set (which the route polyline reuses) is framed.
    expect(view.bounds).toBe(pts)
    expect(view.bounds).toHaveLength(3)
    // Pins stand above their point: more room at the top, zoom capped.
    expect(FIT_OPTIONS.paddingTopLeft[1]).toBeGreaterThan(FIT_OPTIONS.paddingBottomRight[1])
    expect(FIT_OPTIONS.maxZoom).toBe(MAX_FIT_ZOOM)
  })
})

describe('pins, route and directions', () => {
  it('draws a red teardrop pin with the number in the theme white', () => {
    const icon = makePinIcon(7)
    const html = icon.options.html
    expect(html).toContain('<svg')
    expect(html).toContain('aria-hidden="true"')
    expect(html).toContain('fill:rgb(var(--c-red-600))')
    expect(html).toContain('stroke:rgb(var(--c-red-800))')
    expect(html).toContain('color:rgb(var(--c-white))')
    expect(html).toMatch(/>7<\/span>/)
    expect(html).not.toMatch(/#[0-9a-f]{3,6}\b/i)
    expect(icon.options.className).toBe('tp-pin-icon')
    expect(icon.options.iconSize).toEqual([28, 40])
    // The point of the drop sits on the coordinate.
    expect(icon.options.iconAnchor).toEqual([14, 39])
  })

  it('outlines link places in amber, shrinks long numbers and escapes', () => {
    expect(makePinIcon(3, 'violet', true).options.html).toContain('stroke:rgb(var(--c-amber-500))')
    expect(makePinIcon(3, 'violet').options.html).toContain('fill:rgb(var(--c-violet-600))')
    expect(makePinIcon(3, 'nope').options.html).toContain('--c-red-600')
    expect(makePinIcon(123).options.html).toContain('tp-pin-num--sm')
    expect(makePinIcon('<b>').options.html).toContain('&lt;b&gt;')
    expect(PIN_FAMILIES[0]).toBe('red')
  })

  it('styles the route as a blue line over a white casing', () => {
    expect(ROUTE_LINE.color).toBe('rgb(var(--c-blue-500))')
    expect(ROUTE_CASING.color).toBe('rgb(var(--c-white))')
    expect(ROUTE_CASING.weight).toBeGreaterThan(ROUTE_LINE.weight)
    expect(ROUTE_LINE.dashArray).toBeUndefined()
    expect(ROUTE_LINE.interactive).toBe(false)
  })

  it('links directions to Google Maps', () => {
    expect(directionsUrl(35.68, 139.76)).toBe('https://www.google.com/maps/dir/?api=1&destination=35.68%2C139.76')
  })

  it('keeps only valid coordinates', () => {
    const stops = tripStops([{ day_number: 1, slots: [
      { lat: 1, lng: 2, activity: 'A' }, { lat: null, lng: 2 }, { lat: 91, lng: 0 }, { lat: '3', lng: '4', activity: 'B' }, { lat: 'x', lng: 1 },
    ] }])
    expect(stops.map((s) => s.activity)).toEqual(['A', 'B'])
    expect(stops[1].lat).toBe(3)
  })
})

const days = [{
  day_number: 1, city: 'Tokyo',
  slots: [
    { lat: 35.68, lng: 139.76, activity: 'Temple', time_of_day: 'morning' },
    { lat: 35.7, lng: 139.8, activity: 'Market', time_of_day: 'noon', from_link: true },
  ],
}]

describe('<TripMap>', () => {
  let container
  let root
  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
    cfg.value = {}
    cfg.loaded = true
  })
  const render = () => act(() => { root.render(<TripMap days={days} />) })
  const tileSrcs = () => [...container.querySelectorAll('img.leaflet-tile')].map((i) => i.getAttribute('src'))

  it('uses the /config tile provider and its attribution', () => {
    cfg.value = { map: {
      provider: 'test', tile_url: 'https://tiles.example.com/en/{z}/{x}/{y}.png',
      attribution: '&copy; <a href="https://tiles.example.com/terms">Example Maps</a>', subdomains: null, max_zoom: 19, labels: 'en',
    } }
    render()
    const srcs = tileSrcs()
    expect(srcs.length).toBeGreaterThan(0)
    expect(srcs.every((s) => s.startsWith('https://tiles.example.com/en/'))).toBe(true)
    const attr = container.querySelector('.leaflet-control-attribution').innerHTML
    expect(attr).toContain('Example Maps')
    expect(attr).toContain('data-tid="trip.map-attribution"')
    expect(attr).not.toContain('openstreetmap')
  })

  it('falls back to OpenStreetMap tiles without a map block', () => {
    render()
    const srcs = tileSrcs()
    expect(srcs.length).toBeGreaterThan(0)
    expect(srcs.every((s) => /^https:\/\/[abc]\.tile\.openstreetmap\.org\//.test(s))).toBe(true)
    expect(container.querySelector('.leaflet-control-attribution').innerHTML).toContain('OpenStreetMap')
  })

  it('falls back to OSM when the configured tiles are not https', () => {
    cfg.value = { map: { tile_url: 'http://tiles.example.com/{z}/{x}/{y}.png', attribution: 'Example' } }
    render()
    expect(tileSrcs().every((s) => s.includes('tile.openstreetmap.org'))).toBe(true)
  })

  it('holds the tile layer until /config answers', () => {
    cfg.loaded = false
    render()
    expect(tileSrcs()).toEqual([])
    expect(container.querySelectorAll('.tp-pin-icon')).toHaveLength(2)
  })

  it('renders accessible pins, the cased blue route and Google-like zoom controls', () => {
    render()
    const map = container.querySelector('[data-tid="trip.map"]')
    expect(map.getAttribute('role')).toBe('region')
    expect(map.getAttribute('aria-label')).toBeTruthy()
    expect(container.querySelector('.leaflet-container').classList.contains('tp-gmap')).toBe(true)
    const pins = [...container.querySelectorAll('.tp-pin-icon')]
    expect(pins).toHaveLength(2)
    expect(pins[0].getAttribute('title')).toMatch(/1.*Temple/)
    expect(pins[0].getAttribute('aria-label')).toMatch(/1.*Temple/)
    expect(pins[0].getAttribute('role')).toBe('button')
    expect(pins[0].getAttribute('tabindex')).toBe('0')
    expect(pins[1].innerHTML).toContain('--c-amber-500') // from the traveller's link
    const casing = container.querySelector('[data-route="tp-route-casing"]')
    const line = container.querySelector('[data-route="tp-route"]')
    expect(line.dataset.color).toBe('rgb(var(--c-blue-500))')
    expect(casing.dataset.color).toBe('rgb(var(--c-white))')
    expect(Number(casing.dataset.weight)).toBeGreaterThan(Number(line.dataset.weight))
    expect(line.dataset.dash).toBe('')
    expect(line.dataset.points).toBe('2')
    // The casing is drawn under the line.
    expect(casing.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(container.querySelector('.leaflet-bottom.leaflet-right .leaflet-control-zoom')).not.toBeNull()
    expect(container.querySelector('.leaflet-top.leaflet-left .leaflet-control-zoom')).toBeNull()
  })

  it('renders nothing without mappable stops', () => {
    act(() => { root.render(<TripMap days={[{ day_number: 1, slots: [{ activity: 'X' }] }]} />) })
    expect(container.innerHTML).toBe('')
  })
})
