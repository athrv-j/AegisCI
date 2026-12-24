import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import {
  apiRequest,
  type ApiUser,
  type ApiWorkspaceSummary,
  type AuthSessionPayload,
} from '@/lib/api'
import { isServerAsleep, withServerWake } from '@/lib/serverWake'

const WORKSPACE_STORAGE_KEY = 'aegisci_active_workspace_id'

interface AuthContextValue {
  user: ApiUser | null
  workspaces: ApiWorkspaceSummary[]
  activeWorkspace: ApiWorkspaceSummary | null
  accessToken: string | null
  isLoading: boolean
  isAuthenticated: boolean
  login: (email: string, password: string) => Promise<void>
  register: (payload: {
    email: string
    password: string
    fullName: string
    workspaceName?: string
  }) => Promise<void>
  logout: () => Promise<void>
  selectWorkspace: (workspaceId: string) => void
  createWorkspace: (name: string, description?: string) => Promise<ApiWorkspaceSummary>
  refreshWorkspaces: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<ApiUser | null>(null)
  const [workspaces, setWorkspaces] = useState<ApiWorkspaceSummary[]>([])
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(() =>
    typeof window !== 'undefined' ? window.localStorage.getItem(WORKSPACE_STORAGE_KEY) : null
  )
  const [accessToken, setAccessToken] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const hasSessionRef = useRef(false)

  const applySession = useCallback((session: AuthSessionPayload) => {
    hasSessionRef.current = true
    setAccessToken(session.access_token)
    setUser(session.user)
    setWorkspaces(session.workspaces)
    setActiveWorkspaceId((prev) => {
      if (prev && session.workspaces.some((w) => w.id === prev)) return prev
      const next = session.workspaces[0]?.id ?? null
      if (typeof window !== 'undefined') {
        if (next) window.localStorage.setItem(WORKSPACE_STORAGE_KEY, next)
        else window.localStorage.removeItem(WORKSPACE_STORAGE_KEY)
      }
      return next
    })
  }, [])

  const clearSession = useCallback(() => {
    hasSessionRef.current = false
    setAccessToken(null)
    setUser(null)
    setWorkspaces([])
    setActiveWorkspaceId(null)
    if (typeof window !== 'undefined') {
      window.localStorage.removeItem(WORKSPACE_STORAGE_KEY)
    }
  }, [])

  // Attempt silent session restoration via HttpOnly refresh token cookie on mount
  useEffect(() => {
    let active = true
    const restore = async () => {
      try {
        const session = await withServerWake(() =>
          apiRequest<AuthSessionPayload>('/api/v1/auth/refresh', {
            method: 'POST',
            body: JSON.stringify({}),
          })
        )
        if (active) applySession(session)
      } catch {
        if (active) clearSession()
      } finally {
        if (active) setIsLoading(false)
      }
    }
    restore()
    // Refresh short-lived JWT access token every 12 minutes and whenever returning to a hidden tab
    const runRefresh = () => {
      void apiRequest<AuthSessionPayload>('/api/v1/auth/refresh', {
        method: 'POST',
        body: JSON.stringify({}),
      })
        .then((session) => {
          if (active) applySession(session)
        })
        .catch((err) => {
          // A sleeping server is not a sign-out. The next refresh tries again.
          if (active && !isServerAsleep(err)) clearSession()
        })
    }
    const interval = window.setInterval(() => {
      if (document.visibilityState === 'visible' && hasSessionRef.current) runRefresh()
    }, 12 * 60 * 1000)
    const onVisibility = () => {
      if (document.visibilityState === 'visible' && hasSessionRef.current) runRefresh()
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      active = false
      window.clearInterval(interval)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [applySession, clearSession])

  const login = useCallback(
    async (email: string, password: string) => {
      const session = await withServerWake(() =>
        apiRequest<AuthSessionPayload>('/api/v1/auth/login', {
          method: 'POST',
          body: JSON.stringify({ email, password }),
        })
      )
      applySession(session)
    },
    [applySession]
  )

  const register = useCallback(
    async (payload: {
      email: string
      password: string
      fullName: string
      workspaceName?: string
    }) => {
      const session = await apiRequest<AuthSessionPayload>('/api/v1/auth/register', {
        method: 'POST',
        body: JSON.stringify({
          email: payload.email,
          password: payload.password,
          full_name: payload.fullName,
          workspace_name: payload.workspaceName || undefined,
        }),
      })
      applySession(session)
    },
    [applySession]
  )

  const logout = useCallback(async () => {
    try {
      await apiRequest<{ logged_out: boolean }>('/api/v1/auth/logout', {
        method: 'POST',
        body: JSON.stringify({}),
        accessToken,
      })
    } finally {
      clearSession()
    }
  }, [accessToken, clearSession])

  const selectWorkspace = useCallback(
    (workspaceId: string) => {
      if (!workspaces.some((w) => w.id === workspaceId)) return
      setActiveWorkspaceId(workspaceId)
      if (typeof window !== 'undefined') {
        window.localStorage.setItem(WORKSPACE_STORAGE_KEY, workspaceId)
      }
    },
    [workspaces]
  )

  const refreshWorkspaces = useCallback(async () => {
    if (!accessToken) return
    const list = await apiRequest<ApiWorkspaceSummary[]>('/api/v1/workspaces', {
      method: 'GET',
      accessToken,
    })
    setWorkspaces(list)
  }, [accessToken])

  const createWorkspace = useCallback(
    async (name: string, description?: string) => {
      const created = await apiRequest<ApiWorkspaceSummary>('/api/v1/workspaces', {
        method: 'POST',
        accessToken,
        body: JSON.stringify({ name, description }),
      })
      setWorkspaces((prev) => [...prev, created])
      setActiveWorkspaceId(created.id)
      if (typeof window !== 'undefined') {
        window.localStorage.setItem(WORKSPACE_STORAGE_KEY, created.id)
      }
      return created
    },
    [accessToken]
  )

  const activeWorkspace = useMemo(
    () => workspaces.find((w) => w.id === activeWorkspaceId) ?? workspaces[0] ?? null,
    [workspaces, activeWorkspaceId]
  )

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      workspaces,
      activeWorkspace,
      accessToken,
      isLoading,
      isAuthenticated: Boolean(user && accessToken),
      login,
      register,
      logout,
      selectWorkspace,
      createWorkspace,
      refreshWorkspaces,
    }),
    [
      user,
      workspaces,
      activeWorkspace,
      accessToken,
      isLoading,
      login,
      register,
      logout,
      selectWorkspace,
      createWorkspace,
      refreshWorkspaces,
    ]
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside an AuthProvider')
  }
  return ctx
}
