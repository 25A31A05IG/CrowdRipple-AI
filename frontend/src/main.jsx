
import React, { useState, useEffect } from 'react';
import { createRoot } from 'react-dom/client';

import {
  LayoutDashboard, Activity, ChartNoAxesCombined,
  Route, History, FileText, Settings, Play,
  Pause, RotateCcw, Building2
} from 'lucide-react';

import {
  ResponsiveContainer, LineChart, Line, XAxis,
  YAxis, Tooltip, CartesianGrid
} from 'recharts';

import './style.css';
import Vision from './Vision.jsx';
import VenueManager from './VenueManager.jsx';

const api = import.meta.env.VITE_API_URL || 'https://crowdripple-ai.onrender.com';
const pages = [
  'Overview', 'Live Simulation', 'Risk Analysis',
  'Evacuation Planning', 'Incident History', 'Reports',
  'Settings', 'Camera Analysis', 'Venue Management'
];

const icons = [
  LayoutDashboard, Activity, ChartNoAxesCombined,
  Route, History, FileText, Settings, Activity, Building2
];

const colors = {
  Low: '#23865a',
  Moderate: '#d9a520',
  High: '#e27828',
  Critical: '#c83c3c'
};

const scenarios = [
  'Normal', 'Surge', 'Blocked exit', 'Bottleneck', 'Evacuation'
];

