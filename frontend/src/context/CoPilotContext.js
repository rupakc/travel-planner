import { createContext, useContext } from 'react'

// Lets deep content (e.g. itinerary activity cards in the shared TimelineView)
// offer "ask the co-pilot" actions without prop-drilling a handler through
// every layer. The value is a function `askCoPilot(prompt: string)` that opens
// the global co-pilot drawer seeded with `prompt`. Provided app-wide by
// CoPilotProvider, so it is available on every page.
export const CoPilotContext = createContext(null)

// Lets the currently active page register the trip context (searchData,
// selections, results) the co-pilot should reason about. The value is a
// function `setCoPilotContext(ctx)`; pages call it from an effect. Defaults to a
// no-op so consumers outside the provider are safe.
export const CoPilotRegisterContext = createContext(() => {})

export function useCoPilot() {
  return useContext(CoPilotContext)
}

export function useRegisterCoPilot() {
  return useContext(CoPilotRegisterContext)
}
