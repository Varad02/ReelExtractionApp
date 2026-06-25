import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import glob
import shutil
import uuid
import json
import base64
import subprocess
import time
from dataclasses import dataclass
from math import gcd
from openai import OpenAI
from dotenv import load_dotenv
from scenedetect import detect, ContentDetector
from models import Slot, AnalysisResponse, TextOverlay, TextOverlayFrame

_ocr_reader = None

def get_ocr_reader():
    global _ocr_reader
    if _ocr_reader is None:
        import easyocr
        print("[ocr] Loading EasyOCR model (first run may take a moment)...")
        _ocr_reader = easyocr.Reader(['en'], gpu=False)
    return _ocr_reader

load_dotenv()

TEMP_DIR = os.getenv("TEMP_DIR", "./temp")
SCENE_THRESHOLD = float(os.getenv("SCENE_THRESHOLD", "27.0"))

client = OpenAI(
    base_url="https://tritonai-api.ucsd.edu/v1",
    api_key=os.environ["TRITON_API_KEY"],
)

# ── 1. Video metadata ─────────────────────────────────────────────────────────

@dataclass
class VideoInfo:
    duration: float
    width: int
    height: int
    fps: float

    @property
    def aspect_ratio(self) -> str:
        g = gcd(self.width, self.height)
        return f"{self.width // g}:{self.height // g}"

    @classmethod
    def from_file(cls, video_path: str) -> "VideoInfo":
        cmd = [
            "ffprobe", "-v", "quiet",
            "-show_entries", "format=duration:stream=width,height,r_frame_rate",
            "-select_streams", "v:0",
            "-of", "json",
            video_path,
        ]
        data = json.loads(subprocess.run(cmd, capture_output=True, text=True).stdout)
        stream = data.get("streams", [{}])[0]
        num, den = stream.get("r_frame_rate", "30/1").split("/")
        info = cls(
            duration=float(data["format"]["duration"]),
            width=stream.get("width", 1080),
            height=stream.get("height", 1920),
            fps=round(float(num) / float(den), 2),
        )
        print(f"[video] {info.duration:.2f}s  {info.width}x{info.height}  {info.fps}fps  ({info.aspect_ratio})")
        return info


# ── 2. Cut detection ──────────────────────────────────────────────────────────

def detect_cuts(video_path: str) -> list[float]:
    print(f"[cuts] Running PySceneDetect (threshold={SCENE_THRESHOLD})...")
    t = time.time()
    scenes = detect(video_path, ContentDetector(threshold=SCENE_THRESHOLD))
    cuts = [0.0]
    for start_tc, _ in scenes:
        t_cut = round(start_tc.get_seconds(), 3)
        if t_cut > 0.0:
            cuts.append(t_cut)
    cuts = sorted(set(cuts))
    print(f"[cuts] Found {len(cuts)} cuts in {time.time() - t:.1f}s: {cuts}")
    return cuts


# ── 3. Keyframe extraction ────────────────────────────────────────────────────

def extract_keyframes(video_path: str, cuts: list[float], duration: float) -> list[str]:
    print(f"[keyframes] Extracting {len(cuts)} keyframes...")
    t = time.time()
    frame_paths = []
    os.makedirs(TEMP_DIR, exist_ok=True)

    for i, start in enumerate(cuts):
        end = cuts[i + 1] if i + 1 < len(cuts) else duration
        midpoint = start + (end - start) / 2
        out_path = os.path.join(TEMP_DIR, f"frame_{i:03d}.jpg")
        cmd = ["ffmpeg", "-y", "-ss", str(midpoint), "-i", video_path, "-frames:v", "1", "-q:v", "2", out_path]
        subprocess.run(cmd, capture_output=True)
        if os.path.exists(out_path):
            frame_paths.append(out_path)
            print(f"[keyframes] Frame {i + 1}/{len(cuts)} at {midpoint:.2f}s -> {out_path}")
        else:
            print(f"[keyframes] WARNING: Frame {i + 1} failed at {midpoint:.2f}s")

    print(f"[keyframes] Done in {time.time() - t:.1f}s, got {len(frame_paths)} frames")
    return frame_paths


# ── 3. OCR text extraction ────────────────────────────────────────────────────

# Minimum text box height as a fraction of frame height.
# Filters out small watermarks (song names, usernames, platform labels).
_MIN_HEIGHT_FRAC = 0.03

# Upper-right corner zone where platform watermarks always live.
# Any detection whose centre falls here is discarded.
_WATERMARK_X_FRAC = 0.50   # right half
_WATERMARK_Y_FRAC = 0.25   # top quarter

