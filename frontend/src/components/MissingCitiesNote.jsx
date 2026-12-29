import { useTranslation } from 'react-i18next'
import { Info } from 'lucide-react'

// A subtle, honest info note for the per-city list sections (hotels, activities,
// places to see, shopping, gastronomy, events, walking tours). The backend adds
// `data.missing_cities` — the display names of requested stops that returned zero
// items, in trip order — only on multi-city trips when something is missing. We
// surface it at the top of the section body so a missing stopover is never
// silent (the user-visible "suspenders" to the server-side check).
//
// It is deliberately NOT an error state and NOT a verification badge: a muted
// amber note (the same light palette as OverBudgetTag, remapped per theme by
// tokens.css, so no `dark:` utilities are needed) with a small info icon that
// wraps on narrow screens. Returns null when there is nothing to report, so
// callers can render it unconditionally. `className` lets a grid caller span it
// full width (e.g. "md:col-span-2").
export default function MissingCitiesNote({ cities, className = '' }) {
  const { t } = useTranslation('results')
  const list = Array.isArray(cities) ? cities.filter(Boolean) : []
  if (!list.length) return null
  return (
    <div data-testid="missing-cities-note" role="note"
      className={`flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800 ${className}`}>
      <Info size={14} className="mt-0.5 shrink-0 text-amber-500" aria-hidden="true" />
      <span className="min-w-0 whitespace-normal break-words">{t('missingCities', { cities: list.join(', ') })}</span>
    </div>
  )
}
