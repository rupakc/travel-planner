// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { useCollab } from './useCollab'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

// Mock the API seam so the hook never touches the network.
const api = vi.hoisted(() => ({
  openPlanEvents: vi.fn(() => () => {}),
  sendPlanPresence: vi.fn(() => Promise.resolve({ viewers: [] })),
  getPlanVotes: vi.fn(() => Promise.resolve({ tallies: {}, mine: {} })),
  setPlanVote: vi.fn(() => Promise.resolve({})),
}))
vi.mock('../services/api', () => api)

let container, root, hookRef
function Probe(props) { hookRef = useCollab(props); return null }
const mount = (props) => { container = document.createElement('div'); root = createRoot(container); act(() => root.render(<Probe {...props} />)) }

beforeEach(() => { Object.values(api).forEach((f) => f.mockClear()) })
afterEach(() => { act(() => root.unmount()) })

const flush = () => act(async () => { await Promise.resolve() })

describe('useCollab', () => {
  it('does nothing and never calls the API when disabled (older backend)', async () => {
    mount({ planId: 1, token: 't', enabled: false, votingEnabled: false })
    await flush()
    expect(api.openPlanEvents).not.toHaveBeenCalled()
    expect(api.sendPlanPresence).not.toHaveBeenCalled()
    expect(api.getPlanVotes).not.toHaveBeenCalled()
    expect(hookRef.active).toBe(false)
  })

  it('opens the stream, heartbeats and loads votes when enabled', async () => {
    mount({ planId: 7, token: 't', enabled: true, votingEnabled: true })
    await flush()
    expect(api.openPlanEvents).toHaveBeenCalledWith('t', 7, expect.any(Object))
    expect(api.sendPlanPresence).toHaveBeenCalledWith('t', 7, false)
    expect(api.getPlanVotes).toHaveBeenCalledWith('t', 7)
    expect(hookRef.active).toBe(true)
  })

  it('casts a vote and reconciles with the server tally', async () => {
    mount({ planId: 7, token: 't', enabled: true, votingEnabled: true })
    await flush()
    // the server reports the vote back on the post-write refresh
    api.getPlanVotes.mockResolvedValueOnce({
      tallies: { 'activity:Sushi': { up: 1, down: 0, score: 1 } },
      mine: { 'activity:Sushi': 1 },
    })
    await act(async () => { await hookRef.castVote('activity', 'Sushi', 1, 'Sushi') })
    expect(api.setPlanVote).toHaveBeenCalledWith('t', 7, { item_kind: 'activity', item_key: 'Sushi', vote: 1, label: 'Sushi' })
    expect(hookRef.votes.mine['activity:Sushi']).toBe(1)
    expect(hookRef.votes.tallies['activity:Sushi'].up).toBe(1)
  })

  it('does not vote when voting is disabled', async () => {
    mount({ planId: 7, token: 't', enabled: true, votingEnabled: false })
    await flush()
    await act(async () => { await hookRef.castVote('activity', 'Sushi', 1, 'Sushi') })
    expect(api.setPlanVote).not.toHaveBeenCalled()
  })

  it('fires onRemoteUpdate and tracks version from a plan_updated event', async () => {
    const onRemoteUpdate = vi.fn()
    mount({ planId: 7, token: 't', enabled: true, votingEnabled: false, onRemoteUpdate })
    await flush()
    const handlers = api.openPlanEvents.mock.calls[0][2]
    act(() => handlers.onEvent({ type: 'plan_updated', version: 5, by: 'alice' }))
    expect(onRemoteUpdate).toHaveBeenCalledWith(expect.objectContaining({ by: 'alice', version: 5 }))
    expect(hookRef.version).toBe(5)
    expect(hookRef.lastEditedBy).toBe('alice')
  })

  it('updates viewers from a presence event', async () => {
    mount({ planId: 7, token: 't', enabled: true, votingEnabled: false })
    await flush()
    const handlers = api.openPlanEvents.mock.calls[0][2]
    act(() => handlers.onEvent({ type: 'presence', viewers: ['alice', 'bob'] }))
    expect(hookRef.viewers).toEqual(['alice', 'bob'])
  })
})
