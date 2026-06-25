from pydantic import BaseModel
from typing import Optional


class TextOverlayFrame(BaseModel):
    t: float       # seconds relative to slot start
    x: int
    y: int
    width: int
    height: int


class TextOverlay(BaseModel):
    content: str
    x: int         # average x across all detected frames (used as fallback)
    y: int
    width: int
    height: int
    font_style: str = "default"   # bold_caps | bold_modern | thin_modern | handwritten | serif | default
    color: str = "white"
    confidence: float = 1.0
    time_start: float = 0.0
    time_end: float = 9999.0
    frames: list[TextOverlayFrame] = []  # per-frame exact position data


class Slot(BaseModel):
    id: int
    start: float
    end: float
    duration: float
    beat_aligned: bool
    energy_level: str
    subject_position: str
    hook_type: str
    suggested_media: str
    description: str
    text_overlays: list[TextOverlay] = []


class AnalysisResponse(BaseModel):
    template_id: str
    total_duration: float
    aspect_ratio: str
    bpm: Optional[float]
    slot_count: int
    slots: list[Slot]
    audio_path: Optional[str] = None


class FilledSlot(BaseModel):
    id: int
    duration: float
    user_media_path: str
    trim_start: float = 0.0
    text_overlays: list[TextOverlay] = []


class RenderRequest(BaseModel):
    template_id: str
    slots: list[FilledSlot]
    original_audio_path: Optional[str] = None
    remove_music: bool = False


class RenderResponse(BaseModel):
    render_id: str
    status: str
    local_path: Optional[str]
    duration: Optional[float]
    file_size_mb: Optional[float]
    error: Optional[str] = None