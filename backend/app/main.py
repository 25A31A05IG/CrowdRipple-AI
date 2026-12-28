import asyncio
import csv
import io
import math
import os

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .engine import Engine, EXITS, route
from .vision_api import (
    router as vision_router,
    sync_camera,
    register_engine
)
from .evaluation import compare
from .venue_manager import router as venue_router


e = Engine()

register_engine(e)


async def loop():
    while True:
        try:
            e.tick()
        except Exception as exc:
            print("Simulation tick error:", exc)

        try:
            sync_camera()
        except Exception as exc:
            print("Camera synchronization error:", exc)

        await asyncio.sleep(0.25)


@asynccontextmanager
async def life(app):
    task = asyncio.create_task(loop())

    try:
        yield
    finally:
        task.cancel()

        try:
            await task
        except asyncio.CancelledError:
            pass


api = FastAPI(
    title="CrowdRipple AI",
    version="2.2",
    lifespan=life
)


class Command(BaseModel):
    action: str
    value: float | str | None = None


class Evaluation(BaseModel):
    population: int = Field(
        default=100,
        ge=20,
        le=500
    )

    blocked: list[int] = Field(
        default_factory=list
    )

    seed: int = 42


@api.get("/")
def root():
    return {
        "name": "CrowdRipple AI",
        "version": "2.2",
        "status": "online",
        "mode": "Academic prototype",
        "venue_management": True
    }


@api.get("/state")
def state():
    return e.state()


@api.post("/control")
def control(c: Command):
    with e.lock:
        e.sync_venue()

        a = c.action
        v = c.value

        if a in ("speed", "population", "block"):
            try:
                v = float(v)

                if not math.isfinite(v):
                    raise ValueError()

            except (TypeError, ValueError):
                raise HTTPException(
                    status_code=400,
                    detail="Numeric value required"
                )

        if a == "block":
            if not v.is_integer():
                raise HTTPException(
                    status_code=400,
                    detail="Invalid exit index"
                )

            if int(v) not in range(len(e.layout_exits)):
                raise HTTPException(
                    status_code=400,
                    detail="Invalid exit for active venue"
                )

        if a == "population":
            if not v.is_integer() or v < 0:
                raise HTTPException(
                    status_code=400,
                    detail="Population must be a non-negative integer"
                )

            if v > e.capacity:
                raise HTTPException(
                    status_code=400,
                    detail=f"Venue capacity is {e.capacity}"
                )

            if v > 500:
                raise HTTPException(
                    status_code=400,
                    detail="Prototype simulation limit is 500 people"
                )

        if a == "speed" and not 0.25 <= v <= 4:
            raise HTTPException(
                status_code=400,
                detail="Speed must be 0.25–4"
            )

        if a == "start":
            e.running = True

        elif a == "pause":
            e.running = False

        elif a == "reset":
            e.reset()

        elif a == "speed":
            e.speed = float(v)

        elif a == "population":
            n = int(v)

            active = [
                x for x in e.agents
                if not x["done"]
            ]

            evacuated = [
                x for x in e.agents
                if x["done"]
            ]

            if n > len(active):
                e.agents = active + evacuated
                e.add(n - len(active))
            else:
                e.agents = active[:n] + evacuated

            e.sample()

        elif a == "scenario":
            if v not in [
                "Normal",
                "Surge",
                "Blocked exit",
                "Bottleneck",
                "Evacuation"
            ]:
                raise HTTPException(
                    status_code=400,
                    detail="Invalid scenario"
                )

            if v == "Evacuation":
                if not e.layout_exits or all(
                    i in e.blocked
                    for i in range(len(e.layout_exits))
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="No available exit"
                    )

            e.scenario = v
            e.evacuating = v == "Evacuation"

            if v == "Blocked exit":
                if e.layout_exits:
                    e.blocked.add(
                        1 if len(e.layout_exits) > 1 else 0
                    )

            if v == "Normal":
                e.blocked = {
                    i
                    for i, detail in enumerate(e.exit_details)
                    if detail.get("blocked", False)
                }

            if v == "Surge":
                e.add(
                    min(
                        80,
                        max(
                            0,
                            500 - sum(
                                not x["done"]
                                for x in e.agents
                            )
                        )
                    )
                )

            if v in ("Surge", "Bottleneck"):
                corridors = [
                    z for z in e.layout_zones
                    if "corridor" in z[0].lower()
                ]

                if corridors:
                    _, x, y, w, h = corridors[0]

                    tx = x + w / 2
                    ty = y + h / 2

                    if e.is_valid(tx, ty):
                        for agent in e.agents:
                            if not agent["done"]:
                                agent["tx"] = tx
                                agent["ty"] = ty

            e.event(
                "Info",
                "Venue",
                "Scenario: " + v
            )

            e.sample()

        elif a == "block":
            i = int(v)

            if i in e.blocked:
                e.blocked.remove(i)
                msg = "Exit reopened"
            else:
                e.blocked.add(i)
                msg = "Exit blocked"

            exit_name = (
                e.exit_details[i]["name"]
                if i < len(e.exit_details)
                else f"Exit {i + 1}"
            )

            e.event(
                "High",
                exit_name,
                msg,
                "Recalculate routes."
            )

            e.sample()

        elif a == "evacuate":
            if not e.layout_exits or all(
                i in e.blocked
                for i in range(len(e.layout_exits))
            ):
                raise HTTPException(
                    status_code=409,
                    detail="No available exit"
                )

            if not e.evacuating:
                e.event(
                    "High",
                    "Venue",
                    "Evacuation initiated",
                    "Operator review required."
                )

            e.evacuating = True
            e.running = True

        else:
            raise HTTPException(
                status_code=400,
                detail="Invalid action"
            )

        return e.state()


