import os
import uuid
import json
import subprocess
from models import RenderRequest, RenderResponse, TextOverlay

TEMP_DIR = os.getenv("TEMP_DIR", "./temp")

FONTS_DIR = os.path.join(os.path.dirname(__file__), "fonts")
_COMBO = "Cantarell,Imperial_Script,Jim_Nightshade,Montserrat_Alternates"
_MA = os.path.join(FONTS_DIR, "Montserrat_Alternates")
_OTHER = os.path.join(FONTS_DIR, _COMBO)

FONT_MAP = {
    # Heavy geometric — Montserrat Alternates ExtraBold
    "bold_caps":   os.path.join(_MA, "MontserratAlternates-ExtraBold.ttf"),
    # Bold but readable — Montserrat Alternates Bold
    "bold_modern": os.path.join(_MA, "MontserratAlternates-Bold.ttf"),
    # Clean minimal — Cantarell Regular
    "thin_modern": os.path.join(_OTHER, "Cantarell", "Cantarell-Regular.ttf"),
    # Elegant cursive — Imperial Script
    "handwritten": os.path.join(_OTHER, "Imperial_Script", "ImperialScript-Regular.ttf"),
    # Ornate display — Jim Nightshade
    "serif":       os.path.join(_OTHER, "Jim_Nightshade", "JimNightshade-Regular.ttf"),
    # Fallback — Montserrat Alternates Regular
    "default":     os.path.join(_MA, "MontserratAlternates-Regular.ttf"),
}


def _escape_drawtext(text: str) -> str:
    return text.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")


_OUTPUT_FPS = 30.0
_FRAME_DUR = 1.0 / _OUTPUT_FPS


def _build_drawtext_filters(overlays: list[TextOverlay]) -> list[str]:
    filters = []
    for ov in overlays:
        font_path = FONT_MAP.get(ov.font_style, FONT_MAP["default"])
        fontfile_arg = f":fontfile={font_path}" if os.path.exists(font_path) else ""
        escaped = _escape_drawtext(ov.content)
        # Stable fontsize from averaged OCR height (avoids per-frame flicker).
        # OCR bbox height ≈ visible glyph height (~72% of em-size), so scale up.
        fontsize = max(16, round(ov.height * 1.2))

        if ov.frames:
            # Per-frame rendering: one drawtext filter per detected frame using the
            # exact position OCR returned for that frame.
            for frame in ov.frames:
                cx = frame.x + frame.width // 2
                cy = frame.y + frame.height // 2
                t0 = round(frame.t, 4)
                t1 = round(frame.t + _FRAME_DUR, 4)
                enable = f":enable='between(t,{t0},{t1})'"
                filters.append(
                    f"drawtext=text='{escaped}'"
                    f":x={cx}-(tw/2):y={cy}-(th/2)"
                    f":fontsize={fontsize}:fontcolor={ov.color}"
                    f":shadowx=2:shadowy=2:shadowcolor=black@0.7{fontfile_arg}"
                    f"{enable}"
                )
        else:
            # Fallback for overlays without per-frame data
            cx = ov.x + ov.width // 2
            cy = ov.y + ov.height // 2
            enable = f":enable='between(t,{ov.time_start},{ov.time_end})'"
            filters.append(
                f"drawtext=text='{escaped}'"
                f":x={cx}-(tw/2):y={cy}-(th/2)"
                f":fontsize={fontsize}:fontcolor={ov.color}"
                f":shadowx=2:shadowy=2:shadowcolor=black@0.7{fontfile_arg}"
                f"{enable}"
            )
    return filters


# ── 1. Prepare each slot clip ─────────────────────────────────────────────────

