// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k, d) => d || k }) }))

const auth = vi.hoisted(() => ({ value: { user: { username: 'owner' } } }))
vi.mock('../context/AuthContext', () => ({ useOptionalAuth: () => auth.value }))

const api = vi.hoisted(() => ({
  getPlanCollaborators: vi.fn(),
  addPlanCollaborator: vi.fn(),
  removePlanCollaborator: vi.fn(),
}))
vi.mock('../services/api', () => api)

import PlanCollaborators from './PlanCollaborators'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

let container, root
const q = (tid) => container.querySelector(`[data-tid="${tid}"]`)
const qa = (tid) => container.querySelectorAll(`[data-tid="${tid}"]`)
const flush = async () => { await act(async () => { await Promise.resolve(); await Promise.resolve() }) }

async function render(props) {
  await act(async () => { root.render(<PlanCollaborators planId={1} token="t" ownerUsername="owner" {...props} />) })
  await flush()
}

beforeEach(() => {
  auth.value = { user: { username: 'owner' } }
  api.getPlanCollaborators.mockResolvedValue({ owner: 'owner', collaborators: [{ username: 'friend', role: 'editor' }] })
  api.addPlanCollaborator.mockResolvedValue({ username: 'newbie', role: 'editor' })
  api.removePlanCollaborator.mockResolvedValue()
  container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container)
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.clearAllMocks() })

describe('PlanCollaborators', () => {
  it('lists collaborators and shows the invite form to the owner', async () => {
    await render()
    expect(qa('plan.collaborator')).toHaveLength(1)
    expect(container.textContent).toContain('friend')
    expect(q('plan.collaborator-input')).toBeTruthy()
  })

  it('marks someone who has not accepted yet', async () => {
    api.getPlanCollaborators.mockResolvedValue({
      owner: 'owner',
      collaborators: [{ username: 'friend', status: 'accepted' }, { username: 'newbie', status: 'pending' }],
    })
    await render()
    expect(qa('plan.collaborator-pending')).toHaveLength(1)
    expect(qa('plan.collaborator')[1].textContent).toContain('collab.pending')
    expect(qa('plan.collaborator-remove')[1].getAttribute('aria-label')).toBe('collab.withdraw')
  })

  it('owner invites by username and reloads', async () => {
    await render()
    const input = q('plan.collaborator-input')
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
    act(() => { setter.call(input, 'newbie'); input.dispatchEvent(new Event('input', { bubbles: true })) })
    await act(async () => { q('plan.collaborator-invite').closest('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })) })
    await flush()
    expect(api.addPlanCollaborator).toHaveBeenCalledWith(1, 'newbie', 't')
    expect(api.getPlanCollaborators).toHaveBeenCalledTimes(2) // initial + after invite
  })

  it('hides the invite form from a non-owner collaborator and shows leave', async () => {
    auth.value = { user: { username: 'friend' } }
    await render()
    expect(q('plan.collaborator-input')).toBeNull() // not owner → no invite
    expect(q('plan.collaborator-remove')).toBeTruthy() // can remove self (leave)
  })

  it('hides itself when the backend does not support collaborators (404)', async () => {
    api.getPlanCollaborators.mockRejectedValue({ response: { status: 404 } })
    await render()
    expect(q('plan.collaborators')).toBeNull()
  })
})
