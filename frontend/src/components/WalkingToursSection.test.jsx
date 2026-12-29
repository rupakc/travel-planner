// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import WalkingToursSection, { WalkingTourPlanRow } from './WalkingToursSection'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const tour = (over = {}) => ({
  id: 'guruwalk-barcelona-0',
  name: 'Free Tour of the Old Town',
  provider: 'GuruWalk',
  provider_key: 'guruwalk',
  url: 'https://www.guruwalk.com/walks/564-free-tour',
  image_url: 'https://media.guruwalk.com/a.jpg',
  description: 'desc',
  rating: 4.9,
  review_count: 1234,
  duration: '2h 30m',
  price_note: 'Free · tip-based',
  city: 'Barcelona',
  reason: null,
  top_pick: false,
  ...over,
})

describe('WalkingToursSection', () => {
  let container, root
  const render = (props) => act(() => root.render(
    <WalkingToursSection selections={{}} onSelect={() => {}} {...props} />,
  ))

  beforeEach(() => {
    container = document.createElement('div')
    document.body.appendChild(container)
    root = createRoot(container)
  })
  afterEach(() => {
    act(() => root.unmount())
    container.remove()
    vi.restoreAllMocks()
  })

  it('renders a card per tour linking to the original page', () => {
    const t = tour()
    render({ data: { results: [t], sources: [] } })
    const name = [...document.body.querySelectorAll('a')].find(a => a.textContent === t.name)
    const view = [...document.body.querySelectorAll('a')].find(a => a.textContent.includes('View on GuruWalk'))
    for (const a of [name, view]) {
      expect(a.getAttribute('href')).toBe(t.url)
      expect(a.getAttribute('target')).toBe('_blank')
      expect(a.getAttribute('rel')).toContain('noopener')
      expect(a.getAttribute('rel')).toContain('noreferrer')
    }
    expect(document.body.textContent).toContain('(1,234 reviews)')
    expect(document.body.textContent).toContain('2h 30m')
    expect(document.body.textContent).toContain('Free · tip-based')
    const img = document.body.querySelector('img')
    expect(img.getAttribute('referrerpolicy')).toBe('no-referrer')
  })

  it('walking tours card never renders unsafe links', () => {
    render({ data: { results: [tour({ url: 'javascript:alert(1)', image_url: 'javascript:x' })], sources: [{ provider: 'GuruWalk', provider_key: 'guruwalk', city: 'B', url: '', count: 3, status: 'ok' }] } })
    expect(document.body.querySelector('a[href^="javascript"]')).toBeNull()
    expect(document.body.querySelectorAll('a').length).toBe(0)
    expect(document.body.querySelector('img')).toBeNull()
    expect(document.body.textContent).toContain('Free Tour of the Old Town')
    expect(document.body.textContent).toContain('GuruWalk (3)')
  })

  it('shows top picks first and their reasons', () => {
    const results = [
      tour({ name: 'Plain', url: 'https://www.guruwalk.com/a' }),
      tour({ name: 'Star', url: 'https://www.guruwalk.com/b', top_pick: true, reason: 'Matches your history interest' }),
    ]
    const copy = JSON.parse(JSON.stringify(results))
    render({ data: { results, sources: [] } })
    const names = [...document.body.querySelectorAll('h3')].map(h => h.textContent)
    expect(names).toEqual(['Star', 'Plain'])
    expect(document.body.textContent).toContain('Top pick')
    const reason = document.body.querySelector('p.italic')
    expect(reason.textContent).toContain('Matches your history interest')
    expect(results).toEqual(copy)
  })

  it('shows city chips only for multi-city results', () => {
    render({ data: { results: [tour(), tour({ url: 'https://www.guruwalk.com/z' })], sources: [] } })
    expect(document.body.querySelector('[data-testid="city-chip"]')).toBeNull()
    render({ data: { results: [tour(), tour({ url: 'https://www.guruwalk.com/z', city: 'Madrid' })], sources: [] } })
    expect(document.body.querySelectorAll('[data-testid="city-chip"]').length).toBe(2)
  })

  it('Add toggles selection via onSelect', () => {
    const onSelect = vi.fn()
    const t = tour()
    render({ data: { results: [t], sources: [] }, onSelect })
    const btn = document.body.querySelector('button')
    expect(btn.getAttribute('aria-label')).toContain(t.name)
    expect(btn.textContent).toContain('Add')
    act(() => btn.click())
    expect(onSelect).toHaveBeenCalledWith('walking_tours', t)
    render({ data: { results: [t], sources: [] }, onSelect, selections: { walking_tours: [{ url: t.url }] } })
    expect(document.body.querySelector('button').textContent).toContain('Added')
  })

  it('"View details" opens the detail modal with a Book link to the tour', () => {
    const onSelect = vi.fn()
    const t = tour({ meeting_point: 'Plaça Reial', languages: ['English', 'Spanish'] })
    render({ data: { results: [t], sources: [] }, onSelect })
    const detailsBtn = document.body.querySelector('[data-tid="results.tour.details"]')
    expect(detailsBtn).not.toBeNull()
    act(() => detailsBtn.click())
    const dialog = document.body.querySelector('[role="dialog"]')
    expect(dialog).not.toBeNull()
    expect(dialog.textContent).toContain(t.name)
    expect(dialog.textContent).toContain('Plaça Reial')
    const book = dialog.querySelector('[data-tid="modal.book"]')
    expect(book.getAttribute('href')).toBe(t.url)
    expect(book.getAttribute('target')).toBe('_blank')
    act(() => dialog.querySelector('[data-tid="modal.add-to-plan"]').click())
    expect(onSelect).toHaveBeenCalledWith('walking_tours', t)
  })

  describe('About in the detail modal', () => {
    const FIRST = 'Discover the Gothic Quarter on a relaxed stroll led by a local historian.'
    const LONG = Array.from({ length: 40 }, (_, i) => `Sentence ${i + 1} of the provider's own long description.`).join(' ') + ' THE-END'
    const AI = 'This walk through the Gothic Quarter suits first-time visitors.\n\nPlaça Nova still shows a stretch of the old Roman wall.'
    const AI_NOTE = "Written by AI from the details above; check the provider's page."
    const PARTIAL_NOTE = "This is only the beginning of the provider's description. The rest is on their page."
    const open = (t) => {
      render({ data: { results: [t], sources: [] } })
      act(() => document.body.querySelector('[data-tid="results.tour.details"]').click())
      return document.body.querySelector('[role="dialog"]')
    }
    const paragraphs = (dialog) => [...dialog.querySelectorAll('[data-testid="item-modal-body"] p')]

    it('shows the whole provider text, unclamped, with no note and no AI sentence', () => {
      const dialog = open(tour({ description: 'Teaser', about: LONG }))
      const p = paragraphs(dialog).find(n => n.textContent.startsWith('Sentence 1 '))
      expect(p.textContent).toBe(LONG)
      expect(p.className).not.toMatch(/line-clamp|truncate|text-ellipsis|max-h-/)
      expect(p.className).toContain('break-words')
      expect(dialog.querySelector('[data-testid="item-modal-body"]').className).toContain('overflow-y-auto')
      expect(dialog.querySelector('[data-testid="item-modal-note"]')).toBeNull()
      expect(dialog.textContent).not.toContain('Written by AI')
    })

    it('an older backend record (description only) renders as before', () => {
      const dialog = open(tour({ description: FIRST }))
      expect(paragraphs(dialog).map(n => n.textContent)).toEqual([FIRST])
      expect(dialog.querySelector('[data-testid="item-modal-note"]')).toBeNull()
    })

    it('puts the AI text under the provider snippet with the plain AI sentence', () => {
      const dialog = open(tour({ description: FIRST, about_truncated: true, about_ai: AI }))
      // MIN4: label ABOVE the AI paragraph → DOM order is provider, note, AI.
      const texts = paragraphs(dialog).map(n => n.textContent)
      expect(texts).toEqual([FIRST, AI_NOTE, AI])
      const ai = paragraphs(dialog).find(n => n.textContent === AI)
      expect(ai.className).toContain('whitespace-pre-line')
      expect(ai.className).not.toMatch(/line-clamp|truncate/)
      // One sentence only: the AI note replaces the "beginning of" note.
      expect(dialog.querySelectorAll('[data-testid="item-modal-note"]').length).toBe(1)
      expect(dialog.textContent).not.toContain(PARTIAL_NOTE)
      // The sentence is plain text, not a badge/chip/pill.
      const note = dialog.querySelector('[data-testid="item-modal-note"]')
      expect(note.tagName).toBe('P')
      expect(note.className).not.toMatch(/rounded|bg-|border/)
      // The provider's page is one tap away.
      expect(dialog.querySelector('[data-tid="modal.book"]').getAttribute('href')).toBe(tour().url)
    })

    it('shows the AI sentence only with the AI field', () => {
      const dialog = open(tour({ description: FIRST, about_truncated: true }))
      expect(paragraphs(dialog).map(n => n.textContent)).toEqual([FIRST, PARTIAL_NOTE])
      // The note is a plain sentence, not a badge.
      const note = dialog.querySelector('[data-testid="item-modal-note"]')
      expect(note.tagName).toBe('P')
      expect(note.className).not.toMatch(/rounded|bg-|border/)
      expect(dialog.textContent).not.toContain('Written by AI')
      expect(dialog.querySelector('[data-tid="modal.book"]').getAttribute('href')).toBe(tour().url)
    })

    it('ignores blank or non-string AI text and a non-boolean flag', () => {
      const dialog = open(tour({ description: FIRST, about_ai: '   ', about_truncated: 'yes' }))
      expect(paragraphs(dialog).map(n => n.textContent)).toEqual([FIRST])
    })

    it('with no provider text, the short reason is titled as a summary', () => {
      const dialog = open(tour({ description: null, reason: 'Matches your history interest' }))
      expect(dialog.textContent).toContain('Why we picked it')
      expect(dialog.querySelector('[data-testid="item-modal-note"]')).toBeNull()
    })
  })

  it('error and empty states', () => {
    render({ data: { error: 'boom' } })
    expect(document.body.textContent).toContain("Couldn't reach the walking-tour sites this time — the rest of your plan is unaffected.")
    render({ data: { results: [], sources: [] } })
    expect(document.body.textContent).toContain('No free walking tours listed for this destination on GuruWalk, FreeTour.com, SANDEMANs or FreeWalkingTour.com.')
  })

  it('lists searched sources with counts', () => {
    const sources = [
      { provider: 'GuruWalk', provider_key: 'guruwalk', city: 'Barcelona', url: 'https://www.guruwalk.com/barcelona', count: 10, status: 'ok' },
      { provider: 'FreeTour.com', provider_key: 'freetour', city: 'Barcelona', url: 'https://www.freetour.com/barcelona', count: 7, status: 'ok' },
    ]
    render({ data: { results: [tour()], sources } })
    expect(document.body.textContent).toContain('Searched: GuruWalk (10) · FreeTour.com (7)')
    const a = [...document.body.querySelectorAll('a')].find(x => x.textContent.includes('GuruWalk (10)'))
    expect(a.getAttribute('href')).toBe('https://www.guruwalk.com/barcelona')
    expect(a.getAttribute('rel')).toContain('noopener')
  })

  it('sorts top picks first within each city, keeping journey order', () => {
    const results = [
      tour({ name: 'Lisbon plain', url: 'https://www.guruwalk.com/l1', city: 'Lisbon' }),
      tour({ name: 'Lisbon star', url: 'https://www.guruwalk.com/l2', city: 'Lisbon', top_pick: true }),
      tour({ name: 'Porto plain', url: 'https://www.guruwalk.com/p1', city: 'Porto' }),
      tour({ name: 'Porto star', url: 'https://www.guruwalk.com/p2', city: 'Porto', top_pick: true }),
      tour({ name: 'Lisbon late', url: 'https://www.guruwalk.com/l3', city: 'Lisbon' }),
    ]
    render({ data: { results, sources: [] } })
    const names = [...document.body.querySelectorAll('h3')].map(h => h.textContent)
    expect(names).toEqual(['Lisbon star', 'Lisbon plain', 'Lisbon late', 'Porto star', 'Porto plain'])
  })

  it('links only ok sources and labels none/error sources', () => {
    const sources = [
      { provider: 'GuruWalk', provider_key: 'guruwalk', city: 'Lisbon', url: 'https://www.guruwalk.com/lisbon', count: 10, status: 'ok' },
      { provider: 'FreeTour.com', provider_key: 'freetour', city: 'Lisbon', url: 'https://www.freetour.com/lisbon', count: 0, status: 'none' },
      { provider: 'SANDEMANs NewEurope', provider_key: 'sandemans', city: 'Lisbon', url: 'https://www.neweuropetours.eu/sandemans-tours/lisbon/', count: 0, status: 'error' },
    ]
    render({ data: { results: [tour({ city: 'Lisbon' })], sources } })
    const footer = document.body.querySelector('[data-testid="walking-tours-sources"]')
    expect(footer.textContent).toContain('GuruWalk (10)')
    expect(footer.textContent).toContain('FreeTour.com (0)')
    expect(footer.textContent).toContain('SANDEMANs NewEurope (unavailable)')
    const links = [...footer.querySelectorAll('a')]
    expect(links.map(a => a.textContent)).toEqual(['GuruWalk (10)'])
    expect(links[0].getAttribute('href')).toBe('https://www.guruwalk.com/lisbon')
  })

  it('shows the city in source labels for multi-city results', () => {
    const sources = [
      { provider: 'GuruWalk', provider_key: 'guruwalk', city: 'Lisbon', url: 'https://www.guruwalk.com/lisbon', count: 10, status: 'ok' },
      { provider: 'GuruWalk', provider_key: 'guruwalk', city: 'Porto', url: 'https://www.guruwalk.com/porto', count: 0, status: 'none' },
    ]
    const results = [tour({ city: 'Lisbon' }), tour({ city: 'Porto', url: 'https://www.guruwalk.com/p' })]
    render({ data: { results, sources } })
    const footer = document.body.querySelector('[data-testid="walking-tours-sources"]')
    expect(footer.textContent).toContain('GuruWalk · Lisbon (10)')
    expect(footer.textContent).toContain('GuruWalk · Porto (0)')
    expect([...footer.querySelectorAll('a')].map(a => a.textContent)).toEqual(['GuruWalk · Lisbon (10)'])
  })
})

describe('WalkingTourPlanRow', () => {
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

  it('links a safe url', () => {
    act(() => root.render(<WalkingTourPlanRow tour={tour()} onRemove={() => {}} />))
    const a = document.body.querySelector('a')
    expect(a.getAttribute('href')).toBe('https://www.guruwalk.com/walks/564-free-tour')
    expect(a.getAttribute('rel')).toContain('noopener')
  })

  it('renders no url text at all when the url is unsafe', () => {
    act(() => root.render(<WalkingTourPlanRow tour={tour({ url: 'javascript:alert(1)' })} onRemove={() => {}} />))
    expect(document.body.querySelector('a')).toBeNull()
    expect(document.body.textContent).not.toContain('javascript')
    expect(document.body.textContent).toContain('Free Tour of the Old Town')
    expect(document.body.textContent).toContain('GuruWalk')
  })

  it('remove button calls onRemove with the tour', () => {
    const onRemove = vi.fn()
    const t = tour()
    act(() => root.render(<WalkingTourPlanRow tour={t} onRemove={onRemove} />))
    act(() => document.body.querySelector('button').click())
    expect(onRemove).toHaveBeenCalledWith(t)
  })
})
