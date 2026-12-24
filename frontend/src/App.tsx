import { lazy, Suspense } from 'react'
import { MotionConfig } from 'framer-motion'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider } from '@/context/AuthContext'
import { ProtectedRoute } from '@/components/auth/ProtectedRoute'
import { ServerWakeNotice } from '@/components/ServerWakeNotice'
import { AppErrorBoundary } from '@/components/ui/AppErrorBoundary'

const LandingPage = lazy(() =>
  import('@/pages/LandingPage').then((m) => ({ default: m.LandingPage }))
)
const DesignSystemPage = lazy(() =>
  import('@/pages/DesignSystemPage').then((m) => ({ default: m.DesignSystemPage }))
)
const LoginPage = lazy(() =>
  import('@/pages/LoginPage').then((m) => ({ default: m.LoginPage }))
)
const RegisterPage = lazy(() =>
  import('@/pages/RegisterPage').then((m) => ({ default: m.RegisterPage }))
)
const AppLayout = lazy(() =>
  import('@/layouts/AppLayout').then((m) => ({ default: m.AppLayout }))
)
const OverviewPage = lazy(() =>
  import('@/pages/OverviewPage').then((m) => ({ default: m.OverviewPage }))
)
const ContractStudioPage = lazy(() =>
  import('@/pages/ContractStudioPage').then((m) => ({ default: m.ContractStudioPage }))
)
const AgentLabPage = lazy(() =>
  import('@/pages/AgentLabPage').then((m) => ({ default: m.AgentLabPage }))
)
const PolicyEnginePage = lazy(() =>
  import('@/pages/PolicyEnginePage').then((m) => ({ default: m.PolicyEnginePage }))
)
const ProvenancePage = lazy(() =>
  import('@/pages/ProvenancePage').then((m) => ({ default: m.ProvenancePage }))
)
const DigitalTwinPage = lazy(() =>
  import('@/pages/DigitalTwinPage').then((m) => ({ default: m.DigitalTwinPage }))
)
const IntentDriftPage = lazy(() =>
  import('@/pages/IntentDriftPage').then((m) => ({ default: m.IntentDriftPage }))
)
const ExecutionGatewayPage = lazy(() =>
  import('@/pages/ExecutionGatewayPage').then((m) => ({ default: m.ExecutionGatewayPage }))
)
const ApprovalsPage = lazy(() =>
  import('@/pages/ApprovalsPage').then((m) => ({ default: m.ApprovalsPage }))
)
const AuditExplorerPage = lazy(() =>
  import('@/pages/AuditExplorerPage').then((m) => ({ default: m.AuditExplorerPage }))
)
const GitHubIntegrationPage = lazy(() =>
  import('@/pages/GitHubIntegrationPage').then((m) => ({ default: m.GitHubIntegrationPage }))
)
const BenchmarksPage = lazy(() =>
  import('@/pages/BenchmarksPage').then((m) => ({ default: m.BenchmarksPage }))
)
const SettingsPage = lazy(() =>
  import('@/pages/SettingsPage').then((m) => ({ default: m.SettingsPage }))
)
const RouteFallback = ({ surface = 'dark' }: { surface?: 'light' | 'dark' }) => {
  return (
    <div
      className={
        surface === 'light'
          ? 'min-h-screen w-full bg-[#c8c9cb] text-[#050707] flex items-center justify-center'
          : 'min-h-screen w-full bg-[#00171a] text-[#87cad1] flex items-center justify-center'
      }
      role="status"
      aria-live="polite"
    >
      <span className="font-mono text-xs uppercase tracking-[0.18em]">Loading AegisCI…</span>
    </div>
  )
}

export function App() {
  return (
    <MotionConfig reducedMotion="user">
      <AppErrorBoundary fallbackTitle="Application Error">
        <AuthProvider>
          <BrowserRouter>
            <ServerWakeNotice />
            <Suspense fallback={<RouteFallback surface="light" />}>
              <Routes>
                <Route path="/" element={<LandingPage />} />
                <Route
                  path="/login"
                  element={
                    <Suspense fallback={<RouteFallback surface="dark" />}>
                      <LoginPage />
                    </Suspense>
                  }
                />
                <Route
                  path="/register"
                  element={
                    <Suspense fallback={<RouteFallback surface="dark" />}>
                      <RegisterPage />
                    </Suspense>
                  }
                />
                <Route
                  path="/design-system"
                  element={
                    <Suspense fallback={<RouteFallback surface="dark" />}>
                      <DesignSystemPage />
                    </Suspense>
                  }
                />

                <Route
                  path="/app"
                  element={
                    <ProtectedRoute>
                      <Suspense fallback={<RouteFallback surface="dark" />}>
                        <AppLayout />
                      </Suspense>
                    </ProtectedRoute>
                  }
                >
                  <Route
                    index
                    element={
                      <AppErrorBoundary fallbackTitle="Overview Dashboard Error">
                        <OverviewPage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="contracts"
                    element={
                      <AppErrorBoundary fallbackTitle="Contract Studio Error">
                        <ContractStudioPage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="agent-lab"
                    element={
                      <AppErrorBoundary fallbackTitle="AI Agent Lab Error">
                        <AgentLabPage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="benchmarks"
                    element={
                      <AppErrorBoundary fallbackTitle="Benchmarks Error">
                        <BenchmarksPage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="policies"
                    element={
                      <AppErrorBoundary fallbackTitle="Policy Engine Error">
                        <PolicyEnginePage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="provenance"
                    element={
                      <AppErrorBoundary fallbackTitle="Provenance Explorer Error">
                        <ProvenancePage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="drift"
                    element={
                      <AppErrorBoundary fallbackTitle="Intent Drift Timeline Error">
                        <IntentDriftPage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="digital-twin"
                    element={
                      <AppErrorBoundary fallbackTitle="Security Digital Twin Error">
                        <DigitalTwinPage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="executions"
                    element={
                      <AppErrorBoundary fallbackTitle="Execution Gateway Error">
                        <ExecutionGatewayPage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="approvals"
                    element={
                      <AppErrorBoundary fallbackTitle="Approval Center Error">
                        <ApprovalsPage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="audit"
                    element={
                      <AppErrorBoundary fallbackTitle="Audit Explorer Error">
                        <AuditExplorerPage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="github"
                    element={
                      <AppErrorBoundary fallbackTitle="GitHub Integration Error">
                        <GitHubIntegrationPage />
                      </AppErrorBoundary>
                    }
                  />
                  <Route
                    path="settings"
                    element={
                      <AppErrorBoundary fallbackTitle="Workspace Settings Error">
                        <SettingsPage />
                      </AppErrorBoundary>
                    }
                  />
                </Route>

                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Suspense>
          </BrowserRouter>
        </AuthProvider>
      </AppErrorBoundary>
    </MotionConfig>
  )
}

export default App
