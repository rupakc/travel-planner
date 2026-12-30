// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

// Heavy children stubbed; we only exercise the video/low-confidence/empty UI.
vi.mock('../ui/AirportSearch', () => ({ default: () => null }))
vi.mock('../ui/NationalitySearch', () => ({ default: () => null }))
vi.mock('../ui/TravelerPanel', () => ({ default: () => null }))
vi.mock('./ImportMap', () => ({ default: () => null }))
vi.mock('../../services/api', () => ({ resolveImportPlace: vi.fn() }))
// Confidence auto-untick is live: threshold 0.35 from /config.
vi.mock('../../hooks/useClientConfig', () => ({
  useClientConfig: () => ({ config: { features: { import_low_confidence_threshold: 0.35 } }, loaded: true }),
}))

import ImportPreview from './ImportPreview'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

const VIDEO = {
  title: 'Rome in a day',
  source: {
    kind: 'url', url: 'https://youtu.be/abc', site_name: 'YouTube',
    video: { platform: 'youtube', kind: 'video', content_read: 'video', duration_seconds: 720, clipped: true, clip_seconds: 300 },
  },
  destinations: [{ name: 'Rome, Italy', city: 'Rome', country: 'Italy', nights: 2 }],
  places: [
    { id: 'p1', name: 'Colosseum', kind: 'sight', city: 'Rome', destination: 'Rome, Italy', confidence: 0.9, timestamp: 84, quote: 'start at the Colosseum' },
    { id: 'p2', name: 'Maybe Bar', kind: 'drink', city: 'Rome', destination: 'Rome, Italy', confidence: 0.2 },
  ],
  unresolved: [],
  suggested_days: 2,
}

const FORM = { origin: 'LON', nationality: 'British', interests: [], adults: 1, children: 0, seniors: 0, infants: 0 }

describe('ImportPreview — video', () => {
  let container, root
  const render = (preview, props = {}) => act(() => root.render(
    <ImportPreview preview={preview} form={FORM} today="2026-01-01" token="tok"
      onPlan={vi.fn()} onStartOver={vi.fn()} {...props} />,
  ))
  const tid = (name) => container.querySelector(`[data-tid="${name}"]`)
  beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container) })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  it('shows a "Watch at m:ss" deep link, the spoken-quote label, and the video source header', () => {
    render(VIDEO)
    const watch = tid('search.import-watch')
    expect(watch.getAttribute('href')).toBe('https://youtu.be/abc?t=84s')
    expect(watch.textContent).toContain('1:24')
    expect(container.textContent).toContain('spoken')
    expect(container.textContent).toContain('YouTube')
    expect(container.textContent).toContain('12 min')      // 720s
    expect(container.textContent).toContain('first 5 minutes') // clip 300s
  })

  it('auto-unticks a low-confidence place and summarises how many are unsure', () => {
    render(VIDEO)
    const boxes = [...container.querySelectorAll('input[type="checkbox"]')]
    const checked = boxes.map((b) => b.checked)
    expect(checked).toEqual([true, false]) // Colosseum ticked, Maybe Bar unsure → unticked
    expect(tid('search.import-unsure').textContent).toContain('Unsure about 1')
  })

  it('renders a designed empty state with next actions instead of a bare 0', () => {
    render({ ...VIDEO, places: [], unresolved: [] })
    expect(tid('search.import-empty-paste')).toBeTruthy()
    expect(tid('search.import-empty-another')).toBeTruthy()
    expect(tid('search.import-empty-manual')).toBeNull() // only when onManual given
    render({ ...VIDEO, places: [], unresolved: [] }, { onManual: vi.fn() })
    expect(tid('search.import-empty-manual')).toBeTruthy()
  })
})
