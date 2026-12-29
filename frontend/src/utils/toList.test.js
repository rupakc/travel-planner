import { describe, it, expect } from 'vitest'
import { asStringList } from './toList'

describe('asStringList', () => {
  it('keeps a clean string array, trimming and dropping empties', () => {
    expect(asStringList(['Vegan', ' Halal ', '', null, '  '])).toEqual(['Vegan', 'Halal'])
  })

  it('wraps a bare string into a single-element list (the crashing case)', () => {
    expect(asStringList('Vegan')).toEqual(['Vegan'])
  })

  it('coerces numbers to strings', () => {
    expect(asStringList([1, 2])).toEqual(['1', '2'])
    expect(asStringList(3)).toEqual(['3'])
  })

  it('returns an empty array for null, undefined, empty string and objects', () => {
    expect(asStringList(null)).toEqual([])
    expect(asStringList(undefined)).toEqual([])
    expect(asStringList('')).toEqual([])
    expect(asStringList('   ')).toEqual([])
    expect(asStringList({})).toEqual([])
    expect(asStringList([{ a: 1 }, 'ok'])).toEqual(['ok'])
  })
})
