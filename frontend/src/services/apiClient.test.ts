import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  ApiError,
  apiRequest,
  friendlyApiMessage,
  hasSessionHint,
  readCookie,
  retryAfterSeconds,
} from './apiClient.ts'
import { authApi } from './authApi.ts'

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  })
}

describe('apiClient', () => {
  const fetchMock = vi.fn()

  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock)
    vi.stubGlobal('document', { cookie: 'theme=dark; csrf_token=abc%20123' })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    fetchMock.mockReset()
  })

  it('reads cookies and treats the CSRF cookie as a session hint', () => {
    expect(readCookie('csrf_token')).toBe('abc 123')
    expect(readCookie('missing')).toBeNull()
    expect(hasSessionHint()).toBe(true)
  })

  it('sends credentials and the CSRF header on POST', async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true }))
    await apiRequest('/api/v1/auth/logout', { method: 'POST', body: { a: 1 } })

    const [, init] = fetchMock.mock.calls[0]
    expect(init.credentials).toBe('include')
    expect(init.headers['X-CSRF-Token']).toBe('abc 123')
    expect(init.headers['Content-Type']).toBe('application/json')
  })

  it('does not attach the CSRF header to GET or for guests', async () => {
    fetchMock.mockImplementation(async () => jsonResponse(200, {}))
    await apiRequest('/api/v1/users/me')
    expect(fetchMock.mock.calls[0][1].headers['X-CSRF-Token']).toBeUndefined()

    vi.stubGlobal('document', { cookie: '' })
    await apiRequest('/api/v1/chat/temporary', { method: 'POST', body: {} })
    expect(fetchMock.mock.calls[1][1].headers['X-CSRF-Token']).toBeUndefined()
  })

  it('maps the backend error envelope to ApiError', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(409, {
        error: { code: 'email_already_registered', message: 'Email is already registered.', request_id: 'r1' },
      }),
    )

    const error = await apiRequest('/api/v1/auth/signup', { method: 'POST', body: {} }).catch((e) => e)
    expect(error).toBeInstanceOf(ApiError)
    if (!(error instanceof ApiError)) throw new Error('Expected ApiError')
    expect(error).toMatchObject({ status: 409, code: 'email_already_registered', requestId: 'r1' })
    expect(error.message).toBe('Email is already registered.')
  })

  it('uses a route-specific message instead of a saved-chat message', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(404, { error: { code: 'not_found', message: 'Not Found' } }),
    )

    await expect(
      apiRequest('/api/v1/users/me/verify-password', {
        method: 'POST',
        body: { current_password: 'placeholder' },
        notFoundMessage: 'Password verification is unavailable.',
      }),
    ).rejects.toMatchObject({
      status: 404,
      message: 'Password verification is unavailable.',
    })
  })

  it('uses request-specific auth messages for validation and service failures', async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse(422, { error: { code: 'validation_error', message: 'Request validation failed.' } }),
      )
      .mockResolvedValueOnce(
        jsonResponse(503, { error: { code: 'service_unavailable', message: 'Service unavailable.' } }),
      )

    await expect(
      apiRequest('/api/v1/auth/login', {
        method: 'POST',
        body: {},
        validationMessage: 'Please enter a valid email and password.',
      }),
    ).rejects.toMatchObject({
      status: 422,
      message: 'Please enter a valid email and password.',
    })
    await expect(
      apiRequest('/api/v1/auth/login', {
        method: 'POST',
        body: {},
        unavailableMessage: 'The account service is temporarily unavailable.',
      }),
    ).rejects.toMatchObject({
      status: 503,
      message: 'The account service is temporarily unavailable.',
    })
  })

  it('uses a request-specific network message when the account API cannot be reached', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('failed'))

    await expect(
      apiRequest('/api/v1/auth/login', {
        method: 'POST',
        body: {},
        networkErrorMessage: 'Could not reach the account service.',
      }),
    ).rejects.toMatchObject({
      status: 0,
      code: 'network_error',
      message: 'Could not reach the account service.',
    })
  })

  it('uses the email, code and reset grant in the password recovery request bodies', async () => {
    const email = 'traveler@example.com'
    const code = '012345'
    const grant = 'synthetic-reset-grant-for-tests-only'
    const password = 'synthetic-password-for-tests'
    const message = { message: 'If an account exists, a password reset code has been sent.' }
    fetchMock
      .mockResolvedValueOnce(jsonResponse(200, message))
      .mockResolvedValueOnce(jsonResponse(200, message))
      .mockResolvedValueOnce(jsonResponse(200, { reset_grant: grant }))
      .mockResolvedValueOnce(jsonResponse(200, { message: 'Password reset successful.' }))

    await expect(authApi.forgotPassword(email)).resolves.toEqual(message)
    await expect(authApi.resendPasswordCode(email)).resolves.toEqual(message)
    const verified = await authApi.verifyPasswordCode(email, code)
    await authApi.resetPassword(verified.reset_grant, password, password)

    expect(fetchMock.mock.calls.map(([path, init]) => [path, init.method, JSON.parse(init.body)])).toEqual([
      ['/api/v1/auth/forgot-password', 'POST', { email }],
      ['/api/v1/auth/resend-otp', 'POST', { email }],
      ['/api/v1/auth/verify-otp', 'POST', { email, code }],
      ['/api/v1/auth/reset-password', 'POST', { reset_grant: grant, new_password: password, confirm_password: password }],
    ])
  })

  it('reads Retry-After and includes the wait in rate-limit errors', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(
        429,
        { error: { code: 'rate_limited', message: 'Slow down.', request_id: 'r2' } },
        { 'Retry-After': '17' },
      ),
    )

    await expect(apiRequest('/api/v1/conversations')).rejects.toMatchObject({
      status: 429,
      retryAfterSeconds: 17,
      message: 'Too many requests. Please wait 17 seconds and try again.',
    })
    expect(retryAfterSeconds('Wed, 21 Oct 2026 07:28:00 GMT', Date.parse('2026-10-21T07:27:50Z'))).toBe(10)
  })

  it('re-reads the CSRF cookie and retries a failed mutation exactly once', async () => {
    fetchMock
      .mockResolvedValueOnce(
        jsonResponse(403, { error: { code: 'csrf_validation_failed', message: 'CSRF validation failed.' } }),
      )
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }))

    await expect(apiRequest('/api/v1/conversations', { method: 'POST', body: {} })).resolves.toEqual({ ok: true })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('maps the requested common status messages', () => {
    expect(friendlyApiMessage(401)).toContain('sign in')
    expect(friendlyApiMessage(401, undefined, 'invalid_credentials')).toBeNull()
    expect(friendlyApiMessage(403)).toContain('Refresh')
    expect(friendlyApiMessage(404)).toContain('no longer available')
    expect(friendlyApiMessage(409, undefined, 'planning_already_running')).toContain('already running')
    expect(friendlyApiMessage(422)).toContain('trip details')
    expect(friendlyApiMessage(503)).toContain('temporarily unavailable')
  })

  it('survives a non-JSON error and a network failure', async () => {
    fetchMock.mockResolvedValueOnce(new Response('Bad Gateway', { status: 502 }))
    await expect(apiRequest('/x')).rejects.toMatchObject({ status: 502, code: 'unexpected_response' })

    fetchMock.mockRejectedValueOnce(new TypeError('failed'))
    await expect(apiRequest('/x')).rejects.toMatchObject({ status: 0, code: 'network_error' })
  })

  it('returns undefined for 204', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }))
    await expect(apiRequest('/x', { method: 'DELETE' })).resolves.toBeUndefined()
  })
})