def prepare_clip(slot, index: int) -> str:
    out_path = os.path.join(TEMP_DIR, f"clip_{index:03d}.mp4")
    ext = os.path.splitext(slot.user_media_path)[1].lower()
    is_photo = ext in [".jpg", ".jpeg", ".png", ".webp"]

    base_vf = "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2"
    text_filters = _build_drawtext_filters(slot.text_overlays)
    vf = ",".join([base_vf] + text_filters)

    if is_photo:
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1",
            "-i", slot.user_media_path,
            "-c:v", "libx264",
            "-t", str(slot.duration),
            "-pix_fmt", "yuv420p",
            "-vf", vf,
            "-r", "30",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-shortest",
            out_path
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-ss", str(slot.trim_start),
            "-i", slot.user_media_path,
            "-t", str(slot.duration),
            "-c:v", "libx264",
            "-c:a", "aac",
            "-pix_fmt", "yuv420p",
            "-vf", vf,
            "-r", "30",
            out_path
        ]

    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"prepare_clip failed for slot {index + 1}: {result.stderr.decode()}")
    return out_path


# ── 2. Concatenate clips (video only) ────────────────────────────────────────

def concatenate_clips(clip_paths: list[str], output_path: str):
    list_path = os.path.join(TEMP_DIR, "concat_list.txt")
    with open(list_path, "w") as f:
        for path in clip_paths:
            f.write(f"file '{os.path.abspath(path)}'\n")

    cmd = [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", list_path,
        "-c:v", "libx264",
        "-an",              # no audio yet, we mix it in the next step
        "-pix_fmt", "yuv420p",
        output_path
    ]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"concatenate_clips failed: {result.stderr.decode()}")


# ── 3. Mix audio from original reel onto the video ───────────────────────────

def mix_audio(video_path: str, audio_path: str, output_path: str, duration: float):
    """
    Take the original reel's extracted audio and lay it over the new video.
    Trims or loops the audio to match video duration.
    """
    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-i", audio_path,
        "-map", "0:v",
        "-map", "1:a",
        "-c:v", "copy",
        "-c:a", "aac",
        "-t", str(duration),
        "-shortest",
        output_path
    ]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"mix_audio failed: {result.stderr.decode()}")


# ── 4. Main render function ───────────────────────────────────────────────────

def render_video(request: RenderRequest) -> RenderResponse:
    render_id = str(uuid.uuid4())
    os.makedirs(TEMP_DIR, exist_ok=True)

    try:
        # Step 1: Prepare each slot as a trimmed clip
        clip_paths = []
        for i, slot in enumerate(request.slots):
            clip_path = prepare_clip(slot, i)
            clip_paths.append(clip_path)

        # Step 2: Concatenate all clips (video only)
        concat_path = os.path.join(TEMP_DIR, f"{render_id}_concat.mp4")
        concatenate_clips(clip_paths, concat_path)

        # Step 3: Mix audio
        final_path = os.path.join(TEMP_DIR, f"{render_id}_final.mp4")
        total_duration = sum(s.duration for s in request.slots)

        if request.remove_music or not request.original_audio_path:
            # No audio - just copy the silent concat
            subprocess.run(
                ["ffmpeg", "-y", "-i", concat_path, "-c", "copy", final_path],
                capture_output=True, check=True
            )
        else:
            mix_audio(concat_path, request.original_audio_path, final_path, total_duration)

        # Step 4: Get file info
        file_size_mb = round(os.path.getsize(final_path) / (1024 * 1024), 2)
        probe = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "json", final_path],
            capture_output=True, text=True
        )
        duration = float(json.loads(probe.stdout)["format"]["duration"])

        # Step 5: Cleanup intermediates
        for path in clip_paths + [concat_path]:
            if os.path.exists(path):
                os.remove(path)

        return RenderResponse(
            render_id=render_id,
            status="complete",
            local_path=final_path,
            duration=round(duration, 2),
            file_size_mb=file_size_mb
        )

    except Exception as e:
        return RenderResponse(
            render_id=render_id,
            status="failed",
            local_path=None,
            duration=None,
            file_size_mb=None,
            error=str(e)
        )