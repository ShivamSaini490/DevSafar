import { Eye, EyeOff } from 'lucide-react'
import { useId, useState, type InputHTMLAttributes } from 'react'

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string
  error?: string
}

export function Input({ label, error, type, ...props }: InputProps) {
  const id = useId()
  const errorId = `${id}-error`
  const isPassword = type === 'password'
  const [showPassword, setShowPassword] = useState(false)

  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-sm font-semibold text-ink-soft">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          type={isPassword && showPassword ? 'text' : type}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          className={`h-12 w-full rounded-xl border border-line bg-white px-4 text-ink-soft placeholder:text-muted/70 focus:border-teal focus:outline-none focus:ring-2 focus:ring-teal/20 aria-invalid:border-red-500 ${isPassword ? 'pr-12' : ''}`}
          {...props}
        />
        {/* Eye button: shows or hides the password text. */}
        {isPassword && (
          <button
            type="button"
            onClick={() => setShowPassword((shown) => !shown)}
            disabled={props.disabled}
            aria-label={showPassword ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
            aria-pressed={showPassword}
            aria-controls={id}
            title={showPassword ? 'Hide password' : 'Show password'}
            className="absolute inset-y-0 right-1.5 my-auto grid size-9 place-items-center rounded-lg text-muted transition-colors hover:bg-paper hover:text-teal disabled:opacity-50"
          >
            {showPassword
              ? <EyeOff className="size-5" aria-hidden="true" />
              : <Eye className="size-5" aria-hidden="true" />}
          </button>
        )}
      </div>
      {error && (
        <p id={errorId} className="mt-1.5 text-sm text-red-700">
          {error}
        </p>
      )}
    </div>
  )
}
