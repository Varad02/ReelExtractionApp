"use client"
import { useRef, useState, DragEvent } from "react"

interface Props {
  onFile: (file: File) => void
  loading: boolean
}

export default function UploadZone({ onFile, loading }: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  function handleDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    const file = e.dataTransfer.files[0]
    if (file && file.type === "video/mp4") onFile(file)
  }

  function handleChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (file) onFile(file)
  }

  return (
    <div className="flex flex-col items-center justify-center min-h-screen px-6">
      {/* Header */}
      <div className="mb-16 text-center animate-fade-in">
        <p className="font-mono text-dim text-xs tracking-widest uppercase mb-3">
          Template Extractor
        </p>
        <h1 className="text-6xl font-black tracking-tight leading-none text-text">
          REEL
          <span className="text-amber">.</span>
        </h1>
        <p className="text-dim text-sm mt-4 font-mono">
          Drop any Instagram reel. Get the template.
        </p>
      </div>

      {/* Drop zone */}
      <div
        onClick={() => !loading && inputRef.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`
          relative w-full max-w-lg h-64 rounded-2xl border-2 border-dashed
          flex flex-col items-center justify-center gap-4 cursor-pointer
          transition-all duration-200
          ${dragging
            ? "border-amber bg-amber/5 scale-[1.02]"
            : "border-muted hover:border-dim bg-surface"
          }
          ${loading ? "opacity-50 cursor-not-allowed" : ""}
        `}
      >
        {loading ? (
          <div className="flex flex-col items-center gap-4">
            <div className="spinner" />
            <p className="font-mono text-dim text-sm">Analyzing reel...</p>
            <p className="font-mono text-muted text-xs">
              Detecting cuts, beats and structure
            </p>
          </div>
        ) : (
          <>
            {/* Icon */}
            <div className={`
              w-14 h-14 rounded-xl border border-muted flex items-center justify-center
              transition-colors ${dragging ? "border-amber" : ""}
            `}>
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none"
                stroke={dragging ? "#E8A020" : "#888888"} strokeWidth="1.5"
                strokeLinecap="round" strokeLinejoin="round">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
                <polyline points="17 8 12 3 7 8"/>
                <line x1="12" y1="3" x2="12" y2="15"/>
              </svg>
            </div>
            <div className="text-center">
              <p className="text-text text-sm font-medium">
                Drop your reel here
              </p>
              <p className="text-dim text-xs font-mono mt-1">
                or click to browse — MP4 only
              </p>
            </div>
          </>
        )}

        <input
          ref={inputRef}
          type="file"
          accept="video/mp4"
          className="hidden"
          onChange={handleChange}
        />
      </div>

      <p className="mt-8 text-muted text-xs font-mono animate-fade-in">
        Your video is processed locally and never stored
      </p>
    </div>
  )
}
