# DESIGN.md — Reel Template Extractor

## What this project does

A user uploads a short viral MP4 reel. The system reverse-engineers its structure: finds every scene cut, reads every frame of every slot with OCR, calls a vision model to classify energy and font style, and returns a slot-by-slot template. The user fills each slot with their own photo or video, and the backend assembles a new reel with the original audio and matching text overlays rendered frame-accurately.

The GenAI contribution is the entire analysis pipeline: the vision model classifies shot energy, subject position, hook type, and font style from keyframes, and EasyOCR extracts every text element from every frame with spatial and temporal coordinates. Without these two AI components, extracting a reusable template from an arbitrary reel would require manual annotation.

---

## Architecture

```
Browser (Next.js)
    │
    │  POST /analyze (multipart MP4)
    │  POST /upload-media (multipart photo/video)
    │  POST /render (JSON)
    ▼
FastAPI Backend
    ├── analyzer.py   ← GenAI lives here
    │       ├── PySceneDetect → cut list
    │       ├── ffmpeg frame extraction (every frame, native fps)
    │       ├── EasyOCR (per-frame, per-slot)
    │       ├── Vision model API (Triton / OpenAI-compatible)
    │       └── Merge → AnalysisResponse
    └── renderer.py   ← ffmpeg pipeline
            ├── prepare_clip() per slot
            ├── concatenate_clips()
            └── mix_audio()
```

### Frontend (Next.js + Tailwind)

Three screens driven by a single state machine in `app/page.tsx`:

| Screen | State | What it shows |
|--------|-------|---------------|
| Upload | `idle` | Drag-and-drop zone for the source reel |
| Slots | `analyzing` / `ready` | One `SlotCard` per detected slot; each card has a file picker |
| Done | `rendering` / `done` | Download button for the rendered MP4 |

All API communication is typed in `lib/api.ts`. No external state library — React `useState` only.

### Backend (FastAPI + Python)

Three endpoints:

| Endpoint | Input | Output |
|----------|-------|--------|
| `POST /analyze` | `.mp4` file | `AnalysisResponse` JSON |
| `POST /upload-media` | photo or video file | `{ media_path }` string |
| `POST /render` | `RenderRequest` JSON | `video/mp4` file download |

Everything is synchronous. The analysis request blocks for 30–90 seconds; the client waits.

---

## Data models

```
AnalysisResponse
  template_id: str
  total_duration: float
  aspect_ratio: str
  bpm: float | null
  slots: Slot[]

Slot
  id, start, end, duration: float
  beat_aligned: bool
  energy_level: low | medium | high
  subject_position: left | center | right
  hook_type: text | visual | motion | none
  suggested_media: photo | video | either
  description: str
  text_overlays: TextOverlay[]

TextOverlay
  content: str
  x, y, width, height: int     ← average position, output canvas space
  font_style: bold_caps | bold_modern | thin_modern | handwritten | serif | default
  color: str
  confidence: float
  time_start, time_end: float  ← seconds relative to slot start
  frames: TextOverlayFrame[]   ← one entry per detected frame

TextOverlayFrame
  t: float       ← seconds relative to slot start
  x, y, width, height: int   ← exact OCR position for this frame
```

The `frames` list is the key design artifact. Instead of a single static position, every detected frame carries its own coordinates. The renderer emits one `drawtext` ffmpeg filter per frame with a 1/30 s `enable` window, so text follows its exact on-screen position from the original reel.

---

## GenAI components

### 1. EasyOCR — per-frame text extraction

`extract_text_overlays_for_slots()` in `analyzer.py`:

1. ffmpeg dumps every frame of every slot to a temp directory at native fps (no sampling).
2. `_ocr_frame()` runs `reader.readtext()` on each JPEG and filters:
   - confidence < 0.55 → dropped
   - bounding box height < 3% of frame height → dropped (small watermarks)
   - center in upper-right 50%×25% zone → dropped (platform watermarks)
3. Pixel coordinates are transformed from source frame space to the 1080×1920 output canvas using `_to_output_coords()`.

### 2. Deduplication — two-pass grouping

`_deduplicate_overlays()` solves the problem that the same physical text is detected hundreds of times across frames:

