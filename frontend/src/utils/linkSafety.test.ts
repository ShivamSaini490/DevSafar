import { describe, expect, it } from 'vitest'
import { safeHttpsUrl } from './linkSafety.ts'

describe('safeHttpsUrl', () => {
  it('allows only absolute HTTPS links', () => {
    expect(safeHttpsUrl('https://example.com/search?q=trip')).toBe('https://example.com/search?q=trip')
    expect(safeHttpsUrl('http://example.com')).toBeNull()
    expect(safeHttpsUrl('javascript:alert(1)')).toBeNull()
    expect(safeHttpsUrl('https://user:secret@example.com/path')).toBeNull()
    expect(safeHttpsUrl('/relative/path')).toBeNull()
    expect(safeHttpsUrl(null)).toBeNull()
  })
})
