import json
import sqlite3
import uuid

from pathlib import Path
from datetime import datetime, timezone
from typing import Literal

from fastapi import (
    APIRouter,
    HTTPException,
    UploadFile,
    File
)

from fastapi.responses import FileResponse

from pydantic import BaseModel, Field


router = APIRouter(
    prefix="/venues",
    tags=["Venue Management"]
)


BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = BASE_DIR / "data"

FLOORPLAN_DIR = DATA_DIR / "floorplans"

DATA_DIR.mkdir(
    parents=True,
    exist_ok=True
)

FLOORPLAN_DIR.mkdir(
    parents=True,
    exist_ok=True
)

DB_PATH = DATA_DIR / "venues.db"

MAX_FILE_SIZE = 10 * 1024 * 1024


def now():
    return datetime.now(
        timezone.utc
    ).isoformat()


def connect_db():
    connection = sqlite3.connect(
        DB_PATH,
        timeout=15
    )

    connection.row_factory = sqlite3.Row

    connection.execute(
        "PRAGMA foreign_keys = ON"
    )

    return connection


def initialize_database():
    db = connect_db()

    try:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS venues (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                venue_type TEXT NOT NULL,
                capacity INTEGER NOT NULL,
                width REAL NOT NULL,
                height REAL NOT NULL,
                description TEXT DEFAULT '',
                floorplan TEXT,
                configuration TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS venue_settings (
                id INTEGER PRIMARY KEY,
                active_venue_id TEXT
            );
        """)

        db.execute("""
            INSERT OR IGNORE INTO venue_settings
            (id, active_venue_id)
            VALUES (1, NULL)
        """)

        db.commit()

    finally:
        db.close()


initialize_database()


class Zone(BaseModel):
    id: str = Field(
        default_factory=lambda: uuid.uuid4().hex
    )

    name: str = Field(
        min_length=1,
        max_length=100
    )

    zone_type: Literal[
        "general",
        "entrance",
        "exit",
        "corridor",
        "gathering",
        "restricted"
    ] = "general"

    x: float = Field(ge=0)

    y: float = Field(ge=0)

    width: float = Field(gt=0)

    height: float = Field(gt=0)

    capacity: int = Field(
        default=100,
        ge=1
    )


class Exit(BaseModel):
    id: str = Field(
        default_factory=lambda: uuid.uuid4().hex
    )

    name: str = Field(
        min_length=1,
        max_length=100
    )

    x: float = Field(ge=0)

    y: float = Field(ge=0)

    width: float = Field(
        default=2,
        gt=0
    )

    blocked: bool = False


class Camera(BaseModel):
    id: str = Field(
        default_factory=lambda: uuid.uuid4().hex
    )

    name: str = Field(
        min_length=1,
        max_length=100
    )

    x: float = Field(ge=0)

    y: float = Field(ge=0)

    direction: float = Field(
        default=0,
        ge=0,
        le=360
    )

    source_type: Literal[
        "webcam",
        "video",
        "rtsp"
    ] = "webcam"

    enabled: bool = True


class Obstacle(BaseModel):
    id: str = Field(
        default_factory=lambda: uuid.uuid4().hex
    )

    name: str = Field(
        min_length=1,
        max_length=100
    )

    x: float = Field(ge=0)

    y: float = Field(ge=0)

    width: float = Field(gt=0)

    height: float = Field(gt=0)


class VenueCreate(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=150
    )

    venue_type: str = Field(
        default="General",
        max_length=100
    )

    capacity: int = Field(
        default=500,
        ge=1,
        le=1000000
    )

    width: float = Field(
        default=32,
        gt=0,
        le=100000
    )

    height: float = Field(
        default=14,
        gt=0,
        le=100000
    )

    description: str = Field(
        default="",
        max_length=2000
    )

    zones: list[Zone] = Field(
        default_factory=list
    )

    exits: list[Exit] = Field(
        default_factory=list
    )

    cameras: list[Camera] = Field(
        default_factory=list
    )

    obstacles: list[Obstacle] = Field(
        default_factory=list
    )


class VenueUpdate(BaseModel):
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=150
    )

    venue_type: str | None = None

    capacity: int | None = Field(
        default=None,
        ge=1,
        le=1000000
    )

    width: float | None = Field(
        default=None,
        gt=0,
        le=100000
    )

    height: float | None = Field(
        default=None,
        gt=0,
        le=100000
    )

    description: str | None = None

    zones: list[Zone] | None = None

    exits: list[Exit] | None = None

    cameras: list[Camera] | None = None

    obstacles: list[Obstacle] | None = None


def validate_layout(data):
    width = data["width"]

    height = data["height"]

    for zone in data.get("zones", []):
        if (
            zone["x"] + zone["width"] > width
            or zone["y"] + zone["height"] > height
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Zone '{zone['name']}' "
                    "extends outside the venue"
                )
            )

    for obstacle in data.get("obstacles", []):
        if (
            obstacle["x"] + obstacle["width"] > width
            or obstacle["y"] + obstacle["height"] > height
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Obstacle '{obstacle['name']}' "
                    "extends outside the venue"
                )
            )

    for group in ("exits", "cameras"):
        for item in data.get(group, []):
            if (
                item["x"] > width
                or item["y"] > height
            ):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"{item['name']} "
                        "is outside the venue"
                    )
                )

    for group in (
        "zones",
        "exits",
        "cameras",
        "obstacles"
    ):
        ids = [
            item["id"]
            for item in data.get(group, [])
        ]

        if len(ids) != len(set(ids)):
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate IDs in {group}"
            )


def decode_venue(row):
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Venue not found"
        )

    venue = dict(row)

    configuration = json.loads(
        venue.pop("configuration")
    )

    venue.update(configuration)

    venue["area"] = (
        venue["width"] * venue["height"]
    )

    venue["zone_count"] = len(
        venue.get("zones", [])
    )

    venue["exit_count"] = len(
        venue.get("exits", [])
    )

    venue["camera_count"] = len(
        venue.get("cameras", [])
    )

    venue["floorplan_url"] = (
        f"/venues/{venue['id']}/floorplan"
        if venue.get("floorplan")
        else None
    )

    return venue


def get_venue(venue_id):
    db = connect_db()

    try:
        row = db.execute(
            """
            SELECT * FROM venues
            WHERE id = ?
            """,
            (venue_id,)
        ).fetchone()

        return decode_venue(row)

    finally:
        db.close()


def get_active_venue():
    db = connect_db()

    try:
        row = db.execute("""
            SELECT active_venue_id
            FROM venue_settings
            WHERE id = 1
        """).fetchone()

        if not row or not row["active_venue_id"]:
            return None

        venue = db.execute(
            """
            SELECT * FROM venues
            WHERE id = ?
            """,
            (row["active_venue_id"],)
        ).fetchone()

        if venue is None:
            return None

        return decode_venue(venue)

    finally:
        db.close()


@router.get("/")
def list_venues():
    db = connect_db()

    try:
        rows = db.execute("""
            SELECT * FROM venues
            ORDER BY updated_at DESC
        """).fetchall()

        active = db.execute("""
            SELECT active_venue_id
            FROM venue_settings
            WHERE id = 1
        """).fetchone()

        return {
            "venues": [
                decode_venue(row)
                for row in rows
            ],
            "active_venue_id": (
                active["active_venue_id"]
                if active
                else None
            )
        }

    finally:
        db.close()


@router.get("/active")
def active_venue():
    venue = get_active_venue()

    return {
        "mode": (
            "custom"
            if venue
            else "demo"
        ),
        "venue": venue
    }


@router.post("/")
def create_venue(data: VenueCreate):
    values = data.model_dump()

    validate_layout(values)

    venue_id = uuid.uuid4().hex

    timestamp = now()

    configuration = {
        "zones": values["zones"],
        "exits": values["exits"],
        "cameras": values["cameras"],
        "obstacles": values["obstacles"]
    }

    db = connect_db()

    try:
        db.execute("""
            INSERT INTO venues (
                id,
                name,
                venue_type,
                capacity,
                width,
                height,
                description,
                floorplan,
                configuration,
                created_at,
                updated_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?
            )
        """, (
            venue_id,
            values["name"],
            values["venue_type"],
            values["capacity"],
            values["width"],
            values["height"],
            values["description"],
            None,
            json.dumps(configuration),
            timestamp,
            timestamp
        ))

        db.commit()

    finally:
        db.close()

    return {
        "success": True,
        "message": "Venue created successfully",
        "venue": get_venue(venue_id)
    }


@router.get("/{venue_id}")
def read_venue(venue_id: str):
    return get_venue(venue_id)


@router.put("/{venue_id}")
def update_venue(
    venue_id: str,
    data: VenueUpdate
):
    existing = get_venue(venue_id)

    updates = data.model_dump(
        exclude_unset=True,
        exclude_none=True
    )

    existing.update(updates)

    validate_layout(existing)

    configuration = {
        "zones": existing["zones"],
        "exits": existing["exits"],
        "cameras": existing["cameras"],
        "obstacles": existing["obstacles"]
    }

    db = connect_db()

    try:
        db.execute("""
            UPDATE venues
            SET
                name = ?,
                venue_type = ?,
                capacity = ?,
                width = ?,
                height = ?,
                description = ?,
                configuration = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            existing["name"],
            existing["venue_type"],
            existing["capacity"],
            existing["width"],
            existing["height"],
            existing["description"],
            json.dumps(configuration),
            now(),
            venue_id
        ))

        db.commit()

    finally:
        db.close()

    return {
        "success": True,
        "message": "Venue updated successfully",
        "venue": get_venue(venue_id)
    }


