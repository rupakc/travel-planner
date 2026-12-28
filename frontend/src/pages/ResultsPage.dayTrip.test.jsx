// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { ActivitiesSection, PlacesToSeeSection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const props = { selections: { activities: [], places_to_see: [] }, onSelect: () => {} }

const has = (container, tid) => !!container.querySelector(`[data-tid="${tid}"]`)

describe('Day trip pills on result cards', () => {
  let container, root
  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
  })

  const cases = [
    {
      kind: 'activity',
      make: (item) => <ActivitiesSection data={{ results: [item] }} {...props} />,
      base: { name: 'A', category: 'food', description: 'd' },
      domestic: 'results.activity.daytrip',
      intl: 'results.activity.daytrip.intl',
    },
    {
      kind: 'place',
      make: (item) => <PlacesToSeeSection data={{ results: [item] }} {...props} />,
      base: { name: 'P', description: 'd' },
      domestic: 'results.place.daytrip',
      intl: 'results.place.daytrip.intl',
    },
  ]

  cases.forEach(({ kind, make, base, domestic, intl }) => {
    it(`${kind}: day_trip:true shows the domestic pill, not the intl one`, () => {
      act(() => root.render(make({ ...base, day_trip: true })))
      expect(has(container, domestic)).toBe(true)
      expect(has(container, intl)).toBe(false)
    })

    it(`${kind}: day_trip+cross_border shows the intl pill, not the domestic one`, () => {
      act(() => root.render(make({ ...base, day_trip: true, cross_border: true })))
      expect(has(container, intl)).toBe(true)
      expect(has(container, domestic)).toBe(false)
    })

    it(`${kind}: neither flag shows no day-trip pill`, () => {
      act(() => root.render(make({ ...base })))
      expect(has(container, domestic)).toBe(false)
      expect(has(container, intl)).toBe(false)
    })
  })
})
