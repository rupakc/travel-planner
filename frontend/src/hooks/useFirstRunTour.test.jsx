// @vitest-environment jsdom
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import useFirstRunTour from './useFirstRunTour'
import { getAccount, putOnboarding } from '../services/accountApi'
import { announceGame } from '../game/announce'
import { markTourDone, isTourDone } from '../utils/tour'

vi.mock('../services/accountApi', () => ({ getAccount: vi.fn(), putOnboarding: vi.fn() }))
vi.mock('../game/announce', () => ({ announceGame: vi.fn() }))

globalThis.IS_REACT_ACT_ENVIRONMENT = true

describe('useFirstRunTour', () => {
  let container, root, tour

  function Harness(props) {
    tour = useFirstRunTour({ delayMs: 600, ...props })
    return null
  }
  const render = (props) => act(() => root.render(<Harness username="ana" visible eligible {...props} />))
  const wait = (ms) => act(() => { vi.advanceTimersByTime(ms) })

  beforeEach(() => {
    vi.useFakeTimers()
    localStorage.clear()
    vi.clearAllMocks()
    getAccount.mockResolvedValue({ onboarding: { done: false } })
    putOnboarding.mockResolvedValue({ game: { awards: [{ xp: 50 }] } })
    container = document.createElement('div')
    root = createRoot(container)
  })

  afterEach(() => {
    act(() => root.unmount())
    vi.useRealTimers()
  })

  it('opens for a first-time user once the page has settled', () => {
    render()
    expect(tour.open).toBe(false)
    wait(600)
    expect(tour.open).toBe(true)
  })

  it('stays closed once this user has finished it', () => {
    markTourDone('ana')
    render()
    wait(600)
    expect(tour.open).toBe(false)
  })

  it('does not open for users it is not meant for (e.g. who already have search history)', () => {
    render({ eligible: false })
    wait(600)
    expect(tour.open).toBe(false)
  })

  it('only shows while the search form is on screen', () => {
    render({ visible: false })
    wait(600)
    expect(tour.open).toBe(false)
    render({ visible: true })
    wait(600)
    expect(tour.open).toBe(true)
    // Navigating away mid-tour hides it without marking it done
    render({ visible: false })
    expect(tour.open).toBe(false)
    expect(isTourDone('ana')).toBe(false)
  })

  it('closing marks it done for this user only', () => {
    render()
    wait(600)
    act(() => tour.close())
    expect(tour.open).toBe(false)
    expect(isTourDone('ana')).toBe(true)
    expect(isTourDone('ben')).toBe(false)
  })

  it('can be replayed on request even after it was finished', () => {
    markTourDone('ana')
    render({ eligible: false })
    act(() => tour.start())
    expect(tour.open).toBe(true)
  })

  it('waits for a user', () => {
    render({ username: undefined })
    wait(600)
    expect(tour.open).toBe(false)
  })

  describe('server-side gating', () => {
    const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve() })

    it('does not auto-open for an account that already finished/skipped on the server', async () => {
      // No localStorage mark (e.g. a fresh incognito window), but the account says done.
      getAccount.mockResolvedValue({ onboarding: { done: true } })
      render({ token: 't', stepsCount: 3 })
      await flush()
      wait(600)
      expect(tour.open).toBe(false)
    })

    it('auto-opens once the account confirms onboarding is not done', async () => {
      render({ token: 't', stepsCount: 3 })
      wait(600) // server answer not in yet: stays closed
      expect(tour.open).toBe(false)
      await flush()
      wait(600)
      expect(tour.open).toBe(true)
    })
  })

  describe('onboarding completion', () => {
    const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve() })
    const open = async () => { render({ token: 't', stepsCount: 3 }); await flush(); wait(600) }

    it('finishing reports onboarding once (not skipped) and announces the game delta', async () => {
      await open()
      act(() => tour.close({ done: true }))
      await flush()
      expect(putOnboarding).toHaveBeenCalledTimes(1)
      expect(putOnboarding).toHaveBeenCalledWith('t', { step: 3, done: true, skipped: false })
      expect(announceGame).toHaveBeenCalledWith({ awards: [{ xp: 50 }] })
    })

    it('skipping also persists completion (done, skipped) but earns no award', async () => {
      await open()
      act(() => tour.close({ done: false }))
      await flush()
      expect(putOnboarding).toHaveBeenCalledTimes(1)
      expect(putOnboarding).toHaveBeenCalledWith('t', { step: 3, done: true, skipped: true })
      expect(announceGame).not.toHaveBeenCalled()
    })

    it('does not report without a token', () => {
      render({ stepsCount: 3 }); wait(600)
      act(() => tour.close({ done: true }))
      expect(putOnboarding).not.toHaveBeenCalled()
    })

    it('swallows a rejected call', async () => {
      putOnboarding.mockRejectedValue({ status: 404 })
      await open()
      act(() => tour.close({ done: true }))
      await flush()
      expect(isTourDone('ana')).toBe(true)
      expect(announceGame).not.toHaveBeenCalled()
    })
  })
})
