import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Smartphone } from 'lucide-react'
import { useTranslation } from 'react-i18next'

export const ANDROID_PACKAGE = 'io.github.rupakc.travelplanner'
const SAFE = /^[A-Za-z0-9_\-.~]{1,512}$/

// Names our package, so no other app on the phone can take the link.
export const appIntent = (code) =>
  `intent://auth/callback?code=${encodeURIComponent(code)}#Intent;scheme=voyager;package=${ANDROID_PACKAGE};end`

// Where a sign-in that the Android app started ends. The app normally opens
// this address itself; this page is for when the browser keeps it. It never
// uses the code and never opens the app without a tap.
export default function AppReturnPage() {
  const { t } = useTranslation(['oauth'])
  const location = useLocation()
  const [code] = useState(() => {
    const raw = new URLSearchParams(location.search).get('code') || ''
    return SAFE.test(raw) ? raw : ''
  })
  const android = /Android/i.test(navigator.userAgent)

  useEffect(() => {
    window.history.replaceState(null, '', location.pathname)
  }, [location.pathname])

  return (
    <div className="min-h-screen bg-gradient-to-br from-teal-50 via-slate-50 to-sky-50 flex items-center justify-center px-4">
      <main className="w-full max-w-md bg-white rounded-2xl shadow-lg p-8 text-center" data-tid="app-return-card">
        <Smartphone className="mx-auto mb-4 text-teal-600" size={40} aria-hidden="true" />
        <h1 className="text-xl font-bold text-slate-800 mb-2">
          {t(code ? 'oauth:app.title' : 'oauth:app.failedTitle')}
        </h1>
        {!code && <p className="text-slate-600">{t('oauth:app.failedBody')}</p>}
        {code && !android && <p className="text-slate-600">{t('oauth:app.otherDevice')}</p>}
        {code && android && (
          <>
            <p className="text-slate-600">{t('oauth:app.body')}</p>
            <a
              href={appIntent(code)}
              data-tid="app-return.open"
              className="mt-6 inline-flex w-full min-h-[44px] items-center justify-center rounded-xl bg-teal-700 px-4 py-2.5 font-semibold text-white hover:bg-teal-800"
            >
              {t('oauth:app.open')}
            </a>
            <p className="mt-4 text-sm text-slate-500">{t('oauth:app.warning')}</p>
          </>
        )}
      </main>
    </div>
  )
}