**Pass 1 — position-first grouping (IoU > 0.4 with any group member)**
Groups detections that occupy the same screen region. Comparing against any existing group member (not just the first) handles gradual positional drift across frames (e.g., animated text sliding in). Pure position-based grouping also prevents OCR spelling variations from creating duplicate overlays.

**Pass 2 — same-content merge**
After pass 1, groups that represent the same text but drifted far enough spatially to split are reunited by matching their highest-confidence content string (lowercased). This handles text that enters from off-screen.

**Filters applied after grouping:**
- Groups with fewer than `max(2, total_frames // 10)` detections are dropped (single-frame noise).
- Spatial dedup: if two distinct overlays still occupy the same region, only the longer text string is kept.

### 3. Vision model — shot classification

`analyze_frames_with_model()` sends one keyframe per slot (midpoint of each detected scene) to an OpenAI-compatible endpoint (Triton cluster). The prompt requests:
- `energy_level`, `subject_position`, `hook_type`, `suggested_media`, `description` per slot
- `text_styles[]` per slot: content hint + font bucket + color for each visible text element

Font style is then matched to bundled TTF files (Montserrat Alternates, Cantarell, Imperial Script, Jim Nightshade) for use in rendering.

---

## Rendering pipeline

`renderer.py` runs three ffmpeg passes per render request:

**Step 1 — `prepare_clip()` per slot**
```
ffmpeg -ss {trim_start} -i {user_media} -t {duration}
  -vf "scale=1080:1920:force_original_aspect_ratio=decrease,
       pad=1080:1920:(ow-iw)/2:(oh-ih)/2,
       drawtext=...[per frame]"
  -c:v libx264 -r 30
```
Each text overlay generates one `drawtext` filter per detected frame:
```
drawtext=text='...'
  :x={cx}-(tw/2):y={cy}-(th/2)
  :fontsize={ov.height*1.2}
  :fontcolor={color}
  :shadowx=2:shadowy=2:shadowcolor=black@0.7
  :fontfile={path}
  :enable='between(t,{t0},{t1})'
```
Center-based positioning (`cx-(tw/2)`) compensates for ffmpeg anchoring text at the top-left of the full line box rather than the visible glyph box. Fontsize is scaled by 1.2× the OCR bounding-box height to account for cap-height being roughly 72% of em-size.

**Step 2 — `concatenate_clips()`**
ffmpeg concat demuxer merges all slot clips into a single video stream, no audio.

**Step 3 — `mix_audio()`**
The original reel's extracted WAV track is laid over the concatenated video, trimmed to total duration.

---

## Key design decisions

**Why per-frame OCR instead of sampling?**
Sampling 3 frames per slot missed short-duration text (< 0.3 s), produced incorrect time windows, and lost position data for animated overlays. Running OCR on every frame at native fps is slower (30–90 s for a 9-second reel) but produces accurate `time_start`/`time_end` values and per-frame position data that the renderer uses directly.

**Why per-frame `drawtext` filters instead of a single timed filter?**
A single `enable='between(t,start,end)'` at a fixed position fails when text animates or when the OCR bounding box shifts across frames due to video stabilization or encoding artifacts. Per-frame filters reproduce the exact position from the original reel for each output frame.

**Why synchronous API calls?**
The target use case is a local development tool, not a production service. Async job queuing (Celery + Redis) is the natural next step before public deployment but adds significant infrastructure complexity that is out of scope for this deliverable.

**Why no auth/database yet?**
The proposal's first deliverable requires auth + S3 + DB to all be wired together. Rather than ship a broken version of that, the current implementation completes the core AI pipeline end-to-end (upload → analyze → fill → render) with local file storage. Auth and persistence are next.

---

## What the AI model is responsible for vs. what is traditional code

| Component | AI / GenAI | Traditional code |
|-----------|-----------|-----------------|
| Scene cut detection | — | PySceneDetect (signal processing) |
| Text detection | EasyOCR (deep learning) | Confidence/size/zone filters |
| Text grouping and deduplication | — | Two-pass IoU + content merge |
| Font style classification | Vision model | Lookup table → TTF path |
| Shot metadata (energy, hook type) | Vision model | — |
| Coordinate transform | — | Linear scale + pad math |
| Video rendering | — | ffmpeg pipeline |
| Audio extraction and mixing | — | ffmpeg |
