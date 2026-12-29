// @vitest-environment jsdom
import { describe, it, expect } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import AttributionFooter from './AttributionFooter'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

describe('AttributionFooter', () => {
  it('credits GeoNames, the licence, OurAirports and Twemoji with links', () => {
    const container = document.createElement('div')
    const root = createRoot(container)
    act(() => root.render(<AttributionFooter />))
    expect(container.textContent).toContain(
      'Place data © GeoNames (CC BY 4.0) · Airport data: OurAirports',
    )
    // Twemoji flag artwork is CC-BY 4.0, so it must be credited where the flags appear.
    expect(container.textContent).toContain('Flag art by Twemoji (CC BY 4.0)')
    const hrefs = Object.fromEntries(
      [...container.querySelectorAll('a')].map((a) => [a.textContent, a.getAttribute('href')]),
    )
    expect(hrefs).toEqual({
      GeoNames: 'https://www.geonames.org/',
      'CC BY 4.0': 'https://creativecommons.org/licenses/by/4.0/',
      OurAirports: 'https://ourairports.com/',
      Twemoji: 'https://twemoji.twitter.com/',
    })
    act(() => root.unmount())
  })

  it('signs off "Made with <red heart> in Berlin" with a non-text heart mark', () => {
    const container = document.createElement('div')
    const root = createRoot(container)
    act(() => root.render(<AttributionFooter />))
    expect(container.textContent).toContain('Made with')
    expect(container.textContent).toContain('in Berlin')
    const heart = container.querySelector('[data-tid="footer.heart"]')
    expect(heart).not.toBeNull()
    expect(heart.tagName.toLowerCase()).toBe('svg') // a graphic mark, not the word "love"
    expect(heart.getAttribute('class')).toContain('text-red-500') // red
    expect(heart.getAttribute('role')).toBe('img')
    expect(heart.getAttribute('aria-label')).toBe('love') // so it reads "Made with love in Berlin"
    act(() => root.unmount())
  })
})
