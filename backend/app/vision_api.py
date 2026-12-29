
"""Authorized vision inputs and camera observation integration."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from pathlib import Path

import uuid
import threading

from .vision import Vision


router = APIRouter(prefix="/vision")

vision = Vision()

engine_instance = None
sync_lock = threading.Lock()

UPLOAD = (
    Path(__file__).resolve().parents[1]
    / "uploads"
).resolve()

UPLOAD.mkdir(parents=True, exist_ok=True)


def register_engine(engine):
    global engine_instance
    engine_instance = engine


class Start(BaseModel):
    kind: str
    source: str = ""

    line: float = Field(
        default=0.5,
        gt=0,
        lt=1
    )

    permission: bool = False


def sync_camera():
    """Synchronize observations without circular imports."""

    observation = vision.status()

    if engine_instance is not None:
        with sync_lock:
            engine_instance.update_camera(observation)

    return observation


@router.get("/status")
def status():
    return vision.status()


@router.get("/analysis")
def analysis():
    sync_camera()

    if engine_instance is None:
        raise HTTPException(
            status_code=503,
            detail="Camera analysis engine is not initialized"
        )

    return engine_instance.camera_state()


@router.get("/preview")
def preview():
    frame = vision.preview()

    if frame is None:
        raise HTTPException(
            status_code=404,
            detail="No active camera preview"
        )

    return Response(
        content=frame,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "no-store"
        }
    )


@router.post("/upload")
async def upload(request: Request):
    ext = request.query_params.get(
        "ext", ""
    ).lower()

    if ext not in (
        "mp4",
        "avi",
        "mov",
        "webm"
    ):
        raise HTTPException(
            status_code=400,
            detail="Unsupported extension"
        )

    path = UPLOAD / (
        uuid.uuid4().hex + "." + ext
    )

    size = 0

    try:
        with path.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)

                if size > 100 * 1024 * 1024:
                    raise ValueError(
                        "Upload exceeds 100 MB"
                    )

                f.write(chunk)

        if not size:
            raise ValueError("Empty upload")

    except Exception as exc:
        path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )

    return {
        "id": path.name
    }


@router.post("/start")
def start(c: Start):
    if not c.permission:
        raise HTTPException(
            status_code=400,
            detail="Authorized input permission required"
        )

    source = c.source

    if c.kind == "video":
        p = (UPLOAD / source).resolve()

        if p.parent != UPLOAD or not p.is_file():
            raise HTTPException(
                status_code=400,
                detail="Unknown upload"
            )

        source = str(p)

    elif c.kind == "webcam":
        source = "browser"

    elif c.kind == "rtsp":
        if not source.startswith(
            ("rtsp://", "rtsps://")
        ):
            raise HTTPException(
                status_code=400,
                detail="Valid RTSP URL required"
            )

    else:
        raise HTTPException(
            status_code=400,
            detail="Invalid input mode"
        )

    try:
        result = vision.start(
            source,
            c.kind,
            c.line
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )

    sync_camera()

    return result


@router.post("/stop")
def stop():
    result = vision.cancel()

    sync_camera()

    return result


@router.post("/frame")
async def webcam_frame(request: Request):
    data = bytearray()

    async for chunk in request.stream():
        data.extend(chunk)

        if len(data) > 2 * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail="Frame exceeds 2 MB"
            )

    if not data:
        raise HTTPException(
            status_code=400,
            detail="Empty frame"
        )

    try:
        vision.submit_frame(bytes(data))

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc)
        )

    return {
        "ok": True
    }


@router.delete("/upload/{name}")
def delete_upload(name: str):
    p = (UPLOAD / name).resolve()

    if p.parent != UPLOAD or not p.is_file():
        raise HTTPException(
            status_code=404,
            detail="Unknown upload"
        )

    if vision.thread and vision.thread.is_alive():
        raise HTTPException(
            status_code=409,
            detail="Stop analysis before deleting uploads"
        )

    p.unlink()

    return {
        "deleted": True
    }
    
