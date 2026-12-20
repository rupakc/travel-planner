import { useState, useCallback, useMemo } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router-dom'
import { Sparkles } from 'lucide-react'
import { useAuth } from './AuthContext'
import { useSearchData } from './SearchDataContext'
import { CoPilotContext, CoPilotRegisterContext } from './CoPilotContext'
import CoPilotDrawer from '../components/workspace/CoPilotDrawer'

// Maps a route to a short, stable page label the co-pilot gets as context, so it
// knows where the traveller is ("results", "trips", …) without leaking the URL.
const PAGE_LABEL = {
  '/': 'home', '/explore': 'search', '/chat': 'chat', '/nearby': 'nearby',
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
export default function CoPilotProvider({ children }) {
  const { t } = useTranslation('sections')
  const { token, preferences } = useAuth()
  const { hasSearchResults } = useSearchData()
  const location = useLocation()
  const navigate = useNavigate()

  const [isOpen, setIsOpen] = useState(false)
  const [seed, setSeed] = useState(null)
  const [pageCtx, setPageCtx] = useState({})

  const ask = useCallback((prompt) => {
    if (prompt) setSeed({ prompt, nonce: Date.now() })
    setIsOpen(true)
  }, [])

  const setCoPilotContext = useCallback((ctx) => setPageCtx(ctx || {}), [])

  const interests = useMemo(() => {
    const list = preferences?.interests
    return Array.isArray(list) && list.length ? list : undefined
  }, [preferences])

  const page = pageLabelFor(location.pathname)
  // The full Chat page is the co-pilot writ large, and it has its own bottom-right plan pill,
  // so the floating launcher is hidden there (it would be redundant and overlap that pill).
  const onChatPage = location.pathname === '/chat'
  // The bottom-right "My Plan" pill is only on screen on the Results view (the
  // search tab once results have streamed in, classic `/` or journey `/explore`).
  // When it is there the launcher sits one slot ABOVE it so the two never
  // overlap; on every other page there is no My Plan pill, so the launcher drops
  // to the Feedback pill's level and the two FABs line up across the screen.
  const myPlanPresent = hasSearchResults && (location.pathname === '/' || location.pathname === '/explore')
  const launcherOffset = myPlanPresent ? 'bottom-36 sm:bottom-24' : 'bottom-20 sm:bottom-6'

  return (
    <CoPilotContext.Provider value={ask}>
      <CoPilotRegisterContext.Provider value={setCoPilotContext}>
        {children}
        {!isOpen && !onChatPage && (
          <button
            type="button"
            data-tid="page.copilot-open"
            onClick={() => setIsOpen(true)}
            aria-label={t('page.copilot.title')}
            // Right edge aligns with both the My Plan pill and (opposite corner) the
            // Feedback pill (right-6). The vertical offset is `launcherOffset`:
            // above My Plan on the Results view, at the Feedback level everywhere else.
            // h-10 matches the Feedback pill's height so the two launchers sit on exactly the
            // same level (same bottom offset + same height → aligned centres) at every width,
            // including mobile where Feedback is icon-only.
            className={`fixed ${launcherOffset} right-6 z-30 flex h-10 items-center gap-2 rounded-full bg-teal-700 px-4 text-white shadow-lg transition-colors hover:bg-teal-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-400`}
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
          token={token}
          interests={interests}
          page={page}
          seed={seed}
          onSeedConsumed={() => setSeed(null)}
          onExpand={(prompt) => navigate('/chat', prompt ? { state: { coPilotPrompt: prompt } } : undefined)}
        />
      </CoPilotRegisterContext.Provider>
    </CoPilotContext.Provider>
  )
}
