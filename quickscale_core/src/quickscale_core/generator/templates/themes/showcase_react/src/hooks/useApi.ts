import { useQuery } from '@tanstack/react-query'
import { getCsrfToken } from '@/lib/csrf'

export class ApiError extends Error {
  status: number
  data: unknown

  constructor(status: number, message: string, data: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }
}

interface UseApiQueryOptions {
  enabled?: boolean
  retry?: boolean
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

async function parseApiResponse<T>(response: Response): Promise<T | undefined> {
  if (response.status === 204) {
    return undefined
  }

  const contentType = response.headers.get('content-type') ?? ''
  if (!contentType.includes('application/json')) {
    return undefined
  }

  return (await response.json()) as T
}

function getFirstFieldMessage(fields: Record<string, unknown>): string | null {
  for (const value of Object.values(fields)) {
    if (Array.isArray(value) && value.length > 0) {
      const firstValue = value[0]
      if (typeof firstValue === 'string') {
        return firstValue
      }
    }
  }

  return null
}

function normalizeFieldErrors(source: Record<string, unknown>): Record<string, string[]> {
  return Object.fromEntries(
    Object.entries(source).map(([key, value]) => [
      key,
      Array.isArray(value)
        ? value.filter((entry): entry is string => typeof entry === 'string')
        : [],
    ]),
  )
}

// QuickScale answers every API error in one shape:
// `{"error": {"code", "message", "fields"}}`. Nothing else is read: the
// retired pre-convention shapes (`{"error": "<message>"}` and
// `{"errors": {...}}`) are deliberately unparsed, so a payload that carries
// only them is treated as unshaped.
function getErrorFields(payload: unknown): Record<string, string[]> | null {
  if (!isRecord(payload)) {
    return null
  }

  const error = payload.error
  if (isRecord(error)) {
    return isRecord(error.fields) ? normalizeFieldErrors(error.fields) : null
  }

  return null
}

// Reads the one QuickScale shape from a raw payload: the first field message
// when the error carries fields, otherwise its message. Returns null when the
// payload is not an error shape.
export function getApiPayloadMessage(payload: unknown): string | null {
  if (!isRecord(payload)) {
    return null
  }

  const error = payload.error
  if (isRecord(error)) {
    // The shared handler's validation message is generic ("Invalid input."),
    // so the first field message is the actionable one for callers that
    // display only a message (the org member actions, for example).
    const fieldMessage = isRecord(error.fields)
      ? getFirstFieldMessage(error.fields)
      : null
    if (fieldMessage) {
      return fieldMessage
    }
    if (typeof error.message === 'string' && error.message) {
      return error.message
    }
  }

  return null
}

function getApiMessage(payload: unknown, status: number): string {
  return getApiPayloadMessage(payload) ?? `API Error: ${status}`
}

function buildRequestHeaders(options: RequestInit): Headers {
  const headers = new Headers(options.headers ?? {})
  headers.set('Accept', 'application/json')

  if (options.body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const method = options.method?.toUpperCase() ?? 'GET'
  if (method !== 'GET' && method !== 'HEAD' && !headers.has('X-CSRFToken')) {
    const csrfToken = getCsrfToken()
    if (csrfToken) {
      headers.set('X-CSRFToken', csrfToken)
    }
  }

  return headers
}

export async function apiRequest<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(endpoint, {
    ...options,
    headers: buildRequestHeaders(options),
  })
  const data = await parseApiResponse<T>(response)

  if (!response.ok) {
    throw new ApiError(response.status, getApiMessage(data, response.status), data)
  }

  return data as T
}

function appendPageParam(endpoint: string, page: number): string {
  const separator = endpoint.includes('?') ? '&' : '?'
  return `${endpoint}${separator}page=${page}`
}

// Read every page of a bare-list QuickScale endpoint. `PlainListPagination`
// answers a bare array with no count or next link, so the empty page past the
// end is the only termination signal. A backend that ignores `page` (an older
// module release) would repeat one page forever; that is refused rather than
// returning a silently truncated list.
export async function apiRequestAllPages<T>(endpoint: string): Promise<T[]> {
  const items: T[] = []
  let previousPage: string | null = null

  for (let page = 1; ; page += 1) {
    const pageItems = await apiRequest<T[]>(appendPageParam(endpoint, page))
    if (pageItems.length === 0) {
      return items
    }

    const serializedPage = JSON.stringify(pageItems)
    if (serializedPage === previousPage) {
      throw new Error(`The list endpoint did not advance past page ${page - 1}.`)
    }

    previousPage = serializedPage
    items.push(...pageItems)
  }
}

export function getApiFieldErrors(error: unknown): Record<string, string[]> {
  if (error instanceof ApiError) {
    return getErrorFields(error.data) ?? {}
  }

  return {}
}

export function getApiErrorMessage(
  error: unknown,
  fallback = 'An unexpected error occurred. Please try again.',
): string {
  if (error instanceof ApiError) {
    return error.message
  }
  if (error instanceof Error && error.message) {
    return error.message
  }
  return fallback
}

export function useHealthCheck() {
  return useQuery({
    queryKey: ['health'],
    queryFn: () => apiRequest<{ status: string }>('/healthcheck/'),
    retry: false,
  })
}

export function useApiData<T>(
  endpoint: string,
  queryKey: readonly unknown[],
  options: UseApiQueryOptions = {},
) {
  return useQuery({
    queryKey,
    queryFn: () => apiRequest<T>(endpoint),
    enabled: options.enabled ?? true,
    retry: options.retry ?? false,
  })
}

export function useApiList<T>(
  endpoint: string,
  queryKey: readonly unknown[],
  options: UseApiQueryOptions = {},
) {
  return useQuery({
    queryKey,
    queryFn: () => apiRequestAllPages<T>(endpoint),
    enabled: options.enabled ?? true,
    retry: options.retry ?? false,
  })
}
