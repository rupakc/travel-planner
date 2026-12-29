import { describe, it, expect, vi, afterEach } from 'vitest'
import { streamSearch } from './api'

// The search stream's events reach the page through streamSearch; the
// itinerary review's progress travels on `agent_status` itself (no `data`).
describe('streamSearch', () => {
  afterEach(() => vi.unstubAllGlobals())

  const start = () => {
    let worker
    vi.stubGlobal('Worker', class {
      constructor() { worker = this }
      postMessage() {}
      terminate() { this.terminated = true }
    })
    const onResult = vi.fn()
    const onDone = vi.fn()
    streamSearch({ destination: 'Tokyo' }, onResult, onDone, vi.fn())
    return { worker, onResult, onDone }
  }

  it('hands the whole agent_status event to the page, and section data as before', () => {
    const { worker, onResult, onDone } = start()
    const status = { type: 'agent_status', agent: 'stress_test', status: 'searching', phase: 'revising', round: 3, max_rounds: 5, high: 2 }
    worker.onmessage({ data: status })
    expect(onResult).toHaveBeenLastCalledWith('agent_status', status, undefined)
    worker.onmessage({ data: { type: 'stress_test', data: { score: 90 }, source: 'ai' } })
    expect(onResult).toHaveBeenLastCalledWith('stress_test', { score: 90 }, 'ai')
    // an older backend's bare status is just as harmless
    worker.onmessage({ data: { type: 'agent_status', agent: 'flights', status: 'searching' } })
    expect(onResult).toHaveBeenCalledTimes(3)
    worker.onmessage({ data: { type: 'done' } })
    expect(onDone).toHaveBeenCalledTimes(1)
    expect(worker.terminated).toBe(true)
  })
})
