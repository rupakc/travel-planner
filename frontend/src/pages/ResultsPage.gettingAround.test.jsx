// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { GettingAroundSection, RentalCarsSubsection, AirportTransfersSubsection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const rentalCars = {
  available: true,
  items: [
    {
      name: 'Hertz',
      location: 'Arrivals, Terminal 1',
      price_info: 'from ≈$45/day (typical)',
      requirements: 'IDP + home licence; min age 21',
      booking_url: null,
      tips: 'Book online in advance.',
    },
  ],
  notes: 'Drives on the right; motorway tolls common.',
}

const airportTransfers = [
  {
    airport: 'CDG',
    airport_name: 'Paris Charles de Gaulle',
    options: [
      {
        mode: 'train',
        name: 'RER B',
        duration: '≈35 min',
        price_info: '≈€11.80 (typical)',
        frequency: 'every 10–15 min',
        hours: '05:00–23:50',
        how_to: "Follow the 'Paris by train' signs.",
        booking_url: null,
      },
    ],
    notes: 'The same options run city → airport in reverse.',
  },
]

describe('GettingAround v2 subsections', () => {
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

  it('renders rental cars with location, price, requirements and driving notes', () => {
    act(() => root.render(<RentalCarsSubsection rentalCars={rentalCars} />))
    const txt = container.textContent
    expect(txt).toContain('Hertz')
    expect(txt).toContain('Arrivals, Terminal 1')
    expect(txt).toContain('from ≈$45/day (typical)')
    expect(txt).toContain('IDP + home licence; min age 21')
    expect(txt).toContain('Drives on the right')
  })

  it('shows no booking link when booking_url is null (never invented)', () => {
    act(() => root.render(<RentalCarsSubsection rentalCars={rentalCars} />))
    expect(container.querySelector('a[href]')).toBeNull()
  })

  it('renders a real enriched booking link when present', () => {
    const rc = { ...rentalCars, items: [{ ...rentalCars.items[0], booking_url: 'https://www.hertz.com/' }] }
    act(() => root.render(<RentalCarsSubsection rentalCars={rc} />))
    const a = container.querySelector('a[href="https://www.hertz.com/"]')
    expect(a).not.toBeNull()
    expect(a.getAttribute('rel')).toContain('noopener')
  })

  it('flags impractical rental without inventing providers', () => {
    act(() => root.render(<RentalCarsSubsection rentalCars={{ available: false, items: [], notes: 'Great transit; skip a car.' }} />))
    expect(container.textContent).toContain('not recommended')
    expect(container.textContent).toContain('Great transit; skip a car.')
  })

  it('renders airport transfers grouped per airport with the reverse-direction note', () => {
    act(() => root.render(<AirportTransfersSubsection transfers={airportTransfers} />))
    const txt = container.textContent
    expect(txt).toContain('CDG')
    expect(txt).toContain('Paris Charles de Gaulle')
    expect(txt).toContain('RER B')
    expect(txt).toContain('≈35 min')
    expect(txt).toContain('every 10–15 min')
    expect(txt).toContain('city → airport in reverse')
  })

  it('renders one block per airport for multi-airport trips', () => {
    const multi = [
      airportTransfers[0],
      { airport: 'NRT', airport_name: 'Tokyo Narita', options: [{ mode: 'train', name: "N'EX", duration: '≈60 min', booking_url: null }], notes: 'Runs in reverse.' },
    ]
    act(() => root.render(<AirportTransfersSubsection transfers={multi} />))
    const blocks = container.querySelectorAll('[data-tid="results.transport.airport-transfers"] > div')
    expect(blocks.length).toBe(2)
  })

  it('hides both subsections when absent (empty/old backend)', () => {
    act(() => root.render(<RentalCarsSubsection rentalCars={undefined} />))
    expect(container.textContent).toBe('')
    act(() => root.render(<AirportTransfersSubsection transfers={undefined} />))
    expect(container.textContent).toBe('')
  })

  it('hides airport transfers when an entry has no options', () => {
    act(() => root.render(<AirportTransfersSubsection transfers={[{ airport: 'CDG', options: [] }]} />))
    expect(container.textContent).toBe('')
  })

  it('is mobile-first: cards wrap text and never force an overflowing grid', () => {
    act(() => root.render(<RentalCarsSubsection rentalCars={rentalCars} />))
    const grid = container.querySelector('.grid')
    expect(grid.className).toContain('grid-cols-1')
    expect(grid.className).toContain('md:grid-cols-2')
    // every text paragraph wraps rather than forcing width
    for (const p of container.querySelectorAll('p')) {
      expect(p.classList.contains('whitespace-nowrap')).toBe(false)
    }
    // long value lines are allowed to break
    expect([...container.querySelectorAll('p')].some(p => p.classList.contains('break-words'))).toBe(true)
  })

  it('integrates both subsections into the full GettingAroundSection', () => {
    const data = {
      options: [{ name: 'Metro', type: 'metro', scope: 'intra_city' }],
      rental_cars: rentalCars,
      airport_transfers: airportTransfers,
    }
    act(() => root.render(<GettingAroundSection data={data} selections={{}} onSelect={() => {}} />))
    const txt = container.textContent
    expect(txt).toContain('Hertz')
    expect(txt).toContain('RER B')
  })
})