@router.post("/{venue_id}/activate")
def activate_venue(venue_id: str):
    venue = get_venue(venue_id)

    db = connect_db()

    try:
        db.execute("""
            UPDATE venue_settings
            SET active_venue_id = ?
            WHERE id = 1
        """, (venue_id,))

        db.commit()

    finally:
        db.close()

    return {
        "success": True,
        "message": "Venue activated",
        "venue": venue
    }


@router.post("/demo/activate")
def activate_demo():
    db = connect_db()

    try:
        db.execute("""
            UPDATE venue_settings
            SET active_venue_id = NULL
            WHERE id = 1
        """)

        db.commit()

    finally:
        db.close()

    return {
        "success": True,
        "mode": "demo",
        "message": "Demo mode activated"
    }


@router.delete("/{venue_id}")
def delete_venue(venue_id: str):
    venue = get_venue(venue_id)

    db = connect_db()

    try:
        db.execute("""
            UPDATE venue_settings
            SET active_venue_id = NULL
            WHERE active_venue_id = ?
        """, (venue_id,))

        db.execute("""
            DELETE FROM venues
            WHERE id = ?
        """, (venue_id,))

        db.commit()

    finally:
        db.close()

    if venue.get("floorplan"):
        path = FLOORPLAN_DIR / venue["floorplan"]

        if path.exists():
            path.unlink()

    return {
        "success": True,
        "message": "Venue deleted"
    }


