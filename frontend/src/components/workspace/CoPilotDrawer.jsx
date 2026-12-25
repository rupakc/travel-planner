import { useState, useRef, useEffect, useCallback } from 'react'
import { createPortal } from 'react-dom'
import { useTranslation } from 'react-i18next'
import { Sparkles, Send, X, AlertTriangle } from 'lucide-react'
import { streamCoPilot } from '../../utils/coPilotStream'
import { MarkdownContent } from '../MarkdownContent'
import CoPilotChips from './CoPilotChips'
import { COPILOT_CAPABILITIES, buildPageContext } from '../../utils/coPilot'

// Workspace co-pilot (Workspace v2): a docked, collapsible side panel that holds
// a short, context-aware conversation about the trip the user is currently
// looking at. It reuses the full Chat page's Web Worker and /api/chat endpoint
// (see utils/coPilotStream.js) and passes the live workspace `results` and the
// user's `selections` as context, so answers are about *this* trip without a
// re-search. It renders only the conversational text stream; for the full
// planning experience the footer links out to the Chat page (`onExpand`).
//
// Quick-action prompts are destination-agnostic (the model has the trip context
// already), which keeps the translated strings small and avoids per-destination
// interpolation across all seven languages.
const QUICK_ACTIONS = ['lighter', 'rain', 'food', 'hidden']

