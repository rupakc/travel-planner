import { useId } from 'react'
import { useTranslation } from 'react-i18next'
import { carbonBand, normalizeCarbonAppetite } from '../../utils/tripOptions'

/**
 * "Carbon footprint" dial (TravelSearchRequest `carbon_appetite`, 0..1),
 * built exactly like the Discovery style (serendipity) dial on the Search
 * page: same range input, step, accent and band chip, plus a one-line note
 * saying what the chosen band changes.
 *
 * @param {object} props
 * @param {number} props.value 0 = minimise emissions … 1 = flexible
 * @param {(value: number) => void} props.onChange
 * @param {string} [props.tidPrefix] telemetry name prefix, e.g. `search`
 * @param {string} [props.labelClass] the host form's label classes
 */
export default function CarbonAppetiteSlider({
  value, onChange, tidPrefix = 'search', labelClass = 'block text-sm font-medium text-gray-700 mb-1',
}) {
  const { t } = useTranslation('search')
  const id = useId()
  const hintId = `${id}-hint`
  const current = normalizeCarbonAppetite(value)
  const band = carbonBand(current)
  const bandLabel = t(`tripOptions.carbon.band.${band}`)

  return (
    <div>
      <div className="flex items-center justify-between mb-1">
        <label htmlFor={id} className={labelClass}>{t('tripOptions.carbon.label')}</label>
        {/* Re-keyed so the chip pops when the band changes (still for reduced motion) */}
        <span key={band} data-band={band} className="alert-pop text-xs font-semibold text-teal-600">
          {bandLabel}
        </span>
      </div>
      <input id={id} data-tid={`${tidPrefix}.carbon-appetite`}
        type="range" min="0" max="1" step="0.05"
        value={current}
        onChange={e => onChange(normalizeCarbonAppetite(parseFloat(e.target.value)))}
        className="w-full accent-teal-600 cursor-pointer"
        aria-label={t('tripOptions.carbon.aria')}
        aria-valuetext={bandLabel}
        aria-describedby={hintId}
      />
      <div className="flex justify-between text-[11px] text-gray-400 mt-0.5" aria-hidden="true">
        <span>{t('tripOptions.carbon.low')}</span>
        <span>{t('tripOptions.carbon.balanced')}</span>
        <span>{t('tripOptions.carbon.flexible')}</span>
      </div>
      <p id={hintId} className="mt-1.5 text-xs text-gray-500">{t(`tripOptions.carbon.hint.${band}`)}</p>
    </div>
  )
}
