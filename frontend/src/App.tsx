import { lazy, Suspense } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'sonner'
import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom'
import { ApiError } from '@/api/client'
import { AuthProvider, useAuth } from '@/auth/AuthContext'
import { AppShell } from '@/components/AppShell'
import { TooltipProvider } from '@/components/ui/tooltip'
import { CaseDetail } from '@/pages/CaseDetail'
import { Cases } from '@/pages/Cases'
import { DataReview } from '@/pages/DataReview'
import { Demo } from '@/pages/Demo'
import { DmaPage } from '@/pages/DmaPage'
import { Login } from '@/pages/Login'
import { Queue } from '@/pages/Queue'

// The dashboard pulls in the chart library, so it loads only when opened.
const Overview = lazy(() => import('@/pages/Overview').then((m) => ({ default: m.Overview })))

// A failed read is retried once; a 4xx is an answer, not a fault, so it is not retried.
const client = new QueryClient({
  defaultOptions: {
    queries: {
      retry: (count, error) => count < 1 && !(error instanceof ApiError && error.status > 0 && error.status < 500),
      refetchOnWindowFocus: false,
    },
  },
})

function SignedIn() {
  const { user, loading } = useAuth()
  if (loading) return null
  return user ? <Outlet /> : <Navigate to="/login" replace />
}

function AdminOnly() {
  const { can } = useAuth()
  return can() ? <Outlet /> : <Navigate to="/" replace />
}

export default function App() {
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <AuthProvider>
          <TooltipProvider>
            <Toaster position="bottom-right" richColors closeButton duration={2800} />
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route element={<SignedIn />}>
                <Route element={<AppShell />}>
                  <Route index element={<Queue />} />
                  <Route path="dma/:dmaId" element={<DmaPage />} />
                  <Route path="overview" element={<Suspense fallback={null}><Overview /></Suspense>} />
                  <Route path="cases" element={<Cases />} />
                  <Route path="cases/:caseId" element={<CaseDetail />} />
                  <Route path="data" element={<DataReview />} />
                  <Route element={<AdminOnly />}>
                    <Route path="demo" element={<Demo />} />
                  </Route>
                </Route>
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </TooltipProvider>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
