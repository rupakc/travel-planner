import { Plane, TrainFront, Bus, Car } from 'lucide-react'
import { useTranslation } from 'react-i18next'

// The four transport modes, in display order. "mixed" is never a stored mode;
// selecting two or more is how a traveller asks for a combined journey.
const MODES = [
  { id: 'flight', Icon: Plane },
  { id: 'train', Icon: TrainFront },
  { id: 'bus', Icon: Bus },
  { id: 'car', Icon: Car },
]

const SELECTED =
  'bg-teal-700 border-teal-600 text-white shadow-sm ring-2 ring-teal-200 ring-offset-1'
const UNSELECTED =
  'bg-white border-gray-200 text-gray-600 hover:border-teal-300 hover:text-teal-600'

/**
 * Multi-select transport mode chips (Flights / Trains / Buses / Car) for the
 * Explore form. Controlled: `value` is a string[] of selected mode ids,
 * `onChange(next)` gets the new array. `hidden` (e.g. feature flag off) renders
 * nothing. No selection means today's default (flights) — the parent decides.
 */
export default function TransportModePicker({ value = [], onChange, hidden = false }) {
  const { t } = useTranslation('search')
  if (hidden) return null

  const toggle = (id) =>
    onChange(value.includes(id) ? value.filter((m) => m !== id) : [...value, id])

  return (
    <div>
      <label className="block text-sm font-medium text-gray-700 mb-1.5">
        {t('transport.label')}
      </label>
      <div className="flex flex-wrap gap-2" role="group" aria-label={t('transport.label')}>
        {MODES.map(({ id, Icon }) => {
          const selected = value.includes(id)
          return (
            <button
              key={id}
              type="button"
              role="checkbox"
              aria-checked={selected}
              data-tid={`search.transport-${id}`}
              onClick={() => toggle(id)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-sm font-medium border-2 transition-colors min-h-[44px] ${
                selected ? SELECTED : UNSELECTED
              }`}
            >
              <Icon className="w-4 h-4" aria-hidden="true" />
              {t(`transport.${id}`)}
            </button>
          )
        })}
      </div>
    </div>
  )
}
