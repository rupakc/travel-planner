// The saved Preferences `budget_category` (low / medium / high) is a spending
// style: a hint for the kind of stays, food and activities we suggest. It is
// never an amount of money. It used to be turned into $1,000 / $3,000 / $8,000
// and typed into the Search form's budget, whatever the party size or the
// length of the trip, so the agents and the budget checks treated a figure
// nobody typed as the traveller's wish. Nothing here returns an amount.

const STYLES = ['low', 'medium', 'high']

/** The stored style when it is a known one, else null. */
export function savedSpendingStyle(preferences) {
  const style = preferences?.budget_category
  return STYLES.includes(style) ? style : null
}

/**
 * What the Search form's sync-back sends for the style: the stored one,
 * unchanged, or nothing when it is not known (the backend then keeps what it
 * has). A budget typed for one trip never rewrites it.
 */
export function spendingStylePayload(preferences, { backendKeeps = false } = {}) {
  // A backend that keeps the stored style when it is left out gets nothing:
  // this tab's copy may be older than a choice made on another device.
  if (backendKeeps) return {}
  const style = savedSpendingStyle(preferences)
  return style ? { budget_category: style } : {}
}

/**
 * The style the backend will pass to the agents as a hint for this search
 * ('low' or 'high'), else null. Mirrors the backend rule
 * (services/party.apply_spending_style): only when the backend does this at
 * all (`features.spending_style`), only without a budget (a typed budget is
 * the wish), and never 'medium', which is also the stored default of someone
 * who never chose.
 */
export function spendingStyleHint({ preferences, budget, enabled }) {
  if (!enabled) return null
  const amount = budget ? parseFloat(budget) : null
  if (amount) return null
  const style = savedSpendingStyle(preferences)
  return style === 'low' || style === 'high' ? style : null
}
