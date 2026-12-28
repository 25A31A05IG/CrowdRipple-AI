"""Deterministic evacuation experiment with obstacle-adjusted areas."""

import math
import random

from .engine import (
    EXITS,
    ZONES,
    OBSTACLES,
    valid,
    zone,
    route
)


def zone_area(z):
    _, x, y, w, h = ZONES[z]

    obstacle_area = 0.0

    for a, b, ow, oh in OBSTACLES:
        overlap_w = max(
            0,
            min(x + w, a + ow) - max(x, a)
        )

        overlap_h = max(
            0,
            min(y + h, b + oh) - max(y, b)
        )

        obstacle_area += overlap_w * overlap_h

    return max(
        0.001,
        w * h - obstacle_area
    )


def compare(n=100, blocked=(), seed=42):
    n = max(1, min(500, int(n)))

    blocked = {
        int(i)
        for i in blocked
        if int(i) in range(len(EXITS))
    }

    rng = random.Random(seed)

    points = []

    while len(points) < n:
        x = rng.uniform(0.5, 31.5)
        y = rng.uniform(0.5, 13.5)

        if valid(x, y):
            points.append((x, y))

    areas = [
        zone_area(i)
        for i in range(len(ZONES))
    ]

    def run(weighted):
        exits = [
            i
            for i in range(len(EXITS))
            if i not in blocked
        ]

        if not exits:
            return {
                "status": "no available exit"
            }

        paths = []

        exposure = 0
        peak = 0
        max_density = 0

        used = [0] * len(EXITS)

        counts = [
            sum(
                1
                for x, y in points
                if zone(x, y) == i
            )
            for i in range(len(ZONES))
        ]

        costs = {
            i: (
                counts[i] / areas[i] * 15
                if weighted
                else 0
            )
            for i in range(len(ZONES))
        }

        for p in points:
            options = []

            for i in exits:
                path = route(
                    p,
                    EXITS[i],
                    costs
                )

                if not path:
                    continue

                path_cost = sum(
                    1 + costs.get(
                        zone(x + 0.01, y + 0.01),
                        0
                    )
                    for x, y in path[1:]
                )

                options.append(
                    (path_cost, i, path)
                )

            if not options:
                return {
                    "status": "unreachable"
                }

            _, exit_id, path = min(
                options,
                key=lambda item: item[0]
            )

            paths.append(
                (exit_id, path)
            )

        positions = [0] * n
        finished = [False] * n

        t = 0

        while not all(finished) and t < 300:
            occupancy = [0] * len(ZONES)

            for j, (exit_id, path) in enumerate(paths):
                if finished[j]:
                    continue

                k = positions[j]

                x, y = path[k]

                z = zone(
                    x + 0.01,
                    y + 0.01
                )

                if z >= 0:
                    occupancy[z] += 1

                if k >= len(path) - 1:
                    finished[j] = True
                    used[exit_id] += 1
                else:
                    positions[j] += 1

            density = [
                occupancy[i] / areas[i]
                for i in range(len(ZONES))
            ]

            peak = max(
                peak,
                max(occupancy)
            )

            max_density = max(
                max_density,
                max(density)
            )

            exposure += sum(
                occupancy[i]
                for i in range(len(ZONES))
                if density[i] >= 1
            )

            t += 1

        return {
            "status": (
                "completed"
                if all(finished)
                else "timeout"
            ),
            "seconds": t,
            "peak_zone_people": peak,
            "max_zone_density": round(
                max_density, 3
            ),
            "high_density_person_seconds": exposure,
            "exit_counts": used
        }

    return {
        "seed": seed,
        "population": n,
        "shortest": run(False),
        "risk_aware": run(True),
        "limitations": (
            "Static initial density costs; no pedestrian "
            "interaction, exit capacity or physical validation. "
            "High density threshold is an experimental indicator."
        )
    }