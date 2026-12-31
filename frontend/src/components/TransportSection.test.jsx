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

// --- Card details feature: pills, View-details modal, source link ----------
const FIX = {
  modes: ['train', 'bus', 'car'],
  legs: [
    {
      from: 'London',
      to: 'Paris',
      access_points: {
        train: { from: [{ name: 'St Pancras' }], to: [{ name: 'Gare du Nord' }] },
      },
      options: [
        {
          mode: 'train',
          summary: 'Eurostar',
          duration: '2h 20m',
          duration_minutes: 140,
          transfers: 0,
          operators: ['Eurostar'],
          carbon_kg: 4.5,
          carbon_basis: 'factor',
          price: { amount: 120, currency: 'EUR', per: 'person', basis: 'estimate' },
          booking_url: 'https://eurostar.example/book',
          source: 'Eurostar',
        },
        {
          mode: 'bus',
          summary: 'FlixBus',
          duration: '7h 30m',
          transfers: 1,
          operators: ['FlixBus', 'National Express'],
          // amount present but NO currency → must never be shown as a USD figure
          price: { amount: 40, currency: null, per: 'person', basis: 'live' },
          booking_url: null,
          source: 'live',
        },
        // A bare option: only a mode. Must not crash and must show no empty pills.
        { mode: 'car' },
      ],
    },
  ],
  notes: '',
}

// Text of the open dialog only (the modal renders into a body-level portal;
// the card grid also lives in body, so scope assertions to the dialog).
const dialogText = () => document.body.querySelector('[role="dialog"]')?.textContent || ''
const findByTid = (tid) => document.body.querySelector(`[data-tid="${tid}"]`)