# Minimum OCR confidence (0-1). Faint/semi-transparent text scores lower.
_MIN_CONFIDENCE = 0.55

# Output canvas dimensions (matches prepare_clip scale target)
_OUT_W, _OUT_H = 1080, 1920


def _to_output_coords(x, y, w, h, src_w, src_h):
    """Scale OCR pixel coords (source frame space) → output canvas space."""
    scale = min(_OUT_W / src_w, _OUT_H / src_h)
    pad_x = (_OUT_W - src_w * scale) / 2
    pad_y = (_OUT_H - src_h * scale) / 2
    return (
        round(x * scale + pad_x),
        round(y * scale + pad_y),
        round(w * scale),
        round(h * scale),
    )


def _ocr_frame(frame_path: str, src_w: int, src_h: int) -> list[dict]:
    reader = get_ocr_reader()
    results = reader.readtext(frame_path, detail=1, paragraph=False)
    min_h_px = src_h * _MIN_HEIGHT_FRAC
    overlays = []
    for (bbox, text, conf) in results:
        if conf < _MIN_CONFIDENCE or not text.strip():
            continue
        xs = [p[0] for p in bbox]
        ys = [p[1] for p in bbox]
        x, y = int(min(xs)), int(min(ys))
        w, h = int(max(xs) - min(xs)), int(max(ys) - min(ys))

        # Drop boxes that are too short (watermarks, subtitles, small labels)
        if h < min_h_px:
            continue

        # Drop detections centred in the upper-right watermark corner
        cx, cy = x + w / 2, y + h / 2
        if cx > src_w * _WATERMARK_X_FRAC and cy < src_h * _WATERMARK_Y_FRAC:
            continue

        ox, oy, ow, oh = _to_output_coords(x, y, w, h, src_w, src_h)
        overlays.append({"content": text.strip(), "x": ox, "y": oy, "width": ow, "height": oh, "confidence": round(conf, 3)})
    return overlays


def _boxes_overlap(a: dict, b: dict, threshold: float = 0.4) -> bool:
    ax1, ay1, ax2, ay2 = a["x"], a["y"], a["x"] + a["width"], a["y"] + a["height"]
    bx1, by1, bx2, by2 = b["x"], b["y"], b["x"] + b["width"], b["y"] + b["height"]
    ix = max(0, min(ax2, bx2) - max(ax1, bx1))
    iy = max(0, min(ay2, by2) - max(ay1, by1))
    inter = ix * iy
    union = a["width"] * a["height"] + b["width"] * b["height"] - inter
    return (inter / union) > threshold if union > 0 else False


