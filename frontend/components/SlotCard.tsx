"use client"
import { useRef, useState } from "react"
import { Slot } from "@/lib/api"

interface Props {
  slot: Slot
  index: number
  onMediaSelected: (slotId: number, file: File, mediaPath: string) => void
  mediaPath: string | null
  uploading: boolean
}

const ENERGY_COLOR = {
  high:   "text-amber border-amber/30 bg-amber/5",
  medium: "text-blue-400 border-blue-400/30 bg-blue-400/5",
  low:    "text-dim border-muted bg-surface",
}

const HOOK_LABEL = {
  text:   "TXT",
  visual: "VIS",
  motion: "MOT",
  none:   "---",
}

export default function SlotCard({ slot, index, onMediaSelected, mediaPath, uploading }: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [previewIsVideo, setPreviewIsVideo] = useState(false)
  const filled = !!mediaPath

  async function handleFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return

    // Show local preview immediately
    const url = URL.createObjectURL(file)
    setPreview(url)
    setPreviewIsVideo(file.type.startsWith("video/"))

    // Upload to backend
    const form = new FormData()
    form.append("file", file)
    const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/upload-media`, {
      method: "POST",
      body: form,
    })
    const data = await res.json()
    onMediaSelected(slot.id, file, data.media_path)
  }

  return (
    <div
      className={`
        relative rounded-xl border transition-all duration-300 overflow-hidden
        animate-slide-up
        ${filled
          ? "border-amber/40 bg-surface animate-pulse-amber"
          : "border-border bg-surface hover:border-muted"
        }
      `}
      style={{ animationDelay: `${index * 60}ms` }}
    >
      {/* Top bar */}
      <div className="flex items-center justify-between px-4 pt-4 pb-3 border-b border-border">
        <div className="flex items-center gap-3">
          <span className="font-mono text-xs text-muted">
            {String(index + 1).padStart(2, "0")}
          </span>
          <span className="font-mono text-xs text-amber tracking-widest">
            {slot.duration.toFixed(2)}s
          </span>
          {slot.beat_aligned && (
            <span className="font-mono text-xs text-dim">♩ beat</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <span className={`
            font-mono text-xs px-2 py-0.5 rounded-md border
            ${ENERGY_COLOR[slot.energy_level]}
          `}>
            {slot.energy_level}
          </span>
          <span className="font-mono text-xs text-muted border border-border px-2 py-0.5 rounded-md">
            {HOOK_LABEL[slot.hook_type]}
          </span>
        </div>
      </div>

      {/* Content */}
      <div className="flex gap-4 p-4">
        {/* Media preview / picker */}
        <button
          onClick={() => inputRef.current?.click()}
          disabled={uploading}
          className={`
            relative w-24 h-24 rounded-lg border-2 border-dashed flex-shrink-0
            flex items-center justify-center overflow-hidden
            transition-all duration-200
            ${filled
              ? "border-amber/50"
              : "border-muted hover:border-dim cursor-pointer"
            }
            ${uploading ? "opacity-50 cursor-wait" : ""}
          `}
        >
          {uploading && (
            <div className="absolute inset-0 bg-bg/80 flex items-center justify-center z-10">
              <div className="spinner" />
            </div>
          )}
          {preview ? (
            previewIsVideo ? (
              <video
                src={preview}
                className="w-full h-full object-cover"
                muted
                playsInline
              />
            ) : (
              <img src={preview} alt="" className="w-full h-full object-cover" />
            )
          ) : (
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none"
              stroke="#3a3a3a" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
              <line x1="12" y1="5" x2="12" y2="19"/>
              <line x1="5" y1="12" x2="19" y2="12"/>
            </svg>
          )}
        </button>

        {/* Description */}
        <div className="flex flex-col justify-between flex-1 min-w-0">
          <p className="text-sm text-text leading-relaxed">
            {slot.description}
          </p>
          <div className="flex items-center gap-3 mt-2">
            <span className="font-mono text-xs text-muted">
              {slot.suggested_media === "photo" ? "photo" :
               slot.suggested_media === "video" ? "video" : "photo or video"}
            </span>
            <span className="font-mono text-xs text-muted">
              {slot.subject_position}
            </span>
          </div>
          {slot.text_overlays.length > 0 && (
            <div className="flex flex-wrap gap-1 mt-2">
              {slot.text_overlays.map((ov, i) => (
                <span
                  key={i}
                  className="font-mono text-xs px-2 py-0.5 rounded border border-amber/20 text-amber/70 bg-amber/5 truncate max-w-[160px]"
                  title={ov.content}
                >
                  "{ov.content}"
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Timeline bar at bottom */}
      <div className="h-0.5 bg-border">
        {filled && <div className="h-full bg-amber transition-all duration-500 w-full" />}
      </div>

      <input
        ref={inputRef}
        type="file"
        accept="video/mp4,video/mov,video/quicktime,image/jpeg,image/png,image/webp"
        className="hidden"
        onChange={handleFile}
      />
    </div>
  )
}