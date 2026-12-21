import { describe, it, expect } from 'vitest'
import {
  OSM_TILES, isSafeTileUrl, sanitizeAttribution, resolveMapTiles, englishLabels, tileLayerProps, tileLayerKey,
} from './mapTiles'

const GOOD = {
  provider: 'carto_voyager',
  tile_url: 'https://{s}.basemaps.example.com/rastertiles/voyager/{z}/{x}/{y}{r}.png',
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
  subdomains: ['a', 'b', 'c', 'd'],
  max_zoom: 20,
  labels: 'en',
}

describe('resolveMapTiles', () => {
  it('uses the /config map block when it is valid', () => {
    const t = resolveMapTiles({ map: GOOD })
    expect(t.fromConfig).toBe(true)
    expect(t.url).toBe(GOOD.tile_url)
    expect(t.provider).toBe('carto_voyager')
    expect(t.subdomains).toEqual(['a', 'b', 'c', 'd'])
    expect(t.maxZoom).toBe(20)
    expect(englishLabels(t)).toBe(true)
    expect(t.attribution).toContain('CARTO</a>')
  })

  it('falls back to OpenStreetMap without a map block (older backend, 404 config)', () => {
    for (const cfg of [{}, null, undefined, { map: null }, { map: [] }, { map: 'x' }, { features: {} }]) {
      expect(resolveMapTiles(cfg)).toBe(OSM_TILES)
    }
    expect(OSM_TILES.url).toBe('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png')
    expect(OSM_TILES.attribution).toContain('https://www.openstreetmap.org/copyright')
    expect(englishLabels(OSM_TILES)).toBe(false)
  })

  it('enforces https tile URLs and Leaflet-fillable templates', () => {
    const bad = [
      'http://{s}.tile.example.com/{z}/{x}/{y}.png',
      '//tile.example.com/{z}/{x}/{y}.png',
      'javascript:alert(1)//{z}/{x}/{y}',
      'data:image/png;base64,{z}{x}{y}',
      'https://tile.example.com/{z}/{x}.png',
      'https://tile.example.com/{z}/{x}/{y}.png?key={apikey}',
      'https://tile.example.com/{z}/{x}/{y.png',
      'https://user:pw@tile.example.com/{z}/{x}/{y}.png',
      'https://tile.example.com/{z}/{x}/{y}.png" onerror="x',
      '',
      42,
    ]
    for (const url of bad) {
      expect(isSafeTileUrl(url)).toBe(false)
      expect(resolveMapTiles({ map: { ...GOOD, tile_url: url } })).toBe(OSM_TILES)
    }
    expect(isSafeTileUrl('https://tile.example.com/{z}/{x}/{-y}.png')).toBe(true)
    expect(isSafeTileUrl('https://tile.example.com/{z}/{x}/{y}.png?key=abc123')).toBe(true)
  })

  it('never shows a provider unattributed', () => {
    for (const attribution of [undefined, '', '   ', '<a href="https://x.example"></a>', '<script>x</script>'.replace('x', '')]) {
      expect(resolveMapTiles({ map: { ...GOOD, attribution } })).toBe(OSM_TILES)
    }
  })

  it('cleans subdomains and max zoom', () => {
    const t = resolveMapTiles({ map: { ...GOOD, subdomains: null, max_zoom: 99 } })
    expect(t.subdomains).toEqual(['a', 'b', 'c'])
    expect(t.maxZoom).toBe(19)
    const noS = resolveMapTiles({ map: { ...GOOD, tile_url: 'https://tiles.example.com/{z}/{x}/{y}.png', subdomains: ['a'] } })
    expect(noS.subdomains).toEqual([])
    expect(resolveMapTiles({ map: { ...GOOD, subdomains: 'abcd' } }).subdomains).toEqual(['a', 'b', 'c', 'd'])
    expect(resolveMapTiles({ map: { ...GOOD, subdomains: ['a', '<x>', 3] } }).subdomains).toEqual(['a'])
  })
})

describe('sanitizeAttribution', () => {
  it('keeps text, entities and https links only', () => {
    const html = sanitizeAttribution(
      '&copy; <a href="https://osm.org/copyright" onclick="evil()">OSM</a> <b>bold</b> <img src=x onerror=alert(1)>'
      + '<a href="javascript:alert(1)">bad</a> <a href="http://insecure.example">plain</a> A & B <script>alert(1)</script>',
    )
    expect(html).toContain('&copy; <a href="https://osm.org/copyright" target="_blank" rel="noopener noreferrer">OSM</a>')
    expect(html).toContain('bold')
    expect(html).not.toMatch(/onclick|onerror|<img|<b>|<script|javascript:|http:\/\//)
    expect(html).toContain('A &amp; B')
    expect(html).toContain('alert(1)') // script text survives as inert text
    expect((html.match(/<a /g) || []).length).toBe(1)
  })

  it('escapes quotes in hrefs and closes unclosed links', () => {
    const html = sanitizeAttribution('<a href=\'https://x.example/?a="1"&amp;b=2\'>X')
    expect(html).toBe('<a href="https://x.example/?a=%221%22&amp;b=2" target="_blank" rel="noopener noreferrer">X</a>')
  })

  it('marks links with a telemetry id', () => {
    const p = tileLayerProps(OSM_TILES, 'trip.map-attribution')
    expect(p.attribution).toContain('data-tid="trip.map-attribution"')
    expect(sanitizeAttribution('<a href="https://a.example">a</a>', 'bad id"')).not.toContain('data-tid')
  })
})

describe('tileLayerProps', () => {
  it('passes the configured tiles to <TileLayer> and keys by provider', () => {
    const t = resolveMapTiles({ map: GOOD })
    const p = tileLayerProps(t, 'x')
    expect(p.url).toBe(GOOD.tile_url)
    expect(p.subdomains).toEqual(['a', 'b', 'c', 'd'])
    expect(p.maxZoom).toBe(20)
    expect(p).not.toHaveProperty('key')
    expect(tileLayerKey(t)).not.toBe(tileLayerKey(OSM_TILES))
    expect(tileLayerProps(undefined).url).toBe(OSM_TILES.url)
  })
})
