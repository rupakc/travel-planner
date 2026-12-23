// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from 'i18next'
import '../i18n'
import TripTrustSummary from './TripTrustSummary'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const TWO_SITES = { status: 'verified', verifiers: [{ id: 'link', status: 'pass' }, { id: 'web_search', status: 'pass' }] }
const OFFICIAL = { verification: { authority: 'official', rules: 2 } }

describe('TripTrustSummary', () => {
  let container, root
  const render = (ui) => act(() => root.render(ui))
  const panel = () => container.querySelector('[data-tid="plan.trust"]')

  beforeEach(async () => {
    await i18n.changeLanguage('en')
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
  })

  it('renders nothing when no verifiable items are selected', () => {
    render(<TripTrustSummary selections={{}} />)
    expect(container.innerHTML).toBe('')
    render(<TripTrustSummary selections={{ sim: { provider: 'X' }, tips: [{ title: 'a' }] }} />)
    expect(container.innerHTML).toBe('')
  })

  it('summarises confirmed count, estimates and official facts', () => {
    const selections = {
      flights: [{ live_fare: true }, {}],
      hotel: { name: 'H', verification: TWO_SITES },
      activities: [{ name: 'A', verification: TWO_SITES }, { name: 'B' }],
    }
    const sections = { visa: OFFICIAL, emergency_card: OFFICIAL }
    render(<TripTrustSummary selections={selections} sections={sections} />)
    expect(panel()).not.toBeNull()
    const txt = panel().textContent
    // confirmed = verified hotel + verified activity; the live fare has its own line
    expect(txt).toContain('2 of 5 selected items independently confirmed')
    expect(txt).toContain('official sources')
    // estimates = 1 flight w/o live fare + 1 hotel + 2 activities = 4
    expect(txt).toMatch(/4 prices are estimates/)
    // one live price
    expect(txt).toMatch(/1 live price/)
  })

  it('claims official visa and emergency info only when both are official', () => {
    const selections = { activities: [{ name: 'A' }] }
    for (const sections of [{ forex: OFFICIAL }, { visa: OFFICIAL }, { emergency_card: OFFICIAL, forex: OFFICIAL }]) {
      render(<TripTrustSummary selections={selections} sections={sections} />)
      expect(panel().textContent).not.toContain('official sources')
    }
  })

  it('omits the guidance note in plain (print) mode', () => {
    const selections = { activities: [{ name: 'A', verification: TWO_SITES }] }
    render(<TripTrustSummary selections={selections} plain />)
    const note = i18n.t('plan:trust.note')
    expect(panel().textContent).not.toContain(note)
  })
})
