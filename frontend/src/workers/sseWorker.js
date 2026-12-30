// SSE Web Worker — parses the event stream off the main thread
import { responseErrorInfo } from '../utils/httpError.js'

self.onmessage = async ({ data: { url, body, headers } }) => {
  // Once the response body is streaming, a thrown error is a severed connection
  // (TCP reset, proxy drop, instance rollout) rather than a request failure. On
  // the production SSE path (Caddy proxy + per-minute image rollouts that drain
  // streams) this is routine, so we must treat it exactly like a clean
  // mid-stream cut — let the page retry and keep the sections already delivered
  // — instead of surfacing it as a fatal "network error". Only a failure before
  // the stream is established is a real error worth showing.
  let streaming = false
  let sawDone = false
  try {
    const response = await fetch(url, { method: 'POST', headers, body })
    if (!response.ok) {
      // The page translates `code` (workers have no i18n) and reports a
      // 401 session_revoked with the token it sent.
      const { status, code, detail } = await responseErrorInfo(response)
      // `detail` (nullable) is the server's own message; `message` keeps the
      // `HTTP <status>` fallback for callers that only read it. Consumers that
      // want friendly copy when the server said nothing read `detail`.
      self.postMessage({ type: '__error', message: detail || `HTTP ${status}`, detail: detail || null, code, status })
      return
    }
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    streaming = true

    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop()
      for (const line of lines) {
        if (!line.startsWith('data: ')) continue   // skip keepalive comments
        try {
          const parsed = JSON.parse(line.slice(6))
          if (parsed.type === 'done') sawDone = true
          self.postMessage(parsed)
        } catch (_) { /* skip malformed lines */ }
      }
    }
    // A stream that ends without the server's final `done` event was severed
    // mid-run (instance rollout, proxy drop, network blip) — the page must be
    // able to tell the difference so it can retry instead of leaving the
    // not-yet-arrived sections blank forever.
    self.postMessage({ type: sawDone ? '__stream_end' : '__interrupted' })
  } catch (err) {
    // Mid-stream throw → the connection dropped after it was established: this
    // is the same situation as a clean severance, so report it as such (retry +
    // keep delivered sections). If `done` already arrived the run is complete.
    if (streaming) {
      self.postMessage({ type: sawDone ? '__stream_end' : '__interrupted' })
    } else {
      self.postMessage({ type: '__error', message: err.message })
    }
  }
}
