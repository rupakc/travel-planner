import { useRef } from 'react'

// Accessible 4-tab navigation for Workspace v2 (Discover / Itinerary Studio /
// Logistics & Wallet / Deals & Budget). Content-driven on purpose: `tabs`
// carries already-translated labels and an optional lucide icon, so this
// primitive adds no i18n keys of its own and can be unit-tested in isolation.
//
// Props:
//   tabs:     [{ id, label, icon?, badge? }]  (icon = lucide component)
//   value:    the active tab id
//   onChange: (id) => void
//   ariaLabel: accessible name for the tablist (translated by the caller)
export default function WorkspaceTabs({ tabs = [], value, onChange, ariaLabel }) {
  const refs = useRef({})

  // Roving focus: Left/Right (and Home/End) move between tabs, as WAI-ARIA
  // tablists expect; the active tab is the only one in the tab order.
  const onKeyDown = (e) => {
    const i = tabs.findIndex((tt) => tt.id === value)
    if (i < 0) return
    let next = null
    if (e.key === 'ArrowRight') next = (i + 1) % tabs.length
    else if (e.key === 'ArrowLeft') next = (i - 1 + tabs.length) % tabs.length
    else if (e.key === 'Home') next = 0
    else if (e.key === 'End') next = tabs.length - 1
    if (next === null) return
    e.preventDefault()
    const id = tabs[next].id
    onChange?.(id)
    refs.current[id]?.focus()
  }

  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      aria-orientation="horizontal"
      onKeyDown={onKeyDown}
      data-tid="workspace.tabs"
      className="grid grid-cols-2 gap-1 rounded-2xl bg-white/70 p-1 shadow-sm backdrop-blur sm:flex sm:overflow-x-auto"
    >
      {tabs.map((tab) => {
        const active = tab.id === value
        const Icon = tab.icon
        return (
          <button
            key={tab.id}
            ref={(el) => { refs.current[tab.id] = el }}
            type="button"
            role="tab"
            id={`workspace-tab-${tab.id}`}
            aria-selected={active}
            aria-controls={`workspace-panel-${tab.id}`}
            tabIndex={active ? 0 : -1}
            data-tid={`workspace.tab.${tab.id}`}
            onClick={() => onChange?.(tab.id)}
            className={`inline-flex min-h-[44px] min-w-0 items-center justify-center gap-2 whitespace-nowrap rounded-xl px-3 py-2 text-sm font-medium transition-colors sm:flex-1 ${
              active
                ? 'bg-gradient-to-br from-sky-500 to-emerald-500 text-white shadow'
                : 'text-gray-600 hover:bg-white hover:text-gray-900'
            }`}
          >
            {Icon && <Icon size={16} aria-hidden="true" className="shrink-0" />}
            <span className="truncate">{tab.label}</span>
            {tab.badge != null && (
              <span
                className={`ml-0.5 hidden rounded-full px-1.5 text-xs font-semibold sm:inline-block ${
                  active ? 'bg-white/25 text-white' : 'bg-gray-100 text-gray-600'
                }`}
              >
                {tab.badge}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}
