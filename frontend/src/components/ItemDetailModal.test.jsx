// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

import i18n from 'i18next'
import '../i18n'
import ItemDetailModal from './ItemDetailModal'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let container, root

const mount = async (el) => {
  container = document.createElement('div')
  document.body.appendChild(container)
  root = createRoot(container)
  await act(async () => root.render(el))
}
const rerender = async (el) => { await act(async () => root.render(el)) }
const tid = (id) => document.body.querySelector(`[data-tid="${id}"]`)
const click = async (node) => { await act(async () => node.dispatchEvent(new MouseEvent('click', { bubbles: true }))) }

const baseContent = {
  title: 'Sunset Kayak Tour',
  subtitle: '$75 · 3 hours · 4.8★',
  kind: 'activity',
  accent: 'green',
  rows: [
    { type: 'facts', items: [{ label: 'Price', value: '$75' }, { label: 'Duration', value: '3 hours' }] },
    { type: 'paragraph', title: 'About', text: 'Paddle along the coast at golden hour.' },
    { type: 'bullets', title: 'Includes', items: ['Guide', 'Equipment'] },
    { type: 'chips', title: 'Tags', items: ['outdoor', 'water'] },
  ],
  bookingUrl: 'https://example.com/book',
  bookingLabel: 'Book now',
}

beforeEach(async () => { await i18n.changeLanguage('en') })
afterEach(() => {
  act(() => root.unmount()); container.remove()
  vi.restoreAllMocks()
  document.body.style.overflow = ''
})

describe('ItemDetailModal', () => {
  it('renders nothing when closed', async () => {
    await mount(<ItemDetailModal open={false} content={baseContent} onClose={() => {}} onAddToPlan={() => {}} />)
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
  })

  it('renders nothing when open but content is null', async () => {
    await mount(<ItemDetailModal open content={null} onClose={() => {}} onAddToPlan={() => {}} />)
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
  })

  it('renders the title, subtitle and every row type', async () => {
    await mount(<ItemDetailModal open content={baseContent} onClose={() => {}} onAddToPlan={() => {}} />)
    const dialog = document.body.querySelector('[role="dialog"]')
    expect(dialog).not.toBeNull()
    expect(dialog.getAttribute('aria-modal')).toBe('true')
    // labelled by the title element
    const labelledBy = dialog.getAttribute('aria-labelledby')
    expect(document.body.querySelector(`#${labelledBy}`).textContent).toContain('Sunset Kayak Tour')
    const text = dialog.textContent
    expect(text).toContain('$75 · 3 hours · 4.8★')
    expect(text).toContain('Price')            // facts label
    expect(text).toContain('About')            // paragraph title
    expect(text).toContain('Paddle along the coast') // paragraph body
    expect(text).toContain('Includes')         // bullets title
    expect(text).toContain('Guide')            // bullet item
    expect(text).toContain('outdoor')          // chip
  })

  it('portals the overlay to document.body at the z-[100] top tier (above app chrome)', async () => {
    await mount(<ItemDetailModal open content={baseContent} onClose={() => {}} onAddToPlan={() => {}} />)
    const dialog = document.body.querySelector('[role="dialog"]')
    expect(dialog).not.toBeNull()
    const overlay = dialog.closest('.fixed.inset-0')
    expect(overlay).not.toBeNull()
    // escaped the render container and mounted directly under <body>
    expect(container.contains(dialog)).toBe(false)
    expect(overlay.parentElement).toBe(document.body)
    expect(overlay.className).toContain('z-[100]')
  })

  it('shows a Book link opening in a new tab when a http(s) url is given', async () => {
    await mount(<ItemDetailModal open content={baseContent} onClose={() => {}} onAddToPlan={() => {}} />)
    const book = tid('modal.book')
    expect(book).not.toBeNull()
    expect(book.tagName).toBe('A')
    expect(book.getAttribute('href')).toBe('https://example.com/book')
    expect(book.getAttribute('target')).toBe('_blank')
    expect(book.getAttribute('rel')).toContain('noopener')
    expect(book.textContent).toContain('Book now')
  })

  it('hides the Book link when there is no url', async () => {
    await mount(<ItemDetailModal open content={{ ...baseContent, bookingUrl: null }} onClose={() => {}} onAddToPlan={() => {}} />)
    expect(tid('modal.book')).toBeNull()
  })

  it('hides the Book link for a non-http url (never fabricated)', async () => {
    await mount(<ItemDetailModal open content={{ ...baseContent, bookingUrl: 'javascript:alert(1)' }} onClose={() => {}} onAddToPlan={() => {}} />)
    expect(tid('modal.book')).toBeNull()
  })

  it('calls onAddToPlan when Add to plan is clicked and reflects isSelected', async () => {
    const onAddToPlan = vi.fn()
    await mount(<ItemDetailModal open content={baseContent} isSelected={false} onAddToPlan={onAddToPlan} onClose={() => {}} />)
    const add = tid('modal.add-to-plan')
    expect(add.getAttribute('aria-pressed')).toBe('false')
    expect(add.textContent).toContain('Add to plan')
    await click(add)
    expect(onAddToPlan).toHaveBeenCalledTimes(1)

    await rerender(<ItemDetailModal open content={baseContent} isSelected onAddToPlan={onAddToPlan} onClose={() => {}} />)
    const added = tid('modal.add-to-plan')
    expect(added.getAttribute('aria-pressed')).toBe('true')
    expect(added.textContent).not.toContain('Add to plan')
  })

  it('calls onClose from the Close button, the X, the backdrop and Esc', async () => {
    const onClose = vi.fn()
    await mount(<ItemDetailModal open content={baseContent} onAddToPlan={() => {}} onClose={onClose} />)

    await click(tid('modal.close'))
    expect(onClose).toHaveBeenCalledTimes(1)

    await click(tid('modal.close-x'))
    expect(onClose).toHaveBeenCalledTimes(2)

    await click(tid('modal.backdrop'))
    expect(onClose).toHaveBeenCalledTimes(3)

    await act(async () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })))
    expect(onClose).toHaveBeenCalledTimes(4)
  })

  it('renders gracefully with no subtitle and no rows', async () => {
    await mount(<ItemDetailModal open content={{ title: 'Bare', kind: 'place' }} onAddToPlan={() => {}} onClose={() => {}} />)
    const dialog = document.body.querySelector('[role="dialog"]')
    expect(dialog).not.toBeNull()
    expect(dialog.textContent).toContain('Bare')
    expect(tid('modal.add-to-plan')).not.toBeNull()
    expect(tid('modal.close')).not.toBeNull()
  })

  it('locks body scroll while open and restores it on close', async () => {
    await mount(<ItemDetailModal open content={baseContent} onAddToPlan={() => {}} onClose={() => {}} />)
    expect(document.body.style.overflow).toBe('hidden')
    await rerender(<ItemDetailModal open={false} content={baseContent} onAddToPlan={() => {}} onClose={() => {}} />)
    expect(document.body.style.overflow).not.toBe('hidden')
  })
})
