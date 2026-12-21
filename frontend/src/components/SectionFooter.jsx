import { useTranslation } from 'react-i18next'
import { ChevronUp, Minimize2 } from 'lucide-react'

// End-of-section navigation row. The integrator renders this at the bottom of
// every open collapsible section body across all three workspace tabs
// (Discover, Itinerary Studio, Logistics & Wallet). Once a user has scrolled to
// the end of a long section, these two controls let them collapse it or jump
// back to its header without a long scroll.
//
// Props:
//   onCollapse()   — collapse this section (wire to the section's onToggle)
//   onScrollTop()  — scroll the section header back into view
//   tidPrefix      — telemetry id prefix; buttons emit `<tidPrefix>.collapse`
//                    and `<tidPrefix>.top`
//
// Buttons are 48px-tall (h-12), keyboard-focusable with visible focus rings,
// carry aria-labels, and read correctly in light and dark via Tailwind tokens.
export default function SectionFooter({ onCollapse, onScrollTop, tidPrefix }) {
  const { t } = useTranslation('sections')
  const collapseLabel = t('sectionFooter.collapse')
  const topLabel = t('sectionFooter.top')
  const btn =
    'inline-flex items-center gap-1.5 h-12 min-h-12 px-3 rounded-lg text-sm font-medium ' +
    'text-gray-600 hover:text-gray-900 hover:bg-gray-100 ' +
    'dark:text-gray-300 dark:hover:text-white dark:hover:bg-gray-800 ' +
    'focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 ' +
    'transition-colors'

  return (
    <div className="mt-4 pt-3 flex items-center justify-end gap-1 border-t border-gray-200 dark:border-gray-700">
      <button
        type="button"
        onClick={onScrollTop}
        aria-label={topLabel}
        data-tid={`${tidPrefix}.top`}
        className={btn}
      >
        <ChevronUp size={16} aria-hidden="true" />
        <span>{topLabel}</span>
      </button>
      <button
        type="button"
        onClick={onCollapse}
        aria-label={collapseLabel}
        data-tid={`${tidPrefix}.collapse`}
        className={btn}
      >
        <Minimize2 size={16} aria-hidden="true" />
        <span>{collapseLabel}</span>
      </button>
    </div>
  )
}
