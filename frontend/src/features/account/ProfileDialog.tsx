import { ArrowLeft, KeyRound, Mail, Pencil, UserRound, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Button } from '../../components/ui/Button.tsx'
import { Input } from '../../components/ui/Input.tsx'
import { useAuth } from '../../hooks/useAuth.ts'
import { PasswordChangeDialog } from './PasswordChangeDialog.tsx'

interface ProfileDialogProps {
  onClose: () => void
}

export function ProfileDialog({ onClose }: ProfileDialogProps) {
  const {
    user,
    updateProfile,
    requestEmailChange,
    verifyEmailChange,
  } = useAuth()
  const [view, setView] = useState<'profile' | 'name' | 'email' | 'password'>('profile')
  const [name, setName] = useState(user?.name ?? '')
  const [newEmail, setNewEmail] = useState(user?.email ?? '')
  const [emailPassword, setEmailPassword] = useState('')
  const [otp, setOtp] = useState('')
  const [otpRequested, setOtpRequested] = useState(false)

  if (!user) return null

  if (view === 'password') {
    return <PasswordChangeDialog onClose={() => setView('profile')} />
  }

  function saveName(event: FormEvent) {
    event.preventDefault()
    updateProfile.mutate({ name: name.trim() })
  }

  function requestOtp(event: FormEvent) {
    event.preventDefault()
    requestEmailChange.mutate(
      { new_email: newEmail, current_password: emailPassword },
      { onSuccess: () => setOtpRequested(true) },
    )
  }

  function verifyOtp(event: FormEvent) {
    event.preventDefault()
    verifyEmailChange.mutate(
      { new_email: newEmail, code: otp },
      {
        onSuccess: () => {
          setOtpRequested(false)
          setOtp('')
          setEmailPassword('')
        },
      },
    )
  }

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-ink-soft/40 p-4">
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="profile-title"
        className="max-h-[90svh] w-full max-w-2xl overflow-y-auto rounded-3xl bg-white p-5 shadow-xl sm:p-7"
      >
        <div className="flex items-center justify-between gap-4">
          <div>
            {view !== 'profile' && (
              <button
                type="button"
                className="mb-2 inline-flex items-center gap-1 text-sm font-medium text-teal hover:underline"
                onClick={() => setView('profile')}
              >
                <ArrowLeft className="size-4" aria-hidden="true" />
                Back to profile
              </button>
            )}
            <h2 id="profile-title" className="font-display text-3xl font-bold tracking-tight text-ink-soft">
              {view === 'profile' ? 'Profile' : view === 'name' ? 'Edit name' : 'Change email'}
            </h2>
            {view === 'profile' && <p className="mt-1 text-sm text-muted">Your DevSafar account details.</p>}
          </div>
          <button
            type="button"
            aria-label="Close profile"
            className="inline-flex size-10 items-center justify-center rounded-xl text-muted hover:bg-mint hover:text-teal"
            onClick={onClose}
          >
            <X className="size-5" aria-hidden="true" />
          </button>
        </div>

        {view === 'profile' && (
          <div className="mt-6 flex flex-col gap-3">
            <div className="flex items-center gap-4 rounded-2xl border border-line p-4">
              <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-full bg-mint text-teal">
                <UserRound className="size-5" aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-sm text-muted">Name</p>
                <p className="truncate font-semibold text-ink-soft">{user.name}</p>
              </div>
              <button type="button" className="inline-flex items-center gap-1 text-sm font-medium text-teal hover:underline" onClick={() => setView('name')}>
                <Pencil className="size-4" aria-hidden="true" />
                Edit
              </button>
            </div>
            <div className="flex items-center gap-4 rounded-2xl border border-line p-4">
              <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-full bg-mint text-teal">
                <Mail className="size-5" aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-sm text-muted">Email</p>
                <p className="truncate font-semibold text-ink-soft">{user.email}</p>
              </div>
              <button type="button" className="inline-flex items-center gap-1 text-sm font-medium text-teal hover:underline" onClick={() => setView('email')}>
                <Pencil className="size-4" aria-hidden="true" />
                Edit
              </button>
            </div>
            <Button type="button" className="mt-2 inline-flex items-center justify-center gap-2" onClick={() => setView('password')}>
              <KeyRound className="size-5" aria-hidden="true" />
              Reset password
            </Button>
          </div>
        )}

        {view === 'name' && (
          <form onSubmit={saveName} className="mt-6 flex flex-col gap-4">
            <Input label="Full name" autoComplete="name" required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} />
            {updateProfile.error && <p role="alert" className="text-sm text-red-700">{updateProfile.error.message}</p>}
            <Button type="submit" disabled={updateProfile.isPending || !name.trim()}>
              {updateProfile.isPending ? 'Saving…' : 'Save name'}
            </Button>
          </form>
        )}

        {view === 'email' && (
          <form onSubmit={otpRequested ? verifyOtp : requestOtp} className="mt-6 flex flex-col gap-4">
            <p className="text-sm text-muted">A verification code will be sent to your new email.</p>
            <Input label="New email" type="email" autoComplete="email" required value={newEmail} disabled={otpRequested} onChange={(event) => setNewEmail(event.target.value)} />
            {!otpRequested ? (
              <Input label="Current password" type="password" autoComplete="current-password" required value={emailPassword} onChange={(event) => setEmailPassword(event.target.value)} />
            ) : (
              <Input label="6-digit verification code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required value={otp} onChange={(event) => setOtp(event.target.value.replace(/\D/g, ''))} />
            )}
            {requestEmailChange.error && <p role="alert" className="text-sm text-red-700">{requestEmailChange.error.message}</p>}
            {verifyEmailChange.error && <p role="alert" className="text-sm text-red-700">{verifyEmailChange.error.message}</p>}
            <Button type="submit" disabled={requestEmailChange.isPending || verifyEmailChange.isPending}>
              {otpRequested ? (verifyEmailChange.isPending ? 'Verifying…' : 'Verify and update email') : (requestEmailChange.isPending ? 'Sending…' : 'Send verification code')}
            </Button>
          </form>
        )}
      </section>
    </div>
  )
}
