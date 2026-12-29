import { localeField, workerError } from '../services/api'

// Minimal streaming client for the workspace co-pilot drawer.
//
// It reuses the exact same Web Worker (`chatWorker.js`) and `/api/chat`
// endpoint as the full Chat page, so the co-pilot is a thin, context-aware
// conversation rather than a second chat implementation. The difference is
// scope: the co-pilot only renders the conversational text stream, so the
// structured planning/section events the full page handles are forwarded via
// `onEvent` but otherwise ignored here.
//
// Passing the workspace's live `searchResults` (and the user's current
// `selections`) as context is what makes the co-pilot answer about the trip
// the user is looking at, without having to re-run a search.
//
// Returns a cleanup function that terminates the worker (call it on unmount or
// to stop a stream early).
export function streamCoPilot(
  {
    messages, token, selections, searchResults, sessionContext, intent,
    // Co-pilot v2 (additive; older backends ignore unknown fields)
    pageContext, clientCapabilities, action,
  },
  { onDelta, onEvent, onDone, onError } = {},
) {
  const worker = new Worker(
    new URL('../workers/chatWorker.js', import.meta.url),
    { type: 'module' },
  )

  worker.onmessage = ({ data }) => {
    if (data.type === '__error') {
      onError?.(workerError(data, token))
      worker.terminate()
    } else if (data.type === '__stream_end') {
      onDone?.()
      worker.terminate()
    } else if (data.type === 'delta') {
      onDelta?.(data.text || '', false)
    } else if (data.type === 'message' || data.type === 'result') {
      // Non-streaming fallback: a single full-text payload replaces the buffer.
      if (data.text) onDelta?.(data.text, true)
    } else if (data.type === 'error') {
      onError?.(new Error(data.message || data.detail || 'Chat error'))
    } else {
      onEvent?.(data)
    }
  }

  worker.onerror = (e) => {
    onError?.(new Error(e.message || 'Worker error'))
    worker.terminate()
  }

  worker.postMessage({
    url: '/api/chat',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({
      messages,
      selections: selections || {},
      search_results: searchResults || {},
      session_context: sessionContext || {},
      // An explicit co-pilot action (e.g. "itinerary_qa" for the timeline
      // Swap / Why-here pills) so the backend answers about the existing
      // itinerary instead of re-running a full plan. Older backends ignore it.
      ...(intent ? { intent } : {}),
      // Co-pilot v2: where the traveller is, what this client can render, and a
      // tapped confirm/action chip. All additive; older backends ignore them.
      ...(pageContext ? { page_context: pageContext } : {}),
      ...(clientCapabilities ? { client_capabilities: clientCapabilities } : {}),
      ...(action ? { action } : {}),
      ...localeField(),
    }),
  })

  return () => worker.terminate()
}
