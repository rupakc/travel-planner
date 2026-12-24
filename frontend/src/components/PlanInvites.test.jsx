// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (k, p) => (p ? `${k} ${Object.values(p).join(' ')}` : k) }),
}))

const api = vi.hoisted(() => ({
  getPlanInvites: vi.fn(),
  acceptPlanInvite: vi.fn(),
  declinePlanInvite: vi.fn(),
}))
vi.mock('../services/api', () => api)

import PlanInvites from './PlanInvites'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const TOKYO = { plan_id: 7, plan_name: 'Tokyo in spring', invited_by: 'maya' }
const ROME = { plan_id: 8, plan_name: 'Rome', invited_by: 'li' }

let container, root
const qa = (tid) => container.querySelectorAll(`[data-tid="${tid}"]`)
const onAccepted = vi.fn()

async function render() {
  await act(async () => { root.render(<PlanInvites token="t" onAccepted={onAccepted} />) })
}
const click = (el) => act(async () => { el.click() })

beforeEach(() => {
  api.getPlanInvites.mockResolvedValue({ invites: [TOKYO, ROME] })
  api.acceptPlanInvite.mockResolvedValue()
  api.declinePlanInvite.mockResolvedValue()
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.clearAllMocks() })

describe('PlanInvites', () => {
  it('says who invited you to which plan', async () => {
    await render()
    expect(qa('plan.invite')).toHaveLength(2)
    expect(qa('plan.invite')[0].textContent).toContain('maya Tokyo in spring')
  })

  it('accepts one and tells the page to reload its plans', async () => {
    await render()
    await click(qa('plan.invite-accept')[0])
    expect(api.acceptPlanInvite).toHaveBeenCalledWith(7, 't')
    expect(onAccepted).toHaveBeenCalledWith(TOKYO)
    expect(qa('plan.invite')).toHaveLength(1)
  })

  it('declines without touching the plans list', async () => {
    await render()
    await click(qa('plan.invite-decline')[1])
    expect(api.declinePlanInvite).toHaveBeenCalledWith(8, 't')
    expect(onAccepted).not.toHaveBeenCalled()
    expect(container.textContent).not.toContain('Rome')
  })

  it('drops an invitation that was taken back, and says so', async () => {
    api.acceptPlanInvite.mockRejectedValue({ response: { status: 404 } })
    await render()
    await click(qa('plan.invite-accept')[0])
    expect(qa('plan.invite')).toHaveLength(1)
    expect(container.querySelector('[role="alert"]')).toBeTruthy()
    expect(onAccepted).not.toHaveBeenCalled()
  })

  it('shows nothing without invitations or on an older backend', async () => {
    api.getPlanInvites.mockResolvedValue({ invites: [] })
    await render()
    expect(container.textContent).toBe('')
    api.getPlanInvites.mockRejectedValue({ response: { status: 404 } })
    act(() => root.unmount()); root = createRoot(container)
    await render()
    expect(container.textContent).toBe('')
  })
})
