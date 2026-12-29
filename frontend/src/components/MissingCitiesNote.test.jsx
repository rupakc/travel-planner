// @vitest-environment jsdom
// MissingCitiesNote: the honest, subtle info note shown at the top of a
// per-city list section when the backend reports `missing_cities` (stopovers
// that returned zero items). It must render the joined city list when present
// and render nothing at all when the field is absent, empty, or non-array
// (older backend / single-city / nothing missing).
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import i18n from 'i18next'
import '../i18n'
import MissingCitiesNote from './MissingCitiesNote'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

let container, root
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
const render = (ui) => act(() => root.render(ui))
const note = () => container.querySelector('[data-testid="missing-cities-note"]')

describe('MissingCitiesNote', () => {
  it('renders a note naming a single missing city', () => {
    render(<MissingCitiesNote cities={['Singapore']} />)
    expect(note()).not.toBeNull()
    expect(container.textContent).toContain('No results found for Singapore')
  })

  it('joins multiple missing cities in order', () => {
    render(<MissingCitiesNote cities={['Singapore', 'Fiji']} />)
    expect(container.textContent).toContain('No results found for Singapore, Fiji')
  })

  it('renders nothing when cities is undefined (single-city / old backend)', () => {
    render(<MissingCitiesNote cities={undefined} />)
    expect(note()).toBeNull()
    expect(container.textContent).toBe('')
  })

  it('renders nothing for an empty array', () => {
    render(<MissingCitiesNote cities={[]} />)
    expect(note()).toBeNull()
    expect(container.textContent).toBe('')
  })

  it('ignores falsy entries and renders nothing when all are empty', () => {
    render(<MissingCitiesNote cities={[null, '', undefined]} />)
    expect(note()).toBeNull()
  })

  it('tolerates a non-array value without crashing', () => {
    render(<MissingCitiesNote cities={'Singapore'} />)
    expect(note()).toBeNull()
  })

  it('is not an error/badge element and passes through a layout className', () => {
    render(<MissingCitiesNote cities={['Singapore']} className="md:col-span-2" />)
    const el = note()
    expect(el.getAttribute('role')).toBe('note')
    expect(el.className).toContain('md:col-span-2')
    // honest, non-error amber note — never the red error state
    expect(el.className).not.toContain('red')
  })
})
