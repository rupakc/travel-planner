// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from 'i18next'
import '../i18n'
import TripTrustSummary from './TripTrustSummary'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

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
      hotel: { name: 'H', verification: { status: 'verified', verifiers: [] } },
      activities: [{ name: 'A', verification: { status: 'verified', verifiers: [] } }, { name: 'B' }],
    }
    const sections = { visa: { verification: { authority: 'official' } }, emergency_card: { verification: { authority: 'official' } } }
    render(<TripTrustSummary selections={selections} sections={sections} />)
    expect(panel()).not.toBeNull()
    const txt = panel().textContent
    // confirmed = live flight + verified hotel + verified activity = 3 of 5 total
    expect(txt).toContain('3 of 5 selected items independently confirmed')
    expect(txt).toContain('official sources')
    // estimates = 1 flight w/o live fare + 1 hotel + 2 activities = 4
    expect(txt).toMatch(/4 prices are estimates/)
    // one live price
    expect(txt).toMatch(/1 live price/)
  })

  it('omits the guidance note in plain (print) mode', () => {
    const selections = { activities: [{ name: 'A', verification: { status: 'verified', verifiers: [] } }] }
    render(<TripTrustSummary selections={selections} plain />)
    const note = i18n.t('plan:trust.note')
    expect(panel().textContent).not.toContain(note)
  })
})