def _deduplicate_overlays(candidates: list[dict], total_frames: int = 1, fps: float = 30.0) -> list[dict]:
    frame_dur = 1.0 / fps
    min_occ = max(2, total_frames // 10) if total_frames > 10 else 2

    # Pass 1: group by spatial overlap (IoU > 0.4 with ANY existing group member).
    # Position-first grouping prevents OCR spelling variations from creating
    # duplicate overlays. Comparing against any member (not just group[0]) handles
    # gradual positional drift across frames.
    groups: list[list[dict]] = []
    for c in sorted(candidates, key=lambda x: -x["confidence"]):
        if len(c.get("content", "").strip()) < 2:
            continue
        matched = False
        for group in groups:
            if any(_boxes_overlap(c, d, threshold=0.4) for d in group):
                group.append(c)
                matched = True
                break
        if not matched:
            groups.append([c])

    # Pass 2: merge groups with the same canonical content (highest-confidence
    # reading, lowercased). Catches animated text that drifted far enough that
    # pass 1 split it into separate spatial groups.
    while True:
        merged_any = False
        out: list[list[dict]] = []
        canon_cache: list[str] = []
        for g in groups:
            canon = max(g, key=lambda d: d["confidence"])["content"].lower()
            placed = False
            for i, og in enumerate(out):
                if canon_cache[i] == canon:
                    og.extend(g)
                    placed = True
                    merged_any = True
                    break
            if not placed:
                out.append(g)
                canon_cache.append(canon)
        groups = out
        if not merged_any:
            break

    result = []
    for group in groups:
        if len(group) < min_occ:
            continue
        best = max(group, key=lambda d: d["confidence"])
        ordered = sorted(group, key=lambda d: d.get("time", 0.0))
        times = [d.get("time", 0.0) for d in ordered]
        frames = [
            {"t": d.get("time", 0.0), "x": d["x"], "y": d["y"], "width": d["width"], "height": d["height"]}
            for d in ordered
        ]
        result.append({
            "content": best["content"],
            "x": round(sum(d["x"] for d in group) / len(group)),
            "y": round(sum(d["y"] for d in group) / len(group)),
            "width": round(sum(d["width"] for d in group) / len(group)),
            "height": round(sum(d["height"] for d in group) / len(group)),
            "confidence": best["confidence"],
            "time_start": round(min(times), 3),
            "time_end": round(max(times) + frame_dur, 3),
            "frames": frames,
        })

    # Spatial dedup: if two distinct text overlays still occupy the same region
    # after both passes (e.g., different punctuation), keep the longer string.
    result.sort(key=lambda r: -len(r["content"]))
    final: list[dict] = []
    for r in result:
        if not any(_boxes_overlap(r, f, threshold=0.5) for f in final):
            final.append(r)
    return final


def extract_text_overlays_for_slots(
    video_path: str,
    cuts: list[float],
    info: VideoInfo,
) -> list[list[dict]]:
    print(f"[ocr] Extracting text overlays across {len(cuts)} slots at {info.fps}fps (src {info.width}x{info.height})...")
    t = time.time()
    slot_overlays: list[list[dict]] = []

    for i, start in enumerate(cuts):
        end = cuts[i + 1] if i + 1 < len(cuts) else info.duration
        slot_dir = os.path.join(TEMP_DIR, f"ocr_slot_{i:03d}")
        os.makedirs(slot_dir, exist_ok=True)

        cmd = [
            "ffmpeg", "-y",
            "-ss", str(start),
            "-t", str(end - start),
            "-i", video_path,
            "-vf", f"fps={info.fps}",
            "-q:v", "2",
            os.path.join(slot_dir, "f%04d.jpg"),
        ]
        subprocess.run(cmd, capture_output=True)
        frames = sorted(glob.glob(os.path.join(slot_dir, "f*.jpg")))

        candidates: list[dict] = []
        for frame_idx, frame_path in enumerate(frames):
            ts_rel = round(frame_idx / info.fps, 3)
            for det in _ocr_frame(frame_path, info.width, info.height):
                det["time"] = ts_rel
                candidates.append(det)

        shutil.rmtree(slot_dir, ignore_errors=True)

        deduped = _deduplicate_overlays(candidates, total_frames=len(frames), fps=info.fps)
        slot_overlays.append(deduped)
        print(f"[ocr] Slot {i + 1}/{len(cuts)}: {len(frames)} frames -> {len(deduped)} overlay(s)")

    print(f"[ocr] Done in {time.time() - t:.1f}s")
    return slot_overlays


# ── 4. Beat detection ─────────────────────────────────────────────────────────

def extract_audio(video_path: str) -> str:
    print("[audio] Extracting audio track...")
    audio_path = os.path.join(TEMP_DIR, "audio.wav")
    cmd = ["ffmpeg", "-y", "-i", video_path, "-vn", "-acodec", "pcm_s16le", "-ar", "22050", "-ac", "1", audio_path]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode == 0:
        print(f"[audio] Extracted to {audio_path}")
    else:
        print(f"[audio] WARNING: Audio extraction failed")
    return audio_path


def detect_beats(audio_path: str) -> tuple[float, list[float]]:
    print("[beats] Skipping beat detection (disabled)")
    return None, []


def is_beat_aligned(cut_time: float, beat_times: list[float], tolerance: float = 0.08) -> bool:
    return any(abs(cut_time - beat) <= tolerance for beat in beat_times)


# ── 4. Vision model - slot analysis ──────────────────────────────────────────

def analyze_frames_with_model(frame_paths: list[str], cuts: list[float], duration: float) -> list[dict]:
    print(f"[model] Sending {len(frame_paths)} frames to Triton API...")
    t = time.time()
    content = []

    for i, path in enumerate(frame_paths):
        with open(path, "rb") as f:
            img_data = base64.standard_b64encode(f.read()).decode("utf-8")
        end = cuts[i + 1] if i + 1 < len(cuts) else duration
        slot_duration = round(end - cuts[i], 3)
        content.append({"type": "text", "text": f"Frame {i + 1} (slot {i + 1}, duration: {slot_duration}s):"})
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_data}"}})

    content.append({
        "type": "text",
        "text": f"""Analyze these {len(frame_paths)} video keyframes. Return ONLY valid JSON, no markdown.

{{
  "slots": [
    {{
      "slot_number": 1,
      "energy_level": "high",
      "subject_position": "center",
      "hook_type": "visual",
      "suggested_media": "video",
      "description": "Fast hook shot, face centered and high energy",
      "text_styles": [
        {{
          "content_hint": "POV:",
          "font_style": "bold_caps",
          "color": "white"
        }}
      ]
    }}
  ]
}}

Rules:
- Return exactly {len(frame_paths)} slot objects in order
- energy_level: low | medium | high
- subject_position: left | center | right
- hook_type: text | visual | motion | none
- suggested_media: photo | video | either
- description: under 12 words, practical guidance for what media works here
- text_styles: for each visible text element, classify font_style as one of:
    bold_caps (heavy geometric, all-caps display),
    bold_modern (bold but mixed-case, clean sans),
    thin_modern (light weight, minimal, clean),
    handwritten (cursive, script, calligraphic),
    serif (ornate, decorative display),
    default (anything else / uncertain);
  color as the dominant text color (white | black | yellow | red | other)
- If no text is visible in a frame, set text_styles to []
"""
    })

    print(f"[model] Request built, waiting for response...")
    response = client.chat.completions.create(
        model="api-gpt-oss-120b",
        max_tokens=2000,
        messages=[
            {"role": "system", "content": "You are a video structure analyzer. Respond with valid JSON only."},
            {"role": "user", "content": content}
        ]
    )

    raw = response.choices[0].message.content.strip()
    print(f"[model] Response received in {time.time() - t:.1f}s")
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    slots = json.loads(raw.strip()).get("slots", [])
    print(f"[model] Parsed {len(slots)} slots")
    return slots


