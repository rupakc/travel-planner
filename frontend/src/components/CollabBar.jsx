import { Radio, RefreshCw } from 'lucide-react'
import { useTranslation } from 'react-i18next'

function initials(name) {
  const s = String(name || '?').trim()
  if (!s) return '?'
  const parts = s.split(/[\s_@.-]+/).filter(Boolean)
  return (parts.length > 1 ? parts[0][0] + parts[1][0] : s.slice(0, 2)).toUpperCase()
}

const AVATAR_BG = [
  'bg-indigo-500', 'bg-emerald-500', 'bg-rose-500', 'bg-amber-500',
  'bg-sky-500', 'bg-violet-500', 'bg-teal-500',
]
const colorFor = (name) => {
  let h = 0
  for (const ch of String(name)) h = (h * 31 + ch.charCodeAt(0)) >>> 0
  return AVATAR_BG[h % AVATAR_BG.length]
}

/**
 * Live-collaboration status strip for the plan editor: who is viewing now, a
 * banner (with a Refresh action) when someone else just saved, and otherwise
 * who last edited. Renders nothing when there is nothing to report, so a solo
 * private plan stays visually calm even though the live layer is attached.
 */
export default function CollabBar({ viewers = [], me, lastEditedBy, remoteUpdate, onRefresh }) {
  const { t } = useTranslation('plan')
  const others = viewers.filter((v) => v && v !== me)
  const show = others.length > 0 || remoteUpdate || lastEditedBy
  if (!show) return null

  return (
    <div
      className="px-5 py-2 border-b border-indigo-100 bg-indigo-50/70 dark:bg-indigo-950/30 dark:border-indigo-900 text-xs text-slate-600 dark:text-slate-300 flex items-center gap-3 flex-wrap"
      data-tid="plan.collab-bar"
    >
      <span className="inline-flex items-center gap-1 text-indigo-600 dark:text-indigo-300 font-medium">
        <Radio size={12} className="animate-pulse" /> {t('collab.live')}
      </span>

      {others.length > 0 && (
        <span className="inline-flex items-center gap-1.5">
          <span className="flex -space-x-1.5">
            {others.slice(0, 5).map((v) => (
              <span
                key={v}
                title={v}
                className={`w-5 h-5 rounded-full ${colorFor(v)} text-white text-[9px] font-semibold flex items-center justify-center ring-1 ring-white dark:ring-slate-800`}
              >
                {initials(v)}
              </span>
            ))}
          </span>
          <span>{t('collab.hereNow', { count: others.length })}</span>
        </span>
      )}

      {remoteUpdate ? (
        <button
          type="button"
          onClick={onRefresh}
          data-tid="plan.collab-refresh"
          className="ml-auto inline-flex items-center gap-1 rounded-full bg-white dark:bg-slate-800 border border-indigo-200 dark:border-indigo-700 px-2.5 py-1 text-indigo-700 dark:text-indigo-300 hover:bg-indigo-100 dark:hover:bg-slate-700 font-medium"
        >
          <RefreshCw size={11} />
          {t('collab.updatedBy', { name: remoteUpdate.by || t('collab.someone') })} · {t('collab.refresh')}
        </button>
      ) : lastEditedBy ? (
        <span className="ml-auto text-slate-400 dark:text-slate-500">
          {t('collab.lastEditedBy', { name: lastEditedBy })}
        </span>
      ) : null}
    </div>
  )
}
