import { CheckCircle2, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../../components/ui/Button.tsx'
import { Input } from '../../components/ui/Input.tsx'
import { useAuth } from '../../hooks/useAuth.ts'
import { passwordValidation } from './account.ts'

export function PasswordChangeDialog({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const { verifyPassword, changePassword } = useAuth()
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [isCurrentVerified, setIsCurrentVerified] = useState(false)
  const [validationError, setValidationError] = useState<string | null>(null)

  function verifyCurrent(event: FormEvent) {
    event.preventDefault()
    verifyPassword.mutate(
      { current_password: currentPassword },
      { onSuccess: () => setIsCurrentVerified(true) },
    )
  }

  function updatePassword(event: FormEvent) {
    event.preventDefault()
    const error = passwordValidation(currentPassword, newPassword, confirmPassword)
    setValidationError(error)
    if (error) return
    changePassword.mutate(
      {
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword,
      },
      { onSuccess: () => navigate('/login', { replace: true }) },
    )
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-soft/40 p-4">
      <section role="dialog" aria-modal="true" aria-labelledby="password-dialog-title" className="w-full max-w-md rounded-3xl bg-white p-5 shadow-xl sm:p-7">
        <div className="flex items-center justify-between gap-4">
          <div>
            <h2 id="password-dialog-title" className="font-display text-2xl font-bold text-ink-soft">Reset password</h2>
            <p className="mt-1 text-sm text-muted">Verify your current password first.</p>
          </div>
          <button type="button" aria-label="Close password dialog" className="inline-flex size-10 items-center justify-center rounded-xl text-muted hover:bg-mint hover:text-teal" onClick={onClose}>
            <X className="size-5" aria-hidden="true" />
          </button>
        </div>

        <form onSubmit={isCurrentVerified ? updatePassword : verifyCurrent} className="mt-6 flex flex-col gap-4">
          <Input label="Current password" type="password" autoComplete="current-password" required value={currentPassword} disabled={isCurrentVerified} onChange={(event) => setCurrentPassword(event.target.value)} />

          {isCurrentVerified && (
            <>
              <p className="inline-flex items-center gap-2 text-sm font-medium text-teal">
                <CheckCircle2 className="size-4" aria-hidden="true" />
                Current password verified
              </p>
              <Input label="New password" type="password" autoComplete="new-password" required minLength={8} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} />
              <Input label="Confirm new password" type="password" autoComplete="new-password" required minLength={8} value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} />
            </>
          )}

          {(verifyPassword.error || changePassword.error || validationError) && (
            <p role="alert" className="text-sm text-red-700">
              {validationError ?? verifyPassword.error?.message ?? changePassword.error?.message}
            </p>
          )}

          <Button type="submit" disabled={verifyPassword.isPending || changePassword.isPending || !currentPassword}>
            {isCurrentVerified
              ? (changePassword.isPending ? 'Updating…' : 'Update password')
              : (verifyPassword.isPending ? 'Verifying…' : 'Verify current password')}
          </Button>
        </form>
      </section>
    </div>
  )
}
