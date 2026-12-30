// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import TransportSection, { hasTransport } from './TransportSection'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k) => k }) }))

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const DATA = {
  modes: ['train', 'bus'],
  legs: [
    {
      from: 'London',
      to: 'Paris',
      access_points: {
        train: {
          from: [{ name: 'St Pancras', distance_km: 0.4 }],
          to: [{ name: 'Gare du Nord', distance_km: 0.3 }],
        },
      },
      options: [
        {
          mode: 'train',
          summary: 'Eurostar',
          duration: '2h 20m',
          transfers: 0,
          operators: ['Eurostar'],
          carbon_kg: 4.5,
          carbon_basis: 'factor',
          price: { amount: 120, currency: 'USD', per: 'person', basis: 'estimate' },
          booking_url: null,
          source: 'estimate',
        },
        {
          mode: 'bus',
          summary: 'FlixBus',
          duration: '7h 30m',
          transfers: 1,
          operators: ['FlixBus'],
          price: { amount: null, currency: 'USD', per: 'person', basis: 'live' },
          source: 'live',
        },
      ],
    },
  ],
  notes: '',
}

describe('TransportSection', () => {
  let container, root
  const render = (ui) => act(() => root.render(ui))
  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
  })

  it('renders each leg and its options', () => {
    render(<TransportSection data={DATA} selections={{}} onSelect={() => {}} />)
    const text = container.textContent
    expect(text).toContain('Eurostar')
    expect(text).toContain('FlixBus')
    expect(text).toContain('London')
    expect(text).toContain('Paris')
  })

  it('shows an estimate chip for an estimate price and a live chip for a live one', () => {
    render(<TransportSection data={DATA} selections={{}} onSelect={() => {}} />)
    expect(container.textContent).toContain('howToGetThere.estimated')
    expect(container.textContent).toContain('howToGetThere.live')
    // the estimate option shows its amount, the live one does not
    expect(container.textContent).toContain('USD 120')
  })

  it('renders nearest-station access points when present', () => {
    render(<TransportSection data={DATA} selections={{}} onSelect={() => {}} />)
    expect(container.textContent).toContain('St Pancras')
    expect(container.textContent).toContain('Gare du Nord')
  })

  it('shows a labelled CO2e estimate', () => {
    render(<TransportSection data={DATA} selections={{}} onSelect={() => {}} />)
    expect(container.textContent).toContain('4.5')
  })

  it('toggles selection via onSelect', () => {
    const onSelect = vi.fn()
    render(<TransportSection data={DATA} selections={{}} onSelect={onSelect} />)
    const addBtn = container.querySelector('[data-tid="results.transport.option.add"]')
    act(() => addBtn.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(onSelect).toHaveBeenCalledWith(
      'transport',
      expect.objectContaining({ from: 'London', to: 'Paris', mode: 'train', summary: 'Eurostar' }),
    )
  })

  it('shows the Phase-0 station skeleton even when a leg has no options yet', () => {
    const seed = {
      modes: ['train'],
      legs: [{
        from: 'London',
        to: 'Paris',
        options: [],
        access_points: { train: { from: [{ name: 'St Pancras' }], to: [{ name: 'Gare du Nord' }] } },
      }],
      notes: '',
    }
    render(<TransportSection data={seed} selections={{}} onSelect={() => {}} />)
    expect(container.textContent).toContain('St Pancras')
    expect(container.textContent).toContain('Gare du Nord')
  })

  it('renders each leg\'s stations once, not once per option', () => {
    render(<TransportSection data={DATA} selections={{}} onSelect={() => {}} />)
    // DATA's single leg has 2 options; stations must appear once, not twice.
    const matches = container.textContent.split('St Pancras').length - 1
    expect(matches).toBe(1)
  })

  it('hasTransport is true only with legs', () => {
    expect(hasTransport(DATA)).toBe(true)
    expect(hasTransport({ legs: [] })).toBe(false)
    expect(hasTransport(null)).toBe(false)
    expect(hasTransport({ error: 'x' })).toBe(false)
  })
})
