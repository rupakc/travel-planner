import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Zap, Check, X } from 'lucide-react'

// Shared typed-chip row for the Trip Co-pilot (requirement 6). Renders the
// backend's `chips` event: `question` chips re-send a prompt; `action` chips
// invoke a tool, and when `confirm` is true they show an inline two-step
// confirmation (the confirm_text) before round-tripping the action.
//
// These are interactive controls, NOT a trust/verification signal — they use
// their own teal/indigo pill styling and never any verification-badge visuals
// (the 2026-12-23 no-badge rule is about trust signals only).
//
// Props:
//   chips      — array of { id, kind, label, prompt?, tool?, args?, confirm?,
//                confirm_text?, confirm_token? }
//   onQuestion — (prompt) => void  (send the prompt as a new user message)
//   onAction   — (chip)   => void  (round-trip action{tool,args,confirm_token})
//   disabled   — while a stream is in flight
export default function CoPilotChips({ chips, onQuestion, onAction, disabled = false }) {
  const { t } = useTranslation('chat')
  const [confirmingId, setConfirmingId] = useState(null)
  if (!Array.isArray(chips) || chips.length === 0) return null

  return (
    <div className="mt-2 flex flex-col gap-1.5" data-tid="copilot.chips">
      <div className="flex flex-wrap gap-1.5">
        {chips.map((chip, i) => {
          const key = chip.id || `${chip.kind}-${i}`
          if (chip.kind === 'question') {
            return (
              <button
                key={key}
                type="button"
                disabled={disabled}
                data-tid="copilot.chip-question"
                onClick={() => onQuestion?.(chip.prompt || chip.label)}
                className="rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-700 transition-all hover:border-indigo-400 hover:bg-indigo-100 active:scale-95 disabled:opacity-40 dark:border-indigo-800 dark:bg-indigo-950/40 dark:text-indigo-300"
              >
                {chip.label}
              </button>
            )
          }
          // action chip
          if (chip.confirm && confirmingId === key) return null // replaced by the confirm panel below
          return (
            <button
              key={key}
              type="button"
              disabled={disabled}
              data-tid="copilot.chip-action"
              onClick={() => {
                if (chip.confirm) setConfirmingId(key)
                else onAction?.(chip)
              }}
              className="inline-flex items-center gap-1 rounded-full border border-teal-300 bg-teal-50 px-3 py-1.5 text-xs font-semibold text-teal-800 transition-all hover:border-teal-500 hover:bg-teal-100 active:scale-95 disabled:opacity-40 dark:border-teal-700 dark:bg-teal-950/40 dark:text-teal-200"
            >
              <Zap size={12} aria-hidden="true" />
              {chip.label}
            </button>
          )
        })}
      </div>
      {chips.map((chip, i) => {
        const key = chip.id || `${chip.kind}-${i}`
        if (!(chip.kind === 'action' && chip.confirm && confirmingId === key)) return null
        return (
          <div
            key={`confirm-${key}`}
            data-tid="copilot.chip-confirm"
            className="flex flex-col gap-2 rounded-xl border border-teal-300 bg-teal-50 px-3 py-2 text-xs text-teal-900 dark:border-teal-700 dark:bg-teal-950/40 dark:text-teal-100"
          >
            <span className="font-medium">{chip.confirm_text || chip.label}</span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={disabled}
                data-tid="copilot.confirm-yes"
                onClick={() => { setConfirmingId(null); onAction?.(chip) }}
                className="inline-flex items-center gap-1 rounded-full bg-teal-700 px-3 py-1 font-semibold text-white hover:bg-teal-800 disabled:opacity-40"
              >
                <Check size={12} aria-hidden="true" /> {t('copilot.confirm')}
              </button>
              <button
                type="button"
                data-tid="copilot.confirm-no"
                onClick={() => setConfirmingId(null)}
                className="inline-flex items-center gap-1 rounded-full border border-gray-300 px-3 py-1 font-medium text-gray-600 hover:bg-gray-100 dark:border-gray-600 dark:text-gray-300 dark:hover:bg-gray-800"
              >
                <X size={12} aria-hidden="true" /> {t('copilot.cancel')}
              </button>
            </div>
          </div>
        )
      })}
    </div>
  )
}
