import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, Navigate, Outlet, useNavigate, useOutletContext } from 'react-router-dom'
import { Button } from '../components/ui/Button.tsx'
import { Input } from '../components/ui/Input.tsx'
import { AuthLayout } from '../layouts/AuthLayout.tsx'
import { ApiError } from '../services/apiClient.ts'
import { authApi } from '../services/authApi.ts'

const RESEND_COOLDOWN_MS = 60_000
const headingClass = 'font-display text-3xl font-bold tracking-tight text-ink-soft'
const linkClass = 'w-fit text-sm font-medium text-teal hover:underline'

interface Recovery {
  email: string
  message: string
  resendAt: number
  grant?: string
}

interface RecoveryContext {
  recovery: Recovery | null
  setRecovery: (recovery: Recovery | null) => void
}

function useRecoveryRequest() {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const activeRequest = useRef<AbortController | null>(null)

  useEffect(() => () => activeRequest.current?.abort(), [])

  async function run<T>(request: (signal: AbortSignal) => Promise<T>, onSuccess: (result: T) => void) {
    if (activeRequest.current) return
    const controller = new AbortController()
    activeRequest.current = controller
    setError(null)
    setPending(true)
    try {
      const result = await request(controller.signal)
      if (!controller.signal.aborted) onSuccess(result)
    } catch (cause) {
      if (!controller.signal.aborted) {
        setError(cause instanceof ApiError ? cause : new Error('Password recovery could not finish. Please try again.'))
      }
    } finally {
      activeRequest.current = null
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return { run, pending, error }
}

function RecoveryError({ error }: { error: Error | null }) {
  return error && <p role="alert" className="text-sm text-red-700">{error.message}</p>
}

export function PasswordRecoveryLayout() {
  // Keep the email and reset grant in memory across recovery routes.
  const [recovery, setRecovery] = useState<Recovery | null>(null)

  return (
    <AuthLayout headline="Forgot your" accent="password?" intro={<p>Recovery uses a 6-digit code sent by email.</p>}>
      <Outlet context={{ recovery, setRecovery } satisfies RecoveryContext} />
    </AuthLayout>
  )
}

export function ForgotPasswordPage() {
  const { setRecovery } = useOutletContext<RecoveryContext>()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const { run, pending, error } = useRecoveryRequest()

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const address = email.trim()
    void run((signal) => authApi.forgotPassword(address, signal), ({ message }) => {
      setRecovery({ email: address, message, resendAt: Date.now() + RESEND_COOLDOWN_MS })
      navigate('/verify-otp', { replace: true })
    })
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4">
      <h2 className={headingClass}>Forgot password?</h2>
      <p className="text-muted">Enter the email address you use for DevSafar.</p>
      <Input label="Email" type="email" autoComplete="email" value={email} required disabled={pending}
        onChange={(event) => setEmail(event.target.value)} />
      <RecoveryError error={error} />
      <Button type="submit" disabled={pending}>{pending ? 'Sending code…' : 'Send reset code'}</Button>
      <Link to="/login" className={linkClass}>Back to Sign In</Link>
    </form>
  )
}

export function VerifyOtpPage() {
  const { recovery, setRecovery } = useOutletContext<RecoveryContext>()
  const navigate = useNavigate()
  const [code, setCode] = useState('')
  const [now, setNow] = useState(Date.now)
  const { run, pending, error } = useRecoveryRequest()
  const resendAt = recovery?.resendAt ?? 0
  const wait = Math.max(0, Math.ceil((resendAt - now) / 1000))

  useEffect(() => {
    if (!wait) return
    const timer = window.setTimeout(() => setNow(Date.now()), 1000)
    return () => window.clearTimeout(timer)
  }, [now, wait])

  if (!recovery) return <Navigate to="/forgot-password" replace />
  if (recovery.grant) return <Navigate to="/reset-password" replace />
  const challenge = recovery

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void run((signal) => authApi.verifyPasswordCode(challenge.email, code, signal), ({ reset_grant }) => {
      setRecovery({ ...challenge, grant: reset_grant })
      navigate('/reset-password', { replace: true })
    })
  }

  function handleResend() {
    void run((signal) => authApi.resendPasswordCode(challenge.email, signal), ({ message }) => {
      const sentAt = Date.now()
      setNow(sentAt)
      setRecovery({ ...challenge, message, resendAt: sentAt + RESEND_COOLDOWN_MS })
      setCode('')
    })
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4">
      <h2 className={headingClass}>Verify your code</h2>
      <p role="status" className="text-muted">{challenge.message}</p>
      <p className="text-sm text-muted">Check the inbox and spam folder for <span className="break-all">{challenge.email}</span>.</p>
      <Input label="6-digit code" type="text" inputMode="numeric" autoComplete="one-time-code"
        pattern="[0-9]{6}" maxLength={6} value={code} required disabled={pending}
        onChange={(event) => setCode(event.target.value.replace(/[^0-9]/g, ''))} />
      <RecoveryError error={error} />
      <Button type="submit" disabled={pending || code.length !== 6}>Verify code</Button>
      <button type="button" onClick={handleResend} disabled={pending || wait > 0}
        className={`${linkClass} disabled:cursor-not-allowed disabled:text-muted`}>
        {wait > 0 ? `Resend code in ${wait}s` : 'Resend code'}
      </button>
      <Link to="/forgot-password" replace onClick={() => setRecovery(null)} className={linkClass}>Use a different email</Link>
      <nav aria-label="Account" className="flex flex-wrap gap-x-5 gap-y-2 border-t border-line pt-4">
        <Link to="/login" className={linkClass}>Sign In</Link>
        <Link to="/signup" className={linkClass}>Sign Up</Link>
      </nav>
    </form>
  )
}

