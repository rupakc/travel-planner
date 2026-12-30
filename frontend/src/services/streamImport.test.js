// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from 'vitest'
import { streamImport } from './api'

// streamImport drives the generic SSE worker and maps its frames to callbacks.
// Spec §1 frames: stage / preview / done / error (error_code identical to the
// non-stream _fail codes).
describe('streamImport', () => {
  afterEach(() => vi.unstubAllGlobals())

  const start = (opts = {}) => {
    let worker
    vi.stubGlobal('Worker', class {
      constructor() { worker = this }
      postMessage() {}
      terminate() { this.terminated = true }
    })
    const cbs = { onStage: vi.fn(), onPreview: vi.fn(), onError: vi.fn() }
    const stop = streamImport({ url: 'https://youtu.be/abc' }, { ...cbs, ...opts })
    return { worker, stop, ...cbs }
  }
  const send = (worker, data) => worker.onmessage({ data })

  it('forwards stage events then the preview, and terminates on done', () => {
    const { worker, onStage, onPreview } = start()
    send(worker, { type: 'stage', stage: 'reading' })
    send(worker, { type: 'stage', stage: 'watching' })
    expect(onStage.mock.calls.map((c) => c[0])).toEqual(['reading', 'watching'])
    send(worker, { type: 'preview', data: { title: 'Rome', places: [] } })
    expect(onPreview).toHaveBeenCalledWith({ title: 'Rome', places: [] })
    send(worker, { type: 'done' })
    expect(worker.terminated).toBe(true)
  })

  it('maps an error frame to an error card and stops (no preview)', () => {
    const { worker, onError, onPreview } = start()
    send(worker, { type: 'error', error: 'This video is private', error_code: 'video_private' })
    expect(onPreview).not.toHaveBeenCalled()
    expect(onError).toHaveBeenCalledWith(expect.objectContaining({ code: 'video_private', actions: ['text', 'images'] }))
    expect(worker.terminated).toBe(true)
  })

  it('treats a mid-run severance before the preview as a retryable error', () => {
    const { worker, onError } = start()
    send(worker, { type: 'stage', stage: 'reading' })
    send(worker, { type: '__interrupted' })
    expect(onError).toHaveBeenCalledWith(expect.objectContaining({ code: 'interrupted' }))
  })

  it('a severance AFTER the preview is a clean end, not an error', () => {
    const { worker, onError, onPreview } = start()
    send(worker, { type: 'preview', data: { title: 'X', places: [] } })
    send(worker, { type: '__interrupted' })
    expect(onPreview).toHaveBeenCalledTimes(1)
    expect(onError).not.toHaveBeenCalled()
  })

  it('surfaces a pre-stream 429 as a retryable rate-limit card', () => {
    const { worker, onError } = start()
    send(worker, { type: '__error', status: 429, detail: 'Too many requests — wait 30s', message: 'Too many requests — wait 30s' })
    expect(onError).toHaveBeenCalledWith({ code: 'rate_limited', message: 'Too many requests — wait 30s', actions: ['retry'] })
  })

  it('gives friendly rate-limit copy for a 429 with no server message', () => {
    const { worker, onError } = start()
    send(worker, { type: '__error', status: 429, message: 'HTTP 429' })
    const view = onError.mock.calls[0][0]
    expect(view.code).toBe('rate_limited')
    expect(view.message).toBeTruthy()
    expect(view.message).not.toBe('HTTP 429')
    expect(view.actions).toEqual(['retry'])
  })

  it('shows the friendly network card when fetch threw before the stream opened', () => {
    const { worker, onError } = start()
    // The worker reports only a message (no status/code) for a thrown fetch.
    send(worker, { type: '__error', message: 'Failed to fetch' })
    const view = onError.mock.calls[0][0]
    expect(view.code).toBe('network')
    expect(view.message).not.toBe('Failed to fetch')
    expect(view.actions).toEqual(['retry'])
  })

  it('ignores further frames once settled', () => {
    const { worker, onPreview } = start()
    send(worker, { type: 'preview', data: { title: 'A', places: [] } })
    send(worker, { type: 'done' })
    send(worker, { type: 'preview', data: { title: 'B', places: [] } })
    expect(onPreview).toHaveBeenCalledTimes(1)
  })

  it('stops the worker when the signal aborts', () => {
    const ctrl = new AbortController()
    const { worker } = start({ signal: ctrl.signal })
    ctrl.abort()
    expect(worker.terminated).toBe(true)
  })
})
