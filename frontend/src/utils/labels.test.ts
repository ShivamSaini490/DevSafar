import { describe, expect, it } from 'vitest'
import { labelsFor } from './labels.ts'

describe('labelsFor', () => {
  it('returns the requested dictionary and falls back to English', () => {
    expect(labelsFor('hinglish').origin).toBe('Shuruaat')
    expect(labelsFor('en').origin).toBe('Origin')
    expect(labelsFor(undefined).origin).toBe('Origin')
    expect(labelsFor('unsupported').origin).toBe('Origin')
  })
})
