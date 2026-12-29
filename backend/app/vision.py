
"""Local opt-in vision processing without identity recognition."""

import threading
import time
import math
import queue

from copy import deepcopy
from pathlib import Path


class Vision:
    def __init__(self):
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = None
        self.frame = None
        self.webcam_frames = queue.Queue(maxsize=1)

        self.result = {
            "status": "unavailable",
            "count": None,
            "entries": 0,
            "exits": 0,
            "tracks": [],
            "progress": None,
            "updated": None,
            "fps": 0,
            "line": 0.5,
            "risk": "Unknown",
            "heatmap": [],
            "reason": "Configure a local model and input first."
        }

    def status(self):
        with self.lock:
            return deepcopy(self.result)

    def update(self, **kw):
        with self.lock:
            self.result.update(kw)

    def preview(self):
        with self.lock:
            return self.frame

    def submit_frame(self, data):
        with self.lock:
            if (
                self.result.get("kind") != "webcam"
                or self.result["status"] not in (
                    "starting",
                    "running"
                )
                or self.stop.is_set()
            ):
                raise ValueError("No active webcam session")

            try:
                self.webcam_frames.get_nowait()
            except queue.Empty:
                pass

            try:
                self.webcam_frames.put_nowait(data)
            except queue.Full:
                pass

    def cancel(self):
        with self.lock:
            worker = self.thread

            if worker and worker.is_alive():
                self.stop.set()

                if self.result["status"] in (
                    "starting",
                    "running"
                ):
                    self.result["status"] = "stopping"
                    self.result["reason"] = (
                        "Stopping vision processing."
                    )

        if (
            worker
            and worker.is_alive()
            and worker is not threading.current_thread()
        ):
            worker.join(timeout=3)

        return self.status()

    def start(self, source, kind, line=0.5):
        model = (
            Path(__file__).resolve().parents[1]
            / "models"
            / "person.pt"
        )

        if not model.is_file():
            raise ValueError(
                "Place licensed YOLO weights at "
                "backend/models/person.pt first"
            )

        try:
            import cv2
            from ultralytics import YOLO
        except ImportError as exc:
            raise ValueError(
                "Install optional vision dependencies first"
            ) from exc

        if kind not in ("video", "webcam", "rtsp"):
            raise ValueError("Invalid input mode")

        if kind == "rtsp" and not str(source).startswith(
            ("rtsp://", "rtsps://")
        ):
            raise ValueError("RTSP URL required")

        try:
            line = float(line)
        except (TypeError, ValueError):
            raise ValueError("Invalid counting line")

        if not math.isfinite(line) or not 0 < line < 1:
            raise ValueError(
                "Counting line must be between 0 and 1"
            )

        if kind == "webcam":
            source = None

        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError(
                    "A vision job is already active"
                )

            self.stop.clear()
            self.frame = None

            while True:
                try:
                    self.webcam_frames.get_nowait()
                except queue.Empty:
                    break

            self.result = {
                "status": "starting",
                "kind": kind,
                "count": None,
                "entries": 0,
                "exits": 0,
                "tracks": [],
                "progress": None,
                "updated": None,
                "fps": 0,
                "line": line,
                "risk": "Unknown",
                "heatmap": [],
                "reason": "Loading detection model."
            }

            self.thread = threading.Thread(
                target=self.run,
                args=(
                    str(model),
                    source,
                    kind,
                    line
                ),
                daemon=True
            )

            self.thread.start()

            return deepcopy(self.result)

    def run(self, model, source, kind, line):
        cap = None

        try:
            import cv2
            import numpy as np
            from ultralytics import YOLO

            detector = YOLO(model)

            if self.stop.is_set():
                self.update(
                    status="cancelled",
                    reason="Vision processing cancelled."
                )
                return

            if kind != "webcam":
                cap = cv2.VideoCapture(source)

                if not cap.isOpened():
                    raise RuntimeError("Cannot open input")

            total = (
                cap.get(cv2.CAP_PROP_FRAME_COUNT)
                if kind == "video"
                else 0
            )

            if kind == "webcam":
                self.update(
                    status="running",
                    reason="Waiting for browser camera frames."
                )

            previous = {}
            stable_sides = {}
            last_seen = {}

            entries = 0
            exits = 0
            frames = 0

            cols = 8
            rows = 5

            margin = 0.02
            left_boundary = max(0.0, line - margin)
            right_boundary = min(1.0, line + margin)

            start = time.monotonic()

            while not self.stop.is_set():
                if kind == "webcam":
                    try:
                        data = self.webcam_frames.get(timeout=0.5)
                    except queue.Empty:
                        continue

                    frame = cv2.imdecode(
                        np.frombuffer(data, dtype=np.uint8),
                        cv2.IMREAD_COLOR
                    )

                    ok = frame is not None

                    if not ok:
                        continue
                else:
                    ok, frame = cap.read()

                if not ok:
                    if kind == "video":
                        break

                    raise RuntimeError("Feed interrupted")

                if self.stop.is_set():
                    break

                h, w = frame.shape[:2]

                if h <= 0 or w <= 0:
                    continue

                result = detector.track(
                    frame,
                    persist=True,
                    tracker="bytetrack.yaml",
                    classes=[0],
                    device="cpu",
                    imgsz=640,
                    verbose=False
                )[0]

                if self.stop.is_set():
                    break

                tracks = []
                current = {}
                now = time.monotonic()

                heatmap = [
                    [0 for _ in range(cols)]
                    for _ in range(rows)
                ]

                boxes = result.boxes

                if boxes is not None:
                    for box in boxes:
                        xy = box.xyxy[0].tolist()
                        conf = float(box.conf[0])

                        tid = (
                            int(box.id[0])
                            if box.id is not None
                            else None
                        )

                        x1 = max(
                            0.0,
                            min(1.0, xy[0] / w)
                        )

                        y1 = max(
                            0.0,
                            min(1.0, xy[1] / h)
                        )

                        x2 = max(
                            0.0,
                            min(1.0, xy[2] / w)
                        )

                        y2 = max(
                            0.0,
                            min(1.0, xy[3] / h)
                        )

                        cx = (x1 + x2) / 2
                        cy = (y1 + y2) / 2

                        dx = 0.0
                        dy = 0.0

                        if tid is not None:
                            if tid in previous:
                                px, py = previous[tid]

                                dx = cx - px
                                dy = cy - py

                            if cx < left_boundary:
                                side = "left"

                            elif cx > right_boundary:
                                side = "right"

                            else:
                                side = None

                            old_side = stable_sides.get(tid)

                            if side is not None:
                                if (
                                    old_side == "left"
                                    and side == "right"
                                ):
                                    entries += 1

                                elif (
                                    old_side == "right"
                                    and side == "left"
                                ):
                                    exits += 1

                                stable_sides[tid] = side

                            current[tid] = (cx, cy)
                            last_seen[tid] = now

                        gx = min(
                            cols - 1,
                            max(0, int(cx * cols))
                        )

                        gy = min(
                            rows - 1,
                            max(0, int(cy * rows))
                        )

                        heatmap[gy][gx] += 1

                        tracks.append({
                            "id": tid,
                            "box": [
                                x1,
                                y1,
                                x2,
                                y2
                            ],
                            "confidence": round(conf, 3),
                            "dx": round(dx, 5),
                            "dy": round(dy, 5)
                        })

                previous = current

                expired = [
                    tid
                    for tid, seen in last_seen.items()
                    if now - seen > 5
                ]

                for tid in expired:
                    last_seen.pop(tid, None)
                    stable_sides.pop(tid, None)

                frames += 1
                count = len(tracks)

                peak_cell = max(
                    max(row) for row in heatmap
                )

                if count == 0:
                    risk = "No detections"

                elif peak_cell >= 4:
                    risk = "High concentration"

                elif peak_cell >= 2:
                    risk = "Elevated concentration"

                else:
                    risk = "Low concentration"

                overlay = frame.copy()

                for gy in range(rows):
                    for gx in range(cols):
                        n = heatmap[gy][gx]

                        if n == 0:
                            continue

                        x1 = int(gx * w / cols)
                        y1 = int(gy * h / rows)

                        x2 = int((gx + 1) * w / cols)
                        y2 = int((gy + 1) * h / rows)

                        if n >= 4:
                            color = (0, 0, 255)

                        elif n >= 2:
                            color = (0, 165, 255)

                        else:
                            color = (0, 220, 180)

                        cv2.rectangle(
                            overlay,
                            (x1, y1),
                            (x2, y2),
                            color,
                            -1
                        )

                frame = cv2.addWeighted(
                    overlay,
                    0.20,
                    frame,
                    0.80,
                    0
                )

                line_x = int(line * w)

                cv2.line(
                    frame,
                    (line_x, 0),
                    (line_x, h),
                    (255, 220, 0),
                    2
                )

                for track in tracks:
                    x1, y1, x2, y2 = track["box"]

                    x1 = int(x1 * w)
                    y1 = int(y1 * h)
                    x2 = int(x2 * w)
                    y2 = int(y2 * h)

                    tid = track["id"]
                    conf = track["confidence"]

                    label = (
                        f"ID {tid if tid is not None else '-'} "
                        f"{conf * 100:.1f}%"
                    )

                    cv2.rectangle(
                        frame,
                        (x1, y1),
                        (x2, y2),
                        (80, 220, 100),
                        2
                    )

                    cv2.putText(
                        frame,
                        label,
                        (x1, max(20, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (80, 220, 100),
                        2
                    )

                fps = round(
                    frames / max(0.001, now - start),
                    2
                )

                progress = (
                    min(100, 100 * frames / total)
                    if total > 0
                    else None
                )

                encoded, buffer = cv2.imencode(
                    ".jpg",
                    frame,
                    [cv2.IMWRITE_JPEG_QUALITY, 75]
                )

                with self.lock:
                    if self.stop.is_set():
                        break

                    if encoded:
                        self.frame = buffer.tobytes()

                    self.result.update({
                        "status": "running",
                        "count": count,
                        "tracks": tracks,
                        "entries": entries,
                        "exits": exits,
                        "progress": progress,
                        "fps": fps,
                        "updated": time.time(),
                        "width": w,
                        "height": h,
                        "line": line,
                        "risk": risk,
                        "heatmap": heatmap,
                        "reason": (
                            "Relative image-space analysis. "
                            "Not calibrated physical density."
                        )
                    })

            cancelled = self.stop.is_set()

            self.update(
                status=(
                    "cancelled"
                    if cancelled
                    else "completed"
                ),
                progress=(
                    self.result.get("progress")
                    if cancelled
                    else (
                        100 if kind == "video" else None
                    )
                ),
                tracks=[],
                reason=(
                    "Vision processing cancelled."
                    if cancelled
                    else "Vision analysis completed."
                )
            )

        except Exception as exc:
            self.update(
                status=(
                    "cancelled"
                    if self.stop.is_set()
                    else "error"
                ),
                count=None,
                tracks=[],
                risk="Unknown",
                reason=(
                    "Vision processing failed. Check model, "
                    "input and permissions. "
                    + type(exc).__name__
                )
            )

        finally:
            if cap is not None:
                cap.release()
                
