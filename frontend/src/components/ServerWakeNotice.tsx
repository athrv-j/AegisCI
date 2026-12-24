import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { useServerState, waitForServer } from '@/lib/serverWake'

/** Tells people the backend is starting, so a sleeping free server does not look broken. */
export function ServerWakeNotice() {
  const state = useServerState()
  const { pathname } = useLocation()

  // The landing page also sends this, so the server is already starting before sign-in.
  useEffect(() => {
    void waitForServer()
  }, [])

  if (state === 'ready' || pathname === '/') return null

  return (
    <div
      role="status"
      className="fixed inset-x-4 top-4 z-[100] mx-auto flex max-w-md items-start gap-3 rounded-xl border border-[#b89244]/45 bg-[#fffdf8] px-4 py-3 text-[13px] text-[#3f392f] shadow-[0_12px_32px_rgba(24,20,14,0.18)]"
    >
      {state === 'waking' ? (
        <>
          <Loader2 className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-[#8a641b]" />
          <div>
            <strong className="block font-semibold text-[#181611]">Waking up the server</strong>
            It sleeps when nobody is using it. This can take up to a minute.
          </div>
        </>
      ) : (
        <div>
          <strong className="block font-semibold text-[#181611]">The server is not answering</strong>
          Check your internet connection, then{' '}
          <button
            type="button"
            className="cursor-pointer font-semibold text-[#8a641b] underline"
            onClick={() => window.location.reload()}
          >
            try again
          </button>
          .
        </div>
      )}
    </div>
  )
}
