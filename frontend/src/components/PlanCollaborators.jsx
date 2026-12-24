import { useState, useEffect, useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { Users, UserPlus, X, Loader2 } from 'lucide-react'
import { useOptionalAuth } from '../context/AuthContext'
import { getPlanCollaborators, addPlanCollaborator, removePlanCollaborator } from '../services/api'

// Shared-plan collaboration panel for a saved plan (Workspace v2 / plan modal).
// The owner can invite co-editors by username (they join once they accept, see
// PlanInvites) and remove them; a collaborator
// sees the list and can leave. Backend: /api/plans/{id}/collaborators. Degrades
// quietly on older backends (404 → the panel just hides itself).
export default function PlanCollaborators({ planId, token, ownerUsername }) {
  const { t } = useTranslation('plan')
  const { user } = useOptionalAuth()
  const me = user?.username
  const [list, setList] = useState(null) // null = loading, [] = none
  const [owner, setOwner] = useState(ownerUsername || null)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [unsupported, setUnsupported] = useState(false)

  const load = useCallback(() => {
    if (!planId || !token) return
    getPlanCollaborators(planId, token).then(
      (data) => { setList(data.collaborators || []); setOwner(data.owner || ownerUsername || null) },
      (err) => { if (err?.response?.status === 404) setUnsupported(true); else setList([]) },
    )
  }, [planId, token, ownerUsername])

  useEffect(() => { load() }, [load])

  const isOwner = owner != null && me != null && owner === me

  const invite = async (e) => {
    e.preventDefault()
    const username = input.trim()
    if (!username || busy) return
    setBusy(true); setError(null)
    try {
      await addPlanCollaborator(planId, username, token)
      setInput('')
      load()
    } catch (err) {
      setError(err?.response?.data?.detail || t('collab.inviteFailed'))
    } finally { setBusy(false) }
  }

  const remove = async (username) => {
    setBusy(true); setError(null)
    try { await removePlanCollaborator(planId, username, token); load() }
    catch (err) { setError(err?.response?.data?.detail || t('collab.removeFailed')) }
    finally { setBusy(false) }
  }

  if (unsupported || !planId) return null

  return (
    <div className="rounded-xl border border-gray-200 p-3 dark:border-gray-700" data-tid="plan.collaborators">
      <h4 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-gray-700 dark:text-gray-200">
        <Users size={14} aria-hidden="true" /> {t('collab.title')}
      </h4>

      {list === null ? (
        <p className="text-xs text-gray-400"><Loader2 size={12} className="inline animate-spin" /> {t('collab.loading')}</p>
      ) : (
        <>
          {list.length === 0 && <p className="text-xs text-gray-500 dark:text-gray-400">{t('collab.none')}</p>}
          <ul className="space-y-1">
            {list.map((c) => {
              const canRemove = isOwner || c.username === me
              return (
                <li key={c.username} className="flex items-center justify-between gap-2 text-sm" data-tid="plan.collaborator">
                  <span className="min-w-0 break-words text-gray-800 dark:text-gray-100">
                    {c.username}
                    {c.status === 'pending' && (
                      <span data-tid="plan.collaborator-pending" className="ml-2 text-xs text-gray-500 dark:text-gray-400">
                        {t('collab.pending')}
                      </span>
                    )}
                  </span>
                  {canRemove && (
                    <button type="button" onClick={() => remove(c.username)} disabled={busy}
                      data-tid="plan.collaborator-remove" aria-label={c.username === me ? t('collab.leave') : t(c.status === 'pending' ? 'collab.withdraw' : 'collab.remove')}
                      className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 disabled:opacity-40 dark:hover:bg-gray-800">
                      <X size={14} aria-hidden="true" />
                    </button>
                  )}
                </li>
              )
            })}
          </ul>

          {isOwner && (
            <form onSubmit={invite} className="mt-2 flex items-center gap-2">
              <input value={input} onChange={(e) => setInput(e.target.value)}
                data-tid="plan.collaborator-input" placeholder={t('collab.invitePlaceholder')}
                className="min-w-0 flex-1 rounded-lg border border-gray-300 px-2.5 py-1.5 text-sm focus:border-teal-400 focus:outline-none dark:border-gray-600 dark:bg-gray-800 dark:text-gray-100" />
              <button type="submit" disabled={!input.trim() || busy} data-tid="plan.collaborator-invite"
                className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg bg-teal-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-40">
                {busy ? <Loader2 size={14} className="animate-spin" /> : <UserPlus size={14} aria-hidden="true" />} {t('collab.invite')}
              </button>
            </form>
          )}
          {error && <p role="alert" className="mt-1.5 text-xs text-red-600 dark:text-red-400">{error}</p>}
        </>
      )}
    </div>
  )
}
