// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { ForexSection } from './ResultsPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

// Regression guard for the mobile ATM-info layout bug: the "best option" line
// must only span two columns from the md breakpoint up. A bare `col-span-2`
// inside the `grid-cols-1 md:grid-cols-2` container forces an implicit, content-
// sized second column on narrow screens, which collapses the first column to ~0
// width and makes the ATM sentences overlap and overflow. See the headless-
// browser evidence in the PR.
const data = {
  atm_info: {
    availability: 'Widely available throughout the airport in all terminals, landside and airside.',
    networks: 'Visa, Mastercard, Cirrus, Plus and Maestro accepted at most bank-operated machines.',
    withdrawal_limit: '300 to 500 EUR per transaction depending on the operator and your home bank.',
    fees: 'Bank ATMs usually free of operator surcharge; avoid standalone Euronet machines.',
    best_option: 'Use a bank-branded ATM inside the terminal and decline dynamic currency conversion.',
  },
}

describe('ForexSection ATM info — mobile responsiveness', () => {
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

  const render = () => act(() => root.render(<ForexSection data={data} />))

  const bestOptionP = () =>
    [...container.querySelectorAll('p')].find((p) => p.textContent.includes('bank-branded ATM'))

  it('spans two columns only from the md breakpoint, never unconditionally', () => {
    render()
    const p = bestOptionP()
    expect(p).not.toBeNull()
    // Must be the responsive variant …
    expect(p.classList.contains('md:col-span-2')).toBe(true)
    // … and must NOT carry the bare utility that breaks the single-column
    // mobile grid (implicit auto column → collapsed first column → overlap).
    expect(p.classList.contains('col-span-2')).toBe(false)
  })

  it('renders the ATM grid mobile-first (single column, then two from md)', () => {
    render()
    const p = bestOptionP()
    const grid = p.parentElement
    expect(grid.className).toContain('grid')
    expect(grid.className).toContain('grid-cols-1')
    expect(grid.className).toContain('md:grid-cols-2')
  })

  it('does not force any ATM row to a nowrap width that would overflow on mobile', () => {
    render()
    const p = bestOptionP()
    const grid = p.parentElement
    for (const row of grid.querySelectorAll('p')) {
      expect(row.classList.contains('whitespace-nowrap')).toBe(false)
    }
  })
})
