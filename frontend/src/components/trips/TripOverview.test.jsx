// @vitest-environment jsdom
import { describe, it, expect, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('react-router-dom', () => ({ useNavigate: () => vi.fn() }))
vi.mock('../../context/SearchDataContext', () => ({
  useSearchData: () => ({ setPendingPlan: vi.fn(), setPendingSearchData: vi.fn(), showResults: vi.fn() }),
}))
vi.mock('../../services/tripsApi', () => ({ getPrep: () => Promise.resolve({ items: [] }) }))
vi.mock('../../telemetry/client', () => ({ emit: vi.fn() }))
vi.mock('./CompletenessMeter', () => ({ default: () => null }))
// Capture the `editing` prop the inline plan editor receives.
const lastProps = vi.hoisted(() => ({ editing: undefined }))
vi.mock('../PlanViewModal', () => ({
  default: (props) => { lastProps.editing = props.editing; return <div data-tid="plan.inline-stub">{String(props.editing)}</div> },
}))

import '../../i18n'
import TripOverview from './TripOverview'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let container, root
function render(el) {
  container = document.createElement('div'); document.body.appendChild(container)
  root = createRoot(container)
  act(() => root.render(el))
}
afterEach(() => { act(() => root.unmount()); container.remove(); lastProps.editing = undefined })

const tid = (id) => document.body.querySelector(`[data-tid="${id}"]`)

const TRIP = { id: 7, phase: 'ready', destination: 'Lisbon', search_data: { origin: 'NYC', destination: 'Lisbon' } }
const PLAN = { id: 7, name: 'Lisbon in spring', search_data: TRIP.search_data, selections: { hotel: { name: 'Casa Azul' } } }

describe('TripOverview edit affordance', () => {
  it('starts read-only and toggles the inline editor into edit mode', () => {
    render(<TripOverview trip={TRIP} token="tok" plan={PLAN} planStatus="ready" />)
    // Read-only by default.
    expect(lastProps.editing).toBe(false)
    expect(tid('trip.overview.edit')).not.toBeNull()
    // Click Edit → the inline editor receives editing=true.
    act(() => tid('trip.overview.edit').click())
    expect(lastProps.editing).toBe(true)
    expect(tid('trip.overview.editDone')).not.toBeNull()
    // Toggle back.
    act(() => tid('trip.overview.editDone').click())
    expect(lastProps.editing).toBe(false)
  })
})
