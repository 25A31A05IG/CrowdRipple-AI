"""CrowdRipple simulation engine with dynamic venue support."""

import math
import random
import time
import sqlite3
import heapq
import threading

from collections import deque
from pathlib import Path

from .risk_engine import risk, level, factors, camera_risk
from .prediction_engine import forecast, camera_forecast
from .venue_manager import get_active_venue


# =========================================================
# DEFAULT DEMO VENUE
# =========================================================

ZONES = [
    ("West Hall", 0, 0, 10, 10),
    ("Central Plaza", 10, 0, 12, 10),
    ("East Hall", 22, 0, 10, 10),
    ("South Corridor", 10, 10, 12, 4)
]

EXITS = [
    (1, 5),
    (31, 5),
    (16, 13)
]

OBSTACLES = [
    (13, 3, 2, 2),
    (18, 3, 2, 2)
]

DEMO_WIDTH = 32
DEMO_HEIGHT = 14
DEMO_CAPACITY = 500
DEMO_POPULATION = 100


# =========================================================
# GEOMETRY FUNCTIONS
# =========================================================

def zone(x, y, zones=None):

    layout = ZONES if zones is None else zones

    for i, (_, a, b, w, h) in enumerate(layout):

        if a <= x < a + w and b <= y < b + h:
            return i

    return -1


def valid(x, y, zones=None, obstacles=None):

    layout = ZONES if zones is None else zones

    blocks = (
        OBSTACLES
        if obstacles is None
        else obstacles
    )

    return (
        zone(x, y, layout) >= 0
        and not any(
            a <= x < a + w
            and b <= y < b + h
            for a, b, w, h in blocks
        )
    )


def zone_area(index, zones=None, obstacles=None):

    layout = ZONES if zones is None else zones

    blocks = (
        OBSTACLES
        if obstacles is None
        else obstacles
    )

    _, x, y, w, h = layout[index]

    obstacle_area = 0

    for a, b, ow, oh in blocks:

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


# =========================================================
# A* ROUTING
# =========================================================

def route(
    start,
    goal,
    costs,
    zones=None,
    obstacles=None
):

    layout = ZONES if zones is None else zones

    blocks = (
        OBSTACLES
        if obstacles is None
        else obstacles
    )

    start = tuple(map(int, start))
    goal = tuple(map(int, goal))

    if not valid(
        start[0] + 0.01,
        start[1] + 0.01,
        layout,
        blocks
    ):
        return []

    if not valid(
        goal[0] + 0.01,
        goal[1] + 0.01,
        layout,
        blocks
    ):
        return []

    q = [(0, 0, start)]

    prev = {}

    dist = {
        start: 0
    }

    while q:

        _, g, u = heapq.heappop(q)

        if g != dist[u]:
            continue

        if u == goal:

            path = [u]

            while u in prev:

                u = prev[u]

                path.append(u)

            return path[::-1]

        for dx, dy in [
            (1, 0),
            (-1, 0),
            (0, 1),
            (0, -1)
        ]:

            v = (
                u[0] + dx,
                u[1] + dy
            )

            if not valid(
                v[0] + 0.01,
                v[1] + 0.01,
                layout,
                blocks
            ):
                continue

            z = zone(
                v[0] + 0.01,
                v[1] + 0.01,
                layout
            )

            ng = (
                g
                + 1
                + max(0, costs.get(z, 0))
            )

            if ng < dist.get(v, 1e20):

                dist[v] = ng

                prev[v] = u

                heuristic = (
                    abs(v[0] - goal[0])
                    + abs(v[1] - goal[1])
                )

                heapq.heappush(
                    q,
                    (
                        ng + heuristic,
                        ng,
                        v
                    )
                )

    return []


# =========================================================
# SIMULATION ENGINE
# =========================================================

