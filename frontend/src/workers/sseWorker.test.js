// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

// The worker assigns self.onmessage at import time; importing once is enough.
await import('./sseWorker.js')

const enc = new TextEncoder()
const sse = (obj) => enc.encode(`data: ${JSON.stringify(obj)}\n\n`)

// Build a fake streaming Response whose reader yields `chunks` (each a
// Uint8Array) and then, if `throwAfter` is true, rejects read() the way a
// severed connection does; otherwise ends cleanly (done:true).
function fakeStream(chunks, { throwAfter = false } = {}) {
  let i = 0
  return {
    ok: true,
    body: {
      getReader() {
        return {
          read() {
            if (i < chunks.length) return Promise.resolve({ done: false, value: chunks[i++] })
            if (throwAfter) return Promise.reject(new TypeError('NetworkError when attempting to fetch resource.'))
            return Promise.resolve({ done: true, value: undefined })
          },
        }
      },
    },
  }
}

const trigger = async () => {
  self.onmessage({ data: { url: '/api/search', body: '{}', headers: {} } })
  // let the async handler run to completion
  await new Promise((r) => setTimeout(r, 0))
  await new Promise((r) => setTimeout(r, 0))
}

let posted
beforeEach(() => {
  posted = []
  vi.spyOn(self, 'postMessage').mockImplementation((m) => posted.push(m))
})
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

const lastType = () => posted[posted.length - 1]?.type

describe('sseWorker mid-stream severance handling', () => {
  it('reports a mid-stream connection drop (no done yet) as __interrupted, not __error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
      fakeStream([sse({ type: 'weather', data: {} }), sse({ type: 'hotels', data: {} })], { throwAfter: true }),
    ))
    await trigger()
    // delivered the two sections, then a graceful interrupt — never a fatal error
    expect(posted.some((m) => m.type === 'weather')).toBe(true)
    expect(posted.some((m) => m.type === '__error')).toBe(false)
    expect(lastType()).toBe('__interrupted')
  })

  it('reports a drop AFTER done as __stream_end (run already complete)', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
      fakeStream([sse({ type: 'flights', data: {} }), sse({ type: 'done' })], { throwAfter: true }),
    ))
    await trigger()
    expect(posted.some((m) => m.type === '__error')).toBe(false)
    expect(lastType()).toBe('__stream_end')
  })

  it('still reports a clean end without done as __interrupted', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
      fakeStream([sse({ type: 'weather', data: {} })], { throwAfter: false }),
    ))
    await trigger()
    expect(lastType()).toBe('__interrupted')
  })

  it('reports a failure to connect at all as a real __error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await trigger()
    expect(lastType()).toBe('__error')
    expect(posted[posted.length - 1].message).toMatch(/fetch/i)
  })

  it('reports a non-ok HTTP response as __error with status', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false, status: 503,
      json: () => Promise.resolve({ detail: 'unavailable' }),
    }))
    await trigger()
    expect(lastType()).toBe('__error')
    expect(posted[posted.length - 1].status).toBe(503)
  })
})
