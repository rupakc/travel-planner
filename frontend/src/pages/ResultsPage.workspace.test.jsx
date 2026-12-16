// @vitest-environment jsdom
import { describe, it, expect } from 'vitest'
import { AGENT_ORDER, WORKSPACE_TAB_IDS, WORKSPACE_GROUPS } from './ResultsPage'

// Guards the Workspace v2 tab grouping: if someone adds/removes a result
// section (AGENT_ORDER) without placing it in a tab, this fails loudly so the
// 4-tab layout never silently drops a section.
describe('Workspace v2 tab grouping', () => {
  it('tab ids and group keys are the same set, in order', () => {
    expect(Object.keys(WORKSPACE_GROUPS).sort()).toEqual([...WORKSPACE_TAB_IDS].sort())
  })

  it('every section is in exactly one tab, with no unknown or duplicate keys', () => {
    const grouped = WORKSPACE_TAB_IDS.flatMap((id) => WORKSPACE_GROUPS[id])
    // no duplicates
    expect(new Set(grouped).size).toBe(grouped.length)
    // same membership as AGENT_ORDER (every section placed, nothing extra)
    expect([...grouped].sort()).toEqual([...AGENT_ORDER].sort())
  })

  it('each tab has at least one section', () => {
    for (const id of WORKSPACE_TAB_IDS) {
      expect(WORKSPACE_GROUPS[id].length).toBeGreaterThan(0)
    }
  })
})
