
import React, {
  useEffect,
  useState,
  useRef
} from "react";

const api = import.meta.env.VITE_API_URL || 'https://crowdripple-ai.onrender.com';

export default function Vision() {
  const [kind, K] = useState("video");
  const [file, F] = useState(null);
  const [url, U] = useState("");
  const [line, L] = useState(0.5);
  const [permit, P] = useState(false);
  const [s, S] = useState({});
  const [err, E] = useState("");
  const [busy, B] = useState(false);
  const [preview, V] = useState("");
  const [heat, H] = useState(true);

  const cameraRef = useRef(null);
  const streamRef = useRef(null);
  const timerRef = useRef(null);
  const sessionRef = useRef(0);
  const mountedRef = useRef(true);

  const running =
    s.status === "running" ||
    s.status === "starting" ||
    s.status === "stopping";

  function releaseCamera() {
    sessionRef.current += 1;

    clearInterval(timerRef.current);
    timerRef.current = null;

    if (streamRef.current) {
      streamRef.current.getTracks().forEach(
        track => track.stop()
      );

      streamRef.current = null;
    }

    if (cameraRef.current) {
      cameraRef.current.srcObject = null;
    }
  }

  useEffect(() => {
    mountedRef.current = true;

    return () => {
      mountedRef.current = false;
      releaseCamera();
    };
  }, []);

  useEffect(() => {
    let live = true;
    let pending = false;

    async function poll() {
      if (pending) return;

      pending = true;

      try {
        const r = await fetch(
          api + "/vision/status",
          { cache: "no-store" }
        );

        if (!r.ok) {
          throw Error("Vision service unavailable");
        }

        const j = await r.json();

        if (live) S(j);

      } catch {
        if (live) {
          E("Vision service unavailable");
        }

      } finally {
        pending = false;
      }
    }

    poll();

    const timer = setInterval(
      poll,
      1000
    );

    return () => {
      live = false;
      clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    let active = true;
    let previous = "";
    let pending = false;

    async function loadPreview() {
      if (s.status !== "running") {
        if (active) V("");
        return;
      }

      if (pending) return;

      pending = true;

      try {
        const r = await fetch(
          api + "/vision/preview?t=" + Date.now(),
          { cache: "no-store" }
        );

        if (!r.ok) return;

        const blob = await r.blob();

        if (!active) return;

        const next = URL.createObjectURL(blob);

        if (previous) {
          URL.revokeObjectURL(previous);
        }

        previous = next;
        V(next);

      } catch {
        // Keep the last available frame.
      } finally {
        pending = false;
      }
    }

    loadPreview();

    const timer = setInterval(
      loadPreview,
      1000
    );

    return () => {
      active = false;
      clearInterval(timer);

      if (previous) {
        URL.revokeObjectURL(previous);
      }
    };
  }, [s.status]);

  useEffect(() => {
    if (
      streamRef.current &&
      ["error", "cancelled", "completed"].includes(s.status)
    ) {
      releaseCamera();

      if (s.status === "error") {
        E(s.reason || "Webcam analysis failed");
      }
    }
  }, [s.status, s.reason]);

  async function start() {
    try {
      E("");
      B(true);

      let source = url;

      if (kind === "webcam") {
        if (!navigator.mediaDevices?.getUserMedia) {
          throw Error(
            "Camera requires HTTPS and browser permission."
          );
        }

        releaseCamera();

        const stream =
          await navigator.mediaDevices.getUserMedia({
            video: {
              facingMode: { ideal: "environment" },
              width: { ideal: 640 },
              height: { ideal: 480 }
            },
            audio: false
          });

        if (!mountedRef.current) {
          stream.getTracks().forEach(
            track => track.stop()
          );
          return;
        }

        streamRef.current = stream;

        if (!cameraRef.current) {
          throw Error("Camera preview unavailable");
        }

        cameraRef.current.srcObject = stream;

        await cameraRef.current.play();

        source = "browser";
      }

      if (kind === "video") {
        if (!file) {
          throw Error("Choose a video first");
        }

        const ext = file.name
          .split(".")
          .pop()
          .toLowerCase();

        const r = await fetch(
          api + "/vision/upload?ext=" +
          encodeURIComponent(ext),
          {
            method: "POST",
            body: file
          }
        );

        const j = await r.json();

        if (!r.ok) {
          throw Error(j.detail || "Upload failed");
        }

        source = j.id;
      }

      const r = await fetch(
        api + "/vision/start",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            kind,
            source,
            line: Number(line),
            permission: permit
          })
        }
      );

      const j = await r.json();

      if (!r.ok) {
        throw Error(j.detail || "Analysis could not start");
      }

      S(j);

      if (kind === "webcam") {
        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext("2d");

        if (!ctx) {
          throw Error("Camera canvas unavailable");
        }

        const session = ++sessionRef.current;
        let sending = false;

        async function sendFrame() {
          const video = cameraRef.current;

          if (
            sending ||
            !video ||
            video.readyState < 2 ||
            !video.videoWidth ||
            !video.videoHeight ||
            session !== sessionRef.current
          ) return;

          sending = true;

          try {
            canvas.width = 640;

            canvas.height = Math.max(
              1,
              Math.round(
                640 * video.videoHeight / video.videoWidth
              )
            );

            ctx.drawImage(
              video,
              0,
              0,
              canvas.width,
              canvas.height
            );

            const blob = await new Promise(resolve =>
              canvas.toBlob(
                resolve,
                "image/jpeg",
                0.7
              )
            );

            if (
              !blob ||
              session !== sessionRef.current
            ) return;

            const response = await fetch(
              api + "/vision/frame",
              {
                method: "POST",
                headers: {
                  "Content-Type": "image/jpeg"
                },
                body: blob
              }
            );

            if (!response.ok) {
              const detail = await response.json()
                .catch(() => ({}));

              throw Error(
                detail.detail || "Webcam frame upload failed"
              );
            }

            if (session === sessionRef.current) {
              E("");
            }

          } catch (error) {
            if (session === sessionRef.current) {
              E(error.message);
            }

          } finally {
            sending = false;
          }
        }

        timerRef.current = setInterval(
          sendFrame,
          500
        );

        sendFrame();
      }

    } catch (e) {
      releaseCamera();

      E(
        e.name === "NotAllowedError"
          ? "Camera permission denied. Allow camera access in browser settings."
          : e.message
      );

    } finally {
      B(false);
    }
  }

  async function stop() {
    releaseCamera();

    try {
      E("");

      const r = await fetch(
        api + "/vision/stop",
        { method: "POST" }
      );

      if (!r.ok) {
        throw Error("Could not stop worker");
      }

      S(await r.json());

    } catch {
      E("Could not stop worker");
    }
  }

  const metrics = [
    {
      label: "Visible people",
      value: s.count ?? "—"
    },
    {
      label: "Left to right",
      value: s.entries ?? "—"
    },
    {
      label: "Right to left",
      value: s.exits ?? "—"
    },
    {
      label: "Processing FPS",
      value: s.fps ?? "—"
    }
  ];

  return (
    <section className="vision-page">

      <style>{`
        .vision-page {
          display: flex;
          flex-direction: column;
          gap: 18px;
        }

        .vision-panel {
          border: 1px solid #334155;
          border-radius: 14px;
          padding: 20px;
          background: #eceef1;
          color: #0f172a;
        }

        .vision-panel h2,
        .vision-panel h3 {
          margin: 0 0 12px;
          color: #0f172a;
        }

        .vision-muted {
          color: #334155;
          font-size: 13px;
          line-height: 1.6;
        }

        .vision-controls {
          display: flex;
          flex-wrap: wrap;
          gap: 14px;
          align-items: end;
          margin: 16px 0;
        }

        .vision-controls label {
          display: flex;
          flex-direction: column;
          gap: 6px;
          font-size: 13px;
          color: #0f172a;
        }

        .vision-controls input,
        .vision-controls select {
          background: #0b1220;
          color: #f1f5f9;
          border: 1px solid #475569;
          border-radius: 8px;
          padding: 10px;
        }

        .vision-controls input::placeholder {
          color: #cbd5e1;
          opacity: 1;
        }

        .vision-actions {
          display: flex;
          gap: 10px;
          flex-wrap: wrap;
          margin-top: 16px;
        }

        .vision-actions button {
          padding: 10px 18px;
          border: none;
          border-radius: 8px;
          cursor: pointer;
          font-weight: 600;
        }

        .vision-actions .vision-start {
          background: #22c55e;
          color: #052e16;
        }

        .vision-actions .vision-stop {
          background: #334155;
          color: #ffffff;
        }

        .vision-actions .vision-stop:hover:not(:disabled) {
          background: #1e293b;
          color: #ffffff;
        }

        .vision-actions button:disabled {
          opacity: 1;
          cursor: not-allowed;
        }

        .vision-actions .vision-start:disabled {
          background: #bbdfc7;
          color: #14532d;
        }

        .vision-actions .vision-stop:disabled {
          background: #64748b;
          color: #ffffff;
          opacity: 1;
        }

        .vision-metrics {
          display: grid;
          grid-template-columns:
            repeat(auto-fit, minmax(130px, 1fr));
          gap: 12px;
        }

        .vision-metric {
          border: 1px solid #334155;
          border-radius: 12px;
          padding: 16px;
          background: #162235;
          color: #f8fafc;
        }

        .vision-metric .vision-muted {
          color: #cbd5e1;
        }

        .vision-metric strong {
          display: block;
          font-size: 28px;
          color: #f8fafc;
          margin-top: 5px;
        }

        .vision-preview {
          width: 100%;
          min-height: 220px;
          border-radius: 10px;
          background: #080f1c;
          display: flex;
          align-items: center;
          justify-content: center;
          overflow: hidden;
          color: #e2e8f0;
        }

        .vision-preview img {
          width: 100%;
          display: block;
        }

        .vision-status {
          display: inline-block;
          padding: 5px 12px;
          border-radius: 20px;
          background: #334155;
          color: #f1f5f9;
          font-size: 12px;
          text-transform: uppercase;
        }

        .vision-status.running {
          background: #14532d;
          color: #bbf7d0;
        }

        .vision-error {
          color: #b91c1c;
        }

        .vision-track {
          display: flex;
          justify-content: space-between;
          flex-wrap: wrap;
          gap: 8px;
          padding: 10px 0;
          border-bottom: 1px solid #334155;
          font-size: 13px;
          color: #0f172a;
        }
      `}</style>

      <div className="vision-panel">

        <h2>Camera and video analysis</h2>

        <p className="vision-muted">
          Local AI person detection and tracking.
          Counts are estimates, not verified
          occupancy. No face identification.
        </p>

        <div className="vision-controls">

          <label>
            Input source

            <select
              value={kind}
              disabled={running || busy}
              onChange={e => K(e.target.value)}
            >
              <option value="video">
                Uploaded video
              </option>

              <option value="webcam">
                Local webcam
              </option>

              <option value="rtsp">
                Authorized RTSP
              </option>
            </select>
          </label>

          {kind === "video" && (
            <label>
              Video file

              <input
                type="file"
                accept="video/*"
                disabled={running || busy}
                onChange={e =>
                  F(e.target.files[0] || null)
                }
              />
            </label>
          )}

          {kind === "rtsp" && (
            <label>
              RTSP source

              <input
                type="password"
                placeholder="RTSP URL"
                value={url}
                disabled={running || busy}
                onChange={e => U(e.target.value)}
              />
            </label>
          )}

          <label>
            Counting line position

            <input
              type="number"
              min="0.01"
              max="0.99"
              step="0.01"
              value={line}
              disabled={running || busy}
              onChange={e => L(e.target.value)}
            />
          </label>

        </div>

        <label>
          <input
            type="checkbox"
            checked={permit}
            disabled={running || busy}
            onChange={e => P(e.target.checked)}
          />

          {" "}I have permission to analyze this input
        </label>

        <div className="vision-actions">

          <button
            className="vision-start"
            disabled={!permit || running || busy}
            onClick={start}
          >
            {busy ? "Starting..." : "Start analysis"}
          </button>

          <button
            className="vision-stop"
            disabled={!running}
            onClick={stop}
          >
            Cancel analysis
          </button>

        </div>

        {err && (
          <p className="vision-error">
            {err}
          </p>
        )}

      </div>

      <div className="vision-panel">

        <h3>Live camera monitor</h3>

        <span
          className={
            "vision-status " + (s.status || "")
          }
        >
          {s.status || "Unavailable"}
        </span>

        <video
          ref={cameraRef}
          autoPlay
          muted
          playsInline
          style={{
            display: kind === "webcam" && busy
              ? "block"
              : "none",
            width: "100%",
            borderRadius: 10,
            marginTop: 14
          }}
        />

        <div
          className="vision-preview"
          style={{ marginTop: 14 }}
        >

          {running && preview ? (
            <img
              src={preview}
              alt="Live person detection preview"
            />
          ) : (
            <span>
              No active camera preview
            </span>
          )}

        </div>

        <p className="vision-muted">
          Green boxes indicate detected people.
          The vertical line is the counting boundary.
          Shaded areas indicate relative concentration.
        </p>

        <p className="vision-muted">
          {s.reason}
        </p>

      </div>

      <div className="vision-metrics">

        {metrics.map(m => (
          <div
            className="vision-metric"
            key={m.label}
          >

            <span className="vision-muted">
              {m.label}
            </span>

            <strong>
              {m.value}
            </strong>

          </div>
        ))}

      </div>

      <div className="vision-panel">

        <h3>Concentration analysis</h3>

        <p>
          {s.risk || "Awaiting analysis"}
        </p>

        <p className="vision-muted">
          Relative concentration is calculated
          from detections within image-grid cells.
          It is not a physical crowd-density
          measurement or verified safety alert.
        </p>

        <p className="vision-muted">
          Progress: {
            s.progress == null
              ? "Live / unavailable"
              : Number(s.progress).toFixed(1) + "%"
          }
        </p>

        <p className="vision-muted">
          Last update: {
            s.updated
              ? new Date(
                  s.updated * 1000
                ).toLocaleTimeString()
              : "—"
          }
        </p>

      </div>

      <div className="vision-panel">

        <h3>Tracked people</h3>

        {(s.tracks || []).length === 0 && (
          <p className="vision-muted">
            No active tracks.
          </p>
        )}

        {(s.tracks || [])
          .slice(0, 30)
          .map((t, i) => (

            <div
              className="vision-track"
              key={t.id ?? i}
            >

              <span>
                Track {t.id ?? "Unassigned"}
              </span>

              <span>
                Confidence: {
                  (Number(t.confidence) * 100)
                    .toFixed(1)
                }%
              </span>

              <span>
                Movement: {
                  Math.abs(t.dx) < 0.001
                    ? "Stationary"
                    : t.dx > 0
                      ? "Right"
                      : "Left"
                }
              </span>

            </div>

          ))}

      </div>

      <p className="vision-muted">
        Academic prototype only.
        Not a certified emergency management system.
      </p>

    </section>
  );
}
