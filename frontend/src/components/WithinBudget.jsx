import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { fmtNumber } from '../i18n/format'
import { BUDGET_KINDS, budgetOf, sectionWithinBudget } from '../utils/budgetFit'

/**
 * Shows a results section within the trip budget by default.
 *
 * An item that, by itself, costs the party more than the whole trip budget is
 * left out of the list, and one plain sentence says how many were left out
 * and why, with a text button to show them (and to hide them again). When
 * not one item fits, the sentence says so and the cheapest few stay. Items
 * without a price, items in My Plan and places the traveller asked for by
 * name are always shown. Without a budget this renders the section as it is.
 *
 * `children` is a function that receives the section data to draw.
 */
export default function WithinBudget({ section, data, searchData, selections, className = 'px-4 pt-3', children }) {
  const { t } = useTranslation('results')
  const [revealed, setRevealed] = useState(false)
  const view = useMemo(
    () => sectionWithinBudget(section, data, searchData, { selections, revealed }),
    [section, data, searchData, selections, revealed],
  )
  if (!BUDGET_KINDS[section] || !view.over) return children(data)
  const budget = fmtNumber(Math.round(budgetOf(searchData)), { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })
  let sentence
  if (view.allOver) sentence = t(view.hidden ? 'budgetFit.noneFitsCheapest' : 'budgetFit.noneFits', { budget })
  else if (view.hidden) sentence = t(`budgetFit.hidden.${section}`, { count: view.hidden, budget })
  else sentence = t(`budgetFit.shown.${section}`, { count: view.over, budget })
  // Nothing to toggle when not one fits and every one is already on screen
  const canToggle = view.hidden > 0 || revealed
  return (
    <>
      <p className={`${className} text-xs text-gray-600 break-words`} role="status" data-testid={`budget-fit-${section}`}>
        {sentence}{' '}
        {canToggle && (
          <button type="button" data-tid={revealed ? 'results.budget-fit.hide' : 'results.budget-fit.show'}
            onClick={() => setRevealed((v) => !v)}
            className="inline underline font-medium text-teal-700 hover:text-teal-900 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500 rounded">
            {revealed ? t('budgetFit.hideThem') : t(view.allOver ? 'budgetFit.showAll' : 'budgetFit.showThem')}
          </button>
        )}
      </p>
      {children(view.data)}
    </>
  )
}
