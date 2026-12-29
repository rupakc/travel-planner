import { ThumbsDown, ThumbsUp } from 'lucide-react'
import { useTranslation } from 'react-i18next'

/**
 * Group-vote control for one plan item. `tally` is `{up, down, score}`, `mine`
 * is `-1 | 0 | 1`. Clicking the already-active arrow clears the vote. A vote
 * never changes the plan — it only signals the group's preference.
 */
export default function VotePills({ tally, mine = 0, onVote, label }) {
  const { t } = useTranslation('plan')
  const up = tally?.up || 0
  const down = tally?.down || 0

  const Pill = ({ dir, active, count, Icon, aria }) => (
    <button
      type="button"
      onClick={(e) => { e.stopPropagation(); onVote(active ? 0 : dir, label) }}
      aria-pressed={active}
      aria-label={aria}
      data-tid={dir > 0 ? 'plan.vote-up' : 'plan.vote-down'}
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs border transition ${
        active
          ? dir > 0
            ? 'bg-green-100 border-green-300 text-green-700 dark:bg-green-900/40 dark:border-green-700 dark:text-green-300'
            : 'bg-red-100 border-red-300 text-red-700 dark:bg-red-900/40 dark:border-red-700 dark:text-red-300'
          : 'border-slate-200 text-slate-500 hover:bg-slate-50 dark:border-slate-600 dark:text-slate-400 dark:hover:bg-slate-700/50'
      }`}
    >
      <Icon size={12} /> {count}
    </button>
  )

  return (
    <span className="inline-flex items-center gap-1" data-tid="plan.vote">
      <Pill dir={1} active={mine === 1} count={up} Icon={ThumbsUp} aria={t('collab.voteUp')} />
      <Pill dir={-1} active={mine === -1} count={down} Icon={ThumbsDown} aria={t('collab.voteDown')} />
    </span>
  )
}
