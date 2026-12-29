import { useCallback, useEffect, useRef, useState } from 'react'
import { getPlanVotes, openPlanEvents, sendPlanPresence, setPlanVote } from '../services/api'
import { normalizeTallies, viewerNames, voteKey } from '../utils/collab'

const PRESENCE_MS = 20000

/**
 * Live collaboration for one shared plan: opens the SSE stream (auto-reconnect
 * with backoff), sends presence heartbeats, tracks viewers / version / votes,
 * and fires `onRemoteUpdate(event)` when someone else saves. Everything is a
 * no-op — and nothing is fetched — unless `enabled` (feature-detected by the
 * caller via `features.collab_live`), so an older backend is never called.
 */
export function useCollab({ planId, token, enabled, votingEnabled, onRemoteUpdate } = {}) {
  const [viewers, setViewers] = useState([])
  const [version, setVersion] = useState(null)
  const [lastEditedBy, setLastEditedBy] = useState(null)
  const [votes, setVotes] = useState({ tallies: {}, mine: {} })
  const editingRef = useRef(false)
  const updateRef = useRef(onRemoteUpdate)
  updateRef.current = onRemoteUpdate

  const on = !!(enabled && planId && token)
  const votingOn = !!(on && votingEnabled)

  const refreshVotes = useCallback(() => {
    if (!votingOn) return
    getPlanVotes(token, planId)
      .then((v) => { if (v) setVotes({ tallies: normalizeTallies(v.tallies), mine: v.mine || {} }) })
      .catch(() => {})
  }, [votingOn, token, planId])

  // SSE live stream, with reconnect.
  useEffect(() => {
    if (!on) return undefined
    let alive = true
    let stop = null
    let backoff = 2000
    const connect = () => {
      stop = openPlanEvents(token, planId, {
        onEvent: (ev) => {
          backoff = 2000
          if (!ev || typeof ev !== 'object') return
          if (ev.type === 'hello') {
            setViewers(viewerNames(ev.viewers))
            if (ev.version != null) setVersion(ev.version)
          } else if (ev.type === 'presence') {
            setViewers(viewerNames(ev.viewers))
          } else if (ev.type === 'plan_updated') {
            if (ev.version != null) setVersion(ev.version)
            setLastEditedBy(ev.by || null)
            updateRef.current?.(ev)
          } else if (ev.type === 'votes_updated') {
            refreshVotes()
          }
        },
        onError: () => {
          if (!alive) return
          const wait = backoff
          backoff = Math.min(backoff * 2, 30000)
          setTimeout(() => { if (alive) connect() }, wait)
        },
      })
    }
    connect()
    return () => { alive = false; stop?.() }
  }, [on, token, planId, refreshVotes])

  // Presence heartbeat.
  useEffect(() => {
    if (!on) return undefined
    let alive = true
    const beat = () => sendPlanPresence(token, planId, editingRef.current)
      .then((r) => { if (alive && r?.viewers) setViewers(viewerNames(r.viewers)) })
      .catch(() => {})
    beat()
    const id = setInterval(beat, PRESENCE_MS)
    return () => { alive = false; clearInterval(id) }
  }, [on, token, planId])

  // Initial vote load.
  useEffect(() => { refreshVotes() }, [refreshVotes])

  const setEditing = useCallback((v) => { editingRef.current = !!v }, [])

  /** Cast `vote` (+1/-1) or clear (`0`) one item's vote, optimistically. */
  const castVote = useCallback(async (itemKind, itemKey, vote, label) => {
    if (!votingOn) return
    const key = voteKey(itemKind, itemKey)
    setVotes((prev) => {
      const mine = { ...(prev.mine || {}) }
      const tallies = { ...(prev.tallies || {}) }
      const prevVote = mine[key] || 0
      const cur = tallies[key] || { up: 0, down: 0, score: 0 }
      const next = { up: cur.up, down: cur.down }
      if (prevVote === 1) next.up -= 1
      if (prevVote === -1) next.down -= 1
      if (vote === 1) next.up += 1
      if (vote === -1) next.down += 1
      next.score = next.up - next.down
      tallies[key] = next
      if (vote === 0) delete mine[key]; else mine[key] = vote
      return { tallies, mine }
    })
    try { await setPlanVote(token, planId, { item_kind: itemKind, item_key: itemKey, vote, label }) }
    catch { /* a refresh will correct the optimistic guess */ }
    refreshVotes()
  }, [votingOn, token, planId, refreshVotes])

  return { viewers, version, setVersion, lastEditedBy, votes, setEditing, castVote, refreshVotes, active: on }
}
