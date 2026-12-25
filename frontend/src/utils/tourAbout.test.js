import { describe, it, expect } from 'vitest'
import { tourAboutRows } from './tourAbout'
import en from '../i18n/locales/en/results.json'

const tr = (key) => key
const SNIPPET = 'Discover the Gothic Quarter on a relaxed stroll led by a local historian.'
const FULL = `${SNIPPET} We start at Plaça Nova. The walk ends near Santa Maria del Mar.`
const AI = 'A fuller text written from the record.'

describe('tourAboutRows', () => {
  it('prefers the tour page text over the listing description, whole', () => {
    expect(tourAboutRows({ about: FULL, description: SNIPPET }, tr)).toEqual([
      { type: 'paragraph', title: 'detail.about', text: FULL },
    ])
    expect(tourAboutRows({ description: `  ${SNIPPET}  ` }, tr)).toEqual([
      { type: 'paragraph', title: 'detail.about', text: SNIPPET },
    ])
  })

  it('adds the AI text in its own paragraph with the AI label ABOVE it (MIN4)', () => {
    expect(tourAboutRows({ description: SNIPPET, about_truncated: true, about_ai: AI }, tr)).toEqual([
      { type: 'paragraph', title: 'detail.about', text: SNIPPET },
      { type: 'note', text: 'detailAbout.aiNote' },
      { type: 'paragraph', text: AI },
    ])
  })

  it('titles a lone AI text as About and labels it above', () => {
    expect(tourAboutRows({ about_ai: AI, reason: 'r' }, tr)).toEqual([
      { type: 'note', text: 'detailAbout.aiNote' },
      { type: 'paragraph', title: 'detail.about', text: AI },
    ])
  })

  it('says the rest is on the provider page only for a flagged text without AI', () => {
    expect(tourAboutRows({ description: SNIPPET, about_truncated: true }, tr)).toEqual([
      { type: 'paragraph', title: 'detail.about', text: SNIPPET },
      { type: 'note', text: 'detailAbout.partialNote' },
    ])
    // Not flagged → no note.
    expect(tourAboutRows({ description: SNIPPET, about_truncated: 1 }, tr)).toEqual([
      { type: 'paragraph', title: 'detail.about', text: SNIPPET },
    ])
    expect(tourAboutRows({ description: SNIPPET, about_truncated: false }, tr)).toEqual([
      { type: 'paragraph', title: 'detail.about', text: SNIPPET },
    ])
  })

  it('falls back to the reason as a summary, unless the caller shows it', () => {
    expect(tourAboutRows({ reason: 'Fits your interests' }, tr)).toEqual([
      { type: 'paragraph', title: 'detailAbout.summary', text: 'Fits your interests' },
    ])
    expect(tourAboutRows({ reason: 'Fits your interests' }, tr, { summary: false })).toEqual([])
  })

  it('tolerates junk', () => {
    expect(tourAboutRows(null, tr)).toEqual([])
    expect(tourAboutRows({ about: 42, description: {}, about_ai: [] }, tr)).toEqual([])
  })

  it('never shortens: no slice, clamp or ellipsis is applied to long text', () => {
    const long = 'word '.repeat(4000).trim()
    const [row] = tourAboutRows({ about: long }, tr)
    expect(row.text).toBe(long)
    expect(row.text.endsWith('…')).toBe(false)
  })

  it('the sentences are plain sentences', () => {
    expect(en.detailAbout.aiNote).toBe("Written by AI from the details above; check the provider's page.")
    expect(en.detailAbout.partialNote).toMatch(/provider's description\. The rest is on their page\.$/)
  })
})
