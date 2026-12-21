import { useTranslation } from 'react-i18next'
import { Pencil, Check } from 'lucide-react'

/**
 * The Overview "Edit plan" affordance: a single toggle that switches the inline
 * plan editor between a read-only view and the full editor (rename, remove any
 * item, edit itinerary slots and notes). Props: {editing, onToggle}.
 */
export default function EditPlanToggle({ editing, onToggle }) {
  const { t } = useTranslation('trip')
  return (
    <div className="flex flex-col items-start gap-2 rounded-2xl border border-white/60 bg-white/80 p-4 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-sm text-gray-600">{editing ? t('overview.editHint') : t('overview.editReadHint')}</p>
      <button
        type="button"
        onClick={onToggle}
        aria-pressed={editing}
        data-tid={editing ? 'trip.overview.editDone' : 'trip.overview.edit'}
        className={`inline-flex min-h-[44px] shrink-0 items-center gap-2 rounded-lg px-5 text-sm font-semibold transition-colors ${
          editing
            ? 'bg-teal-700 text-white hover:bg-teal-800'
            : 'border border-teal-700 text-teal-700 hover:bg-teal-50'
        }`}
      >
        {editing ? (
          <><Check size={16} aria-hidden="true" /> {t('overview.editDone')}</>
        ) : (
          <><Pencil size={16} aria-hidden="true" /> {t('overview.edit')}</>
        )}
      </button>
    </div>
  )
}