export function ResetPasswordPage() {
  const { recovery, setRecovery } = useOutletContext<RecoveryContext>()
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [success, setSuccess] = useState(false)
  const { run, pending, error } = useRecoveryRequest()
  const mismatch = confirmation.length > 0 && confirmation !== password
  const invalidGrant = error instanceof ApiError && error.code === 'invalid_reset_grant'
  const grant = recovery?.grant

  if (success) {
    return (
      <div className="flex flex-col gap-4">
        <h2 className={headingClass}>Password reset</h2>
        <p role="status" className="text-muted">Your password has been updated. Sign in with your new password.</p>
        <Link to="/login" replace className={linkClass}>Back to Sign In</Link>
      </div>
    )
  }
  if (!grant) return <Navigate to={recovery ? '/verify-otp' : '/forgot-password'} replace />
  const resetGrant = grant

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (password !== confirmation || invalidGrant) return
    void run((signal) => authApi.resetPassword(resetGrant, password, confirmation, signal), () => {
      setPassword('')
      setConfirmation('')
      setSuccess(true)
      setRecovery(null)
    })
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4">
      <h2 className={headingClass}>Set a new password</h2>
      <Input label="New password" type="password" autoComplete="new-password" minLength={8} maxLength={128}
        value={password} required disabled={pending || invalidGrant} onChange={(event) => setPassword(event.target.value)} />
      <Input label="Confirm password" type="password" autoComplete="new-password" minLength={8} maxLength={128}
        value={confirmation} required disabled={pending || invalidGrant} onChange={(event) => setConfirmation(event.target.value)}
        error={mismatch ? 'Passwords do not match.' : undefined} />
      <RecoveryError error={invalidGrant ? new Error('Your reset authorization has expired. Request a new code to continue.') : error} />
      <Button type="submit" disabled={pending || mismatch || invalidGrant}>{pending ? 'Resetting password…' : 'Reset password'}</Button>
      <Link to="/forgot-password" replace onClick={() => setRecovery(null)} className={linkClass}>Request a new code</Link>
    </form>
  )
}
