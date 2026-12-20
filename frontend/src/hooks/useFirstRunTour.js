import { useEffect, useState } from 'react'
import { getAccount, putOnboarding } from '../services/accountApi'
import { announceGame } from '../game/announce'
import { isTourDone, markTourDone } from '../utils/tour'

/**
 * When to show a first-run tour.
 *
 * - Opens by itself once, `delayMs` after the page is `visible` and the user
 *   is `eligible` (e.g. has no search history yet), unless they finished or
 *   skipped it. "Done" is read from the signed-in account's server-side
 *   onboarding flag (not just this browser's localStorage), so a fresh
 *   incognito window — which carries no localStorage — never re-shows the tour
 *   for a user who already finished or skipped it on another session/device.
 * - Shows only while `visible`: navigating away mid-tour hides it without
 *   marking it done, so it starts over on return.
 * - `start()` replays it on request; `close()` marks it done for this user.
 * - `close()` persists completion to the account so it never reappears on
 *   later logins: a genuine finish (`{ done: true }`) earns the starter XP; a
 *   skip (anything else) is recorded as done-but-skipped (no award). The call
 *   is fire-and-forget; a 404 or failure is ignored (localStorage still gates
 *   the current browser).
 */
export default function useFirstRunTour({ username, visible, eligible, delayMs, token, stepsCount }) {
  const [open, setOpen] = useState(false)
  // The account's server-side onboarding completion: null until known (or when
  // signed out / the lookup failed), then true/false. Gating waits for it so a
  // user who already finished elsewhere never sees the tour flash.
  const [serverDone, setServerDone] = useState(null)

  useEffect(() => {
    setServerDone(null)
    if (!token) return undefined
    let live = true
    Promise.resolve(getAccount(token))
      .then((acct) => { if (live) setServerDone(acct?.onboarding?.done === true) })
      .catch(() => { if (live) setServerDone(null) })
    return () => { live = false }
  }, [token])

  useEffect(() => {
    if (!username || !visible || !eligible) return undefined
    // Already finished/skipped — on this browser (localStorage) or the account.
    if (isTourDone(username) || serverDone === true) return undefined
    // With a token, wait for the server's answer before auto-opening so a
    // returning user on a clean browser never sees the tour appear and vanish.
    if (token && serverDone === null) return undefined
    const timer = setTimeout(() => setOpen(true), delayMs)
    return () => clearTimeout(timer)
  }, [username, visible, eligible, delayMs, token, serverDone])

  return {
    open: open && visible,
    start: () => setOpen(true),
    close: (result) => {
      if (username) markTourDone(username)
      setServerDone(true)
      if (token && stepsCount) {
        const finished = result?.done === true
        try {
          Promise.resolve(putOnboarding(token, { step: Math.min(stepsCount, 5), done: true, skipped: !finished }))
            .then((res) => { if (finished) announceGame(res?.game) })
            .catch(() => {})
        } catch { /* ignored */ }
      }
      setOpen(false)
    },
  }
}
