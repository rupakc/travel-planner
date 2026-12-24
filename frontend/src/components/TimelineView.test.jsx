// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import TimelineView from './TimelineView'
import { CoPilotContext } from '../context/CoPilotContext'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

describe('TimelineView', () => {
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

  it('shows each activity\'s estimated times', () => {
    const itineraryData = {
      days: [{
        day_number: 1, date: '2027-05-01', slots: [
          { key: '1-morning', time_of_day: 'morning', activity: 'Castle', duration_hours: 2 },
          { key: '1-evening', time_of_day: 'evening', activity: 'Fado' },
        ],
      }],
    }
    act(() => root.render(<TimelineView itineraryData={itineraryData} />))
    const times = [...container.querySelectorAll('[data-slot-time]')].map((n) => n.textContent)
    expect(times).toEqual(['09:00–11:00', '18:30–21:00'])
  })

  const ITIN = { days: [{ day_number: 1, date: '2027-05-01', slots: [
    { key: '1-morning', time_of_day: 'morning', activity: 'Castle', duration_hours: 2 },
  ] }] }

  it('shows no co-pilot pills when no CoPilot context is provided (classic view)', () => {
    act(() => root.render(<TimelineView itineraryData={ITIN} />))
    expect(container.querySelector('[data-tid="workspace.copilot.slot-swap"]')).toBeNull()
  })

  it('shows co-pilot pills under the CoPilot provider and asks with the activity name', () => {
    const ask = vi.fn()
    act(() => root.render(
      <CoPilotContext.Provider value={ask}>
        <TimelineView itineraryData={ITIN} />
      </CoPilotContext.Provider>
    ))
    const why = container.querySelector('[data-tid="workspace.copilot.slot-why"]')
    expect(why).toBeTruthy()
    act(() => why.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(ask).toHaveBeenCalledTimes(1)
    expect(ask.mock.calls[0][0]).toContain('Castle')
  })

  it('shows each card\'s "more" details expanded by default and toggles closed on click', () => {
    const itineraryData = { days: [{
      day_number: 1, date: '2027-05-01', slots: [
        { key: '1-morning', time_of_day: 'morning', activity: 'Castle', notes: 'Bring a hat and water' },
      ],
    }] }
    act(() => root.render(<TimelineView itineraryData={itineraryData} />))
    const hasNotes = () => [...container.querySelectorAll('p')].some((p) => p.textContent.includes('Bring a hat and water'))
    // Open by default (task #11)
    expect(hasNotes()).toBe(true)
    // Toggle still works: clicking the card collapses the details
    const card = container.querySelector('[title="Castle"]')
    act(() => card.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(hasNotes()).toBe(false)
  })

  it('styles the day header with the theme teal→cyan gradient, not weather colours', () => {
    act(() => root.render(
      <TimelineView
        itineraryData={ITIN}
        weatherData={{ days: [{ date: '2027-05-01', weather_code: 0, temp_high_c: 20, temp_low_c: 10 }] }}
      />
    ))
    const header = container.querySelector('[data-tid="timeline.day-toggle"]')
    expect(header).toBeTruthy()
    expect(header.className).toContain('from-teal-600')
    expect(header.className).toContain('to-cyan-700')
    // Old weather-driven gradient (clear sky → amber/orange) must be gone
    expect(header.className).not.toContain('amber')
    expect(header.className).not.toContain('orange')
  })

  describe('daily carbon (#12)', () => {
    const day = (n, extra) => ({ day_number: n, date: `2027-05-0${n}`, daily_estimated_cost_usd: 120, slots: [
      { key: `${n}-morning`, time_of_day: 'morning', activity: 'Castle' },
    ], ...extra })

    it('never shows a template plan\'s filler costs: no daily spend bar, no slot cost', () => {
      const days = [{ ...day(1), slots: [{ key: '1-morning', time_of_day: 'morning', activity: 'Castle', estimated_cost_usd: 30 }] }]
      act(() => root.render(<TimelineView itineraryData={{ days }} />))
      expect(container.textContent).toContain('Est. daily spend')
      expect(container.textContent).toContain('$30')
      for (const mark of [{ source: 'template' }, { price_basis: 'placeholder' }]) {
        act(() => root.render(<TimelineView itineraryData={{ days, ...mark }} />))
        expect(container.textContent).not.toContain('Est. daily spend')
        expect(container.textContent).not.toContain('$30')
        expect(container.textContent).not.toContain('$120')
        expect(container.textContent).toContain('Castle')
      }
    })

    it('renders nothing for days without carbon (older backend)', () => {
      act(() => root.render(<TimelineView itineraryData={{ days: [day(1)] }} />))
      expect(container.textContent).toContain('Est. daily spend')
      expect(container.querySelector('[data-testid="daily-carbon"]')).toBeNull()
    })

    it('shows "~N kg CO₂e" like the daily spend, scaled to the heaviest day, with an estimate tag and basis', () => {
      const days = [
        day(1, { carbon: { kg: 3.25, method: 'estimate', basis: 'Two metro rides', breakdown: { transport: 3.25 } } }),
        day(2, { carbon: { kg: 40, method: 'estimate', basis: '', breakdown: {} } }),
        day(3, { carbon: { kg: 'junk' } }),
      ]
      act(() => root.render(<TimelineView itineraryData={{ days }} />))
      const rows = container.querySelectorAll('[data-testid="daily-carbon"]')
      expect(rows).toHaveLength(2)
      expect(rows[0].textContent).toContain('Est. daily carbon footprint')
      expect(rows[0].textContent).toContain('Estimate')
      expect(rows[0].querySelector('[data-testid="daily-carbon-value"]').textContent).toBe('~3.3 kg CO₂e')
      expect(rows[1].querySelector('[data-testid="daily-carbon-value"]').textContent).toBe('~40 kg CO₂e')
      const bar = (r) => r.querySelector('.bg-gradient-to-r').style.width
      expect(bar(rows[0])).toBe('8.125%')
      expect(bar(rows[1])).toBe('100%')
      // placed right under the daily spend row
      const spend = [...container.querySelectorAll('span')].find((s) => s.textContent === 'Est. daily spend').closest('.px-3')
      expect(spend.nextElementSibling).toBe(rows[0])
      // basis toggle: the backend's text, else a generic explanation
      const info = rows[0].querySelector('[data-tid="timeline.daily-carbon-basis"]')
      expect(info.getAttribute('title')).toBe('Two metro rides')
      expect(info.getAttribute('aria-expanded')).toBe('false')
      act(() => info.dispatchEvent(new MouseEvent('click', { bubbles: true })))
      expect(info.getAttribute('aria-expanded')).toBe('true')
      expect(rows[0].textContent).toContain('Two metro rides')
      expect(rows[1].querySelector('[data-tid="timeline.daily-carbon-basis"]').getAttribute('title'))
        .toContain('official emission factors')
    })
  })

  describe('add to My Plan (all / day / slot)', () => {
    const ITIN2 = { days: [
      { day_number: 1, date: '2027-05-01', slots: [
        { key: '1-morning', time_of_day: 'morning', activity: 'Castle' },
        { key: '1-afternoon', time_of_day: 'afternoon', activity: 'Museum' },
      ] },
      { day_number: 2, date: '2027-05-02', slots: [
        { key: '2-morning', time_of_day: 'morning', activity: 'Beach' },
      ] },
    ] }
    const tid = (name) => container.querySelector(`[data-tid="${name}"]`)
    const tids = (name) => [...container.querySelectorAll(`[data-tid="${name}"]`)]
    const clk = (el) => act(() => el.dispatchEvent(new MouseEvent('click', { bubbles: true })))

    it('renders no plan controls without the callbacks', () => {
      act(() => root.render(<TimelineView itineraryData={ITIN2} />))
      expect(tid('itinerary.addAll')).toBeNull()
      expect(tid('itinerary.addDay')).toBeNull()
      expect(tid('itinerary.plan')).toBeNull()
    })

    it('adds the whole itinerary, a single day, and one slot', () => {
      const onAddItineraryAll = vi.fn()
      const onAddItineraryDay = vi.fn()
      const onAddItinerarySlot = vi.fn()
      act(() => root.render(<TimelineView itineraryData={ITIN2}
        onAddItineraryAll={onAddItineraryAll} onAddItineraryDay={onAddItineraryDay}
        onAddItinerarySlot={onAddItinerarySlot} selectedSlotKeys={new Set()} />))
      clk(tid('itinerary.addAll'))
      expect(onAddItineraryAll.mock.calls[0][0].map((s) => s.key)).toEqual(['1-morning', '1-afternoon', '2-morning'])
      const days = tids('itinerary.addDay')
      expect(days).toHaveLength(2)
      clk(days[1])
      expect(onAddItineraryDay.mock.calls[0][0]).toBe(1)
      expect(onAddItineraryDay.mock.calls[0][1].map((s) => s.key)).toEqual(['2-morning'])
      clk(tid('itinerary.plan'))
      expect(onAddItinerarySlot.mock.calls[0][0].key).toBe('1-morning')
    })

    it('reflects the Added state from selectedSlotKeys', () => {
      act(() => root.render(<TimelineView itineraryData={ITIN2}
        onAddItineraryAll={vi.fn()} onAddItineraryDay={vi.fn()}
        selectedSlotKeys={new Set(['1-morning', '1-afternoon', '2-morning'])} />))
      expect(tid('itinerary.addAll').disabled).toBe(true)
      expect(tid('itinerary.addAll').textContent.trim()).toBe('Added')
      expect(tids('itinerary.addDay').every((b) => b.disabled)).toBe(true)
    })
  })
})

