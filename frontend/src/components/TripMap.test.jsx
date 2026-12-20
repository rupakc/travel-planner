import { describe, it, expect } from 'vitest'
import { mapViewForPositions, SINGLE_POINT_ZOOM } from './TripMap'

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
  })
})
