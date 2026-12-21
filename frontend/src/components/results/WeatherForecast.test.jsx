// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { WeatherSection, tempScale, num } from './WeatherForecast'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const day = (date, extra = {}) => ({ date, description: 'Clear sky', weather_code: 0, temp_high_c: 20, temp_low_c: 12, precipitation_mm: 0, wind_kmh: 14, is_poor: false, ...extra })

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
const rows = () => [...container.querySelectorAll('[data-testid="weather-day"]')]

describe('WeatherSection — full-width aligned daily grid', () => {
  it('renders one row per day, every row a full-width grid with the shared template', () => {
    const days = ['2026-04-01', '2026-04-02', '2026-04-03', '2026-04-04', '2026-04-05'].map((d, i) => day(d, { temp_high_c: 18 + i }))
    render(<WeatherSection data={{ days, poor_weather_day_count: 0, source: 'open-meteo' }} />)
    const r = rows()
    expect(r).toHaveLength(5)
    const templates = new Set(r.map(el => [...el.classList].filter(c => c.includes('grid-cols') || c.includes('grid-template-areas')).join(' ')))
    expect(templates.size).toBe(1) // identical columns on every row → aligned
    for (const el of r) {
      expect(el.classList.contains('grid')).toBe(true)
      expect(el.classList.contains('w-full')).toBe(true)
    }
    // no horizontal scroller (the old strip used overflow-x-auto)
    expect(container.querySelector('.overflow-x-auto')).toBeNull()
    expect(container.querySelector('[data-testid="weather-forecast"]').classList.contains('w-full')).toBe(true)
  })

  it('shows temperatures, rain and wind with an accessible per-day summary', () => {
    render(<WeatherSection data={{ days: [day('2026-04-01', { precipitation_mm: 2.4, wind_kmh: 18.4, temp_high_c: 24.6, temp_low_c: 11.2 })] }} />)
    const r = rows()[0]
    expect(r.textContent).toContain('25°')
    expect(r.textContent).toContain('11°')
    expect(r.textContent).toContain('2.4 mm')
    expect(r.textContent).toContain('18 km/h')
    expect(r.getAttribute('aria-label')).toMatch(/high 25°C.*low 11°C.*rain 2\.4 mm.*wind 18 km\/h/)
    expect(r.querySelector('[data-testid="weather-range"]')).not.toBeNull()
  })

  it('flags poor-weather days and keeps the poor-days banner', () => {
    render(<WeatherSection data={{ days: [day('2026-04-01', { is_poor: true, description: 'Heavy rain' })], poor_weather_day_count: 1 }} />)
    expect(rows()[0].className).toContain('bg-amber-50')
    expect(rows()[0].querySelector('[data-testid="weather-poor"]')).not.toBeNull()
    expect(rows()[0].getAttribute('aria-label')).toContain('Weather may affect outdoor plans')
    expect(container.textContent).toContain('1 day with poor weather')
  })

  it('never crashes on missing or malformed fields', () => {
    render(<WeatherSection data={{ days: [{}, { date: 'not-a-date', temp_high_c: 'x' }, null, day('2026-04-03', { temp_low_c: null, wind_kmh: undefined, precipitation_mm: undefined })] }} />)
    expect(rows()).toHaveLength(3)
    expect(rows()[0].textContent).toContain('—')
  })

  it('renders nothing without days', () => {
    render(<WeatherSection data={{ days: [] }} />)
    expect(container.innerHTML).toBe('')
    render(<WeatherSection data={null} />)
    expect(container.innerHTML).toBe('')
  })

  it('groups multi-city days with one list per stop', () => {
    render(<WeatherSection data={{ days: [day('2026-04-01', { city: 'Paris, France' }), day('2026-04-02', { city: 'Rome, Italy' })] }} />)
    expect(container.querySelectorAll('ul[role="list"]')).toHaveLength(2)
    expect(container.textContent).toContain('Paris')
    expect(container.textContent).toContain('Rome')
  })

  it('shows rain chance only when the backend sends it', () => {
    render(<WeatherSection data={{ days: [day('2026-04-01', { precipitation_probability: 60 })] }} />)
    expect(rows()[0].textContent).toContain('60%')
  })
})

describe('tempScale / num', () => {
  it('spans the whole forecast and ignores junk', () => {
    expect(tempScale([day('a', { temp_low_c: 5, temp_high_c: 20 }), day('b', { temp_low_c: 8, temp_high_c: 28 })])).toEqual({ lo: 5, hi: 28 })
    expect(tempScale([{ temp_low_c: 'x' }])).toBeNull()
    expect(tempScale([{ temp_low_c: 10, temp_high_c: 10 }])).toEqual({ lo: 10, hi: 11 })
    expect(num('3.5')).toBe(3.5)
    expect(num(null)).toBeNull()
    expect(num('abc')).toBeNull()
  })
})
