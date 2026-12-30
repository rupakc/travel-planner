// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('../../services/api', () => ({ extractImport: vi.fn(), streamImport: vi.fn() }))
vi.mock('../../utils/analytics', () => ({ track: vi.fn() }))
// SSE endpoint + video reading on → the real staged story runs.
vi.mock('../../hooks/useClientConfig', () => ({
  useClientConfig: () => ({ config: { features: { import_stream: true, import_video: true } }, loaded: true }),
  featureOn: (c, n) => c?.features?.[n] === true,
}))

import ImportPanel from './ImportPanel'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

describe('ImportPanel — stream path', () => {
  let container, root, onPreview, streamer, captured
  const setValue = (el, value) => {
    const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set
    act(() => { setter.call(el, value); el.dispatchEvent(new Event('input', { bubbles: true })) })
  }
  const textarea = () => container.querySelector('textarea')
  const submit = () => container.querySelector('button[type="submit"]')
  const tid = (name) => container.querySelector(`[data-tid="${name}"]`)

  beforeEach(() => {
    container = document.createElement('div'); document.body.appendChild(container)
    root = createRoot(container)
    onPreview = vi.fn()
    captured = null
    streamer = vi.fn((body, opts) => { captured = { body, opts }; return vi.fn() })
    act(() => root.render(<ImportPanel token="tok" onPreview={onPreview} streamer={streamer} />))
  })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  it('shows the honest YouTube note up front and streams real stages into the story', () => {
    setValue(textarea(), 'https://youtu.be/abc123')
    // Honest up-front copy for a YouTube video (import_video on).
    expect(tid('search.import-video-note').textContent).toContain('first 5 minutes')

    act(() => { submit().dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })) })
    expect(streamer).toHaveBeenCalledTimes(1)
    expect(captured.body).toEqual({ url: 'https://youtu.be/abc123' })

    // The caption-free video path emits a "watching" stage; the faked timer is gone.
    act(() => captured.opts.onStage('reading'))
    act(() => captured.opts.onStage('watching'))
    expect(container.textContent).toContain('Watching the video')
    expect(tid('search.import-cancel')).toBeTruthy()

    act(() => captured.opts.onPreview({ title: 'Rome', places: [] }))
    expect(onPreview).toHaveBeenCalledWith({ title: 'Rome', places: [] })
  })

  it('maps a streamed error to the existing error card', () => {
    setValue(textarea(), 'https://youtu.be/zzz')
    act(() => { submit().dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })) })
    act(() => captured.opts.onError({ code: 'video_private', message: 'This video is private', actions: ['text', 'images'] }))
    expect(container.textContent).toContain('This video is private')
    expect(tid('search.import-action-text')).toBeTruthy()
    expect(tid('search.import-action-images')).toBeTruthy()
  })
})
