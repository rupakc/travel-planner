// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { act, createElement } from 'react'
import { createRoot } from 'react-dom/client'

const emit = vi.hoisted(() => vi.fn())
vi.mock('../telemetry/client', () => ({ emit }))

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let container, root

async function render(features, override) {
  vi.resetModules()
  if (override === undefined) localStorage.removeItem('tp_workspace')
  else localStorage.setItem('tp_workspace', override)
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
    features === null ? { ok: false, status: 404 } : { ok: true, json: async () => ({ features }) }))
  const { useWorkspace } = await import('./useWorkspace')
  const seen = []
  function Probe() { seen.push(useWorkspace()); return null }
  container = document.createElement('div')
  root = createRoot(container)
  await act(async () => root.render(createElement(Probe)))
  await act(async () => { await new Promise((r) => setTimeout(r, 0)) })
  return seen
}

beforeEach(() => { emit.mockClear() })
afterEach(() => { act(() => root.unmount()); localStorage.clear(); vi.unstubAllGlobals() })

describe('useWorkspace', () => {
  it('old backend keeps the classic page: no features.workspace_v2', async () => {
    const seen = await render({ accounts: true })
    expect(seen.at(-1)).toEqual({ enabled: false, loaded: true })
  })

  it('a 404 /config keeps the classic page', async () => {
    const seen = await render(null)
    expect(seen.at(-1)).toEqual({ enabled: false, loaded: true })
  })

  it('is off before /config answers', async () => {
    const seen = await render({ workspace_v2: true })
    expect(seen[0]).toEqual({ enabled: false, loaded: false })
  })

  it('features.workspace_v2 true → enabled', async () => {
    const seen = await render({ workspace_v2: true })
    expect(seen.at(-1)).toEqual({ enabled: true, loaded: true })
    await vi.waitFor(() => expect(emit).toHaveBeenCalledWith('workspace_shell', { enabled: true, source: 'config' }))
  })

  it('tp_workspace=1 turns it on for this browser', async () => {
    const seen = await render({ workspace_v2: false }, '1')
    expect(seen.at(-1)).toEqual({ enabled: true, loaded: true })
    await vi.waitFor(() => expect(emit).toHaveBeenCalledWith('workspace_shell', { enabled: true, source: 'override' }))
  })

  it('tp_workspace=0 → off, even when the server enables it', async () => {
    const seen = await render({ workspace_v2: true }, '0')
    expect(seen.at(-1)).toEqual({ enabled: false, loaded: true })
    await vi.waitFor(() => expect(emit).toHaveBeenCalledWith('workspace_shell', { enabled: false, source: 'off' }))
  })

  it('emits workspace_shell once per page load', async () => {
    await render({ workspace_v2: true })
    const { useWorkspace } = await import('./useWorkspace')
    function Probe() { useWorkspace(); return null }
    const second = createRoot(document.createElement('div'))
    await act(async () => second.render(createElement(Probe)))
    act(() => second.unmount())
    await vi.waitFor(() => expect(emit).toHaveBeenCalled())
    expect(emit.mock.calls.filter(([e]) => e === 'workspace_shell')).toHaveLength(1)
  })
})
