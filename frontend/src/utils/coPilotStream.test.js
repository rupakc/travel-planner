// @vitest-environment jsdom
import { describe, it, expect, vi } from 'vitest'

vi.mock('../services/api', () => ({
  localeField: () => ({ locale: 'en' }),
  workerError: (d) => new Error(d.message || 'worker error'),
}))

let lastWorker
class FakeWorker {
  constructor(url, opts) { this.url = url; this.opts = opts; this.posted = []; this.terminated = false; lastWorker = this }
  postMessage(m) { this.posted.push(m) }
  terminate() { this.terminated = true }
}
globalThis.Worker = FakeWorker

const { streamCoPilot } = await import('./coPilotStream')

describe('streamCoPilot', () => {
  it('posts /api/chat with the live context and routes text events', () => {
    const onDelta = vi.fn(); const onDone = vi.fn(); const onEvent = vi.fn()
    const cleanup = streamCoPilot(
      { messages: [{ role: 'user', content: 'hi' }], token: 't', selections: { a: 1 }, searchResults: { weather: {} }, sessionContext: { destination: 'Tokyo' } },
      { onDelta, onDone, onEvent },
    )
    const msg = lastWorker.posted[0]
    expect(msg.url).toBe('/api/chat')
    expect(msg.headers.Authorization).toBe('Bearer t')
    const body = JSON.parse(msg.body)
    expect(body.search_results).toEqual({ weather: {} })
    expect(body.selections).toEqual({ a: 1 })
    expect(body.session_context).toEqual({ destination: 'Tokyo' })
    expect(body.locale).toBe('en')

    lastWorker.onmessage({ data: { type: 'delta', text: 'hello' } })
    expect(onDelta).toHaveBeenCalledWith('hello', false)
    lastWorker.onmessage({ data: { type: 'result', text: 'full' } })
    expect(onDelta).toHaveBeenCalledWith('full', true)
    lastWorker.onmessage({ data: { type: 'agent_status', agent: 'x' } }) // non-text → onEvent
    expect(onEvent).toHaveBeenCalled()
    lastWorker.onmessage({ data: { type: '__stream_end' } })
    expect(onDone).toHaveBeenCalled()
    expect(lastWorker.terminated).toBe(true)
    cleanup()
  })

  it('omits the auth header when anonymous and routes a worker error', () => {
    const onError = vi.fn()
    streamCoPilot({ messages: [], token: null }, { onError })
    expect(lastWorker.posted[0].headers.Authorization).toBeUndefined()
    lastWorker.onmessage({ data: { type: '__error', message: 'boom' } })
    expect(onError).toHaveBeenCalled()
    expect(lastWorker.terminated).toBe(true)
  })
})
