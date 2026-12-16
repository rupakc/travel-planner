import { useTranslation } from 'react-i18next'
import { Stamp, Banknote, Smartphone, Phone } from 'lucide-react'

// Traffic-light "at a glance" strip for the Logistics & Wallet tab: compact
// chips summarising the trip's wallet facts (visa status, currency + USD rate,
// eSIM availability, emergency number), each shown only when its data is
// present. The full sections render below; this is the summary-first layer.
const VISA_TONE = {
  'visa-free': 'emerald',
  'visa-on-arrival': 'sky',
  'e-visa': 'amber',
  'visa-required': 'rose',
}
const TONE = {
  emerald: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  sky: 'bg-sky-50 text-sky-700 border-sky-200',
  amber: 'bg-amber-50 text-amber-700 border-amber-200',
  rose: 'bg-rose-50 text-rose-700 border-rose-200',
  gray: 'bg-gray-50 text-gray-700 border-gray-200',
}

function Chip({ tone = 'gray', icon: Icon, label, value, tid }) {
  return (
    <div data-tid={tid} className={`inline-flex items-center gap-2 rounded-xl border px-3 py-2 ${TONE[tone] || TONE.gray}`}>
      {Icon && <Icon size={15} className="shrink-0" aria-hidden="true" />}
      <span className="text-[11px] font-semibold uppercase tracking-wide opacity-70">{label}</span>
      <span className="text-sm font-medium">{value}</span>
    </div>
  )
}

export default function WalletSummary({ visa, forex, sim, emergency }) {
  const { t } = useTranslation('sections')
  const chips = []

  const vt = visa?.requirement?.visa_type
  if (vt) {
    chips.push(
      <Chip key="visa" tid="workspace.wallet.visa" tone={VISA_TONE[vt] || 'gray'} icon={Stamp}
        label={t('page.wallet.visa')} value={vt.replace(/-/g, ' ')} />
    )
  }

  const cur = forex?.local_currency
  if (cur?.code) {
    const usd = (forex?.exchange_rates || []).find((r) => r?.from_currency === 'USD' && r?.rate != null)
    chips.push(
      <Chip key="currency" tid="workspace.wallet.currency" tone="gray" icon={Banknote}
        label={t('page.wallet.currency')} value={usd ? `1 USD ≈ ${usd.rate} ${cur.code}` : cur.code} />
    )
  }

  if (sim?.plans?.length) {
    chips.push(
      <Chip key="esim" tid="workspace.wallet.esim" tone="sky" icon={Smartphone}
        label={t('page.wallet.esim')} value={t('page.wallet.available')} />
    )
  }

  const en = emergency?.emergency_numbers
  const primary = en && (en.universal || en.general || en.police)
  if (typeof primary === 'string' && primary.trim()) {
    chips.push(
      <Chip key="emergency" tid="workspace.wallet.emergency" tone="rose" icon={Phone}
        label={t('page.wallet.emergency')} value={primary} />
    )
  }

  if (!chips.length) return null
  return <div data-tid="workspace.wallet-summary" className="flex flex-wrap gap-2">{chips}</div>
}
