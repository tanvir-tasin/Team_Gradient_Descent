import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { get, setUnauthorizedHandler, signIn as apiSignIn, tokenStore } from '@/api/client'
import type { User } from '@/api/types'

interface Auth {
  user: User | null
  loading: boolean
  signIn: (username: string, password: string) => Promise<void>
  signOut: () => void
  can: (...roles: User['role'][]) => boolean
}

const AuthContext = createContext<Auth | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(Boolean(tokenStore.get()))
  const client = useQueryClient()

  const signOut = useCallback(() => {
    tokenStore.clear()
    setUser(null)
    client.clear()
  }, [client])

  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null))
    if (!tokenStore.get()) return
    get<User>('/api/v1/auth/me')
      .then(setUser)
      .catch(() => tokenStore.clear())
      .finally(() => setLoading(false))
  }, [])

  const value = useMemo<Auth>(
    () => ({
      user,
      loading,
      signIn: async (username, password) => setUser(await apiSignIn(username, password)),
      signOut,
      // The admin role may do everything, as on the server.
      can: (...roles) => Boolean(user && (user.role === 'admin' || roles.includes(user.role))),
    }),
    [user, loading, signOut],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider')
  return value
}
