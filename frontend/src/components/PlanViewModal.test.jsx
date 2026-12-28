// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('./alerts/WatchFareButton', () => ({ default: () => null }))
vi.mock('./alerts/WatchTripButton', () => ({ default: () => null }))
// The classic bell watch controls that replace the removed QuickWatch pill —
// mocked to a text marker so we can assert each section still mounts one.
vi.mock('./alerts/WatchHotelButton', () => ({ default: () => 'WATCH_HOTEL_MARKER' }))
vi.mock('./alerts/WatchActivityButton', () => ({ default: () => 'WATCH_ACTIVITY_MARKER' }))
vi.mock('./PlanExport', () => ({ default: () => null }))

import PlanViewModal from './PlanViewModal'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let container, root

const PLAN = {
  id: 3,
  name: 'Lisbon in spring',
  search_data: { origin: 'NYC', destination: 'Lisbon', departure_date: '2027-04-01', return_date: '2027-04-08' },
  selections: { hotel: { name: 'Casa Azul', price_per_night: 120 } },
}

async function render(el) {
  await act(async () => root.render(el))
}

beforeEach(() => {
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
})
afterEach(() => {
  act(() => root.unmount())
  container.remove()
})

const tid = (id) => document.body.querySelector(`[data-tid="${id}"]`)

describe('PlanViewModal', () => {
  it('as a modal (unchanged): the fixed overlay with the backdrop, the close buttons and Delete', async () => {
    const onClose = vi.fn()
    await render(<PlanViewModal plan={PLAN} token="tok" onClose={onClose} />)
    expect(document.body.querySelector('.fixed.inset-0')).not.toBeNull()
    expect(tid('plan.modal-close-x')).not.toBeNull()
    expect(tid('plan.modal-close')).not.toBeNull()
    expect(tid('plan.delete')).not.toBeNull()
    expect(tid('plan.name-input')).not.toBeNull()
    await act(async () => document.body.querySelector('.backdrop-blur-sm').click())
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('a plan shared to view only: no editing, sharing or deleting', async () => {
    await render(<PlanViewModal plan={{ ...PLAN, access: 'viewer' }} token="tok" onClose={() => {}} />)
    for (const id of ['plan.name-input', 'plan.save', 'plan.share', 'plan.delete']) expect(tid(id)).toBeNull()
    expect(document.body.textContent).toContain('Lisbon in spring')
  })

  it('an editor saves, but only the owner shares or deletes', async () => {
    await render(<PlanViewModal plan={{ ...PLAN, access: 'editor' }} token="tok" onClose={() => {}} />)
    expect(tid('plan.save')).not.toBeNull()
    expect(tid('plan.share')).toBeNull()
    expect(tid('plan.delete')).toBeNull()
  })

  it('says why a plan is too big to save', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ error_code: 'plan_too_large' }), { status: 422 })))
    await render(<PlanViewModal plan={PLAN} token="tok" onClose={() => {}} />)
    await act(async () => { tid('plan.save').click() })
    await act(async () => { await new Promise((r) => setTimeout(r, 0)) })
    vi.unstubAllGlobals()
    expect(document.body.textContent).toContain('too big to save')
  })

  it('inline: no dialog role, no backdrop, no close button; the plan body and Save stay', async () => {
    await render(<PlanViewModal plan={PLAN} token="tok" inline />)
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
    expect(document.body.querySelector('[aria-modal]')).toBeNull()
    expect(document.body.querySelector('.backdrop-blur-sm')).toBeNull()
    expect(tid('plan.modal-close-x')).toBeNull()
    expect(tid('plan.modal-close')).toBeNull()
    expect(document.body.querySelector('.fixed')).toBeNull()
    await act(async () => tid('plan.section-hotel').click())
    expect(document.body.textContent).toContain('Casa Azul')
    expect(tid('plan.save')).not.toBeNull()
  })

  it('inline: the trip screen owns the title and Delete', async () => {
    await render(<PlanViewModal plan={PLAN} token="tok" inline />)
    expect(tid('plan.name-input')).toBeNull()
    expect(tid('plan.delete')).toBeNull()
  })

  it('inline editing=false: read-only — no Remove, no Save, no name input', async () => {
    await render(<PlanViewModal plan={PLAN} token="tok" inline editing={false} />)
    await act(async () => tid('plan.section-hotel').click())
    expect(document.body.textContent).toContain('Casa Azul')
    expect(tid('plan.remove-hotel')).toBeNull()
    expect(tid('plan.save')).toBeNull()
    expect(tid('plan.name-input')).toBeNull()
  })

  it('inline editing=true: name input, Remove and Save, plus itinerary slot editors', async () => {
    const plan = {
      ...PLAN,
      selections: {
        hotel: { name: 'Casa Azul', price_per_night: 120 },
        itinerary_slots: [{ key: 'd1-morning', day_number: 1, time_of_day: 'morning', activity: 'Castle visit' }],
      },
    }
    await render(<PlanViewModal plan={plan} token="tok" inline editing />)
    expect(tid('plan.name-input')).not.toBeNull()
    await act(async () => tid('plan.section-hotel').click())
    expect(tid('plan.remove-hotel')).not.toBeNull()
    await act(async () => tid('plan.section-itinerary-slots').click())
    expect(tid('plan.edit-slot-activity')).not.toBeNull()
    expect(tid('plan.edit-slot-note')).not.toBeNull()
    expect(tid('plan.edit-slot-activity').value).toBe('Castle visit')
    expect(tid('plan.save')).not.toBeNull()
  })

  it('keeps a hotel and an activity watch control after the QuickWatch pill is removed', async () => {
    const plan = {
      ...PLAN,
      selections: {
        hotel: { name: 'Casa Azul', price_per_night: 120 },
        activities: [{ name: 'Tram 28 ride' }],
      },
    }
    await render(<PlanViewModal plan={plan} token="tok" inline />)
    await act(async () => tid('plan.section-hotel').click())
    await act(async () => tid('plan.section-activities').click())
    // The classic bell (mocked) renders in both sections — no orphaned card.
    expect(document.body.textContent).toContain('WATCH_HOTEL_MARKER')
    expect(document.body.textContent).toContain('WATCH_ACTIVITY_MARKER')
    // The removed one-tap pill leaves no trace.
    expect(document.body.querySelector('[data-tid="quick-watch"]')).toBeNull()
  })
})