# ── 6. Merge OCR positions with model styles ──────────────────────────────────

def _merge_text_overlays(ocr_overlays: list[dict], style_hints: list[dict]) -> list[TextOverlay]:
    result = []
    for ocr in ocr_overlays:
        # Find best matching style hint by content substring match
        style = next(
            (s for s in style_hints if s.get("content_hint", "").lower() in ocr["content"].lower()
             or ocr["content"].lower() in s.get("content_hint", "").lower()),
            {}
        )
        result.append(TextOverlay(
            content=ocr["content"],
            x=ocr["x"],
            y=ocr["y"],
            width=ocr["width"],
            height=ocr["height"],
            font_style=style.get("font_style", "default"),
            color=style.get("color", "white"),
            confidence=ocr["confidence"],
            time_start=ocr.get("time_start", 0.0),
            time_end=ocr.get("time_end", 9999.0),
            frames=[TextOverlayFrame(**f) for f in ocr.get("frames", [])],
        ))
    return result


# ── 7. Main ───────────────────────────────────────────────────────────────────

def analyze_video(video_path: str) -> AnalysisResponse:
    total_start = time.time()
    print(f"\n[analyze] Starting analysis of {video_path}")
    template_id = str(uuid.uuid4())

    info = VideoInfo.from_file(video_path)
    cuts = detect_cuts(video_path)
    audio_path = extract_audio(video_path)
    bpm, beat_times = detect_beats(audio_path)
    frame_paths = extract_keyframes(video_path, cuts, info.duration)
    model_slots = analyze_frames_with_model(frame_paths, cuts, info.duration)
    slot_ocr = extract_text_overlays_for_slots(video_path, cuts, info)

    slots = []
    for i, cut_start in enumerate(cuts):
        cut_end = cuts[i + 1] if i + 1 < len(cuts) else info.duration
        model_data = model_slots[i] if i < len(model_slots) else {}
        text_overlays = _merge_text_overlays(
            slot_ocr[i] if i < len(slot_ocr) else [],
            model_data.get("text_styles", []),
        )
        slots.append(Slot(
            id=i + 1,
            start=round(cut_start, 3),
            end=round(cut_end, 3),
            duration=round(cut_end - cut_start, 3),
            beat_aligned=is_beat_aligned(cut_start, beat_times),
            energy_level=model_data.get("energy_level", "medium"),
            subject_position=model_data.get("subject_position", "center"),
            hook_type=model_data.get("hook_type", "none"),
            suggested_media=model_data.get("suggested_media", "either"),
            description=model_data.get("description", ""),
            text_overlays=text_overlays,
        ))

    print(f"\n[analyze] Complete in {time.time() - total_start:.1f}s")
    print(f"[analyze] Result: {len(slots)} slots, BPM={bpm}")
    return AnalysisResponse(
        template_id=template_id,
        total_duration=round(info.duration, 3),
        aspect_ratio=info.aspect_ratio,
        bpm=bpm,
        slot_count=len(slots),
        slots=slots,
        audio_path=audio_path if os.path.exists(audio_path) else None
    )