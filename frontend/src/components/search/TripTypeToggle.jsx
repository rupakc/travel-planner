import { useId } from 'react'
import { useTranslation } from 'react-i18next'
import { ArrowLeftRight, ArrowRight } from 'lucide-react'
import { normalizeTripType } from '../../utils/tripOptions'

const OPTIONS = [
  { value: 'round_trip', icon: ArrowLeftRight },
  { value: 'one_way', icon: ArrowRight },
]

/**
 * Round trip / One way segmented radio group (TravelSearchRequest
 * `trip_type`). Native radios inside a radiogroup, so arrow keys move the
 * choice and screen readers announce "1 of 2". A pill slides behind the
 * chosen option (still for reduced motion).
 *
 * @param {object} props
 * @param {'round_trip'|'one_way'} props.value
 * @param {(value: 'round_trip'|'one_way') => void} props.onChange
 * @param {string} [props.tidPrefix] telemetry name prefix, e.g. `search`
 * @param {string} [props.className]
 */
export default function TripTypeToggle({ value, onChange, tidPrefix = 'search', className = '' }) {
  const { t } = useTranslation('search')
  const name = useId()
  const labelId = `${name}-label`
  const current = normalizeTripType(value)
  const oneWay = current === 'one_way'

  return (
    <div className={className}>
      <span id={labelId} className="sr-only">{t('tripOptions.tripType.label')}</span>
      <div role="radiogroup" aria-labelledby={labelId} data-tid={`${tidPrefix}.trip-type`}
        className="relative grid w-full grid-cols-2 rounded-xl bg-gray-100 p-1 sm:w-auto sm:min-w-[18rem] sm:inline-grid">
        {/* Sliding highlight behind the checked option */}
        <span aria-hidden="true"
          className={`pointer-events-none absolute inset-y-1 left-1 w-[calc(50%-0.25rem)] rounded-lg bg-white shadow ring-1 ring-black/5 transition-transform duration-300 ease-out motion-reduce:transition-none ${oneWay ? 'translate-x-full' : 'translate-x-0'}`} />
        {OPTIONS.map(({ value: option, icon: Icon }) => {
          const checked = current === option
          return (
            <label key={option}
              className={`relative z-10 flex min-h-[44px] cursor-pointer select-none items-center justify-center gap-1.5 rounded-lg px-3 text-sm font-medium transition-colors focus-within:ring-2 focus-within:ring-teal-400 ${checked ? 'text-gray-900' : 'text-gray-500 hover:text-gray-700'}`}>
              <input type="radio" name={name} value={option} checked={checked}
                onChange={() => onChange(option)}
                data-tid={`${tidPrefix}.trip-type-${option === 'one_way' ? 'one-way' : 'round-trip'}`}
                className="sr-only" />
              <Icon size={14} aria-hidden="true"
                className={`shrink-0 transition-transform duration-300 motion-reduce:transition-none ${checked ? 'text-teal-600 scale-110' : ''}`} />
              <span className="text-center leading-tight">{t(`tripOptions.tripType.${option === 'one_way' ? 'oneWay' : 'roundTrip'}`)}</span>
            </label>
          )
        })}
      </div>
    </div>
  )
}
