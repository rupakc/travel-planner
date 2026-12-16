// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (k) => k }) }))

import WalletSummary from './WalletSummary'

globalThis.IS_REACT_ACT_ENVIRONMENT = true

describe('WalletSummary', () => {
  let container, root
  const render = (props) => act(() => root.render(<WalletSummary {...props} />))
  const q = (tid) => container.querySelector(`[data-tid="${tid}"]`)
  beforeEach(() => { container = document.createElement('div'); document.body.appendChild(container); root = createRoot(container) })
  afterEach(() => { act(() => root.unmount()); container.remove() })

  it('shows a visa chip with the type and a currency chip with the USD rate', () => {
    render({
      visa: { requirement: { visa_type: 'visa-free' } },
      forex: { local_currency: { code: 'JPY' }, exchange_rates: [{ from_currency: 'USD', rate: 150 }] },
    })
    expect(q('workspace.wallet.visa').textContent).toContain('visa free')
    expect(q('workspace.wallet.currency').textContent).toContain('1 USD ≈ 150 JPY')
  })

  it('falls back to the currency code when no USD rate is present', () => {
    render({ forex: { local_currency: { code: 'EUR' } } })
    expect(q('workspace.wallet.currency').textContent).toContain('EUR')
    expect(q('workspace.wallet.currency').textContent).not.toContain('USD')
  })

  it('shows eSIM and emergency chips when available', () => {
    render({ sim: { plans: [{}, {}] }, emergency: { emergency_numbers: { general: '112' } } })
    expect(q('workspace.wallet.esim')).toBeTruthy()
    expect(q('workspace.wallet.emergency').textContent).toContain('112')
  })

  it('renders nothing when no wallet data is present', () => {
    render({})
    expect(q('workspace.wallet-summary')).toBeNull()
  })

  it('omits chips whose data is missing', () => {
    render({ visa: { requirement: { visa_type: 'e-visa' } } })
    expect(q('workspace.wallet.visa')).toBeTruthy()
    expect(q('workspace.wallet.currency')).toBeNull()
    expect(q('workspace.wallet.esim')).toBeNull()
    expect(q('workspace.wallet.emergency')).toBeNull()
  })
})
