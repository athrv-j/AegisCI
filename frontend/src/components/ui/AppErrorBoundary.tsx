import { Component, type ErrorInfo, type ReactNode } from 'react'
import { AlertTriangle, RotateCcw } from 'lucide-react'

interface AppErrorBoundaryProps {
  children: ReactNode
  fallbackTitle?: string
}

interface AppErrorBoundaryState {
  hasError: boolean
  message: string
}

export class AppErrorBoundary extends Component<AppErrorBoundaryProps, AppErrorBoundaryState> {
  state: AppErrorBoundaryState = { hasError: false, message: '' }

  static getDerivedStateFromError(error: Error): AppErrorBoundaryState {
    return {
      hasError: true,
      message: error?.message || 'An unexpected rendering error occurred.',
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('[AegisCI ErrorBoundary]', error, info.componentStack)
  }

  private handleReset = () => {
    this.setState({ hasError: false, message: '' })
  }

  render() {
    if (!this.state.hasError) {
      return this.props.children
    }

    return (
      <div
        role="alert"
        className="min-h-[320px] w-full bg-[#00171a] text-white flex items-center justify-center p-6"
      >
        <div className="max-w-md w-full border border-white/15 bg-[#002125] p-6 space-y-4">
          <div className="flex items-center gap-3 text-[#f3a6a6]">
            <AlertTriangle className="h-5 w-5 shrink-0" />
            <h2 className="text-sm font-bold uppercase tracking-[0.12em]">
              {this.props.fallbackTitle ?? 'Something went wrong'}
            </h2>
          </div>
          <p className="text-xs font-mono text-white/70 break-words">{this.state.message}</p>
          <div className="flex flex-wrap items-center gap-3 pt-2">
            <button
              type="button"
              onClick={this.handleReset}
              className="inline-flex items-center gap-2 bg-[#2f94a0] px-4 py-2 text-xs font-semibold uppercase tracking-[0.1em] text-white hover:bg-[#3ca8b5] transition-colors cursor-pointer"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Try again
            </button>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="border border-white/20 px-4 py-2 text-xs font-semibold uppercase tracking-[0.1em] text-white/80 hover:text-white hover:border-white/40 transition-colors cursor-pointer"
            >
              Reload page
            </button>
          </div>
        </div>
      </div>
    )
  }
}
