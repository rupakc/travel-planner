// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { WeatherSection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const day = (date, city) => ({ date, city, description: 'Clear', weather_code: 0, temp_high_c: 20, temp_low_c: 12, precipitation_mm: 0, is_poor: false })
const advice = { seasonal: 'Mild and pleasant in spring.', adjacent: 'Cooler before, warmer after.', best_time: 'Spring is the best time to visit.' }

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
const render = (el) => act(() => root.render(el))
const text = () => container.textContent

describe('WeatherSection — travel advice (feature-detected)', () => {
  it('renders nothing extra when the backend sends no advice (old backend)', () => {
    render(<WeatherSection data={{ days: [day('2026-04-01')], poor_weather_day_count: 0, source: 'open-meteo' }} />)
    expect(text()).not.toContain('When to go')
    expect(text()).not.toContain('Best time to visit')
  })

  it('renders the single-destination advice block', () => {
    render(<WeatherSection data={{ days: [day('2026-04-01')], poor_weather_day_count: 0, source: 'open-meteo', advice }} />)
    expect(text()).toContain('When to go')
    expect(text()).toContain('Best time to visit')
    expect(text()).toContain('Spring is the best time to visit.')
    expect(text()).toContain('Mild and pleasant in spring.')
  })

  it('renders advice per destination for a multi-city trip', () => {
    const data = {
      days: [day('2026-04-01', 'Paris, France'), day('2026-04-04', 'Rome, Italy')],
      poor_weather_day_count: 0,
      source: 'llm-estimate',
      advice_by_city: {
        'Paris, France': { ...advice, best_time: 'Visit Paris in spring.' },
        'Rome, Italy': { ...advice, best_time: 'Visit Rome in autumn.' },
      },
    }
    render(<WeatherSection data={data} />)
    expect(text()).toContain('Visit Paris in spring.')
    expect(text()).toContain('Visit Rome in autumn.')
    // one advice block per stop
    expect((text().match(/When to go/g) || []).length).toBe(2)
  })
})
