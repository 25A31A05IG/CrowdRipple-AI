"""Transparent crowd risk indicators, not injury probabilities."""

import math


def safe_number(value, default=0.0):
    try:
        value = float(value)

        if not math.isfinite(value):
            return default

        return value

    except (TypeError, ValueError):
        return default


def risk(density, slowdown, opposing, growth, blocked):
    density = max(0, safe_number(density))
    slowdown = max(0, safe_number(slowdown))
    opposing = max(0, safe_number(opposing))
    growth = max(0, safe_number(growth))
    blocked = max(0, safe_number(blocked))

    score = (
        density * 15
        + slowdown * 18
        + opposing * 12
        + growth * 8
        + blocked * 10
    )

    return round(min(100, max(0, score)))


def level(score):
    score = safe_number(score)

    if score >= 75:
        return "Critical"

    if score >= 50:
        return "High"

    if score >= 25:
        return "Moderate"

    return "Low"


def factors(density, slowdown, opposing, growth, blocked):
    return {
        "density": round(
            max(0, safe_number(density)) * 15, 2
        ),
        "slowdown": round(
            max(0, safe_number(slowdown)) * 18, 2
        ),
        "opposing": round(
            max(0, safe_number(opposing)) * 12, 2
        ),
        "growth": round(
            max(0, safe_number(growth)) * 8, 2
        ),
        "blocked_exits": round(
            max(0, safe_number(blocked)) * 10, 2
        )
    }


def camera_risk(observation):
    status = observation.get("status")

    if status not in ("running", "completed"):
        return {
            "available": False,
            "score": None,
            "level": "Unknown",
            "source": "camera",
            "reason": "No active camera observation."
        }

    count = observation.get("count")

    if count is None:
        return {
            "available": False,
            "score": None,
            "level": "Unknown",
            "source": "camera",
            "reason": "Detection count is unavailable."
        }

    count = max(0, int(safe_number(count)))

    heatmap = observation.get("heatmap") or []

    cells = []

    for row in heatmap:
        if not isinstance(row, (list, tuple)):
            continue

        for value in row:
            cells.append(
                max(0, int(safe_number(value)))
            )

    peak = max(cells, default=0)
    total = sum(cells)

    concentration = (
        peak / total if total > 0 else 0
    )

    if count == 0:
        score = 0
        concentration_level = "No detections"

    elif peak >= 4:
        score = min(100, 50 + (peak - 4) * 5)
        concentration_level = "High concentration"

    elif peak >= 2:
        score = 25 + (peak - 2) * 10
        concentration_level = "Elevated concentration"

    else:
        score = 10
        concentration_level = "Low concentration"

    return {
        "available": True,
        "source": "camera",
        "score": score,
        "level": level(score),
        "count": count,
        "peak_cell_count": peak,
        "concentration": round(concentration, 3),
        "concentration_level": concentration_level,
        "calibrated": False,
        "reason": (
            "Experimental image-space concentration indicator. "
            "Not a physical density or injury probability."
        ),
        "factors": {
            "detected_people": count,
            "peak_cell_count": peak,
            "image_concentration": round(
                concentration, 3
            )
        }
    }