// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

// Stub the heavy leaflet/timeline children so we test ItineraryStudio's own
// composition (panes, sticky map, stress-test slot), not their internals.
vi.mock('../TimelineView', () => ({ default: () => <div data-tid="stub-timeline" /> }))
vi.mock('../TripMap', () => ({ default: ({ days }) => <div data-tid="stub-map" data-days={days?.length ?? 0} /> }))

import ItineraryStudio from './ItineraryStudio'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const withRoute = {
  days: [{ day_number: 1, slots: [{ activity: 'Louvre', lat: 48.86, lng: 2.33 }, { activity: 'Eiffel', lat: 48.85, lng: 2.29 }] }],
}
const noRoute = { days: [{ day_number: 1, slots: [{ activity: 'Rest', lat: null, lng: null }] }] }

describe('ItineraryStudio', () => {
  let container, root
  const render = (props) => act(() => root.render(<ItineraryStudio {...props} />))
  const q = (tid) => container.querySelector(`[data-tid="${tid}"]`)
  beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container) })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  const openItinerary = () => act(() => q('workspace.itinerary-toggle').dispatchEvent(new MouseEvent('click', { bubbles: true })))

  it('stacks the map above the timeline, which lives in a collapsed Itinerary accordion', () => {
    render({ itineraryData: withRoute })
    expect(q('workspace.itinerary-map')).toBeTruthy()
    expect(q('stub-map').getAttribute('data-days')).toBe('1')
    // The daily timeline is enclosed in one accordion, closed by default.
    expect(q('stub-timeline')).toBeNull()
    openItinerary()
    expect(q('stub-timeline')).toBeTruthy()
  })

  it('omits the map pane when no stop has coordinates (timeline still available in the accordion)', () => {
    render({ itineraryData: noRoute })
    expect(q('workspace.itinerary-map')).toBeNull()
    expect(q('stub-timeline')).toBeNull()
    openItinerary()
    expect(q('stub-timeline')).toBeTruthy()
  })

  it('renders the stress-test slot when provided', () => {
    render({ itineraryData: withRoute, stressTest: <div data-tid="stub-stress" /> })
    expect(q('stub-stress')).toBeTruthy()
  })

  it('handles a missing/empty itinerary without crashing', () => {
    render({ itineraryData: null })
    expect(q('workspace.itinerary-studio')).toBeTruthy()
    expect(q('workspace.itinerary-map')).toBeNull()
  })
})
