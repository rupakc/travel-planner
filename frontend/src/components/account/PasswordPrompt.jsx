import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toApiError, errorText } from '../../services/apiError'

/**
 * Asks for the account password before a sensitive change. `onConfirm(password)`
 * makes the change; when it rejects, the reason shows here and the password can
 * be typed again. `inForm` renders without a <form> (inside another one).
 */
export default function PasswordPrompt({ message, onConfirm, onCancel, inForm = false }) {
  const { t } = useTranslation(['common', 'errors'])
  const id = useId()
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async (e) => {
    e?.preventDefault()
    if (!password || busy) return
    setBusy(true)
    setError('')
    try {
      await onConfirm(password)
    } catch (err) {
      setError(errorText(t, err?.response ? toApiError(err) : err))
      setPassword('')
    } finally {
      setBusy(false)
    }
  }

  const Box = inForm ? 'div' : 'form'
  const enter = (e) => { if (inForm && e.key === 'Enter') submit(e) }

  return (
    <Box {...(inForm ? { role: 'group' } : { onSubmit: submit })} data-tid="password-prompt"
      className="mt-3 space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-left">
      {message && <p role="status" className="text-sm text-slate-700">{message}</p>}
      <label htmlFor={id} className="block text-sm font-medium text-slate-700">{t('common:passwordPrompt.label')}</label>
      <input id={id} type="password" autoComplete="current-password" autoFocus value={password}
        onChange={(e) => setPassword(e.target.value)} onKeyDown={enter} data-tid="password-prompt.input"
        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-400" />
      {error && <p role="alert" className="text-sm text-red-700" data-tid="password-prompt.error">{error}</p>}
      <div className="flex gap-2">
        <button type={inForm ? 'button' : 'submit'} onClick={inForm ? submit : undefined} disabled={busy || !password}
          data-tid="password-prompt.confirm"
          className="rounded-lg bg-teal-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-50">
          {t('common:passwordPrompt.confirm')}
        </button>
        {onCancel && (
          <button type="button" onClick={onCancel} data-tid="password-prompt.cancel"
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100">
            {t('common:passwordPrompt.cancel')}
          </button>
        )}
      </div>
    </Box>
  )
}
