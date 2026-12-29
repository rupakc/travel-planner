import { useId, useState } from 'react'
import { CheckCircle2, Loader2, Mail } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { errorText, toApiError } from '../../services/apiError'
import PasswordPrompt from '../account/PasswordPrompt'

// Mirrors the server's check: local@domain.tld, no spaces
const EMAIL_RE = /^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$/
export const isEmail = (v) => EMAIL_RE.test(String(v || '').trim())

/**
 * Account email used for fare alert emails (saved on its own, right away).
 * `onSave(email, password)`: the password only when the server asked for it.
 */
export default function AlertEmailField({ email, emailAlertsAvailable, onSave, onSaved }) {
  const { t } = useTranslation(['alerts', 'errors'])
  const id = useId()
  const [value, setValue] = useState(email || '')
  const [asking, setAsking] = useState(false) // for the password
  const [waiting, setWaiting] = useState('')  // address whose link must be opened
  const [error, setError] = useState(null)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)

  const save = async (password) => {
    const res = await onSave(value.trim(), password)
    setAsking(false)
    setValue(res.pending_email || res.email || '')
    setWaiting(res.verification_sent ? res.pending_email || res.email || '' : '')
    onSaved?.(res.email, res)
    setSaved(true)
  }

  const submit = async (e) => {
    e.preventDefault()
    const trimmed = value.trim()
    setSaved(false)
    setAsking(false)
    if (trimmed && !isEmail(trimmed)) {
      setError(t('email.invalid'))
      return
    }
    setError(null)
    setSaving(true)
    try {
      await save()
    } catch (err) {
      const apiErr = toApiError(err)
      if (apiErr.code === 'reauth_required') setAsking(true)
      else setError(apiErr.code || apiErr.detail ? errorText(t, apiErr) : t('email.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit} noValidate>
      <label htmlFor={id} className="mb-1.5 block text-sm font-medium text-gray-700">
        <span className="flex items-center gap-1.5"><Mail size={14} /> {t('email.label')}</span>
      </label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <input id={id} data-tid="alerts.email-input" type="email" autoComplete="email" value={value}
          onChange={e => { setValue(e.target.value); setSaved(false); setAsking(false) }}
          aria-invalid={!!error} aria-describedby={`${id}-help`}
          placeholder="name@example.com"
          className="w-full rounded-lg border border-gray-300 bg-white px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-teal-400" />
        <button type="submit" data-tid="alerts.email-save" disabled={saving}
          className="flex shrink-0 items-center justify-center gap-1.5 rounded-lg border border-teal-600 px-4 py-2.5 text-sm font-semibold text-teal-700 hover:bg-teal-50 disabled:opacity-50">
          {saving && <Loader2 size={14} className="animate-spin" />} {t('email.save')}
        </button>
      </div>
      {error
        ? <p role="alert" id={`${id}-help`} className="mt-1 text-xs text-red-600">{error}</p>
        : (
          <p id={`${id}-help`} className="mt-1 text-xs text-gray-400">
            {saved && waiting
              ? <span data-tid="alerts.email-pending" className="text-slate-700">{t('email.pending', { email: waiting })}</span>
              : saved
              ? <span className="inline-flex items-center gap-1 text-green-600"><CheckCircle2 size={12} /> {t('email.saved')}</span>
              : emailAlertsAvailable
                ? t('email.helpOn')
                : t('email.helpOff')}
          </p>
        )}
      {asking && (
        <PasswordPrompt inForm message={t('errors:reauth_required')} onConfirm={save} onCancel={() => setAsking(false)} />
      )}
    </form>
  )
}
