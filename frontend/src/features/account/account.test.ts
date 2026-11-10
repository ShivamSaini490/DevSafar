import { describe, expect, it } from 'vitest'
import { ACCOUNT_MENU_LABELS, accountInitial, passwordValidation } from './account.ts'

describe('account helpers', () => {
  it('keeps exactly the three requested account menu options', () => {
    expect(ACCOUNT_MENU_LABELS).toEqual(['Profile', 'Clear all Chat', 'Logout'])
  })

  it('creates an account initial without exposing profile data', () => {
    expect(accountInitial(' Shivam Saini ')).toBe('S')
    expect(accountInitial('')).toBe('?')
  })

  it('validates password edits before sending them', () => {
    expect(passwordValidation('', 'Strong-pass-42', 'Strong-pass-42')).toBe('Enter your current password.')
    expect(passwordValidation('current', 'short', 'short')).toBe('Use at least 8 characters for the new password.')
    expect(passwordValidation('current', 'Strong-pass-42', 'different')).toBe('New passwords do not match.')
    expect(passwordValidation('current', 'Strong-pass-42', 'Strong-pass-42')).toBeNull()
  })
})
