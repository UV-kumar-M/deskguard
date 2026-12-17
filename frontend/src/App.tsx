import { useEffect, useState } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { me } from './api/auth'
import { clearToken, getToken } from './api/client'
import type { User } from './types'
import { LoginPage } from './pages/LoginPage'
import { EmployeePage } from './pages/EmployeePage'
import { AdminPage } from './pages/AdminPage'

function FullPageLoading() {
  return (
    <div className="page-loading" aria-busy="true" aria-live="polite">
      <div className="spinner" />
      <p className="muted">Loading...</p>
    </div>
  )
}

function RequireAuth({ user, children }: { user: User | null; children: React.ReactNode }) {
  const location = useLocation()
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />
  return <>{children}</>
}

function AppRoutes() {
  const navigate = useNavigate()
  const [user, setUser] = useState<User | null>(null)
  const [booting, setBooting] = useState(true)

  useEffect(() => {
    const token = getToken()
    if (!token) {
      setBooting(false)
      return
    }
    void (async () => {
      try {
        const current = await me()
        setUser(current)
      } catch {
        clearToken()
        setUser(null)
      } finally {
        setBooting(false)
      }
    })()
  }, [])

  const handleLogin = (nextUser: User) => {
    setUser(nextUser)
  }

  const handleSignOut = () => {
    if (user) sessionStorage.removeItem(`deskguard_chat_${user.id}`)
    clearToken()
    setUser(null)
    navigate('/login', { replace: true })
  }

  if (booting) return <FullPageLoading />

  return (
    <Routes>
      <Route
        path="/login"
        element={
          user ? <Navigate to={user.role === 'it_agent' ? '/admin' : '/employee'} replace /> : <LoginPage onLogin={handleLogin} />
        }
      />
      <Route
        path="/employee"
        element={
          <RequireAuth user={user}>
            {user?.role === 'it_agent' ? (
              <Navigate to="/admin" replace />
            ) : (
              <EmployeePage user={user!} onSignOut={handleSignOut} />
            )}
          </RequireAuth>
        }
      />
      <Route
        path="/admin"
        element={
          <RequireAuth user={user}>
            {user?.role !== 'it_agent' ? (
              <Navigate to="/employee" replace />
            ) : (
              <AdminPage user={user} onSignOut={handleSignOut} />
            )}
          </RequireAuth>
        }
      />
      <Route
        path="/"
        element={<Navigate to={user ? (user.role === 'it_agent' ? '/admin' : '/employee') : '/login'} replace />}
      />
      <Route
        path="*"
        element={<Navigate to={user ? (user.role === 'it_agent' ? '/admin' : '/employee') : '/login'} replace />}
      />
    </Routes>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  )
}
