// The "About" rows of a free walking tour's detail modal, shared by the
// Walking tours section and the best-value package so both show the same text.
//
// What is shown, in order (every field is feature-detected, so a record from
// an older backend renders exactly as before):
//   1. The provider's own words, complete and never clamped: the tour page's
//      full text (`about`) when present, else the listing `description`.
//   2. `about_ai`, only when the backend sent it: a fuller text the model wrote
//      from the tour's own record because the provider's text reached us cut
//      off. It sits UNDER the provider's words in its own paragraph, followed
//      by a plain sentence saying that AI wrote it. Never a badge.
//   3. With no AI text, a provider text flagged `about_truncated` gets a plain
//      sentence saying that the rest is on the provider's page (the modal's
//      Book button opens that page).
//   4. With no provider text at all, our short AI `reason`, titled as a summary
//      (`summary: false` skips this where the caller shows the reason itself).

const text = (v) => (typeof v === 'string' && v.trim() ? v.trim() : null)

export function tourAboutRows(tour, tr, { summary = true } = {}) {
  if (!tour || typeof tour !== 'object') return []
  const provider = text(tour.about) || text(tour.description)
  const ai = text(tour.about_ai)
  const rows = []
  if (provider) {
    rows.push({ type: 'paragraph', title: tr('detail.about'), text: provider })
    // No AI text: say the rest is on the provider's page (plain sentence, below).
    if (!ai && tour.about_truncated === true) rows.push({ type: 'note', text: tr('detailAbout.partialNote') })
  }
  if (ai) {
    // MIN4: the "written by AI" label comes ABOVE the AI text, so a top-down
    // reader meets the label before the AI prose.
    rows.push({ type: 'note', text: tr('detailAbout.aiNote') })
    rows.push({ type: 'paragraph', ...(provider ? {} : { title: tr('detail.about') }), text: ai })
  }
  if (!rows.length && summary && text(tour.reason)) {
    // Only our short AI reason exists: label it as a summary, not the provider's About.
    rows.push({ type: 'paragraph', title: tr('detailAbout.summary'), text: text(tour.reason) })
  }
  return rows
}
