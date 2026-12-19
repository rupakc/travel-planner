// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'

vi.mock('../context/AuthContext', () => ({ useAuth: () => ({ token: 't' }) }))

import { initI18n } from '../i18n/index'
import FeedbackWidget from './FeedbackWidget'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let container, root
beforeEach(async () => {
  await initI18n({ lng: 'en' })
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
  act(() => root.render(<MemoryRouter><FeedbackWidget /></MemoryRouter>))
})
afterEach(() => {
  act(() => root.unmount()); container.remove()
  document.body.removeAttribute('data-bottom-tabs')
})
const tid = (id) => container.querySelector(`[data-tid="${id}"]`)

describe('FeedbackWidget', () => {
  it('opens the panel on the voyager:open-feedback event', () => {
    expect(tid('feedback.send')).toBeNull()
    act(() => { window.dispatchEvent(new Event('voyager:open-feedback')) })
    expect(tid('feedback.send')).not.toBeNull()
  })
  it('shows the pill on every screen, including phones, and is dark-safe', () => {
    const cls = tid('feedback.toggle').className
    expect(cls).not.toMatch(/\bhidden\b/)
    expect(cls).toMatch(/\bflex\b/)
    expect(cls).toContain('bg-teal-700')
    expect(cls).not.toContain('slate-700')
  })
  it('clears the mobile tab bar and aligns with My Plan on desktop', () => {
    // Same vertical level as the My Plan pill on every size: bottom-20 on mobile
    // (above the bottom tab bar), bottom-6 on desktop. Static, so it never drifts.
    const cls = tid('feedback.toggle').className
    expect(cls).toContain('bottom-20')
    expect(cls).toContain('sm:bottom-6')
    expect(cls).toContain('left-6')
  })
})
