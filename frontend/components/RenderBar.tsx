"use client"

interface Props {
  filledCount: number
  totalCount: number
  removeMusic: boolean
  onToggleMusic: () => void
  onRender: () => void
  rendering: boolean
}

export default function RenderBar({
  filledCount, totalCount, removeMusic, onToggleMusic, onRender, rendering
}: Props) {
  const allFilled = filledCount === totalCount
  const progress = totalCount > 0 ? (filledCount / totalCount) * 100 : 0

  return (
    <div className="fixed bottom-0 left-0 right-0 z-50">
      {/* Progress line */}
      <div className="h-px bg-border">
        <div
          className="h-full bg-amber transition-all duration-500"
          style={{ width: `${progress}%` }}
        />
      </div>

      <div className="bg-bg/95 backdrop-blur-sm border-t border-border px-6 py-4">
        <div className="max-w-3xl mx-auto flex items-center justify-between gap-6">

          {/* Slot fill count */}
          <div className="flex items-center gap-3">
            <span className="font-mono text-xs text-dim">
              <span className="text-text">{filledCount}</span>
              <span className="text-muted"> / {totalCount}</span>
              <span className="ml-1">slots filled</span>
            </span>
          </div>

          <div className="flex items-center gap-4">
            {/* Remove music toggle */}
            <button
              onClick={onToggleMusic}
              className={`
                flex items-center gap-2 font-mono text-xs px-3 py-2 rounded-lg
                border transition-all duration-200
                ${removeMusic
                  ? "border-red-500/40 text-red-400 bg-red-500/5"
                  : "border-border text-dim hover:border-muted"
                }
              `}
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none"
                stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                {removeMusic ? (
                  <>
                    <line x1="1" y1="1" x2="23" y2="23"/>
                    <path d="M9 9v3a3 3 0 0 0 5.12 2.12M15 9.34V4a3 3 0 0 0-5.94-.6"/>
                    <path d="M17 16.95A7 7 0 0 1 5 12v-2m14 0v2a7 7 0 0 1-.11 1.23"/>
                    <line x1="12" y1="19" x2="12" y2="23"/>
                    <line x1="8" y1="23" x2="16" y2="23"/>
                  </>
                ) : (
                  <>
                    <path d="M9 18V5l12-2v13"/>
                    <circle cx="6" cy="18" r="3"/>
                    <circle cx="18" cy="16" r="3"/>
                  </>
                )}
              </svg>
              {removeMusic ? "no audio" : "keep audio"}
            </button>

            {/* Render button */}
            <button
              onClick={onRender}
              disabled={!allFilled || rendering}
              className={`
                flex items-center gap-2 px-6 py-2 rounded-lg font-mono text-sm
                font-medium transition-all duration-200
                ${allFilled && !rendering
                  ? "bg-amber text-bg hover:bg-amber/90 active:scale-95"
                  : "bg-muted text-dim cursor-not-allowed"
                }
              `}
            >
              {rendering ? (
                <>
                  <div className="spinner !border-bg/30 !border-t-bg" />
                  rendering...
                </>
              ) : (
                <>
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
                    <polygon points="5 3 19 12 5 21 5 3"/>
                  </svg>
                  render
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