function App() {
  const [page, P] = useState('Overview');
  const [s, S] = useState(null);
  const [err, E] = useState('');
  const [events, V] = useState([]);
  const [selected, Q] = useState(0);
  const [layer, L] = useState('Risk');
  const [demo, D] = useState(0);
  const [pop, N] = useState(100);
  const [showAgents, A] = useState(true);
  const [showRoutes, R] = useState(false);
  const [evaluation, EV] = useState(null);

  async function refresh() {
    try {
      const r = await fetch(api + '/state');
      if (!r.ok) throw new Error('Backend unavailable');

      const data = await r.json();
      S(data);
      E('');
      return data;
    } catch {
      E('Backend unavailable. Start FastAPI on port 8001.');
      return null;
    }
  }

  async function loadEvents() {
    try {
      const r = await fetch(api + '/events');
      if (!r.ok) return;

      const data = await r.json();
      V(Array.isArray(data) ? data : []);
    } catch {
      // Preserve the last loaded events.
    }
  }

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 500);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    loadEvents();
    const timer = setInterval(loadEvents, 2500);
    return () => clearInterval(timer);
  }, []);

  async function cmd(action, value) {
    try {
      const r = await fetch(api + '/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, value })
      });

      const data = await r.json();

      if (!r.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail : 'Command failed'
        );
      }

      S(data);
      E('');
      await loadEvents();
      return true;
    } catch (error) {
      E(error.message || 'Command failed.');
      return false;
    }
  }

  async function venueChanged() {
    const data = await refresh();
    Q(0);
    D(0);
    EV(null);

    if (data) {
      N(data.population ?? data.agents?.length ?? 100);
    }

    await loadEvents();
  }

  async function evaluate() {
    try {
      const r = await fetch(api + '/evaluate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          population: Math.max(20, Math.min(500,
            s?.agents?.filter(a => !a.done).length || 100)),
          blocked: s?.blocked || [],
          seed: 42
        })
      });

      const data = await r.json();
      if (!r.ok) throw new Error(
        typeof data.detail === 'string'
          ? data.detail : 'Evaluation failed.'
      );

      EV(data);
      E('');
    } catch (e) {
      E(e.message);
    }
  }

  async function acknowledge(id) {
    try {
      const r = await fetch(api + '/ack/' + id, { method: 'POST' });
      if (!r.ok) throw new Error();
      await loadEvents();
    } catch {
      E('Unable to acknowledge the incident.');
    }
  }

  const config = s?.venue_config || {};
  const width = Number(s?.venue_width || config.width || 32);
  const height = Number(s?.venue_height || config.height || 14);
  const capacity = Number(s?.capacity || config.capacity || 500);
  const custom = s?.venue_mode === 'custom';
  const venueName = s?.venue_name || 'Demo venue';

  const zones = s?.zones || [];
  const geometry = s?.geometry || [];
  const exits = s?.exits || [];
  const blocked = s?.blocked || [];
  const zone = zones[selected];

  const active = s?.agents?.filter(a => !a.done).length || 0;
  const camera = s?.camera || {};
  const observation = camera.observation || {};
  const assessment = camera.assessment || {};
  const prediction = camera.prediction || {};
  const cameraAvailable = assessment.available === true;
  const cameraLevel = assessment.level || 'Unavailable';
  const cameraHistory = Array.isArray(camera.history)
    ? camera.history : [];

  const area = width * height;
  const mapScale = Math.min(640 / width, 285 / height);
  const mapX = (680 - width * mapScale) / 2;
  const mapY = (325 - height * mapScale) / 2;

  const steps = [
    ['Start normal simulation', 'scenario', 'Normal'],
    ['Increase population', 'population',
      Math.min(capacity, 350)],
    ['Introduce surge', 'scenario', 'Surge'],
    ['Focus on congestion', 'scenario', 'Bottleneck'],
    ['Block an exit', 'block',
      exits.findIndex((_, i) => !blocked.includes(i))],
    ['Begin evacuation', 'evacuate', 0]
  ];

  async function nextDemo() {
    if (demo >= steps.length) return;

    if (demo === 0) {
      if (!await cmd('reset')) return;
      if (!await cmd('start')) return;
    }

    const [, action, value] = steps[demo];

    if (action === 'block' && value < 0) {
      E('No open exit is available to block.');
      return;
    }

    if (!await cmd(action, value)) return;

    D(demo + 1);
    P(demo === steps.length - 1
      ? 'Evacuation Planning' : 'Live Simulation');
  }

  const metrics = [
    ['People in venue', s ? active : '—'],
    ['Monitored zones', s ? zones.length : '—'],
    ['High-risk zones', s
      ? zones.filter(z => z.risk >= 50).length : '—'],
    ['Average density', s
      ? (active / area).toFixed(2) + ' /m²' : '—'],
    ['Available exits', s ? exits.length - blocked.length : '—'],
    ['Elapsed simulation', s ? s.t + ' s' : '—']
  ];

  function cameraSummary() {
    return (
      <section>
        <div className="sectionhead">
          <div>
            <h2>Camera intelligence</h2>
            <small>Live vision assessment</small>
          </div>
          <span className="pill" style={{
            color: cameraAvailable ? colors[cameraLevel] : '#64748b'
          }}>
            {cameraAvailable ? cameraLevel + ' risk' : 'No active assessment'}
          </span>
        </div>

        {cameraAvailable ? (
          <>
            <div className="metrics">
              {[
                ['Estimated people', assessment.count ?? '—'],
                ['Camera risk score', (assessment.score ?? '—') + '/100'],
                ['Forecast risk', (prediction.score ?? '—') + '/100'],
                ['Risk trend', prediction.trend || 'Unavailable']
              ].map(([k, v]) => (
                <div className="metric" key={k}>
                  <small>{k}</small><strong>{v}</strong>
                </div>
              ))}
            </div>

            <dl>
              <dt>Observation status</dt>
              <dd>{observation.status || 'Unknown'}</dd>
              <dt>Peak heatmap cell count</dt>
              <dd>{assessment.peak_cell_count ?? '—'}</dd>
              <dt>Concentration</dt>
              <dd>{assessment.concentration_level || '—'}</dd>
            </dl>

            <small>Camera counts and risk forecasts are experimental.</small>
          </>
        ) : (
          <p>Start camera or video analysis to display vision intelligence.</p>
        )}

        <div className="toolbar">
          <button onClick={() => P('Camera Analysis')}>
            Open camera analysis
          </button>
        </div>
      </section>
    );
  }

  function sim() {
    return (
      <section>
        <div className="sectionhead">
          <div>
            <h2>Venue monitoring</h2>
            <small>{venueName} · {width} × {height} m</small>
          </div>
          <span className="pill">{s?.running ? 'Running' : 'Paused'}</span>
        </div>

        <div className="toolbar">
          <button onClick={() => cmd('start')}><Play size={14}/> Start</button>
          <button onClick={() => cmd('pause')}><Pause size={14}/> Pause</button>
          <button onClick={async () => {
            if (await cmd('reset')) {
              N(Math.min(100, capacity));
              Q(0);
            }
          }}><RotateCcw size={14}/> Reset</button>

          <select value={s?.scenario || 'Normal'}
            onChange={e => cmd('scenario', e.target.value)}>
            {scenarios.map(x => <option key={x}>{x}</option>)}
          </select>
        </div>

        <svg className="venue" viewBox="0 0 680 325"
          role="img" aria-label="Simulated venue map">
          <rect width="680" height="325" fill="#e9edf1"/>

          <g transform={`translate(${mapX} ${mapY}) scale(${mapScale})`}>
            <rect x="0" y="0" width={width} height={height}
              fill="#ffffff" stroke="#8798a8"
              strokeWidth={1 / mapScale}/>

            {geometry.map(([name, x, y, w, h], i) => (
              <g key={i} onClick={() => Q(i)} style={{ cursor: 'pointer' }}>
                <rect x={x} y={y} width={w} height={h}
                  fill={layer === 'Risk'
                    ? colors[zones[i]?.level] || '#ffffff'
                    : layer === 'Density' ? '#e1ad58' : '#ffffff'}
                  fillOpacity={layer === 'None' ? 1 : 0.23}
                  stroke={selected === i ? '#17324d' : '#8798a8'}
                  strokeWidth={(selected === i ? 2 : 1) / mapScale}/>
                <text x={x + 0.3} y={y + 12 / mapScale}
                  fontSize={10 / mapScale} fill="#17324d" fontWeight="600">
                  {name}
                </text>
              </g>
            ))}

            {(s?.obstacles || []).map(([x, y, w, h], i) => (
              <rect key={i} x={x} y={y} width={w} height={h}
                fill="#657586"/>
            ))}

            {showRoutes && (s?.routes || []).map((r, i) => (
              <polyline key={i}
                points={(r.path || []).map(([x, y]) =>
                  `${x + 0.5},${y + 0.5}`).join(' ')}
                stroke="#246a9a" strokeWidth={2 / mapScale}
                fill="none" strokeDasharray={`${5 / mapScale} ${3 / mapScale}`}/>
            ))}

            {showAgents && (s?.agents || []).filter(a => !a.done)
              .map((a, i) => (
                <circle key={i} cx={a.x} cy={a.y}
                  r={Math.min(0.13, 2.5 / mapScale)}
                  fill="#253e56" opacity=".85"/>
              ))}

            {exits.map(([x, y], i) => (
              <g key={i} onClick={() => cmd('block', i)}
                style={{ cursor: 'pointer' }}>
                <circle cx={x} cy={y} r={8 / mapScale}
                  fill={blocked.includes(i) ? '#c83c3c' : '#23865a'}/>
                <text x={x} y={y + 3 / mapScale}
                  textAnchor="middle" fill="white" fontSize={9 / mapScale}>
                  {i + 1}
                </text>
              </g>
            ))}
          </g>
        </svg>

        <div className="toolbar">
          <label>Overlay{' '}
            <select value={layer} onChange={e => L(e.target.value)}>
              <option>Risk</option><option>Density</option><option>None</option>
            </select>
          </label>
          <label><input type="checkbox" checked={showAgents}
            onChange={e => A(e.target.checked)}/> Agents</label>
          <label><input type="checkbox" checked={showRoutes}
            onChange={e => R(e.target.checked)}/> Routes</label>
        </div>

        <div className="toolbar">
          <label>Population{' '}
            <input type="number" min="20" max={Math.min(500, capacity)}
              value={pop} onChange={e => N(Number(e.target.value))}/>
          </label>
          <button onClick={() => cmd('population', pop)}>Apply</button>

          <label>Speed{' '}
            <select value={s?.speed || 1}
              onChange={e => cmd('speed', Number(e.target.value))}>
              {[0.25, 0.5, 1, 2, 4].map(v => (
                <option key={v} value={v}>{v}×</option>
              ))}
            </select>
          </label>
        </div>

        <small>Simulation population is limited to 500 agents and venue capacity.</small>
      </section>
    );
  }

  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <img src="/logo.svg" alt="CrowdRipple logo"/>
          <div><strong>CrowdRipple</strong><small>Safety console</small></div>
        </div>

        <nav>
          {pages.map((x, i) => {
            const I = icons[i];
            return (
              <button key={x} className={page === x ? 'nav active' : 'nav'}
                onClick={() => P(x)}>
                <I size={18}/>{x}
              </button>
            );
          })}
        </nav>

        <div className="sidefoot">
          Academic prototype<br/>Local simulation
        </div>
      </aside>

      <main>
        <header>
          <div>
            <small>CONTROL ROOM / {page.toUpperCase()}</small>
            <h1>{page}</h1>
            <small>Active venue: {venueName}</small>
          </div>
          <div className="clock">{new Date().toLocaleString()}</div>
        </header>

        {err && <p className="error">{err}</p>}

        {page === 'Venue Management' && (
          <VenueManager onChanged={venueChanged}/>
        )}

        {['Overview', 'Live Simulation'].includes(page) && (
          <>
            <div className="metrics">
              {metrics.map(([k, v]) => (
                <div className="metric" key={k}>
                  <small>{k}</small><strong>{v ?? '—'}</strong>
                </div>
              ))}
            </div>

            <div className="workspace">
              {sim()}
              <section>
                <h2>Zone details</h2>
                <select value={selected} onChange={e => Q(Number(e.target.value))}>
                  {zones.map((z, i) => (
                    <option key={i} value={i}>{z.name}</option>
                  ))}
                </select>

                {zone && (
                  <>
                    <h3>{zone.name}</h3>
                    <span className="pill" style={{ color: colors[zone.level] }}>
                      {zone.level} risk
                    </span>

                    <dl>
                      {[
                        ['Population', zone.count],
                        ['Density', zone.density + ' /m²'],
                        ['Mean speed', zone.speed + ' m/s'],
                        ['Current risk', zone.risk + '/100'],
                        ['Forecast risk', zone.predicted + '/100'],
                        ['Density change', zone.growth]
                      ].map(([k, v]) => (
                        <React.Fragment key={k}>
                          <dt>{k}</dt><dd>{v}</dd>
                        </React.Fragment>
                      ))}
                    </dl>

                    <small>Experimental 15-second linear density forecast.</small>
                    <h3>Risk contributors</h3>

                    {Object.entries(zone.factors || {}).map(([k, v]) => (
                      <p key={k}>
                        {k.replaceAll('_', ' ')}: {Number(v).toFixed(1)} points
                      </p>
                    ))}

                    <small>Raw contributions before score cap of 100.</small>
                  </>
                )}
              </section>
            </div>
          </>
        )}

        {page === 'Overview' && cameraSummary()}

        {page === 'Risk Analysis' && (
          <>
            <section>
              <h2>Simulation risk trend</h2>
              <div style={{ height: 280 }}>
                <ResponsiveContainer>
                  <LineChart data={s?.history || []}>
                    <CartesianGrid strokeDasharray="3 3"/>
                    <XAxis dataKey="t"/>
                    <YAxis domain={[0, 100]}/>
                    <Tooltip/>
                    <Line dataKey="risk" stroke="#426b8a" dot={false}/>
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section>
              <h2>Zone assessment</h2>
              {zones.map((z, i) => (
                <p key={i}>
                  {z.name} — {z.risk}/100 · forecast {z.predicted} · {z.level}
                </p>
              ))}
            </section>

            {cameraSummary()}

            {cameraHistory.length > 1 && (
              <section>
                <h2>Camera risk history</h2>
                <pre style={{ whiteSpace: 'pre-wrap' }}>
                  {JSON.stringify(cameraHistory, null, 2)}
                </pre>
              </section>
            )}
          </>
        )}

        {page === 'Evacuation Planning' && (
          <>
            <section>
              <h2>Exit availability</h2>
              <div className="toolbar">
                {exits.map((_, i) => (
                  <button key={i} onClick={() => cmd('block', i)}>
                    {config.exits?.[i]?.name || `Exit ${i + 1}`}:{' '}
                    {blocked.includes(i) ? 'Blocked — reopen' : 'Open — block'}
                  </button>
                ))}
                <button onClick={() => cmd('evacuate')}>Start evacuation</button>
              </div>
            </section>

            {sim()}

            <section>
              <h2>Route planning</h2>
              <p>Weighted A* simulation routes excluding blocked exits.</p>
              {(s?.routes || []).map((r, i) => (
                <p key={i}>
                  Exit {r.exit} · {Math.max(0, (r.path?.length || 0) - 1)} grid steps
                </p>
              ))}
              <small>Routes are experimental, not verified evacuation instructions.</small>
            </section>

            <section>
              <h2>Routing evaluation</h2>
              <p>Compare strategies using the same seeded starting population.</p>
              <button onClick={evaluate} disabled={custom}>
                Run comparison
              </button>
              {custom && <p>Evaluation is currently available for demo mode only.</p>}
              {evaluation && (
                <pre style={{ whiteSpace: 'pre-wrap' }}>
                  {JSON.stringify(evaluation, null, 2)}
                </pre>
              )}
            </section>
          </>
        )}

        {page === 'Incident History' && (
          <section>
            <h2>Event log</h2>
            {!events.length && <small>No incidents recorded yet.</small>}
            {events.map(e => (
              <div className="event" key={e.id}>
                <small>{e.ts} · {e.severity} · {e.zone}</small>
                <p>{e.message}</p><small>{e.action}</small>
                {!e.acknowledged ? (
                  <button onClick={() => acknowledge(e.id)}>Acknowledge</button>
                ) : <small> · Acknowledged</small>}
              </div>
            ))}
          </section>
        )}

        {page === 'Reports' && (
          <>
            <section>
              <h2>Incident exports</h2>
              <p>Export simulation results, incidents and camera assessments.</p>
              <div className="toolbar">
                <a href={api + '/report?format=csv'}>Download CSV</a>
                <a href={api + '/report?format=pdf'}>Download PDF</a>
              </div>
            </section>
            {cameraSummary()}
          </>
        )}

        {page === 'Camera Analysis' && <Vision/>}

        {page === 'Settings' && (
          <section>
            <h2>Simulation settings</h2>
            <p>Configure population and speed in Live Simulation.</p>
            <button onClick={() => P('Venue Management')}>Manage venues</button>
            <button onClick={async () => {
              if (await cmd('reset')) {
                N(Math.min(100, capacity));
                P('Live Simulation');
              }
            }}>Reset simulation</button>
          </section>
        )}

        <section>
          <div className="sectionhead">
            <h2>Review Demo</h2>
            <span className="pill">Step {demo} / {steps.length}</span>
          </div>

          <div className="toolbar">
            <button disabled={demo >= steps.length} onClick={nextDemo}>
              {demo === 0 ? 'Begin demo'
                : demo < steps.length ? 'Next: ' + steps[demo][0] : 'Demo complete'}
            </button>

            <button onClick={async () => {
              if (await cmd('reset')) {
                D(0);
                N(Math.min(100, capacity));
              }
            }}>Reset demo</button>

            <button onClick={() => P('Reports')}>Reports</button>
          </div>
        </section>

        {['Overview', 'Live Simulation'].includes(page) && (
          <section>
            <h2>Recent alerts</h2>
            {events.length ? events.slice(0, 4).map(e => (
              <div className="event" key={e.id}>
                <small>{e.ts} · {e.severity}</small>
                <p>{e.message}</p>
              </div>
            )) : <small>No events recorded yet.</small>}
          </section>
        )}

        <footer>
          Academic prototype. Camera estimates and simulation results
          are not a certified emergency management system.
        </footer>
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App/>);