describe('PlanViewModal tips and walking tours (regression: no t() shadow)', () => {
  // The tips and walking-tours sections used to name their .map() callback `t`,
  // shadowing the i18n `t` function; the delete button's aria-label={t('modal.delete')}
  // then called a tip/tour object as a function and crashed the whole overview.
  const plan = {
    ...PLAN,
    selections: {
      tips: [
        { title: 'Carry cash', body: 'Many places are cash-only.', severity: 'warning', source_url: 'https://ex.com/tip' },
        { title: 'Tap water is fine' },
      ],
      walking_tours: [
        { name: 'Alfama free tour', provider: 'GuruWalk', city: 'Lisbon', url: 'https://ex.com/tour' },
        { name: 'Baixa stroll' },
      ],
    },
  }

  it('renders tips and tours inline without throwing, with working delete labels', async () => {
    await render(<PlanViewModal plan={plan} token="tok" inline />)
    const tips = tid('plan.section-tips')
    if (tips) await act(async () => tips.click())
    const tours = tid('plan.section-walking-tours')
    if (tours) await act(async () => tours.click())
    expect(document.body.textContent).toContain('Carry cash')
    expect(document.body.textContent).toContain('Alfama free tour')
    // The delete buttons exist with a resolved aria-label — proof t() is the i18n fn, not a tip/tour.
    expect(tid('plan.remove-tips')).not.toBeNull()
    expect(tid('plan.remove-walking-tours')).not.toBeNull()
    expect(tid('plan.remove-tips').getAttribute('aria-label')).toBeTruthy()
  })
})

describe('PlanViewModal place facts', () => {
  it('shows a crawler fact with its source link and licence attribution', async () => {
    const plan = {
      ...PLAN,
      selections: {
        place_facts: [
          { id: 'c:3', place: 'Berlin', text: 'Berlin’s motto is “Berlin bleibt doch Berlin”.', origin: 'crawler', value_lang: 'de',
            citation: { name: 'Wikidata', url: 'https://www.wikidata.org/wiki/Q64#P1451', attribution: 'Wikidata (CC0 1.0)', licence_url: 'https://creativecommons.org/publicdomain/zero/1.0/' } },
          { id: 'a:1', text: 'Berlin has more bridges than Venice.', origin: 'ai', citation: null },
        ],
      },
    }
    await render(<PlanViewModal plan={plan} token="tok" inline />)
    const section = tid('plan.section-place_facts')
    if (section && !document.body.querySelector('[data-testid="selected-fact"]')) await act(async () => section.click())
    expect(document.body.querySelector('[data-testid="selected-fact"] [lang="de"]').textContent).toBe('Berlin bleibt doch Berlin')
    expect(document.body.querySelector('q')).toBeNull()
    const links = [...document.body.querySelectorAll('a')].map((a) => a.getAttribute('href'))
    expect(links).toContain('https://www.wikidata.org/wiki/Q64#P1451')
    expect(links).toContain('https://creativecommons.org/publicdomain/zero/1.0/')
    expect(document.body.textContent).toContain('Wikidata (CC0 1.0)')
    expect(document.body.textContent).not.toContain('AI-suggested')
  })
})

describe('PlanViewModal places to see', () => {
  const plan = {
    ...PLAN,
    selections: {
      places_to_see: [
        { name: 'Belém Tower', category: 'Landmark', neighbourhood: 'Belém', admission_fee_usd: 0, info_url: 'https://example.org/belem' },
        { name: 'Jerónimos Monastery', category: 'Landmark' },
      ],
    },
  }

  it('renders a Places to see section with each place and a details link', async () => {
    await render(<PlanViewModal plan={plan} token="tok" inline />)
    const section = tid('plan.section-places-to-see')
    expect(section).not.toBeNull()
    await act(async () => section.click())
    expect(document.body.textContent).toContain('Belém Tower')
    expect(document.body.textContent).toContain('Jerónimos Monastery')
    expect(tid('plan.place-info-link').getAttribute('href')).toBe('https://example.org/belem')
  })

  it('editing=true exposes a Remove button for places; editing=false hides it', async () => {
    await render(<PlanViewModal plan={plan} token="tok" inline editing />)
    await act(async () => tid('plan.section-places-to-see').click())
    expect(tid('plan.remove-places-to-see')).not.toBeNull()
  })

  it('read-only (editing=false) shows no Remove button for places', async () => {
    await render(<PlanViewModal plan={plan} token="tok" inline editing={false} />)
    await act(async () => tid('plan.section-places-to-see').click())
    expect(tid('plan.remove-places-to-see')).toBeNull()
  })
})
