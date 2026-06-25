# Reel Template Extractor

Upload a viral MP4 reel, extract its structure as a reusable template — including every text overlay with frame-accurate timing — fill each slot with your own footage or photos, and render a new reel with the original audio and matching text.

## How it works

1. **Upload** — drop any MP4 reel into the web app
2. **Analyze** — the backend runs four steps in sequence:
   - **Cut detection** — PySceneDetect finds every scene cut
   - **Vision model** — one keyframe per slot is sent to a vision model which returns energy level, subject position, hook type, and text style hints
   - **OCR** — every frame of every slot is extracted at native fps and run through EasyOCR; detections are filtered, deduplicated, and averaged across frames to produce stable positions with frame-accurate `time_start` / `time_end` values
   - **Merge** — OCR positions are matched to vision model style hints (font bucket + color) to produce complete `TextOverlay` objects
3. **Template** — the response includes each slot's timing, metadata, and all text overlays with positions mapped to the 1080×1920 output canvas
4. **Fill** — tap each slot card in the UI and upload your own photo or video clip
5. **Render** — ffmpeg scales each clip to 1080×1920, draws each text overlay only during the frames it was visible in the original (via `enable='between(t,...)'`), concatenates all clips, and mixes in the original reel's audio track

## Project structure

```
ReelExtractionApp/
├── backend/
│   ├── main.py          # FastAPI app — /analyze, /upload-media, /render, /health
│   ├── analyzer.py      # cut detection, per-frame OCR, vision model, overlay merge
│   ├── renderer.py      # ffmpeg pipeline: prepare clips → concat → mix audio
│   ├── models.py        # Pydantic models: Slot, TextOverlay, RenderRequest, …
│   ├── fonts/           # bundled TTF families used for text rendering
│   │   ├── Cantarell/
│   │   ├── Imperial_Script/
│   │   ├── Jim_Nightshade/
│   │   └── Montserrat_Alternates/
│   ├── requirements.txt
│   └── .env             # API keys and config (do not commit)
└── frontend/
    ├── app/
    │   └── page.tsx     # main UI: upload → slots → done screens
    ├── components/
    │   ├── UploadZone.tsx
    │   ├── SlotCard.tsx  # shows slot metadata + detected text as badges
    │   └── RenderBar.tsx
    └── lib/
        └── api.ts       # typed fetch wrappers for /analyze, /upload-media, /render
```

## Prerequisites

- Python 3.10+
- Node.js 18+
- `ffmpeg` and `ffprobe` on your PATH
- A Triton API key (UCSD GPU cluster) or any OpenAI-compatible vision model endpoint

```bash
brew install ffmpeg   # macOS
```

## Backend setup

```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in `backend/`:

```env
TRITON_API_KEY=your_key_here
TEMP_DIR=./temp
SCENE_THRESHOLD=27.0
```

Start the server:

```bash
uvicorn main:app --reload --port 8000
```

The first request that triggers OCR will download the EasyOCR model weights (~200 MB). Subsequent requests use the cached weights.

## Frontend setup

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). The frontend expects the backend at `http://localhost:8000`; override with the `NEXT_PUBLIC_API_URL` environment variable.

## API reference

### `POST /analyze`

Upload an MP4 reel. Returns a template with detected slots and text overlays.

- **Body:** `multipart/form-data`, field `file` (`.mp4` only)
- **Response:** `AnalysisResponse`

```json
{
  "template_id": "uuid",
  "total_duration": 9.2,
  "aspect_ratio": "9:16",
  "bpm": null,
  "slot_count": 4,
  "slots": [
    {
      "id": 1,
      "start": 0.0,
      "end": 2.1,
      "duration": 2.1,
      "beat_aligned": false,
      "energy_level": "high",
      "subject_position": "center",
      "hook_type": "text",
      "suggested_media": "video",
      "description": "Fast hook shot, face centered and high energy",
      "text_overlays": [
        {
          "content": "I hope you",
          "x": 156,
          "y": 874,
          "width": 768,
          "height": 98,
          "font_style": "bold_caps",
          "color": "white",
          "confidence": 0.99,
          "time_start": 0.267,
          "time_end": 1.834
        }
      ]
    }
  ],
  "audio_path": "./temp/audio.wav"
}
```