@router.post("/{venue_id}/floorplan")
async def upload_floorplan(
    venue_id: str,
    file: UploadFile = File(...)
):
    venue = get_venue(venue_id)

    allowed = {
        ".png",
        ".jpg",
        ".jpeg",
        ".webp"
    }

    extension = Path(
        file.filename or ""
    ).suffix.lower()

    if extension not in allowed:
        raise HTTPException(
            status_code=400,
            detail="Only PNG, JPG and WEBP are supported"
        )

    content = await file.read(
        MAX_FILE_SIZE + 1
    )

    await file.close()

    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail="Maximum file size is 10 MB"
        )

    if not content:
        raise HTTPException(
            status_code=400,
            detail="Empty file"
        )

    signatures = {
        ".png": content.startswith(
            b"\x89PNG\r\n\x1a\n"
        ),
        ".jpg": content.startswith(
            b"\xff\xd8\xff"
        ),
        ".jpeg": content.startswith(
            b"\xff\xd8\xff"
        ),
        ".webp": (
            content[:4] == b"RIFF"
            and content[8:12] == b"WEBP"
        )
    }

    if not signatures.get(extension):
        raise HTTPException(
            status_code=400,
            detail="Invalid image file"
        )

    filename = (
        f"{venue_id}_{uuid.uuid4().hex}"
        f"{extension}"
    )

    path = FLOORPLAN_DIR / filename

    path.write_bytes(content)

    db = connect_db()

    try:
        db.execute("""
            UPDATE venues
            SET floorplan = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            filename,
            now(),
            venue_id
        ))

        db.commit()

    except Exception:
        path.unlink(missing_ok=True)
        raise

    finally:
        db.close()

    if venue.get("floorplan"):
        old_path = (
            FLOORPLAN_DIR / venue["floorplan"]
        )

        old_path.unlink(missing_ok=True)

    return {
        "success": True,
        "message": "Floor plan uploaded",
        "floorplan_url": (
            f"/venues/{venue_id}/floorplan"
        )
    }


@router.get("/{venue_id}/floorplan")
def get_floorplan(venue_id: str):
    venue = get_venue(venue_id)

    filename = venue.get("floorplan")

    if not filename:
        raise HTTPException(
            status_code=404,
            detail="No floor plan uploaded"
        )

    path = FLOORPLAN_DIR / filename

    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail="Floor plan file missing"
        )

    return FileResponse(path)


@router.delete("/{venue_id}/floorplan")
def delete_floorplan(venue_id: str):
    venue = get_venue(venue_id)

    db = connect_db()

    try:
        db.execute("""
            UPDATE venues
            SET floorplan = NULL,
                updated_at = ?
            WHERE id = ?
        """, (
            now(),
            venue_id
        ))

        db.commit()

    finally:
        db.close()

    if venue.get("floorplan"):
        path = (
            FLOORPLAN_DIR / venue["floorplan"]
        )

        path.unlink(missing_ok=True)

    return {
        "success": True,
        "message": "Floor plan removed"
    }