export default function CoPilotDrawer({
  isOpen,
  onClose,
  searchData,
  selections,
  results,
  activeSection = null,
  onPlanAction = undefined,
  token,
  onExpand,
  seed = null,
  onSeedConsumed,
  interests = undefined,
  page = undefined,
}) {
  const { t } = useTranslation('sections')
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const cleanupRef = useRef(null)
  const scrollRef = useRef(null)
  const inputRef = useRef(null)

  // Terminate any live stream when the drawer unmounts.
  useEffect(() => () => { if (cleanupRef.current) cleanupRef.current() }, [])

  // Keep the transcript scrolled to the latest message.
  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight
  }, [messages])

  // Focus the input when the drawer opens.
  useEffect(() => {
    if (isOpen && inputRef.current) inputRef.current.focus()
  }, [isOpen])

  const sessionContext = {
    destination: searchData?.destination || '',
    destinations: searchData?.destinations || undefined,
    departure_date: searchData?.departure_date || '',
    return_date: searchData?.return_date || '',
    // Page and traveller context so the co-pilot is aware of where the user is
    // and what they like, on every page (older backends ignore unknown fields).
    page: page || undefined,
    interests: interests && interests.length ? interests : undefined,
  }

  const pageContext = buildPageContext({
    page,
    searchData,
    activeSection,
    surface: 'drawer',
    trip: searchData?.destination ? { title: searchData.destination } : null,
    signedIn: !!token,
  })

  // One stream run: a typed message, or a tapped action/confirm chip (`action`).
  const runStream = useCallback(({ text, intent, action } = {}) => {
    const q = (text || '').trim()
    if (isStreaming) return
    if (!q && !action) return
    const history = q ? [...messages, { role: 'user', content: q }] : [...messages]
    const assistantIdx = history.length
    setMessages([...history, { role: 'assistant', content: '', streaming: true }])
    setInput('')
    setIsStreaming(true)

    const apiMessages = history.map((m) => ({ role: m.role, content: m.content }))
    cleanupRef.current = streamCoPilot(
      {
        messages: apiMessages, token, selections, searchResults: results,
        sessionContext, intent, pageContext,
        clientCapabilities: COPILOT_CAPABILITIES, action,
      },
      {
        onDelta: (chunk, replace) => setMessages((prev) => {
          const u = [...prev]
          const cur = u[assistantIdx] || { role: 'assistant', content: '' }
          u[assistantIdx] = { ...cur, content: replace ? chunk : (cur.content + chunk) }
          return u
        }),
        onEvent: (event) => {
          if (!event || !event.type) return
          // A confirmed co-pilot action mutates My Plan: apply it to the SAME
          // selections the My Plan drawer reads, so the added item surfaces at
          // once (the drawer is read-only for ordinary sends — only a confirmed
          // tool action, which emits plan_action, applies). On a surface with no
          // live plan to write (home, nearby, …), don't silently succeed: flag
          // the reply so the bubble shows a gentle "open your results" hint.
          if (event.type === 'plan_action') {
            if (onPlanAction) onPlanAction(event)
            else setMessages((prev) => {
              const u = [...prev]
              const cur = u[assistantIdx] || { role: 'assistant', content: '' }
              u[assistantIdx] = { ...cur, planUnsaved: true }
              return u
            })
            return
          }
          setMessages((prev) => {
            const u = [...prev]
            const cur = u[assistantIdx] || { role: 'assistant', content: '' }
            if (event.type === 'chips' && Array.isArray(event.chips)) {
              u[assistantIdx] = { ...cur, chips: event.chips }
            } else if (event.type === 'tool_proposed') {
              u[assistantIdx] = { ...cur, toolRunning: event.tool }
            } else if (event.type === 'tool_result') {
              u[assistantIdx] = { ...cur, toolRunning: null, toolOk: event.ok }
            } else if (event.type === 'confirm_required') {
              u[assistantIdx] = { ...cur }
            }
            return u
          })
        },
        onError: (err) => setMessages((prev) => {
          const u = [...prev]
          u[assistantIdx] = { role: 'assistant', content: '', error: (err && err.message) || String(err) }
          return u
        }),
        onDone: () => {
          setIsStreaming(false)
          setMessages((prev) => {
            const u = [...prev]
            if (u[assistantIdx]) u[assistantIdx] = { ...u[assistantIdx], streaming: false, toolRunning: null }
            return u
          })
        },
      },
    )
  }, [messages, isStreaming, token, selections, results, sessionContext, pageContext, onPlanAction])

  const sendPrompt = useCallback((text, intent) => runStream({ text, intent }), [runStream])
  const sendAction = useCallback((chip) => runStream({
    action: { tool: chip.tool, args: chip.args || {}, confirm_token: chip.confirm_token },
  }), [runStream])

  // Seeded prompt from an inline action (e.g. an itinerary "Why here?" pill):
  // when the drawer is open and a new seed arrives, send it once. The nonce
  // guards against re-sending the same seed on unrelated re-renders.
  const seedNonceRef = useRef(null)
  useEffect(() => {
    if (isOpen && seed && seed.prompt && seed.nonce !== seedNonceRef.current) {
      seedNonceRef.current = seed.nonce
      sendPrompt(seed.prompt, seed.intent)
      onSeedConsumed?.()
    }
  }, [isOpen, seed, sendPrompt, onSeedConsumed])

  const onKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendPrompt(input) }
  }

  if (!isOpen) return null

  // Body portal + z-[100] top-tier so the drawer always floats above the app
  // chrome (FABs and bottom nav sit at z-50); otherwise the bottom nav occludes
  // the sheet's input on mobile.
  return createPortal(
    <>
      <div className="fixed inset-0 z-[100] bg-black/30" onClick={onClose} data-tid="workspace.copilot.backdrop" aria-hidden="true" />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={t('page.copilot.title')}
        data-tid="workspace.copilot"
        // Mobile: a contained bottom sheet (rounded top, capped height) so it
        // never covers the whole viewport — the same "it's a drawer, not a page"
        // feel as the My Plan drawer. Desktop (sm+): the right-side panel,
        // unchanged.
        className="fixed inset-x-0 bottom-0 z-[101] flex max-h-[85vh] flex-col overflow-hidden rounded-t-2xl bg-white shadow-2xl dark:bg-gray-900 sm:inset-x-auto sm:right-0 sm:top-0 sm:bottom-auto sm:h-full sm:max-h-none sm:w-full sm:max-w-md sm:rounded-none"
      >
        <header className="flex items-center justify-between border-b border-gray-200 px-4 py-3 dark:border-gray-700">
          <h2 className="flex items-center gap-2 font-semibold text-gray-900 dark:text-gray-100">
            <Sparkles size={16} className="text-teal-600" aria-hidden="true" />
            {t('page.copilot.title')}
          </h2>
          <button onClick={onClose} data-tid="workspace.copilot.close" aria-label={t('page.copilot.close')}
            className="rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-800">
            <X size={18} aria-hidden="true" />
          </button>
        </header>

        <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto px-4 py-4">
          {messages.length === 0 ? (
            <div className="space-y-4">
              <p className="text-sm text-gray-600 dark:text-gray-300">{t('page.copilot.intro')}</p>
              <div className="flex flex-col gap-2">
                {QUICK_ACTIONS.map((key) => (
                  <button key={key} data-tid={`workspace.copilot.quick-${key}`}
                    onClick={() => sendPrompt(t(`page.copilot.quick.${key}`))}
                    className="rounded-xl border border-gray-200 px-3 py-2 text-left text-sm text-gray-700 hover:border-teal-300 hover:bg-teal-50 dark:border-gray-700 dark:text-gray-200 dark:hover:bg-gray-800">
                    {t(`page.copilot.quick.${key}`)}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m, i) => (
              <div key={i} className={m.role === 'user' ? 'flex justify-end' : 'flex justify-start'}>
                <div className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm ${
                  m.role === 'user'
                    ? 'bg-teal-700 text-white'
                    : 'bg-gray-100 text-gray-800 dark:bg-gray-800 dark:text-gray-100'
                }`}>
                  {m.error ? (
                    <span className="flex items-center gap-1.5 text-red-600 dark:text-red-400">
                      <AlertTriangle size={13} aria-hidden="true" />{m.error}
                    </span>
                  ) : m.role === 'user' ? (
                    <span className="whitespace-pre-wrap">{m.content}</span>
                  ) : (
                    <div className="prose-sm">
                      <MarkdownContent text={m.content} />
                      {m.streaming && <span className="animate-pulse">▋</span>}
                    </div>
                  )}
                  {m.role === 'assistant' && !m.error && m.planUnsaved && (
                    <p className="mt-2 flex items-start gap-1.5 text-xs text-amber-700 dark:text-amber-400" data-tid="workspace.copilot.plan-unsaved">
                      <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
                      {t('page.copilot.planElsewhere')}
                    </p>
                  )}
                  {m.role === 'assistant' && !m.error && !m.streaming && m.chips?.length > 0 && (
                    <CoPilotChips
                      chips={m.chips}
                      disabled={isStreaming}
                      onQuestion={(prompt) => sendPrompt(prompt)}
                      onAction={(chip) => sendAction(chip)}
                    />
                  )}
                </div>
              </div>
            ))
          )}
        </div>

        <div className="border-t border-gray-200 px-4 py-3 dark:border-gray-700">
          <div className="flex items-end gap-2">
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              data-tid="workspace.copilot.input"
              placeholder={t('page.copilot.placeholder')}
              className="flex-1 resize-none rounded-xl border border-gray-300 px-3 py-2 text-sm focus:border-teal-400 focus:outline-none focus:ring-1 focus:ring-teal-300 dark:border-gray-600 dark:bg-gray-800 dark:text-gray-100"
            />
            <button onClick={() => sendPrompt(input)} disabled={!input.trim() || isStreaming}
              data-tid="workspace.copilot.send" aria-label={t('page.copilot.send')}
              className="rounded-xl bg-teal-700 p-2.5 text-white hover:bg-teal-800 disabled:opacity-40">
              <Send size={16} aria-hidden="true" />
            </button>
          </div>
          {onExpand && (
            <button
              onClick={() => onExpand(input.trim() || [...messages].reverse().find((m) => m.role === 'user')?.content || '')}
              data-tid="workspace.copilot.expand"
              className="mt-2 text-xs font-medium text-teal-700 hover:text-teal-900 dark:text-teal-400">
              {t('page.copilot.openFull')}
            </button>
          )}
        </div>
      </aside>
    </>,
    document.body,
  )
}
