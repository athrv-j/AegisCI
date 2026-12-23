/**
 * Typed HTTP client for AegisCI FastAPI backend.
 * Surfaces real server errors — never fakes success responses.
 */

export const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? ''

export interface ApiUser {
  id: string
  email: string
  full_name: string
  is_active: boolean
  is_verified: boolean
  created_at: string
  last_login_at: string | null
}

export interface ApiWorkspaceSummary {
  id: string
  name: string
  slug: string
  role: 'owner' | 'admin' | 'developer' | 'reviewer' | 'member' | 'viewer'
  description?: string | null
  is_active?: boolean
  created_at?: string
}

export interface AuthSessionPayload {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
  user: ApiUser
  workspaces: ApiWorkspaceSummary[]
}

export interface ApiEnvelope<T> {
  success: boolean
  data: T
  meta?: {
    request_id?: string | null
    timestamp?: string
    version?: string
  }
}

export class ApiError extends Error {
  status: number
  code: string

  constructor(message: string, status: number, code = 'API_ERROR') {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit & { accessToken?: string | null; workspaceId?: string | null } = {}
): Promise<T> {
  const { accessToken, workspaceId, headers, ...rest } = options
  const mergedHeaders = new Headers(headers)
  if (!mergedHeaders.has('Content-Type') && rest.body) {
    mergedHeaders.set('Content-Type', 'application/json')
  }
  if (accessToken) {
    mergedHeaders.set('Authorization', `Bearer ${accessToken}`)
  }
  if (workspaceId) {
    mergedHeaders.set('X-Workspace-Id', workspaceId)
  }

  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...rest,
      headers: mergedHeaders,
      credentials: 'include',
    })
  } catch {
    throw new ApiError(
      'Unable to reach the AegisCI backend server. Verify the API is running.',
      0,
      'NETWORK_ERROR'
    )
  }

  let json: unknown = null
  try {
    json = await res.json()
  } catch {
    json = null
  }

  if (!res.ok) {
    const errObj = json as { error?: { message?: string; code?: string }; detail?: string } | null
    const message =
      errObj?.error?.message || errObj?.detail || `Request failed (${res.status}).`
    const code = errObj?.error?.code || `HTTP_${res.status}`
    throw new ApiError(message, res.status, code)
  }

  const envelope = json as ApiEnvelope<T>
  return envelope.data
}
