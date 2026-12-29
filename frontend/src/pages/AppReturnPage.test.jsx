// @vitest-environment jsdom
import { readFileSync } from 'node:fs'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import '../i18n'
import AppReturnPage, { ANDROID_PACKAGE } from './AppReturnPage'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let container, root
const mount = async (url, userAgent) => {
  vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(userAgent)
  await act(async () => root.render(
    <MemoryRouter initialEntries={[url]}><AppReturnPage /></MemoryRouter>))
}
const link = () => container.querySelector('[data-tid="app-return.open"]')
const PHONE = 'Mozilla/5.0 (Linux; Android 16; Pixel 9)'

beforeEach(() => {
  container = document.createElement('div'); document.body.appendChild(container)
  root = createRoot(container)
  vi.spyOn(window.history, 'replaceState')
})
afterEach(() => { act(() => root.unmount()); container.remove(); vi.restoreAllMocks() })

describe('AppReturnPage', () => {
  it('hands the code to our app only, after a tap, and clears the address bar', async () => {
    await mount('/auth/app?code=abc-1_2', PHONE)
    expect(link().getAttribute('href')).toBe(
      `intent://auth/callback?code=abc-1_2#Intent;scheme=voyager;package=${ANDROID_PACKAGE};end`)
    expect(window.history.replaceState).toHaveBeenCalledWith(null, '', '/auth/app')
  })

  it.each([
    '/auth/app', '/auth/app?error=cancelled', '/auth/app?code=',
    '/auth/app?code=a%23Intent%3Bpackage%3Devil%3Bend',
  ])('offers nothing to open for %s', async (url) => {
    await mount(url, PHONE)
    expect(link()).toBeNull()
    expect(container.textContent).toContain('start again')
  })

  it('on a computer it says where the link works', async () => {
    await mount('/auth/app?code=abc', 'Mozilla/5.0 (X11; Linux x86_64)')
    expect(link()).toBeNull()
    expect(container.textContent).toContain('phone where you started')
  })

  it('the site vouches for the same app', () => {
    const [entry] = JSON.parse(readFileSync('public/.well-known/assetlinks.json', 'utf8'))
    expect(entry.relation).toEqual(['delegate_permission/common.handle_all_urls'])
    expect(entry.target.package_name).toBe(ANDROID_PACKAGE)
    expect(entry.target.sha256_cert_fingerprints[0]).toMatch(/^([0-9A-F]{2}:){31}[0-9A-F]{2}$/)
  })
})
