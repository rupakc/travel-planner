// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import '../i18n'
import WithinBudget from './WithinBudget'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

let container, root
beforeEach(() => {
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})
const cleanup = () => {
  act(() => root.unmount())
  container.remove()
}
afterEach(cleanup)
const note = () => container.querySelector('[role="status"]')
const button = (name) => [...container.querySelectorAll('button')].find((b) => b.textContent === name)
const click = (name) => act(() => button(name).click())

// 2 travellers, 7 nights, one room, $1,500 for everything
const SEARCH = { departure_date: '2027-04-01', return_date: '2027-04-08', num_travelers: 2, budget_usd: 1500 }
const hotel = (name, nightly) => ({ name, price_per_night_usd: nightly })
const HOTELS = { results: [hotel('Grand', 600), hotel('Inn', 100), hotel('Palace', 900), { name: 'Mystery' }] }

const List = ({ data }) => <ul>{data.results.map((h) => <li key={h.name}>{h.name}</li>)}</ul>
const names = () => [...container.querySelectorAll('li')].map((li) => li.textContent)
const show = (props) => act(() => root.render(
  <WithinBudget section="hotels" data={HOTELS} searchData={SEARCH} selections={{}} {...props}>
    {(data) => <List data={data} />}
  </WithinBudget>,
))

describe('WithinBudget', () => {
  it('hides what costs more than the whole budget and says so in one sentence', () => {
    show()
    expect(names()).toEqual(['Inn', 'Mystery'])
    expect(note().textContent).toContain(
      '2 hotels cost more for the whole stay than your whole trip budget of $1,500 and are hidden.')
  })

  it('shows them, and hides them again, on a plain text button', () => {
    show()
    click('Show them')
    expect(names()).toEqual(['Grand', 'Inn', 'Palace', 'Mystery'])
    expect(note().textContent).toContain(
      '2 hotels in this list cost more for the whole stay than your whole trip budget of $1,500.')
    click('Hide them')
    expect(names()).toEqual(['Inn', 'Mystery'])
  })

  it('uses the singular for one', () => {
    show({ data: { results: [hotel('Grand', 600), hotel('Inn', 100)] } })
    expect(note().textContent).toContain('1 hotel costs more for the whole stay')
  })

  it('never hides what is in My Plan', () => {
    show({ selections: { hotel: { name: 'Grand' } } })
    expect(names()).toEqual(['Grand', 'Inn', 'Mystery'])
    expect(note().textContent).toContain('1 hotel costs more')
  })

  it('says that nothing fits and keeps the cheapest three', () => {
    show({ data: { results: [hotel('Palace', 900), hotel('Grand', 600), hotel('Ritz', 700), hotel('Tower', 650)] } })
    expect(names()).toEqual(['Grand', 'Ritz', 'Tower'])
    expect(note().textContent).toContain(
      'Nothing found here fits your whole trip budget of $1,500. These are the cheapest options.')
    click('Show all')
    expect(names()).toEqual(['Palace', 'Grand', 'Ritz', 'Tower'])
    expect(note().textContent).toContain('Nothing found here fits your whole trip budget of $1,500.')
    expect(note().textContent).not.toContain('cheapest')
  })

  it('offers no button when nothing fits and everything is already shown', () => {
    show({ data: { results: [hotel('Palace', 900), hotel('Grand', 600)] } })
    expect(names()).toEqual(['Palace', 'Grand'])
    expect(note().textContent).toContain('Nothing found here fits')
    expect(container.querySelector('button')).toBeNull()
  })

  it('adds no sentence and hides nothing without a budget', () => {
    show({ searchData: { ...SEARCH, budget_usd: null } })
    expect(names()).toEqual(['Grand', 'Inn', 'Palace', 'Mystery'])
    expect(note()).toBeNull()
  })

  it('adds no sentence when everything fits, or for a section that is not a priced list', () => {
    show({ data: { results: [hotel('Inn', 100)] } })
    expect(note()).toBeNull()
    show({ section: 'tips' })
    expect(names()).toHaveLength(4)
    expect(note()).toBeNull()
  })

  it('acts on the verdict the server sent', () => {
    // The server judged this cheap-looking hotel over (it knows the nights of this city)
    show({ data: { results: [{ ...hotel('Inn', 100), budget_fit: 'over', budget_fit_cost: 9000 }, hotel('Hut', 50)] } })
    expect(names()).toEqual(['Hut'])
  })

  it('adds no badge, chip or pill: only a sentence and a text button', () => {
    show()
    expect(note().tagName).toBe('P')
    expect(note().className).not.toMatch(/rounded-full|border|bg-/)
    expect(container.querySelectorAll('[class*="rounded-full"]')).toHaveLength(0)
  })

  it('has every sentence in every language', async () => {
    const { default: i18n } = await import('../i18n')
    for (const lang of ['es', 'de', 'fr', 'hi', 'zh', 'bn']) {
      const cat = (await import(`../i18n/locales/${lang}/results.json`)).default
      for (const section of ['flights', 'hotels', 'activities', 'places_to_see', 'events']) {
        for (const group of ['hidden', 'shown']) {
          const text = cat.budgetFit[group][`${section}_other`]
          expect(text, `${lang} ${group} ${section}`).toContain('{{count}}')
          expect(text).toContain('{{budget}}')
        }
      }
    }
    expect(i18n.t('results:budgetFit.showThem')).toBe('Show them')
  })
})