@api.get("/events")
def events():
    return e.events()


@api.post("/ack/{id}")
def ack(id: int):
    with e.lock:
        e.db.execute(
            "UPDATE events SET acknowledged=1 WHERE id=?",
            (id,)
        )

        e.db.commit()

    return {"ok": True}


@api.get("/camera/assessment")
def camera_assessment():
    sync_camera()
    return e.camera_state()


@api.get("/report")
def report(format: str = "csv"):
    if format not in ("csv", "pdf"):
        raise HTTPException(
            status_code=400,
            detail="Unsupported format"
        )

    rows = e.events()

    camera = e.camera_state()

    assessment = camera.get("assessment") or {}
    prediction = camera.get("prediction") or {}
    observation = camera.get("observation") or {}

    peak_risk = max(
        (h["risk"] for h in e.hist),
        default=0
    )

    peak_density = max(
        (h["density"] for h in e.hist),
        default=0
    )

    camera_available = assessment.get(
        "available", False
    )

    venue_name = (
        e.venue["name"]
        if e.venue
        else "CrowdRipple Demo Venue"
    )

    population = sum(
        not agent["done"]
        for agent in e.agents
    )

    if format == "pdf":
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet

        from reportlab.platypus import (
            SimpleDocTemplate,
            Paragraph,
            Spacer,
            Table,
            TableStyle
        )

        from xml.sax.saxutils import escape

        b = io.BytesIO()

        doc = SimpleDocTemplate(
            b,
            pagesize=A4,
            rightMargin=36,
            leftMargin=36,
            topMargin=36,
            bottomMargin=36
        )

        styles = getSampleStyleSheet()
        content = []

        content.append(
            Paragraph(
                "CrowdRipple AI",
                styles["Title"]
            )
        )

        content.append(
            Paragraph(
                "Crowd Safety and Incident Report",
                styles["Heading2"]
            )
        )

        content.append(Spacer(1, 14))

        content.append(
            Paragraph(
                "1. Simulation Summary",
                styles["Heading2"]
            )
        )

        summary = [
            ["Metric", "Value"],
            ["Venue", Paragraph(
                escape(venue_name),
                styles["BodyText"]
            )],
            ["Venue capacity", str(e.capacity)],
            ["Simulated population", str(population)],
            ["Scenario", str(e.scenario)],
            ["Simulation time", str(round(e.t, 1)) + " s"],
            ["Peak zone risk", str(peak_risk)],
            ["Peak density", str(peak_density) + " people/m2"],
            ["Blocked exits", str(len(e.blocked))]
        ]

        table = Table(
            summary,
            colWidths=[200, 290]
        )

        table.setStyle(
            TableStyle([
                (
                    "BACKGROUND",
                    (0, 0),
                    (-1, 0),
                    colors.HexColor("#1e293b")
                ),
                (
                    "TEXTCOLOR",
                    (0, 0),
                    (-1, 0),
                    colors.white
                ),
                (
                    "GRID",
                    (0, 0),
                    (-1, -1),
                    0.5,
                    colors.lightgrey
                ),
                (
                    "PADDING",
                    (0, 0),
                    (-1, -1),
                    8
                )
            ])
        )

        content.append(table)
        content.append(Spacer(1, 18))

        content.append(
            Paragraph(
                "2. Camera Analysis",
                styles["Heading2"]
            )
        )

        if camera_available:
            camera_lines = [
                "Estimated people: "
                + str(assessment.get("count", "N/A")),

                "Camera risk score: "
                + str(assessment.get("score", "N/A")),

                "Risk level: "
                + str(assessment.get("level", "N/A")),

                "Peak heatmap cell count: "
                + str(assessment.get("peak_cell_count", "N/A")),

                "Predicted risk score: "
                + str(prediction.get("score", "N/A")),

                "Prediction trend: "
                + str(prediction.get("trend", "N/A")),

                "Observation status: "
                + str(observation.get("status", "N/A"))
            ]

            for line in camera_lines:
                content.append(
                    Paragraph(
                        escape(line),
                        styles["BodyText"]
                    )
                )

        else:
            content.append(
                Paragraph(
                    "No camera assessment available.",
                    styles["BodyText"]
                )
            )

        content.append(Spacer(1, 18))

        content.append(
            Paragraph(
                "3. Incident History",
                styles["Heading2"]
            )
        )

        if not rows:
            content.append(
                Paragraph(
                    "No incidents recorded.",
                    styles["BodyText"]
                )
            )

        for r in rows[:100]:
            message = (
                str(r.get("ts", ""))
                + " | "
                + str(r.get("severity", ""))
                + " | "
                + str(r.get("zone", ""))
                + " | "
                + str(r.get("message", ""))
            )

            content.append(
                Paragraph(
                    escape(message),
                    styles["BodyText"]
                )
            )

            content.append(Spacer(1, 6))

        content.append(Spacer(1, 18))

        content.append(
            Paragraph(
                "4. System Limitations",
                styles["Heading2"]
            )
        )

        content.append(
            Paragraph(
                "This is an academic prototype. "
                "Camera counts are estimates. "
                "Camera risk scores and predictions "
                "are heuristic and have not been "
                "validated for real-world safety "
                "decisions. Simulation results do not "
                "represent verified physical occupancy. "
                "Human operator review is required.",
                styles["BodyText"]
            )
        )

        doc.build(content)
        b.seek(0)

        return StreamingResponse(
            b,
            media_type="application/pdf",
            headers={
                "Content-Disposition":
                "attachment; filename=crowdripple_report.pdf"
            }
        )

    b = io.StringIO()
    w = csv.writer(b)

    w.writerow([
        "timestamp",
        "severity",
        "zone",
        "scenario",
        "message",
        "action",
        "acknowledged"
    ])

    for r in rows:
        w.writerow([
            r.get("ts", ""),
            r.get("severity", ""),
            r.get("zone", ""),
            r.get("scenario", ""),
            r.get("message", ""),
            r.get("action", ""),
            r.get("acknowledged", "")
        ])

    w.writerow([])
    w.writerow(["VENUE SUMMARY"])
    w.writerow(["venue_name", venue_name])
    w.writerow(["capacity", e.capacity])
    w.writerow(["simulated_population", population])
    w.writerow(["peak_risk", peak_risk])
    w.writerow(["peak_density", peak_density])

    w.writerow([])
    w.writerow(["CAMERA ASSESSMENT"])

    w.writerow([
        "available",
        camera_available
    ])

    if camera_available:
        w.writerow([
            "estimated_people",
            assessment.get("count", "")
        ])

        w.writerow([
            "camera_risk_score",
            assessment.get("score", "")
        ])

        w.writerow([
            "camera_risk_level",
            assessment.get("level", "")
        ])

        w.writerow([
            "peak_cell_count",
            assessment.get("peak_cell_count", "")
        ])

        w.writerow([
            "predicted_risk",
            prediction.get("score", "")
        ])

        w.writerow([
            "prediction_trend",
            prediction.get("trend", "")
        ])

        w.writerow([
            "validated",
            False
        ])

    return StreamingResponse(
        iter([b.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=crowdripple_events.csv"
        }
    )


api.include_router(vision_router)

api.include_router(venue_router)


@api.post("/evaluate")
def evaluate(c: Evaluation):
    e.sync_venue()

    if e.venue is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "Evaluation currently supports the demo venue only. "
                "Custom venue evaluation is not yet implemented."
            )
        )

    if any(
        i not in range(len(EXITS))
        for i in c.blocked
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid exit"
        )

    return compare(
        c.population,
        c.blocked,
        c.seed
    )


# -----------------------------------------
# CORS CONFIGURATION
# -----------------------------------------

allowed_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "https://crowd-ripple-ai.vercel.app",
    "https://crowd-ripple-93rer9be5-ramesh-netheti-s-projects.vercel.app"
]

frontend_url = os.getenv(
    "FRONTEND_URL", ""
).strip().rstrip("/")

if frontend_url:
    if frontend_url not in allowed_origins:
        allowed_origins.append(frontend_url)


app = CORSMiddleware(
    app=api,
    allow_origins=allowed_origins,
    allow_origin_regex=(
        r"^https://crowd-ripple-[a-z0-9-]+"
        r"-ramesh-netheti-s-projects\.vercel\.app$"
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
    max_age=600
)
