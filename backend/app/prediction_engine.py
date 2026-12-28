"""Experimental crowd risk forecasting."""

import math

from .risk_engine import (
    risk,
    level,
    safe_number,
    camera_risk
)


def forecast(
    density,
    growth,
    slowdown,
    opposing,
    blocked,
    horizon=15
):
    density = max(0, safe_number(density))
    growth = safe_number(growth)
    horizon = max(0, min(300, safe_number(horizon, 15)))

    projected = max(
        0,
        density + growth * horizon
    )

    return risk(
        projected,
        slowdown,
        opposing,
        growth,
        blocked
    )


def camera_forecast(history, horizon=15):
    horizon = max(
        0,
        min(300, safe_number(horizon, 15))
    )

    samples = []

    for item in history or []:
        if not isinstance(item, dict):
            continue

        timestamp = safe_number(
            item.get("updated"),
            -1
        )

        assessment = camera_risk(item)

        if timestamp < 0 or not assessment["available"]:
            continue

        samples.append((
            timestamp,
            assessment["score"]
        ))

    samples.sort(key=lambda item: item[0])

    if len(samples) < 3:
        return {
            "available": False,
            "source": "camera",
            "predicted": None,
            "level": "Unknown",
            "forecast_horizon": horizon,
            "reason": "Insufficient camera observation history."
        }

    latest_time, latest_score = samples[-1]

    samples = [
        (t, s)
        for t, s in samples
        if latest_time - t <= 30
    ]

    if len(samples) < 3:
        return {
            "available": False,
            "source": "camera",
            "predicted": None,
            "level": "Unknown",
            "forecast_horizon": horizon,
            "reason": "Insufficient recent observations."
        }

    first_time, first_score = samples[0]
    elapsed = latest_time - first_time

    if elapsed <= 0:
        return {
            "available": False,
            "source": "camera",
            "predicted": None,
            "level": "Unknown",
            "forecast_horizon": horizon,
            "reason": "Observation timestamps must differ."
        }

    trend = (latest_score - first_score) / elapsed

    predicted = round(
        max(
            0,
            min(100, latest_score + trend * horizon)
        )
    )

    return {
        "available": True,
        "source": "camera",
        "current": latest_score,
        "predicted": predicted,
        "level": level(predicted),
        "trend_per_second": round(trend, 3),
        "forecast_horizon": horizon,
        "sample_count": len(samples),
        "calibrated": False,
        "reason": (
            "Experimental image-space concentration forecast. "
            "Not a validated safety prediction."
        )
    }