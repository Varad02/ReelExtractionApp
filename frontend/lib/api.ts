const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

export interface TextOverlayFrame {
  t: number
  x: number
  y: number
  width: number
  height: number
}

export interface TextOverlay {
  content: string
  x: number
  y: number
  width: number
  height: number
  font_style: "bold_caps" | "bold_modern" | "thin_modern" | "handwritten" | "serif" | "default"
  color: string
  confidence: number
  time_start: number
  time_end: number
  frames: TextOverlayFrame[]
}

export interface Slot {
  id: number
  start: number
  end: number
  duration: number
  beat_aligned: boolean
  energy_level: "low" | "medium" | "high"
  subject_position: "left" | "center" | "right"
  hook_type: "text" | "visual" | "motion" | "none"
  suggested_media: "photo" | "video" | "either"
  description: string
  text_overlays: TextOverlay[]
}

export interface AnalysisResponse {
  template_id: string
  total_duration: number
  aspect_ratio: string
  bpm: number | null
  slot_count: number
  slots: Slot[]
  audio_path: string | null
}

export interface FilledSlot {
  id: number
  duration: number
  user_media_path: string
  trim_start: number
  text_overlays: TextOverlay[]
}

export interface RenderRequest {
  template_id: string
  slots: FilledSlot[]
  original_audio_path: string | null
  remove_music: boolean
}

export async function analyzeReel(file: File): Promise<AnalysisResponse> {
  const form = new FormData()
  form.append("file", file)
  const res = await fetch(`${API}/analyze`, { method: "POST", body: form })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || "Analysis failed")
  }
  return res.json()
}

export async function uploadMedia(file: File): Promise<string> {
  const form = new FormData()
  form.append("file", file)
  const res = await fetch(`${API}/upload-media`, { method: "POST", body: form })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || "Upload failed")
  }
  const data = await res.json()
  return data.media_path
}

export async function renderVideo(request: RenderRequest): Promise<Blob> {
  const res = await fetch(`${API}/render`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || "Render failed")
  }
  return res.blob()
}