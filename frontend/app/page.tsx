"use client"
import { useState } from "react"
import UploadZone from "@/components/UploadZone"
import SlotCard from "@/components/SlotCard"
import RenderBar from "@/components/RenderBar"
import { analyzeReel, renderVideo, AnalysisResponse } from "@/lib/api"

type AppState = "upload" | "slots" | "done"

interface SlotMedia {
  file: File
  mediaPath: string
}

export default function Home() {
  const [state, setState] = useState<AppState>("upload")
  const [analyzing, setAnalyzing] = useState(false)
  const [rendering, setRendering] = useState(false)
  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null)
  const [slotMedia, setSlotMedia] = useState<Record<number, SlotMedia>>({})
  const [uploadingSlot, setUploadingSlot] = useState<number | null>(null)
  const [removeMusic, setRemoveMusic] = useState(false)
  const [downloadUrl, setDownloadUrl] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function handleReelUpload(file: File) {
    setAnalyzing(true)
    setError(null)
    try {
      const result = await analyzeReel(file)
      setAnalysis(result)
      setState("slots")
    } catch (e: any) {
      setError(e.message || "Analysis failed")
    } finally {
      setAnalyzing(false)
    }
  }

  function handleMediaSelected(slotId: number, file: File, mediaPath: string) {
    setSlotMedia(prev => ({ ...prev, [slotId]: { file, mediaPath } }))
    setUploadingSlot(null)
  }

  async function handleRender() {
    if (!analysis) return
    setRendering(true)
    setError(null)
    try {
      const blob = await renderVideo({
        template_id: analysis.template_id,
        slots: analysis.slots.map(slot => ({
          id: slot.id,
          duration: slot.duration,
          user_media_path: slotMedia[slot.id].mediaPath,
          trim_start: 0.0,
          text_overlays: slot.text_overlays,
        })),
        original_audio_path: analysis.audio_path,
        remove_music: removeMusic,
      })

      // Create a download URL from the returned blob
      const url = URL.createObjectURL(blob)
      setDownloadUrl(url)
      setState("done")
    } catch (e: any) {
      setError(e.message || "Render failed")
    } finally {
      setRendering(false)
    }
  }

  function handleReset() {
    setState("upload")
    setAnalysis(null)
    setSlotMedia({})
    setDownloadUrl(null)
    setError(null)
    setRemoveMusic(false)
  }

  const filledCount = Object.keys(slotMedia).length
  const totalCount = analysis?.slot_count ?? 0

  // ── Upload screen ──────────────────────────────────────────────────────────
  if (state === "upload") {
    return (
      <>
        <UploadZone onFile={handleReelUpload} loading={analyzing} />
        {error && (
          <div className="fixed bottom-8 left-1/2 -translate-x-1/2 bg-red-500/10 border border-red-500/30 text-red-400 font-mono text-xs px-4 py-3 rounded-lg">
            {error}
          </div>
        )}
      </>
    )
  }

  // ── Done screen ────────────────────────────────────────────────────────────
  if (state === "done" && downloadUrl) {
    return (
      <div className="flex flex-col items-center justify-center min-h-screen gap-8 px-6 animate-fade-in">
        <div className="text-center">
          <p className="font-mono text-dim text-xs tracking-widest uppercase mb-3">
            Render complete
          </p>
          <h2 className="text-5xl font-black tracking-tight text-text">
            DONE<span className="text-amber">.</span>
          </h2>
        </div>

        {/* Video preview */}
        <div className="w-full max-w-xs rounded-2xl overflow-hidden border border-border bg-surface">
          <video
            src={downloadUrl}
            controls
            playsInline
            className="w-full aspect-[9/16] object-cover"
          />
        </div>

        <div className="flex flex-col gap-3 w-full max-w-xs">
          <a
            href={downloadUrl}
            download="reel.mp4"
            className="flex items-center justify-center gap-2 w-full py-3 bg-amber text-bg rounded-xl font-mono text-sm font-medium hover:bg-amber/90 transition-colors active:scale-95"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none"
              stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
              <polyline points="7 10 12 15 17 10"/>
              <line x1="12" y1="15" x2="12" y2="3"/>
            </svg>
            download reel
          </a>
          <button
              onClick={() => setState("slots")}
              className="w-full py-3 border border-amber/40 text-amber rounded-xl font-mono text-sm hover:border-amber hover:bg-amber/5 transition-colors"
            >
              re-fill slots
            </button>
            <button
              onClick={handleReset}
              className="w-full py-3 border border-border text-dim rounded-xl font-mono text-sm hover:border-muted hover:text-text transition-colors"
            >
              start over
            </button>
        </div>
      </div>
    )
  }

  // ── Slots screen ───────────────────────────────────────────────────────────
  return (
    <div className="min-h-screen pb-28">
      {/* Header */}
      <div className="sticky top-0 z-40 bg-bg/95 backdrop-blur-sm border-b border-border px-6 py-4">
        <div className="max-w-3xl mx-auto flex items-center justify-between">
          <div>
            <h1 className="font-black text-lg tracking-tight">
              REEL<span className="text-amber">.</span>
            </h1>
          </div>
          <div className="flex items-center gap-4 font-mono text-xs text-dim">
            {analysis?.bpm && (
              <span>{analysis.bpm} <span className="text-muted">bpm</span></span>
            )}
            <span>{analysis?.total_duration.toFixed(1)}<span className="text-muted">s</span></span>
            <span>{analysis?.aspect_ratio}</span>
            <button
              onClick={handleReset}
              className="text-muted hover:text-dim transition-colors"
            >
              ← new reel
            </button>
          </div>
        </div>
      </div>

      {/* Slots */}
      <div className="max-w-3xl mx-auto px-6 py-8">
        <div className="flex items-baseline justify-between mb-6">
          <p className="font-mono text-xs text-dim uppercase tracking-widest">
            {totalCount} slots detected
          </p>
          <p className="font-mono text-xs text-muted">
            tap a slot to add your media
          </p>
        </div>

        <div className="grid gap-3">
          {analysis?.slots.map((slot, i) => (
            <SlotCard
              key={slot.id}
              slot={slot}
              index={i}
              onMediaSelected={handleMediaSelected}
              mediaPath={slotMedia[slot.id]?.mediaPath ?? null}
              uploading={uploadingSlot === slot.id}
            />
          ))}
        </div>

        {error && (
          <div className="mt-6 bg-red-500/10 border border-red-500/30 text-red-400 font-mono text-xs px-4 py-3 rounded-lg">
            {error}
          </div>
        )}
      </div>

      <RenderBar
        filledCount={filledCount}
        totalCount={totalCount}
        removeMusic={removeMusic}
        onToggleMusic={() => setRemoveMusic(p => !p)}
        onRender={handleRender}
        rendering={rendering}
      />
    </div>
  )
}