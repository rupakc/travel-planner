import { createContext, useContext } from 'react'

// Lets deep content (e.g. itinerary activity cards in the shared TimelineView)
// offer "ask the co-pilot" actions without prop-drilling a handler through
// every layer. The value is a function `askCoPilot(prompt: string)` that opens
// the workspace co-pilot drawer seeded with `prompt`, or `null` when no
// co-pilot is available (e.g. the classic Results view) — consumers render
// their co-pilot affordances only when the value is non-null, so nothing
// changes outside the workspace.
export const CoPilotContext = createContext(null)

export function useCoPilot() {
  return useContext(CoPilotContext)
}
