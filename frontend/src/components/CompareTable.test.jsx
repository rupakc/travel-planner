// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import CompareTable, { madeOf } from './CompareTable'

vi.mock('../utils/analytics', () => ({ track: vi.fn() }))
import { track } from '../utils/analytics'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const summary = (over = {}) => ({
  destination: 'Tokyo', label: 'Tokyo',
  flight: { price_usd: 900, stops: 1, duration_minutes: 840, airline: 'ANA', source: 'estimate' },
  hotel: { typical_nightly_usd: 120, cheapest_good_nightly_usd: 80, count: 5 },
  weather: { avg_high_c: 20, avg_low_c: 12, poor_days: 2, total_days: 7, source: 'climate-table' },
  visa: { visa_type: 'Visa-free', max_stay_days: 90, fee_usd: 0, processing_time: null, verified: true },
  ease: { total: 85, grade: 'green', safety: 18, english: 10, infrastructure: 18, visa_ease: 20 },
  daily_cost_usd: 150,
  estimate: { total_usd: 2200, partial: true, budget_status: 'under' },
  missing: [],
  ...over,
})

describe('CompareTable', () => {
  let container, root
  const render = (columns, props = {}) => act(() => root.render(
    <CompareTable columns={columns} onPlan={() => {}} onRetry={() => {}} {...props} />,
  ))
  const table = () => container.querySelector('table')

  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
    vi.clearAllMocks()
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
  })

  it('renders one column per destination with labels', () => {
    render([
      { destination: 'Tokyo', status: 'done', summary: summary() },
      { destination: 'Paris', status: 'done', summary: summary({ label: 'Paris', visa: { visa_type: 'Schengen', verified: false } , weather: { avg_high_c: 18, avg_low_c: 9, poor_days: 1, total_days: 7, source: 'open-meteo' } }) },
    ])
    expect(table().querySelectorAll('thead th')).toHaveLength(3)
    const text = table().textContent
    expect(text).toContain('Tokyo')
    expect(text).toContain('Paris')
    expect(text).toContain('estimate')
    expect(text).toContain('Verified')
    expect(text).toContain('AI — check official site')
    expect(text).toContain('climate estimate')
    expect(text).toContain('partial')
    expect(text).toContain('Under budget')
    expect(text).toContain('2 of 7 days poor')
  })

  it('keeps the short pill and says in a sentence that the verdict is by this estimate', () => {
    const badges = () => [...table().querySelectorAll('span')].map((el) => el.textContent)
    const basis = () => container.querySelector('table [data-testid="compare-verdict-basis"]')
    render([{ destination: 'A', status: 'done', summary: summary({ estimate: { total_usd: 2200, partial: false, budget_status: 'under' } }) }])
    // The total is a reference daily spend plus (here) an AI-written fare: the pill alone claimed too much
    expect(badges()).toContain('Under budget')
    expect(basis().textContent).toBe('Budget compared by this estimate, not a fact.')
    render([{ destination: 'A', status: 'done', summary: summary({ estimate: { total_usd: 2200, partial: false, budget_status: 'over' } }) }])
    expect(badges()).toContain('Over budget')
    expect(basis().textContent).toBe('Budget compared by this estimate, not a fact.')
    // no verdict, no sentence
    render([{ destination: 'A', status: 'done', summary: summary({ estimate: { total_usd: 2200, partial: true, budget_status: null } }) }])
    expect(basis()).toBeNull()
  })

  it('shows the amount the budget was compared with: the whole party\'s', () => {
    const basis = () => container.querySelector('table [data-testid="compare-verdict-basis"]')
    render([{ destination: 'A', status: 'done', summary: summary({ estimate: { total_usd: 2200, partial: false, budget_status: 'over', travelers: 2, party_total_usd: 4400 } }) }])
    // $2,200 a head looked "under" a $3,000 budget; the budget is for both travellers
    expect(basis().textContent).toBe('Budget compared by this estimate, not a fact. About $4,400 for all 2 travellers.')
    // One traveller: the per-person figure already is the party's
    render([{ destination: 'A', status: 'done', summary: summary({ estimate: { total_usd: 2200, partial: false, budget_status: 'under', travelers: 1, party_total_usd: 2200 } }) }])
    expect(basis().textContent).toBe('Budget compared by this estimate, not a fact.')
  })

  it('ends the party sentence with the language\'s own punctuation, not an appended "."', async () => {
    const i18n = (await import('../i18n')).default
    const text = (lng) => i18n.t('misc:compare.byEstimateParty', { lng, count: 2, amount: '$4,400' })
    await Promise.all(['hi', 'zh', 'bn'].map((lng) => i18n.loadLanguages(lng)))
    expect(text('hi').endsWith('।')).toBe(true)
    expect(text('bn').endsWith('।')).toBe(true)
    expect(text('zh').endsWith('。')).toBe(true)
    expect(text('en').endsWith('travellers.')).toBe(true)
  })

  it('says per column what the cost adds up, and never "daily spend" where there is none', () => {
    const made = () => container.querySelector('table [data-testid="compare-made-of"]')
    const est = (o) => summary({ estimate: { total_usd: 1000, partial: false, budget_status: null, ...o } })
    // inside our daily-spend table: flight + daily (stay included)
    render([{ destination: 'A', status: 'done', summary: est({ flight_usd: 600, daily_usd: 700, stay_usd: 385, included_in_daily: true }) }])
    expect(made().textContent).toBe('Adds the flight price shown below and our reference daily spend (stay included) for each day.')
    // outside it: flight + the hotel agent's rate, with no food or transport. The old note still said "daily spend (stay included)"
    render([{ destination: 'A', status: 'done', summary: est({ flight_usd: 600, daily_usd: null, stay_usd: 385, included_in_daily: false, partial: true }) }])
    expect(made().textContent).toBe('Adds the flight price shown below and a typical hotel rate for the stay. Food, local transport and activities are not in it.')
    expect(made().textContent).not.toContain('daily spend')
    // no flight price
    render([{ destination: 'A', status: 'done', summary: est({ flight_usd: null, daily_usd: 700, included_in_daily: true, partial: true }) }])
    expect(made().textContent).toContain('No flight price was found, so the flight is not in it.')
    render([{ destination: 'A', status: 'done', summary: est({ flight_usd: null, daily_usd: null, stay_usd: 385, included_in_daily: false, partial: true }) }])
    expect(made().textContent).toContain('A typical hotel rate for the stay only.')
    render([{ destination: 'A', status: 'done', summary: est({ flight_usd: 600, daily_usd: null, stay_usd: null, included_in_daily: false, partial: true }) }])
    expect(made().textContent).toBe('The flight price shown below only. No stay or daily costs are in it.')
    // a summary that does not say (not from this API): nothing is claimed
    render([{ destination: 'A', status: 'done', summary: est({}) }])
    expect(made()).toBeNull()
    // the server prefers a live fare to an AI-written one, so "the cheapest flight found" was not literal
    render([{ destination: 'A', status: 'done', summary: est({ flight_usd: 600, daily_usd: 700, included_in_daily: true }) }])
    expect(made().textContent).not.toContain('cheapest')
  })

  it('madeOf picks the sentence from what the server summed', () => {
    expect(madeOf({ flight_usd: 1, included_in_daily: true })).toBe('flightDaily')
    expect(madeOf({ flight_usd: null, included_in_daily: true })).toBe('daily')
    expect(madeOf({ flight_usd: 1, stay_usd: 2, included_in_daily: false })).toBe('flightStay')
    expect(madeOf({ flight_usd: 1, stay_usd: null, included_in_daily: false })).toBe('flight')
    expect(madeOf({ flight_usd: null, stay_usd: 2, included_in_daily: false })).toBe('stay')
    expect(madeOf({ flight_usd: null, stay_usd: null, included_in_daily: false })).toBeNull()
    expect(madeOf({})).toBeNull()
    expect(madeOf(null)).toBeNull()
  })

  it('madeOf uses the ground transport driver when flights are deselected', () => {
    expect(madeOf({ transport_usd: 1, included_in_daily: true })).toBe('transportDaily')
    expect(madeOf({ transport_usd: 1, stay_usd: 2, included_in_daily: false })).toBe('transportStay')
    expect(madeOf({ transport_usd: 1, stay_usd: null, included_in_daily: false })).toBe('transport')
    // A flight, when present, still leads over any transport figure
    expect(madeOf({ flight_usd: 1, transport_usd: 9, included_in_daily: true })).toBe('flightDaily')
  })

  it('shows exactly one getting-there row: transport (not flight) when flights are deselected', () => {
    const ground = summary({
      flight: null,
      transport: { mode: 'train', price_usd: 60, duration_minutes: 180, per_person_usd: 120, basis: 'estimate', currency: 'USD' },
      estimate: { total_usd: 1000, transport_usd: 120, flight_usd: null, partial: false, budget_status: 'under', included_in_daily: true },
    })
    render([{ destination: 'Interlaken', status: 'done', summary: ground }])
    const rows = () => [...table().querySelectorAll('tbody tr')]
    const transportRow = rows().find((r) => r.textContent.includes('Cheapest transport / person'))
    expect(transportRow).toBeTruthy()
    expect(transportRow.textContent).toContain('Train')
    expect(transportRow.textContent).toContain('each way')
    // ground-only mode drops the inactive flight row entirely — no empty row
    expect(rows().find((r) => r.textContent.includes('Cheapest flight / person'))).toBeFalsy()
  })

  it('shows the flight row and NO empty transport row on a normal flights comparison', () => {
    // The dominant case must stay byte-identical to pre-transport: a flight row,
    // and no "Cheapest transport / person" row at all (not even an empty one).
    render([{ destination: 'Tokyo', status: 'done', summary: summary() }])
    const rows = [...table().querySelectorAll('tbody tr')]
    expect(rows.find((r) => r.textContent.includes('Cheapest flight / person'))).toBeTruthy()
    expect(rows.find((r) => r.textContent.includes('Cheapest transport / person'))).toBeFalsy()
  })

  it('the note under the table makes no claim about what a column adds up', () => {
    render([{ destination: 'A', status: 'done', summary: summary() }])
    const note = container.querySelector('[data-testid="compare-estimate-note"]').textContent
    expect(note).toContain('each column says what it adds up')
    expect(note).not.toContain('daily spend')
    expect(note).toContain('not a quote')
    expect(note).toContain('for all travellers')
  })

  it('shows climate estimate only for non open-meteo weather', () => {
    render([{ destination: 'A', status: 'done', summary: summary({ weather: { avg_high_c: 1, avg_low_c: 0, poor_days: 0, total_days: 3, source: 'open-meteo' } }) }])
    expect(table().textContent).not.toContain('climate estimate')
  })

  it('null-safe weather temperatures', () => {
    const w = (over) => ({ avg_high_c: null, avg_low_c: null, poor_days: 1, total_days: 7, source: 'open-meteo', ...over })
    render([{ destination: 'A', status: 'done', summary: summary({ weather: w() }) }])
    const row = () => [...table().querySelectorAll('tbody tr')].find((r) => r.textContent.includes('Weather')).textContent
    expect(row()).not.toContain('0°')
    expect(row()).not.toContain('NaN')
    expect(row()).toContain('—')
    expect(row()).toContain('1 of 7 days poor')
    render([{ destination: 'A', status: 'done', summary: summary({ weather: w({ avg_high_c: 21.4 }) }) }])
    expect(row()).toContain('21°')
    expect(row()).toContain('—')
    expect(row()).not.toContain('NaN')
  })

  it('flight estimate badge appears in the flight row only when source is estimate', () => {
    render([{ destination: 'A', status: 'done', summary: summary({ weather: { avg_high_c: 1, avg_low_c: 0, poor_days: 0, total_days: 3, source: 'open-meteo' }, estimate: { total_usd: 1 }, flight: { price_usd: 900, stops: 0, duration_minutes: 60, airline: 'X', source: 'estimate' } }) }])
    const rowText = (label) => [...table().querySelectorAll('tbody tr')].find((r) => r.textContent.includes(label)).textContent
    expect(rowText('Cheapest flight')).toContain('estimate')
    expect(rowText('Weather')).not.toContain('estimate')
    expect(rowText('Hotel')).not.toContain('estimate')
  })

  it('stacked cards render labels, Best, Retry and Plan callbacks', () => {
    const onPlan = vi.fn()
    const onRetry = vi.fn()
    render([
      { destination: 'A', status: 'done', summary: summary({ estimate: { total_usd: 3000 } }) },
      { destination: 'B', status: 'done', summary: summary({ estimate: { total_usd: 2000 } }) },
      { destination: 'C', status: 'error' },
    ], { onPlan, onRetry })
    const cards = container.querySelectorAll('.md\\:hidden > div')
    expect(cards).toHaveLength(3)
    expect(cards[0].textContent).toContain('Est. trip cost / person')
    const estRow = (card) => [...card.children].find((r) => r.textContent.includes('Est. trip cost')).textContent
    expect(estRow(cards[0])).not.toContain('Best')
    expect(estRow(cards[1])).toContain('Best')
    act(() => [...cards[1].querySelectorAll('button')].find((b) => b.textContent === 'Plan this trip').click())
    expect(onPlan).toHaveBeenCalledWith(1)
    act(() => [...cards[2].querySelectorAll('button')].find((b) => b.textContent === 'Retry').click())
    expect(onRetry).toHaveBeenCalledWith(2)
  })

  it('shows dashes for null data and no Best with a single column', () => {
    render([{ destination: 'X', status: 'done', summary: summary({ flight: null, hotel: null, weather: null, visa: null, ease: null, daily_cost_usd: null }) }])
    expect(table().textContent).toContain('—')
    expect(table().textContent).not.toContain('Best')
  })

  it('marks Best on the cheaper column only', () => {
    render([
      { destination: 'A', status: 'done', summary: summary({ estimate: { total_usd: 3000 } }) },
      { destination: 'B', status: 'done', summary: summary({ estimate: { total_usd: 2000 } }) },
    ])
    const row = [...table().querySelectorAll('tbody tr')].find((r) => r.textContent.includes('Est. trip cost'))
    const cells = row.querySelectorAll('td')
    expect(cells[0].textContent).not.toContain('Best')
    expect(cells[1].textContent).toContain('Best')
  })

  it('renders loading skeleton and error with Retry', () => {
    const onRetry = vi.fn()
    render([
      { destination: 'A', status: 'loading' },
      { destination: 'B', status: 'error', error: 'boom' },
    ], { onRetry })
    expect(table().querySelectorAll('[data-testid="compare-skeleton"]').length).toBeGreaterThan(0)
    expect(table().textContent).toContain('Couldn')
    const retry = [...table().querySelectorAll('button')].find((b) => b.textContent === 'Retry')
    act(() => retry.click())
    expect(onRetry).toHaveBeenCalledWith(1)
  })

  it('Plan this trip calls onPlan with the column index and tracks', () => {
    const onPlan = vi.fn()
    render([
      { destination: 'A', status: 'done', summary: summary() },
      { destination: 'B', status: 'done', summary: summary() },
    ], { onPlan })
    const buttons = [...table().querySelectorAll('button')].filter((b) => b.textContent === 'Plan this trip')
    expect(buttons).toHaveLength(2)
    act(() => buttons[1].click())
    expect(onPlan).toHaveBeenCalledWith(1)
    expect(track).toHaveBeenCalledWith('compare_plan_clicked', 'search', { position: 1 })
  })

  it('colours the Travel Ease grade from the backend green/amber/red value', () => {
    const easeCell = (grade) => {
      render([{ destination: 'A', status: 'done', summary: summary({ ease: { total: 50, grade, safety: 10, english: 10 } }) }])
      return [...table().querySelectorAll('tbody tr')].find((r) => r.textContent.includes('Travel Ease')).querySelector('td')
    }
    expect(easeCell('green').innerHTML).toContain('emerald')
    expect(easeCell('green').textContent).toContain('Easy')
    expect(easeCell('amber').innerHTML).toContain('amber')
    expect(easeCell('amber').textContent).toContain('Moderate')
    expect(easeCell('red').innerHTML).toContain('red')
    expect(easeCell('red').textContent).toContain('Hard')
    for (const g of ['green', 'amber', 'red']) expect(easeCell(g).textContent).not.toContain(g)
    expect(easeCell('weird').textContent).toBe('50/100')
  })

  it('labels per-person cost rows', () => {
    render([{ destination: 'A', status: 'done', summary: summary() }])
    const labels = [...table().querySelectorAll('tbody th')].map((th) => th.textContent)
    expect(labels).toContain('Est. trip cost / person')
    expect(labels).toContain('Cheapest flight / person')
    expect(labels).toContain('Typical daily spend / person (incl. stay)')
    expect(labels).toContain('Hotel / night (per room)')
  })

  it('shows the stored failure reason under Couldn\'t load', () => {
    render([{ destination: 'A', status: 'error', error: 'Please check the trip details' }, { destination: 'B', status: 'error', error: { detail: 'obj' } }])
    const heads = table().querySelectorAll('thead th')
    expect(heads[1].textContent).toContain('Please check the trip details')
    expect(heads[2].textContent).not.toContain('[object Object]')
    expect(heads[2].textContent).toContain('Couldn')
  })

  it('also renders stacked cards for mobile', () => {
    render([{ destination: 'A', status: 'done', summary: summary() }])
    expect(container.querySelector('.md\\:hidden')).not.toBeNull()
  })
})
