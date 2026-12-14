import { useId, useState } from 'react'
import { ChevronDown } from 'lucide-react'

// Progressive-disclosure header for Workspace v2 sections: a traffic-light dot
// + a one-line TL;DR + up to a few summary bullets, with the dense body hidden
// behind "Read full breakdown". The four statuses mirror the verification
// levels used across the app (see VerificationBadge.jsx) so the colour language
// stays consistent.
//
// Content-driven (summary, bullets, labels are passed already translated), so
// this primitive adds no i18n keys of its own.
//
// Props:
//   status:   'verified' | 'partial' | 'unverified' | 'conflict'  (traffic light)
//   title:    section title (string or node)
//   summary:  one-line TL;DR (string)
//   bullets:  string[]  — short "need-to-know" points
//   children: the full, dense breakdown (revealed on expand)
//   toggleLabel / collapseLabel: translated labels for the disclosure button
//   defaultOpen: start expanded (default false)
const DOTS = {
  verified: 'bg-emerald-500',
  partial: 'bg-amber-500',
  unverified: 'bg-gray-400',
  conflict: 'bg-rose-500',
}

export default function SectionSummary({
  status = 'unverified',
  title,
  summary,
  bullets = [],
  children,
  toggleLabel = 'Read full breakdown',
  collapseLabel = 'Hide breakdown',
  defaultOpen = false,
}) {
  const [open, setOpen] = useState(defaultOpen)
  const panelId = useId()
  const dot = DOTS[status] || DOTS.unverified

  return (
    <div data-tid="workspace.summary" className="rounded-2xl bg-white/80 p-4 shadow-sm">
      <div className="flex items-start gap-2">
        <span
          aria-hidden="true"
          className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${dot}`}
        />
        <div className="min-w-0 flex-1">
          {title && <p className="font-semibold text-gray-900">{title}</p>}
          {summary && <p className="mt-0.5 text-sm text-gray-600">{summary}</p>}
        </div>
      </div>

      {bullets.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {bullets.map((b, i) => (
            <li key={i} className="flex items-start gap-2 text-sm text-gray-700">
              <span aria-hidden="true" className="mt-2 h-1 w-1 shrink-0 rounded-full bg-gray-400" />
              <span className="min-w-0">{b}</span>
            </li>
          ))}
        </ul>
      )}

      {children != null && (
        <>
          <button
            type="button"
            data-tid="workspace.summary.toggle"
            aria-expanded={open}
            aria-controls={panelId}
            onClick={() => setOpen((o) => !o)}
            className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-sky-700 hover:text-sky-900"
          >
            <ChevronDown
              size={16}
              aria-hidden="true"
              className={`transition-transform ${open ? 'rotate-180' : ''}`}
            />
            {open ? collapseLabel : toggleLabel}
          </button>
          {open && (
            <div id={panelId} data-tid="workspace.summary.body" className="mt-3">
              {children}
            </div>
          )}
        </>
      )}
    </div>
  )
}
