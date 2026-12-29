import { describe, it, expect } from 'vitest'
import { changedSections, isDirty, normalizeTallies, rebase, viewerNames, voteKey } from './collab'

describe('changedSections', () => {
  it('is empty when nothing changed', () => {
    const s = { hotel: { name: 'A' }, activities: [{ name: 'x' }] }
    expect(changedSections(s, { ...s })).toEqual({})
  })

  it('returns only the keys whose value changed', () => {
    const base = { hotel: { name: 'A' }, activities: [{ name: 'x' }] }
    const cur = { hotel: { name: 'B' }, activities: [{ name: 'x' }] }
    expect(changedSections(base, cur)).toEqual({ hotel: { name: 'B' } })
  })

  it('maps a removed key to null so the server clears it', () => {
    expect(changedSections({ sim: { p: 1 } }, {})).toEqual({ sim: null })
  })

  it('treats a newly added key as a change', () => {
    expect(changedSections({}, { tips: ['t'] })).toEqual({ tips: ['t'] })
  })

  it('handles null/undefined inputs', () => {
    expect(changedSections(null, null)).toEqual({})
    expect(changedSections(undefined, { a: 1 })).toEqual({ a: 1 })
  })
})

describe('isDirty', () => {
  it('false when equal, true when different', () => {
    expect(isDirty({ a: 1 }, { a: 1 })).toBe(false)
    expect(isDirty({ a: 1 }, { a: 2 })).toBe(true)
  })
})

describe('rebase', () => {
  it('keeps the server sections the user did not touch and re-applies the ones they did', () => {
    // base: what we loaded; server added a hotel; we edited activities.
    const base = { hotel: { name: 'A' }, activities: ['a'] }
    const server = { hotel: { name: 'A' }, activities: ['a'], events: ['gig'] } // someone added events
    const mine = { hotel: { name: 'A' }, activities: ['a', 'b'] }               // we added b
    const { selections, patch } = rebase(server, base, mine)
    // our activity edit wins, their events survive
    expect(selections.activities).toEqual(['a', 'b'])
    expect(selections.events).toEqual(['gig'])
    expect(patch).toEqual({ activities: ['a', 'b'] })
  })

  it('two editors on different sections never collide', () => {
    const base = { hotel: null, activities: [] }
    const server = { hotel: { name: 'Server hotel' }, activities: [] }
    const mine = { hotel: null, activities: [{ name: 'mine' }] }
    const { selections } = rebase(server, base, mine)
    expect(selections.hotel).toEqual({ name: 'Server hotel' })
    expect(selections.activities).toEqual([{ name: 'mine' }])
  })
})

describe('voteKey', () => {
  it('joins kind and key', () => {
    expect(voteKey('activity', 'Sushi tour')).toBe('activity:Sushi tour')
  })
})

describe('normalizeTallies', () => {
  it('turns the backend list into a map keyed kind:key', () => {
    const raw = [
      { item_kind: 'activity', item_key: 'Sushi', up: 2, down: 1, score: 1, label: 'Sushi' },
      { item_kind: 'place', item_key: 'Park', up: 0, down: 0, score: 0, label: 'Park' },
    ]
    const m = normalizeTallies(raw)
    expect(m['activity:Sushi']).toEqual({ up: 2, down: 1, score: 1, label: 'Sushi' })
    expect(m['place:Park'].up).toBe(0)
  })

  it('tolerates an already-keyed object and junk', () => {
    expect(normalizeTallies({ 'a:b': { up: 1 } })['a:b']).toEqual({ up: 1, down: 0, score: 0, label: '' })
    expect(normalizeTallies(null)).toEqual({})
    expect(normalizeTallies(undefined)).toEqual({})
  })
})

describe('viewerNames', () => {
  it('reads usernames from viewer objects', () => {
    expect(viewerNames([{ username: 'alice', role: 'editor', editing: true }, { username: 'bob' }])).toEqual(['alice', 'bob'])
  })

  it('tolerates bare strings and drops blanks', () => {
    expect(viewerNames(['alice', { username: '' }, null, 'bob'])).toEqual(['alice', 'bob'])
    expect(viewerNames(null)).toEqual([])
  })
})