describe('TransportSection — pills, detail modal & source', () => {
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

  it('renders pills (duration, Direct/transfers, price, carbon) without crashing on a bare option', () => {
    render(<TransportSection data={FIX} selections={{}} onSelect={() => {}} />)
    const text = container.textContent
    expect(text).toContain('2h 20m') // duration pill
    expect(text).toContain('howToGetThere.direct') // transfers === 0
    expect(text).toContain('4.5') // carbon
    // bare car option renders (3 option cards) and adds no stray "Direct"/price text
    expect((text.split('howToGetThere.direct').length - 1)).toBe(1)
  })

  it('never assumes USD: shows the real currency, and no figure when currency is absent', () => {
    render(<TransportSection data={FIX} selections={{}} onSelect={() => {}} />)
    const text = container.textContent
    expect(text).toContain('EUR 120') // real currency shown
    expect(text).not.toContain('USD') // never assumed
    expect(text).not.toMatch(/\b40\b/) // amount with no currency → no figure
    expect(text).toContain('howToGetThere.live') // but the label-only chip stays
  })

  it('opens a detail modal with route, operators, a nearest-station line and a source button', () => {
    render(<TransportSection data={FIX} selections={{}} onSelect={() => {}} />)
    const btns = container.querySelectorAll('[data-tid="results.transport.option.details"]')
    expect(btns.length).toBe(3) // one per option
    act(() => btns[0].dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const text = dialogText()
    expect(text).toContain('London')
    expect(text).toContain('Paris')
    expect(text).toContain('Eurostar') // operator chip
    expect(text).toContain('St Pancras') // nearest-station line
    expect(text).toContain('Gare du Nord')
    const book = findByTid('modal.book')
    expect(book).toBeTruthy()
    expect(book.getAttribute('href')).toBe('https://eurostar.example/book')
    expect(book.textContent).toContain('howToGetThere.viewRoute')
  })

  it('falls back to a clearly-labelled web search when there is no booking_url', () => {
    render(<TransportSection data={FIX} selections={{}} onSelect={() => {}} />)
    const btns = container.querySelectorAll('[data-tid="results.transport.option.details"]')
    act(() => btns[1].dispatchEvent(new MouseEvent('click', { bubbles: true }))) // FlixBus
    const book = findByTid('modal.book')
    expect(book).toBeTruthy()
    expect(book.getAttribute('href')).toContain('google.com/search')
    expect(book.textContent).toContain('howToGetThere.findRoutesOnline')
  })

  it('does not show another mode\'s stations in a concrete-mode modal', () => {
    render(<TransportSection data={FIX} selections={{}} onSelect={() => {}} />)
    const btns = container.querySelectorAll('[data-tid="results.transport.option.details"]')
    // The bare "car" option (index 2): the leg only lists train access points,
    // so its modal must show no "Nearest stations" at all.
    act(() => btns[2].dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const text = dialogText()
    expect(text).not.toContain('St Pancras')
    expect(text).not.toContain('howToGetThere.nearestStations')
  })

  it('shows every mode\'s stations for a mixed route', () => {
    const MIXED = {
      legs: [{
        from: 'A', to: 'B',
        access_points: {
          train: { from: [{ name: 'Alpha Hbf' }], to: [{ name: 'Beta Centrale' }] },
          bus: { from: [{ name: 'Alpha Coach' }] },
        },
        options: [{ mode: 'mixed', summary: 'Train + bus', duration: '5h' }],
      }],
    }
    render(<TransportSection data={MIXED} selections={{}} onSelect={() => {}} />)
    const btn = container.querySelector('[data-tid="results.transport.option.details"]')
    act(() => btn.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const text = dialogText()
    expect(text).toContain('Alpha Hbf')
    expect(text).toContain('Beta Centrale')
    expect(text).toContain('Alpha Coach')
  })

  it('modal Add-to-plan toggles the SAME selection key as the card', () => {
    const onSelect = vi.fn()
    render(<TransportSection data={FIX} selections={{}} onSelect={onSelect} />)
    const btns = container.querySelectorAll('[data-tid="results.transport.option.details"]')
    act(() => btns[0].dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const add = findByTid('modal.add-to-plan')
    expect(add).toBeTruthy()
    act(() => add.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    expect(onSelect).toHaveBeenCalledWith(
      'transport',
      expect.objectContaining({ from: 'London', to: 'Paris', mode: 'train', summary: 'Eurostar' }),
    )
  })

  it('shows a card source link on every option: real booking_url vs. web-search fallback', () => {
    render(<TransportSection data={FIX} selections={{}} onSelect={() => {}} />)
    const links = container.querySelectorAll('[data-tid="results.transport.option.source"]')
    // Every option carries a source (from/to always exist in a leg): Eurostar's
    // real booking_url, and a clearly-labelled web search for the rest.
    expect(links.length).toBe(3)
    const hrefs = [...links].map((a) => a.getAttribute('href'))
    expect(hrefs).toContain('https://eurostar.example/book')
    expect(hrefs.filter((h) => h && h.includes('google.com/search')).length).toBe(2)
    // a11y: the source link carries a visible keyboard-focus ring like its
    // sibling "View details" button.
    expect(links[0].className).toContain('focus-visible:ring')
  })
})

// --- Comprehensive route detail, Good-to-know & Google Maps link -----------
const ROUTE = {
  modes: ['mixed'],
  legs: [
    {
      from: 'Paris',
      to: 'Nice',
      options: [
        {
          mode: 'mixed',
          summary: 'Train + coach',
          duration: '7h',
          transfers: 1,
          operators: ['SNCF', 'FlixBus'],
          carbon_kg: 12,
          price: { amount: 60, currency: 'EUR', per: 'person', basis: 'estimate' },
          segments: [
            { mode: 'train', from: 'Paris', to: 'Marseille', operator: 'SNCF', duration: '3h' },
            { mode: 'bus', from: 'Marseille', to: 'Nice', operator: 'FlixBus', duration: '2h' },
          ],
          booking_url: null,
        },
        // malformed segments (object, not array) must not drop the option
        { mode: 'car', summary: 'Drive', duration: '9h', segments: {} },
      ],
    },
  ],
  notes: 'Book coach seats ahead in summer.',
}

describe('TransportSection — route steps, Good to know & Maps link', () => {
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

  it('shows the step-by-step route, Good-to-know caveats and a Maps link in the modal', () => {
    render(<TransportSection data={ROUTE} selections={{}} onSelect={() => {}} />)
    const btns = container.querySelectorAll('[data-tid="results.transport.option.details"]')
    act(() => btns[0].dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const text = dialogText()
    expect(text).toContain('howToGetThere.routeSteps') // Route heading
    expect(text).toContain('Paris → Marseille') // segment 1 hop
    expect(text).toContain('Marseille → Nice') // segment 2 hop
    expect(text).toContain('SNCF')
    expect(text).toContain('FlixBus')
    expect(text).toContain('howToGetThere.goodToKnow') // notes heading
    expect(text).toContain('Book coach seats ahead in summer.')
    // A Maps directions link is in the modal, pointing at google maps dir.
    const maps = [...document.body.querySelectorAll('[role="dialog"] a')]
      .find((a) => (a.getAttribute('href') || '').includes('google.com/maps/dir'))
    expect(maps).toBeTruthy()
    expect(maps.getAttribute('href')).toContain('origin=Paris')
    expect(maps.getAttribute('href')).toContain('destination=Nice')
    expect(maps.getAttribute('href')).toContain('waypoints=Marseille')
    // The sr-only hint is the shared "opens in a new tab" affordance, not a
    // second echo of the visible "Open in Maps" label (a11y).
    expect(maps.textContent).toContain('detailLinks.newTab')
    expect(maps.textContent.match(/howToGetThere\.openInMaps/g) || []).toHaveLength(1)
  })

  it('does not drop an option whose segments value is malformed', () => {
    render(<TransportSection data={ROUTE} selections={{}} onSelect={() => {}} />)
    // Both options render (route option + the car option with segments:{}).
    expect(container.querySelectorAll('[data-tid="results.transport.option.details"]').length).toBe(2)
    expect(container.textContent).toContain('Drive')
  })

  it('shows an Open-in-Maps link on every card with endpoints', () => {
    render(<TransportSection data={ROUTE} selections={{}} onSelect={() => {}} />)
    const maps = container.querySelectorAll('[data-tid="results.transport.option.maps"]')
    expect(maps.length).toBe(2) // both options; leg has from/to
    maps.forEach((a) => expect(a.getAttribute('href')).toContain('google.com/maps/dir'))
  })

  it('shows no Maps link when a leg has no endpoints and the option has no segments', () => {
    const NOENDS = {
      legs: [{ from: '', to: '', options: [{ mode: 'train', summary: 'Mystery train', duration: '1h' }] }],
    }
    render(<TransportSection data={NOENDS} selections={{}} onSelect={() => {}} />)
    expect(container.querySelectorAll('[data-tid="results.transport.option.maps"]').length).toBe(0)
    // and the modal shows none either
    const btn = container.querySelector('[data-tid="results.transport.option.details"]')
    act(() => btn.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const maps = [...document.body.querySelectorAll('[role="dialog"] a')]
      .find((a) => (a.getAttribute('href') || '').includes('google.com/maps/dir'))
    expect(maps).toBeFalsy()
  })

  it('builds the Maps link from the segments when the leg endpoints are blank', () => {
    const SEGENDS = {
      legs: [{
        from: '', to: '',
        options: [{
          mode: 'train',
          summary: 'Regional',
          segments: [
            { mode: 'train', from: 'Gare A', to: 'Gare Mid' },
            { mode: 'train', from: 'Gare Mid', to: 'Gare B' },
          ],
        }],
      }],
    }
    render(<TransportSection data={SEGENDS} selections={{}} onSelect={() => {}} />)
    const a = container.querySelector('[data-tid="results.transport.option.maps"]')
    expect(a).toBeTruthy()
    const href = a.getAttribute('href')
    expect(href).toContain('origin=Gare%20A') // first segment's from
    expect(href).toContain('destination=Gare%20B') // last segment's to
    expect(href).toContain('waypoints=Gare%20Mid') // the intermediate stop
  })

  it('uses driving mode for a car card link', () => {
    const CAR = { legs: [{ from: 'Lyon', to: 'Nice', options: [{ mode: 'car', summary: 'Drive', duration: '6h' }] }] }
    render(<TransportSection data={CAR} selections={{}} onSelect={() => {}} />)
    const a = container.querySelector('[data-tid="results.transport.option.maps"]')
    expect(a.getAttribute('href')).toContain('travelmode=driving')
  })

  it('route lines drop missing fields and skip a segment with no hop and no mode', () => {
    const PARTIAL = {
      legs: [{
        from: 'A', to: 'B',
        options: [{
          mode: 'mixed', summary: 'Mix',
          segments: [
            { mode: 'train', from: 'A', to: 'Mid' }, // no operator/duration → no trailing separators
            { operator: 'Ghost Co' }, // no hop and no mode → skipped entirely
          ],
        }],
      }],
    }
    render(<TransportSection data={PARTIAL} selections={{}} onSelect={() => {}} />)
    const btn = container.querySelector('[data-tid="results.transport.option.details"]')
    act(() => btn.dispatchEvent(new MouseEvent('click', { bubbles: true })))
    const text = dialogText()
    expect(text).toContain('A → Mid') // the real hop renders
    expect(text).not.toContain('Ghost Co') // the undescribable segment is dropped, not invented
    expect(text).not.toContain('→  ·') // no empty hop artifacts
    expect(text).not.toMatch(/·\s*·/) // no doubled separators from dropped blanks
  })
})