### `POST /upload-media`

Upload a photo or video clip to fill a slot.

- **Body:** `multipart/form-data`, field `file` (`.mp4`, `.mov`, `.jpg`, `.jpeg`, `.png`, `.webp`)
- **Response:** `{ "media_path": "./temp/uuid.ext" }`

### `POST /render`

Render the final reel from a filled template.

- **Body:** JSON `RenderRequest`

```json
{
  "template_id": "uuid",
  "slots": [
    {
      "id": 1,
      "duration": 2.1,
      "user_media_path": "./temp/uuid.mp4",
      "trim_start": 0.0,
      "text_overlays": [
        {
          "content": "I hope you",
          "x": 156, "y": 874, "width": 768, "height": 98,
          "font_style": "bold_caps",
          "color": "white",
          "confidence": 0.99,
          "time_start": 0.267,
          "time_end": 1.834
        }
      ]
    }
  ],
  "original_audio_path": "./temp/audio.wav",
  "remove_music": false
}
```

- **Response:** `video/mp4` file download

### `GET /health`

Returns `{ "status": "ok" }`.

## Text overlay pipeline

### Detection

EasyOCR runs on every frame of every slot (at the video's native fps). Each detection is filtered by:

| Filter | Value | Purpose |
|---|---|---|
| Confidence | ≥ 0.55 | Drop faint / semi-transparent text |
| Box height | ≥ 3% of frame height | Drop small labels (song names, usernames) |
| Watermark zone | upper-right 50% × 25% | Drop platform watermarks |
| Min occurrences | ≥ 10% of slot frames (min 2) | Drop single-frame noise |
| Content length | ≥ 2 characters | Drop single-char artifacts |

Detections of the same text across multiple frames are grouped by content + IoU overlap, then averaged to produce a stable position and a `[time_start, time_end]` window (seconds relative to slot start). A spatial deduplication pass removes overlapping boxes with different content, keeping only the longer text string.

### Style classification

Font style is classified into five buckets by the vision model:

| Bucket | Font used |
|---|---|
| `bold_caps` | Montserrat Alternates ExtraBold |
| `bold_modern` | Montserrat Alternates Bold |
| `thin_modern` | Cantarell Regular |
| `handwritten` | Imperial Script Regular |
| `serif` | Jim Nightshade Regular |
| `default` | Montserrat Alternates Regular |

### Rendering

Each text overlay is injected as an ffmpeg `drawtext` filter chained after the scale/pad step:

```
scale=1080:1920:force_original_aspect_ratio=decrease,
pad=1080:1920:(ow-iw)/2:(oh-ih)/2,
drawtext=text='...'
       :x=156:y=874
       :fontsize=98:fontcolor=white
       :shadowx=2:shadowy=2:shadowcolor=black@0.7
       :fontfile=fonts/Montserrat_Alternates/MontserratAlternates-ExtraBold.ttf
       :enable='between(t,0.267,1.834)'
```

The `enable` expression makes each text element appear and disappear at exactly the frames it was visible in the source reel.

## Environment variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `TRITON_API_KEY` | Yes | — | API key for the vision model (OpenAI-compatible endpoint) |
| `TEMP_DIR` | No | `./temp` | Directory for intermediate and output files |
| `SCENE_THRESHOLD` | No | `27.0` | PySceneDetect sensitivity — lower detects more cuts |

## Performance notes

- **Analysis time:** 30–90 seconds for a typical 9-second reel — dominated by per-frame OCR (CPU) and the vision model call. EasyOCR weights are loaded lazily on the first request.
- **Render time:** 5–15 seconds depending on clip count and total duration.
- **Cleanup:** Intermediate files (slot clips, concat list, OCR frame directories) are deleted after each successful render. The source upload and final MP4 remain in `TEMP_DIR`.
- **Beat detection:** Librosa-based BPM detection is implemented but currently disabled. The `bpm` field will always be `null` until re-enabled in `analyzer.py`.
