// @vitest-environment jsdom
import { describe, it, expect, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

import '../../i18n'
import EditPlanToggle from './EditPlanToggle'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let container, root
function render(el) {
  container = document.createElement('div'); document.body.appendChild(container)
  root = createRoot(container)
  act(() => root.render(el))
}
afterEach(() => { act(() => root.unmount()); container.remove() })

const tid = (id) => document.body.querySelector(`[data-tid="${id}"]`)

describe('EditPlanToggle', () => {
  it('shows the Edit affordance when not editing and calls onToggle', () => {
    const onToggle = vi.fn()
    render(<EditPlanToggle editing={false} onToggle={onToggle} />)
    const btn = tid('trip.overview.edit')
    expect(btn).not.toBeNull()
    expect(btn.getAttribute('aria-pressed')).toBe('false')
    expect(tid('trip.overview.editDone')).toBeNull()
    act(() => btn.click())
    expect(onToggle).toHaveBeenCalledTimes(1)
  })

  it('shows the Done affordance when editing', () => {
    render(<EditPlanToggle editing onToggle={() => {}} />)
    const btn = tid('trip.overview.editDone')
    expect(btn).not.toBeNull()
    expect(btn.getAttribute('aria-pressed')).toBe('true')
    expect(tid('trip.overview.edit')).toBeNull()
  })
})
