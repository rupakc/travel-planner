import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { UserPlus } from 'lucide-react'
import { getPlanInvites, acceptPlanInvite, declinePlanInvite } from '../services/api'

// Plans other people asked the signed-in user to co-edit. Nothing is shared
// until they accept. Shows nothing without invitations, and on a backend
// that has no invitations yet.
export default function PlanInvites({ token, onAccepted, className = '' }) {
  const { t } = useTranslation('plan')
  const [invites, setInvites] = useState([])
  const [busy, setBusy] = useState(null)
  const [failed, setFailed] = useState(false)

  const load = useCallback(async () => {
    if (!token) return []
    try {
      const data = await getPlanInvites(token)
      return Array.isArray(data?.invites) ? data.invites : []
    } catch {
      return []
    }
  }, [token])

  useEffect(() => {
    let live = true
    load().then((list) => { if (live) setInvites(list) })
    return () => { live = false }
  }, [load])

  const answer = async (invite, accept) => {
    setBusy(invite.plan_id); setFailed(false)
    try {
      await (accept ? acceptPlanInvite : declinePlanInvite)(invite.plan_id, token)
      setInvites((list) => list.filter((i) => i.plan_id !== invite.plan_id))
      if (accept) onAccepted?.(invite)
    } catch (err) {
      // 404: withdrawn, or already answered in another tab
      if (err?.response?.status === 404) setInvites((list) => list.filter((i) => i.plan_id !== invite.plan_id))
      setFailed(true)
    } finally { setBusy(null) }
  }

  if (!invites.length && !failed) return null

  return (
    <section data-tid="plan.invites" aria-label={t('collab.invites.title')}
      className={`rounded-xl border border-teal-200 bg-teal-50 p-3 dark:border-teal-800 dark:bg-teal-950 ${className}`}>
      <h3 className="flex items-center gap-1.5 text-sm font-semibold text-teal-900 dark:text-teal-100">
        <UserPlus size={14} aria-hidden="true" /> {t('collab.invites.title')}
      </h3>
      <ul className="mt-2 space-y-2">
        {invites.map((i) => (
          <li key={i.plan_id} data-tid="plan.invite" className="flex flex-wrap items-center justify-between gap-2">
            <span className="min-w-0 flex-1 basis-40 break-words text-sm text-gray-800 dark:text-gray-100">
              {t(i.role === 'viewer' ? 'collab.invites.textView' : 'collab.invites.text', { user: i.invited_by, plan: i.plan_name })}
            </span>
            <span className="flex gap-2">
              <button type="button" data-tid="plan.invite-accept" disabled={busy != null} onClick={() => answer(i, true)}
                className="min-h-[44px] rounded-lg bg-teal-700 px-3 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-40">
                {t('collab.invites.accept')}
              </button>
              <button type="button" data-tid="plan.invite-decline" disabled={busy != null} onClick={() => answer(i, false)}
                className="min-h-[44px] rounded-lg border border-gray-300 bg-white px-3 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-40 dark:border-gray-600 dark:bg-gray-800 dark:text-gray-100">
                {t('collab.invites.decline')}
              </button>
            </span>
          </li>
        ))}
      </ul>
      {failed && <p role="alert" className="mt-2 text-xs text-red-700 dark:text-red-300">{t('collab.invites.failed')}</p>}
    </section>
  )
}