class Engine:

    def __init__(self):

        self.lock = threading.RLock()

        self.db = sqlite3.connect(
            Path(__file__).resolve().parent.parent
            / "events.db",
            check_same_thread=False
        )

        self.db.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY,
                ts TEXT,
                severity TEXT,
                zone TEXT,
                scenario TEXT,
                message TEXT,
                action TEXT,
                acknowledged INTEGER DEFAULT 0
            )
            """
        )

        self.db.commit()

        # Camera observation state

        self.camera_observation = None
        self.camera_assessment = None
        self.camera_prediction = None
        self.camera_previous = None
        self.camera_updated = None

        self.camera_history = deque(
            maxlen=120
        )

        self.camera_alert_level = None

        # Dynamic venue state

        self.venue = None
        self.venue_id = None

        self.width = DEMO_WIDTH
        self.height = DEMO_HEIGHT
        self.capacity = DEMO_CAPACITY

        self.layout_zones = list(ZONES)
        self.layout_exits = list(EXITS)
        self.layout_obstacles = list(OBSTACLES)

        self.zone_capacities = []
        self.exit_details = []

        self.reset()

    # =====================================================
    # LOAD VENUE CONFIGURATION
    # =====================================================

    def load_venue(self):

        venue = get_active_venue()

        self.venue = venue

        if venue is None:

            self.venue_id = None

            self.width = DEMO_WIDTH
            self.height = DEMO_HEIGHT
            self.capacity = DEMO_CAPACITY

            self.layout_zones = list(ZONES)

            self.layout_exits = list(EXITS)

            self.layout_obstacles = list(
                OBSTACLES
            )

            self.zone_capacities = [
                150,
                200,
                150,
                100
            ]

            self.exit_details = [
                {
                    "id": f"demo_exit_{i + 1}",
                    "name": f"Exit {i + 1}",
                    "x": x,
                    "y": y,
                    "width": 2,
                    "blocked": False
                }
                for i, (x, y) in enumerate(
                    EXITS
                )
            ]

            return

        self.venue_id = venue["id"]

        self.width = float(
            venue["width"]
        )

        self.height = float(
            venue["height"]
        )

        self.capacity = int(
            venue["capacity"]
        )

        configured_zones = venue.get(
            "zones",
            []
        )

        if configured_zones:

            self.layout_zones = [
                (
                    z["name"],
                    float(z["x"]),
                    float(z["y"]),
                    float(z["width"]),
                    float(z["height"])
                )
                for z in configured_zones
            ]

            self.zone_capacities = [
                int(
                    z.get(
                        "capacity",
                        self.capacity
                    )
                )
                for z in configured_zones
            ]

        else:

            self.layout_zones = [
                (
                    "General Area",
                    0,
                    0,
                    self.width,
                    self.height
                )
            ]

            self.zone_capacities = [
                self.capacity
            ]

        self.exit_details = [
            dict(e)
            for e in venue.get(
                "exits",
                []
            )
        ]

        self.layout_exits = [
            (
                float(e["x"]),
                float(e["y"])
            )
            for e in self.exit_details
        ]

        self.layout_obstacles = [
            (
                float(o["x"]),
                float(o["y"]),
                float(o["width"]),
                float(o["height"])
            )
            for o in venue.get(
                "obstacles",
                []
            )
        ]

    def venue_changed(self):

        current = get_active_venue()

        if current is None:
            return self.venue is not None

        if self.venue is None:
            return True

        return (
            current["id"] != self.venue["id"]
            or current["updated_at"]
            != self.venue["updated_at"]
        )

    def sync_venue(self):

        if self.venue_changed():
            self.reset()

    # =====================================================
    # GEOMETRY WRAPPERS
    # =====================================================

    def get_zone(self, x, y):

        return zone(
            x,
            y,
            self.layout_zones
        )

    def is_valid(self, x, y):

        return valid(
            x,
            y,
            self.layout_zones,
            self.layout_obstacles
        )

    def get_zone_area(self, index):

        return zone_area(
            index,
            self.layout_zones,
            self.layout_obstacles
        )

    def calculate_route(
        self,
        start,
        goal,
        costs
    ):

        return route(
            start,
            goal,
            costs,
            self.layout_zones,
            self.layout_obstacles
        )

    # =====================================================
    # EVENT LOGGING
    # =====================================================

    def event(
        self,
        sev,
        z,
        msg,
        action="Monitor conditions.",
        source="Simulation"
    ):

        with self.lock:

            scenario = (
                self.scenario
                if source == "Simulation"
                else source
            )

            self.db.execute(
                """
                INSERT INTO events (
                    ts,
                    severity,
                    zone,
                    scenario,
                    message,
                    action
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    time.strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    sev,
                    z,
                    scenario,
                    msg,
                    action
                )
            )

            self.db.commit()

    # =====================================================
    # RESET SIMULATION
    # =====================================================

    def reset(self):

        with self.lock:

            self.load_venue()

            self.last_t = 0

            self.running = False

            self.t = 0

            self.scenario = "Normal"

            self.blocked = {
                i
                for i, e in enumerate(
                    self.exit_details
                )
                if e.get("blocked", False)
            }

            self.agents = []

            self.hist = deque(
                maxlen=120
            )

            self.last = [
                0
            ] * len(self.layout_zones)

            self.scores = [
                0
            ] * len(self.layout_zones)

            self.alerted = {}

            self.evacuating = False

            self.speed = 1

            self.seed = random.Random(42)

            # Default population is limited by capacity.

            initial_population = min(
                DEMO_POPULATION,
                self.capacity
            )

            self.add(initial_population)

            self.sample()

    # =====================================================
    # RANDOM VALID POSITION
    # =====================================================

    def random_position(self):

        if not self.layout_zones:
            return None

        for _ in range(2000):

            _, x, y, w, h = self.seed.choice(
                self.layout_zones
            )

            px = self.seed.uniform(
                x,
                x + w
            )

            py = self.seed.uniform(
                y,
                y + h
            )

            if self.is_valid(px, py):

                return px, py

        return None

    # =====================================================
    # ADD CROWD
    # =====================================================

    def add(self, n):

        with self.lock:

            n = max(
                0,
                int(n)
            )

            active_count = sum(
                not a["done"]
                for a in self.agents
            )

            remaining_capacity = max(
                0,
                self.capacity - active_count
            )

            n = min(
                n,
                remaining_capacity
            )

            for _ in range(n):

                position = self.random_position()

                if position is None:
                    break

                x, y = position

                self.agents.append({
                    "x": x,
                    "y": y,
                    "tx": x,
                    "ty": y,
                    "v": (
                        0.8
                        + self.seed.random() * 0.5
                    ),
                    "angle": (
                        self.seed.random() * 6.28
                    ),
                    "done": False
                })

    # =====================================================
    # CROWD SAMPLING
    # =====================================================

    def sample(self):

        with self.lock:

            counts = [
                0
            ] * len(self.layout_zones)

            speeds = [
                0
            ] * len(self.layout_zones)

            dirs = [
                []
                for _ in self.layout_zones
            ]

            for a in self.agents:

                z = self.get_zone(
                    a["x"],
                    a["y"]
                )

                if z >= 0 and not a["done"]:

                    counts[z] += 1

                    speeds[z] += a["v"]

                    dirs[z].append(
                        a["angle"]
                    )

            zs = []

            for i, (
                name,
                x,
                y,
                w,
                h
            ) in enumerate(self.layout_zones):

                area = self.get_zone_area(i)

                d = counts[i] / area

                avg = (
                    speeds[i]
                    / max(1, counts[i])
                )

                growth = (
                    (
                        d - self.last[i]
                    )
                    / (
                        self.t - self.last_t
                    )
                    if self.t > self.last_t
                    else 0
                )

                opposing = (
                    1 - abs(
                        sum(
                            math.cos(a)
                            for a in dirs[i]
                        )
                    ) / max(
                        1,
                        counts[i]
                    )
                    if counts[i]
                    else 0
                )

                slowdown = (
                    max(
                        0,
                        1 - avg / 1.3
                    )
                    if counts[i]
                    else 0
                )

                blocked_ratio = (
                    len(self.blocked)
                    / max(
                        1,
                        len(self.layout_exits)
                    )
                )

                s = risk(
                    d,
                    slowdown,
                    opposing,
                    growth,
                    blocked_ratio
                )

                prev = self.scores[i]

                self.scores[i] = s

                pred = forecast(
                    d,
                    growth,
                    slowdown,
                    opposing,
                    blocked_ratio
                )

                capacity = (
                    self.zone_capacities[i]
                    if i < len(
                        self.zone_capacities
                    )
                    else self.capacity
                )

                zs.append({
                    "name": name,
                    "count": counts[i],
                    "density": round(d, 2),
                    "speed": round(avg, 2),
                    "risk": s,
                    "predicted": pred,
                    "level": level(s),
                    "growth": round(
                        growth,
                        3
                    ),
                    "opposing": round(
                        opposing,
                        2
                    ),
                    "factors": factors(
                        d,
                        slowdown,
                        opposing,
                        growth,
                        blocked_ratio
                    ),
                    "forecast_horizon": 15,
                    "area": area,
                    "capacity": capacity,
                    "occupancy_percent": round(
                        counts[i]
                        / max(1, capacity)
                        * 100,
                        1
                    )
                })

                if s >= 50 and prev < 50:

                    self.event(
                        level(s),
                        name,
                        (
                            f"{level(s)} crowd "
                            f"risk in {name}."
                        ),
                        (
                            "Reduce inflow and "
                            "inspect nearby exits."
                        )
                    )

            self.last = [
                z["count"] / z["area"]
                for z in zs
            ]

            self.last_t = self.t

            self.zones = zs

            self.hist.append({
                "t": round(
                    self.t,
                    1
                ),
                "risk": max(
                    self.scores,
                    default=0
                ),
                "density": round(
                    max(
                        (
                            z["density"]
                            for z in zs
                        ),
                        default=0
                    ),
                    2
                )
            })

    # =====================================================
    # CAMERA OBSERVATIONS
    # =====================================================

    def update_camera(self, observation):

        if not isinstance(
            observation,
            dict
        ):
            return

        with self.lock:

            assessment = camera_risk(
                observation
            )

            if not assessment.get(
                "available"
            ):

                self.camera_observation = dict(
                    observation
                )

                self.camera_assessment = assessment

                self.camera_prediction = None

                self.camera_previous = None

                self.camera_updated = None

                self.camera_alert_level = None

                return

            timestamp = observation.get(
                "updated"
            )

            if timestamp is None:
                return

            try:

                timestamp = float(
                    timestamp
                )

            except (
                TypeError,
                ValueError
            ):
                return

            if not math.isfinite(
                timestamp
            ):
                return

            if timestamp == self.camera_updated:
                return

            score = assessment["score"]

            prediction = None

            if self.camera_previous is not None:

                (
                    previous_score,
                    previous_time
                ) = self.camera_previous

                elapsed = (
                    timestamp
                    - previous_time
                )

                if elapsed > 0:

                    prediction = camera_forecast(
                        score,
                        previous_score,
                        elapsed
                    )

            self.camera_observation = dict(
                observation
            )

            self.camera_assessment = assessment

            self.camera_prediction = prediction

            self.camera_previous = (
                score,
                timestamp
            )

            self.camera_updated = timestamp

            self.camera_history.append({
                "ts": timestamp,
                "count": assessment["count"],
                "risk": score,
                "level": assessment["level"],
                "peak_cell_count": (
                    assessment[
                        "peak_cell_count"
                    ]
                )
            })

            current_level = assessment["level"]

            if (
                score >= 50
                and current_level
                != self.camera_alert_level
            ):

                self.event(
                    current_level,
                    "Camera View",
                    (
                        "Camera concentration "
                        "indicator: "
                        f"{current_level}."
                    ),
                    (
                        "Review the camera feed "
                        "and verify conditions "
                        "with on-site personnel."
                    ),
                    source="Camera"
                )

            self.camera_alert_level = (
                current_level
            )

    def camera_state(self):

        with self.lock:

            return {
                "observation": (
                    dict(
                        self.camera_observation
                    )
                    if self.camera_observation
                    is not None
                    else None
                ),
                "assessment": (
                    dict(
                        self.camera_assessment
                    )
                    if self.camera_assessment
                    is not None
                    else None
                ),
                "prediction": (
                    dict(
                        self.camera_prediction
                    )
                    if self.camera_prediction
                    is not None
                    else None
                ),
                "history": list(
                    self.camera_history
                ),
                "updated": self.camera_updated,
                "calibrated": False,
                "validated": False
            }

    # =====================================================
    # SIMULATION TICK
    # =====================================================

    def tick(self, dt=0.25):

        with self.lock:

            self.sync_venue()

            if not self.running:
                return

            dt *= self.speed

            self.t += dt

            route_cache = {}

            for a in self.agents:

                if a["done"]:
                    continue

                if self.evacuating:

                    opts = []

                    for i, (
                        x,
                        y
                    ) in enumerate(
                        self.layout_exits
                    ):

                        if i in self.blocked:
                            continue

                        opts.append(
                            (
                                math.hypot(
                                    a["x"] - x,
                                    a["y"] - y
                                ),
                                i,
                                x,
                                y
                            )
                        )

                    if not opts:
                        continue

                    opts.sort()

                    selected_path = None

                    for _, i, x, y in opts:

                        if math.hypot(
                            x - a["x"],
                            y - a["y"]
                        ) < 0.8:

                            a["done"] = True

                            break

                        key = (
                            int(a["x"]),
                            int(a["y"]),
                            i
                        )

                        if key not in route_cache:

                            route_cache[key] = (
                                self.calculate_route(
                                    (
                                        a["x"],
                                        a["y"]
                                    ),
                                    (x, y),
                                    {
                                        j: s / 20
                                        for j, s in
                                        enumerate(
                                            self.scores
                                        )
                                    }
                                )
                            )

                        path = route_cache[key]

                        if len(path) > 1:

                            selected_path = path

                            break

                    if a["done"]:
                        continue

                    if selected_path:

                        a["tx"] = (
                            selected_path[1][0]
                            + 0.5
                        )

                        a["ty"] = (
                            selected_path[1][1]
                            + 0.5
                        )

                    else:

                        a["tx"] = a["x"]
                        a["ty"] = a["y"]

                        continue

                elif math.hypot(
                    a["tx"] - a["x"],
                    a["ty"] - a["y"]
                ) < 0.4:

                    position = None

                    if self.scenario in (
                        "Surge",
                        "Bottleneck"
                    ):

                        corridor_zones = [
                            z
                            for z in self.layout_zones
                            if (
                                "corridor"
                                in z[0].lower()
                            )
                        ]

                        if corridor_zones:

                            _, x, y, w, h = (
                                corridor_zones[0]
                            )

                            for _ in range(50):

                                px = self.seed.uniform(
                                    x,
                                    x + w
                                )

                                py = self.seed.uniform(
                                    y,
                                    y + h
                                )

                                if self.is_valid(
                                    px,
                                    py
                                ):

                                    position = (
                                        px,
                                        py
                                    )

                                    break

                    if position is None:

                        position = (
                            self.random_position()
                        )

                    if position is not None:

                        a["tx"], a["ty"] = (
                            position
                        )

                dx = a["tx"] - a["x"]

                dy = a["ty"] - a["y"]

                length = math.hypot(
                    dx,
                    dy
                ) or 1

                z = self.get_zone(
                    a["x"],
                    a["y"]
                )

                d = (
                    self.zones[z]["density"]
                    if z >= 0
                    else 0
                )

                v = (
                    0.9
                    + 0.2 * math.cos(
                        a["angle"]
                    )
                ) / (
                    1 + d * 0.65
                )

                step = min(
                    length,
                    v * dt
                )

                nx = (
                    a["x"]
                    + dx / length * step
                )

                ny = (
                    a["y"]
                    + dy / length * step
                )

                if self.is_valid(nx, ny):

                    a["x"] = nx
                    a["y"] = ny
                    a["v"] = v

                    a["angle"] = math.atan2(
                        dy,
                        dx
                    )

                else:

                    a["v"] = 0

                    if not self.evacuating:

                        a["tx"] = a["x"]
                        a["ty"] = a["y"]

            self.sample()

    # =====================================================
    # ROUTE VISUALIZATION
    # =====================================================

    def paths(self):

        with self.lock:

            costs = {
                i: z["risk"] / 20
                for i, z in enumerate(
                    self.zones
                )
            }

            result = []

            start = (
                self.width / 2,
                self.height / 2
            )

            if not self.is_valid(
                start[0],
                start[1]
            ):

                for _, x, y, w, h in (
                    self.layout_zones
                ):

                    candidate = (
                        x + w / 2,
                        y + h / 2
                    )

                    if self.is_valid(
                        candidate[0],
                        candidate[1]
                    ):

                        start = candidate

                        break

            for i, (
                x,
                y
            ) in enumerate(
                self.layout_exits
            ):

                if i in self.blocked:
                    continue

                path = self.calculate_route(
                    start,
                    (x, y),
                    costs
                )

                result.append({
                    "exit": i + 1,
                    "path": path
                })

            return result

    # =====================================================
    # FRONTEND STATE
    # =====================================================

    def state(self):

        with self.lock:

            self.sync_venue()

            population = sum(
                not a["done"]
                for a in self.agents
            )

            evacuated = sum(
                a["done"]
                for a in self.agents
            )

            return {
                "running": self.running,
                "t": round(self.t, 1),
                "scenario": self.scenario,
                "blocked": sorted(
                    self.blocked
                ),
                "evacuating": self.evacuating,
                "speed": self.speed,

                "agents": [
                    {
                        k: a[k]
                        for k in (
                            "x",
                            "y",
                            "done"
                        )
                    }
                    for a in self.agents
                ],

                "zones": self.zones,

                "history": list(
                    self.hist
                ),

                "routes": self.paths(),

                "exits": self.layout_exits,

                "obstacles": (
                    self.layout_obstacles
                ),

                "geometry": self.layout_zones,

                "camera": self.camera_state(),

                # Dynamic venue information

                "venue_mode": (
                    "custom"
                    if self.venue
                    else "demo"
                ),

                "venue_id": self.venue_id,

                "venue_name": (
                    self.venue["name"]
                    if self.venue
                    else "CrowdRipple Demo Venue"
                ),

                "venue_width": self.width,

                "venue_height": self.height,

                "venue_capacity": self.capacity,

                "population": population,

                "evacuated": evacuated,

                "occupancy_percent": round(
                    population
                    / max(1, self.capacity)
                    * 100,
                    1
                ),

                "exit_details": (
                    self.exit_details
                ),

                "venue_config": self.venue
            }

    # =====================================================
    # EVENT HISTORY
    # =====================================================

    def events(self):

        with self.lock:

            self.db.row_factory = (
                sqlite3.Row
            )

            return [
                dict(r)
                for r in self.db.execute(
                    """
                    SELECT *
                    FROM events
                    ORDER BY id DESC
                    LIMIT 300
                    """
                )
            ]