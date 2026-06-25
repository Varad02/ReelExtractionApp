import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import uuid
import aiofiles
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

from models import RenderRequest, RenderResponse, AnalysisResponse
from analyzer import analyze_video
from renderer import render_video

load_dotenv()

import logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TEMP_DIR = os.getenv("TEMP_DIR", "./temp")
os.makedirs(TEMP_DIR, exist_ok=True)

app = FastAPI(title="Reel Template Extractor API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],        # tighten this when frontend URL is known
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Health check ──────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}


# ── POST /analyze ─────────────────────────────────────────────────────────────

@app.post("/analyze", response_model=AnalysisResponse)
async def analyze(file: UploadFile = File(...)):
    """
    Upload an MP4 reel. Returns a template JSON with slots and text overlays.
    """
    if not file.filename.endswith(".mp4"):
        raise HTTPException(status_code=400, detail="Only .mp4 files are supported.")

    # Save upload to temp
    temp_filename = f"{uuid.uuid4()}.mp4"
    temp_path = os.path.join(TEMP_DIR, temp_filename)

    async with aiofiles.open(temp_path, "wb") as f:
        content = await file.read()
        await f.write(content)

    try:
        result = analyze_video(temp_path)
        return result
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# ── POST /upload-media ────────────────────────────────────────────────────────

@app.post("/upload-media")
async def upload_media(file: UploadFile = File(...)):
    """
    Upload a user's photo or video for a slot.
    Returns the local temp path to be used in the render request.
    """
    allowed = [".mp4", ".mov", ".jpg", ".jpeg", ".png", ".webp"]
    ext = os.path.splitext(file.filename)[1].lower()

    if ext not in allowed:
        raise HTTPException(status_code=400, detail=f"File type {ext} not supported.")

    temp_filename = f"{uuid.uuid4()}{ext}"
    temp_path = os.path.join(TEMP_DIR, temp_filename)

    async with aiofiles.open(temp_path, "wb") as f:
        content = await file.read()
        await f.write(content)

    return {"media_path": temp_path}


# ── POST /render ──────────────────────────────────────────────────────────────

@app.post("/render")
def render(request: RenderRequest):
    """
    Takes the filled template (slots with user media paths) and renders the final MP4.
    Returns the file directly as a download.
    """
    result = render_video(request)
    if result.status == "failed":
        raise HTTPException(status_code=500, detail=result.error)
    return FileResponse(
        path=result.local_path,
        media_type="video/mp4",
        filename=f"render_{result.render_id}.mp4"
    )