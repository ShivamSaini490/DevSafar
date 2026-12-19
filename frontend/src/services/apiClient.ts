const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''
const CSRF_COOKIE_NAME = 'csrf_token'
const SAFE_METHODS = new Set(['GET', 'HEAD'])

export interface ApiErrorDetail {
  location: string
  type: string
}

interface ApiErrorMessages {
  notFound?: string
  validation?: string
  unavailable?: string
}

interface ApiRequestOptions {
  method?: string
  body?: unknown
  signal?: AbortSignal
  notFoundMessage?: string
  validationMessage?: string
  unavailableMessage?: string
  networkErrorMessage?: string
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId?: string
  readonly details?: ApiErrorDetail[]
  readonly retryAfterSeconds?: number

  constructor(
    status: number,
    code: string,
    message: string,
    requestId?: string,
    details?: ApiErrorDetail[],
    retryAfterSeconds?: number,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.requestId = requestId
    this.details = details
    this.retryAfterSeconds = retryAfterSeconds
  }
}

export function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`
}

export function readCookie(name: string): string | null {
  const prefix = `${name}=`
  const match = document.cookie.split('; ').find((cookie) => cookie.startsWith(prefix))
  return match ? decodeURIComponent(match.slice(prefix.length)) : null
}

/** The CSRF cookie is the only auth cookie JavaScript can see, so it doubles as a "maybe signed in" hint. */
export function hasSessionHint(): boolean {
  return readCookie(CSRF_COOKIE_NAME) !== null
}

export function retryAfterSeconds(value: string | null, now = Date.now()): number | undefined {
  if (!value) return undefined
  if (/^\d+$/.test(value.trim())) return Number(value.trim())
  const date = Date.parse(value)
  if (Number.isNaN(date)) return undefined
  return Math.max(0, Math.ceil((date - now) / 1000))
}

export function friendlyApiMessage(status: number, retryAfter?: number, code?: string): string | null {
  switch (status) {
    case 401:
      // A wrong email/password is not an expired session: let the server message show.
      return code === 'invalid_credentials'
        ? null
        : 'Your session expired. Go to sign in and try again.'
    case 403:
      return 'The security check failed. Refresh the page and try again.'
    case 404:
      return 'That saved chat or trip is no longer available.'
    case 409:
      return code === 'planning_already_running'
        ? 'A trip plan is already running in this chat. Wait for it to finish before sending here again.'
        : null
    case 422:
      return 'Please check your trip details and try again.'
    case 429:
      return retryAfter === undefined
        ? 'Too many requests. Please wait and try again.'
        : `Too many requests. Please wait ${retryAfter} seconds and try again.`
    case 503:
      return 'DevSafar is temporarily unavailable. Please try again shortly.'
    default:
      return null
  }
}

export async function apiErrorFromResponse(
  response: Response,
  messages: ApiErrorMessages = {},
): Promise<ApiError> {
  const body = await response.json().catch(() => null)
  const error = body?.error
  const wait = retryAfterSeconds(response.headers.get('Retry-After'))
  const requestSpecificMessage = response.status === 404
    ? messages.notFound
    : response.status === 422
      ? messages.validation
      : [502, 503, 504].includes(response.status)
        ? messages.unavailable
        : undefined
  const friendly = requestSpecificMessage ?? friendlyApiMessage(response.status, wait, error?.code)
  if (error?.message) {
    return new ApiError(response.status, error.code, friendly ?? error.message, error.request_id, error.details, wait)
  }
  return new ApiError(
    response.status,
    'unexpected_response',
    friendly ?? 'DevSafar could not finish that request. Please try again.',
    undefined,
    undefined,
    wait,
  )
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const method = options.method ?? 'GET'
  const perform = async (): Promise<Response> => {
    const headers: Record<string, string> = { Accept: 'application/json' }
    if (options.body !== undefined) headers['Content-Type'] = 'application/json'
    if (!SAFE_METHODS.has(method)) {
      const csrfToken = readCookie(CSRF_COOKIE_NAME)
      if (csrfToken) headers['X-CSRF-Token'] = csrfToken
    }

    try {
      return await fetch(apiUrl(path), {
        method,
        headers,
        credentials: 'include',
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
        signal: options.signal,
      })
    } catch {
      throw new ApiError(
        0,
        'network_error',
        options.networkErrorMessage ?? 'Could not reach DevSafar. Check your connection and try again.',
      )
    }
  }

  let response = await perform()
  if (!response.ok) {
    const messages = {
      notFound: options.notFoundMessage,
      validation: options.validationMessage,
      unavailable: options.unavailableMessage,
    }
    let error = await apiErrorFromResponse(response, messages)
    if (!SAFE_METHODS.has(method) && error.status === 403 && error.code === 'csrf_validation_failed') {
      response = await perform()
      if (response.ok) return response.status === 204 ? (undefined as T) : ((await response.json()) as T)
      error = await apiErrorFromResponse(response, messages)
    }
    throw error
  }
  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}
