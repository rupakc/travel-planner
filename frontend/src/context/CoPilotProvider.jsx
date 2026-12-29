import { useState, useCallback, useMemo } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { useLocation } from 'react-router-dom'
import { Sparkles, X } from 'lucide-react'
import { useAuth } from './AuthContext'
import { useSearchData } from './SearchDataContext'
import { CoPilotContext, CoPilotRegisterContext } from './CoPilotContext'
import CoPilotDrawer from '../components/workspace/CoPilotDrawer'
import ChatPage from '../pages/ChatPage'

// Maps a route to a short, stable page label the co-pilot gets as context, so it
// knows where the traveller is ("results", "trips", …) without leaking the URL.
const PAGE_LABEL = {
  '/': 'home', '/explore': 'search', '/nearby': 'nearby',
  '/preferences': 'preferences', '/alerts': 'alerts', '/account': 'account',
  '/trips': 'trips', '/play': 'play', '/you': 'you',
}
function pageLabelFor(pathname) {
  if (PAGE_LABEL[pathname]) return PAGE_LABEL[pathname]
  if (pathname.startsWith('/trips/')) return 'trip'
  if (pathname.startsWith('/u/') || pathname.startsWith('/feed')) return 'social'
  return 'app'
}

// App-wide Trip co-pilot: a single drawer + floating launcher mounted once, so
// the co-pilot is available on every page (like the My Plan drawer) rather than
// only on Results. It is contextually aware: the active page registers its trip
// context (searchData/selections/results) via useRegisterCoPilot, and the
// provider always adds the signed-in traveller's interests and the current page.
//
// The co-pilot is also the app's single conversational + planning surface: there
// is no Chat tab or /chat route. The drawer is the lightweight, context-aware
// chat; its "expand" opens the FULL planning experience (comprehensive itinerary,
// trip map, suggestion chips, in-chat My Plan) by mounting the whole ChatPage in
// a full-screen overlay this provider owns — rendered through a body portal at
// z-[100] so it floats above all app chrome (bottom nav and FABs sit at z-50),
// never as a navigable route. ChatPage is mounted lazily on the first expand and
// then kept alive (hidden when collapsed) so an in-flight stream is never lost.
//
// `searchShown`: the search tab (form or results) is the page on screen. The app
// shell passes it because only the shell knows which route is showing (`/` and
// `/explore` both show the search; other journey routes do not).
export default function CoPilotProvider({ children, searchShown = false }) {
  const { t } = useTranslation('sections')
  const { token, preferences } = useAuth()
  const { hasSearchResults } = useSearchData()
  const location = useLocation()

  const [isOpen, setIsOpen] = useState(false)
  const [seed, setSeed] = useState(null)
  const [pageCtx, setPageCtx] = useState({})
  // Full-screen expanded ChatPage: `hasExpanded` keeps it mounted after the first
  // open; `expanded` toggles its visibility; `expandSeed` carries a one-off prompt.
  const [expanded, setExpanded] = useState(false)
  const [hasExpanded, setHasExpanded] = useState(false)
  const [expandSeed, setExpandSeed] = useState(null)

  const ask = useCallback((prompt, opts) => {
    // `opts.intent` marks an inline action (e.g. the itinerary Swap / Why-here
    // pills → "itinerary_qa") so the co-pilot answers about the existing
    // itinerary instead of re-running a full plan.
    if (prompt) setSeed({ prompt, nonce: Date.now(), intent: opts?.intent })
    setIsOpen(true)
  }, [])

  const setCoPilotContext = useCallback((ctx) => setPageCtx(ctx || {}), [])

  const interests = useMemo(() => {
    const list = preferences?.interests
    return Array.isArray(list) && list.length ? list : undefined
  }, [preferences])

  const openExpanded = useCallback((prompt) => {
    // Hand off from the drawer to the full planning view: close the drawer, seed
    // the full chat with the prompt (if any) and open its overlay.
    setIsOpen(false)
    const p = (prompt || '').trim()
    setExpandSeed(p ? { prompt: p, nonce: Date.now() } : null)
    setHasExpanded(true)
    setExpanded(true)
  }, [])

  const page = pageLabelFor(location.pathname)
  // The bottom-right "My Plan" pill is only on screen on the Results view. When it
  // is there the launcher sits one step ABOVE it so the two never overlap; anywhere
  // else it is on the Feedback pill's level. Both heights come from index.css.
  const myPlanPresent = searchShown && hasSearchResults

  return (
    <CoPilotContext.Provider value={ask}>
      <CoPilotRegisterContext.Provider value={setCoPilotContext}>
        {children}
        {/* The launcher is hidden while the drawer or the full co-pilot is open
            (each has its own controls, and the full view owns its own My Plan pill). */}
        {!isOpen && !expanded && (
          <button
            type="button"
            data-tid="page.copilot-open"
            onClick={() => setIsOpen(true)}
            aria-label={t('page.copilot.title')}
            // Right edge aligns with both the My Plan pill and (opposite corner) the
            // Feedback pill (right-6). The level is above My Plan on
            // the Results view, the Feedback pill's everywhere else.
            // h-10 matches the Feedback pill's height so the two launchers sit on exactly the
            // same level (same .fab-level + same height → aligned centres) at every width,
            // including mobile where Feedback is icon-only.
            className={`fixed ${myPlanPresent ? 'fab-level-raised' : 'fab-level'} right-6 z-30 flex h-10 items-center gap-2 rounded-full bg-teal-700 px-4 text-white shadow-lg transition-colors hover:bg-teal-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-400`}
          >
            <Sparkles size={16} aria-hidden="true" />
            <span className="text-sm font-semibold">{t('page.copilot.title')}</span>
          </button>
        )}
        <CoPilotDrawer
          isOpen={isOpen}
          onClose={() => setIsOpen(false)}
          searchData={pageCtx.searchData}
          selections={pageCtx.selections}
          results={pageCtx.results}
          activeSection={pageCtx.activeSection}
          onPlanAction={pageCtx.applyPlanAction}
          token={token}
          interests={interests}
          page={page}
          seed={seed}
          onSeedConsumed={() => setSeed(null)}
          onExpand={openExpanded}
        />
        {/* Full-screen expanded co-pilot: the whole ChatPage, owned here and shown
            through a body portal above all chrome. Mounted on first expand and kept
            alive (hidden) afterwards so streaming/plan state survives a collapse. */}
        {hasExpanded && createPortal(
          <div
            role="dialog"
            aria-modal="true"
            aria-label={t('page.copilot.title')}
            data-tid="copilot.fullscreen"
            className={`fixed inset-0 z-[100] flex flex-col bg-gradient-to-br from-sky-50 via-white to-teal-50 ${expanded ? '' : 'hidden'}`}
          >
            <header className="flex h-14 shrink-0 items-center justify-between border-b border-gray-200 bg-white/95 px-4 backdrop-blur-md">
              <h2 className="flex items-center gap-2 font-semibold text-slate-800">
                <Sparkles size={16} className="text-teal-600" aria-hidden="true" />
                {t('page.copilot.title')}
              </h2>
              <button
                type="button"
                data-tid="copilot.fullscreen.close"
                onClick={() => setExpanded(false)}
                aria-label={t('page.copilot.close')}
                className="rounded-lg p-2 text-gray-500 hover:bg-gray-100"
              >
                <X size={20} aria-hidden="true" />
              </button>
            </header>
            <div className="min-h-0 flex-1">
              <ChatPage embedded seed={expandSeed} />
            </div>
          </div>,
          document.body,
        )}
      </CoPilotRegisterContext.Provider>
    </CoPilotContext.Provider>
  )
}
