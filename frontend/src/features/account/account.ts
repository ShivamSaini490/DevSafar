export const ACCOUNT_MENU_LABELS = ['Profile', 'Clear all Chat', 'Logout'] as const

export function accountInitial(name: string): string {
  return name.trim().charAt(0).toUpperCase() || '?'
}

export function passwordValidation(
  currentPassword: string,
  newPassword: string,
  confirmPassword: string,
): string | null {
  if (!currentPassword) return 'Enter your current password.'
  if (newPassword.length < 8) return 'Use at least 8 characters for the new password.'
  if (newPassword !== confirmPassword) return 'New passwords do not match.'
  return null
}
