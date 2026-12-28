
import React, { useState, useEffect } from 'react';

const API = import.meta.env.VITE_API_URL || 'https://crowdripple-ai.onrender.com';

const emptyVenue = () => ({
  name: '',
  venue_type: 'General',
  description: '',
  capacity: 500,
  width: 32,
  height: 14,
  zones: [],
  exits: [],
  cameras: [],
  obstacles: []
});

const groups = ['zones', 'exits', 'cameras', 'obstacles'];

function newItem(group) {
  const item = {
    id: crypto.randomUUID(),
    name: '',
    x: 0,
    y: 0
  };

  if (group === 'zones') {
    return {
      ...item,
      zone_type: 'general',
      width: 5,
      height: 5,
      capacity: 100
    };
  }

  if (group === 'exits') {
    return { ...item, width: 2, blocked: false };
  }

  if (group === 'cameras') {
    return {
      ...item,
      direction: 0,
      source_type: 'webcam',
      enabled: true
    };
  }

  return { ...item, width: 2, height: 2 };
}

async function request(path, options = {}) {
  const response = await fetch(API + path, options);
  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    const detail = data.detail;

    throw new Error(
      typeof detail === 'string'
        ? detail
        : 'Request failed. Check the entered values.'
    );
  }

  return data;
}

export default function VenueManager({ onChanged }) {
  const [venues, setVenues] = useState([]);
  const [active, setActive] = useState(null);
  const [form, setForm] = useState(emptyVenue);
  const [editing, setEditing] = useState(null);
  const [file, setFile] = useState(null);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [showForm, setShowForm] = useState(false);

  async function load() {
    try {
      const data = await request('/venues/');
      setVenues(data.venues || []);
      setActive(data.active_venue_id || null);
    } catch (e) {
      setError(e.message);
    }
  }

  useEffect(() => {
    load();
  }, []);

  function field(key, value) {
    setForm(old => ({ ...old, [key]: value }));
  }

  function updateItem(group, index, key, value) {
    setForm(old => ({
      ...old,
      [group]: old[group].map((item, i) =>
        i === index ? { ...item, [key]: value } : item
      )
    }));
  }

  function addItem(group) {
    field(group, [...form[group], newItem(group)]);
  }

  function removeItem(group, index) {
    field(group, form[group].filter((_, i) => i !== index));
  }

  function createNew() {
    setForm(emptyVenue());
    setEditing(null);
    setFile(null);
    setError('');
    setMessage('');
    setShowForm(true);
  }

  function editVenue(venue) {
    setForm({
      name: venue.name,
      venue_type: venue.venue_type,
      description: venue.description || '',
      capacity: venue.capacity,
      width: venue.width,
      height: venue.height,
      zones: venue.zones || [],
      exits: venue.exits || [],
      cameras: venue.cameras || [],
      obstacles: venue.obstacles || []
    });

    setEditing(venue.id);
    setFile(null);
    setError('');
    setMessage('');
    setShowForm(true);
  }

  async function changed() {
    await load();
    if (onChanged) await onChanged();
  }

  async function save() {
    setBusy(true);
    setError('');
    setMessage('');

    try {
      if (!form.name.trim()) {
        throw new Error('Enter a venue name.');
      }

      const result = await request(
        editing ? '/venues/' + editing : '/venues/',
        {
          method: editing ? 'PUT' : 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(form)
        }
      );

      const id = result.venue.id;

      setEditing(id);

      if (file) {
        const body = new FormData();
        body.append('file', file);

        await request('/venues/' + id + '/floorplan', {
          method: 'POST',
          body
        });
      }

      setMessage('Venue saved successfully.');
      setShowForm(false);
      setFile(null);
      await changed();
    } catch (e) {
      setError(e.message);
      await load();
    } finally {
      setBusy(false);
    }
  }

  async function activate(id) {
    setBusy(true);
    setError('');
    setMessage('');

    try {
      await request(
        id ? '/venues/' + id + '/activate' : '/venues/demo/activate',
        { method: 'POST' }
      );

      setMessage(id ? 'Custom venue activated.' : 'Demo venue activated.');
      await changed();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function deleteVenue(id) {
    if (!window.confirm('Delete this venue and its floor plan?')) return;

    setBusy(true);
    setError('');

    try {
      await request('/venues/' + id, { method: 'DELETE' });
      setMessage('Venue deleted.');
      if (editing === id) setShowForm(false);
      await changed();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function removeFloorplan() {
    if (!editing) return;
    if (!window.confirm('Remove the saved floor plan?')) return;

    try {
      await request('/venues/' + editing + '/floorplan', {
        method: 'DELETE'
      });
      setMessage('Floor plan removed.');
      await changed();
    } catch (e) {
      setError(e.message);
    }
  }

  const numberField = (label, value, onChange, min = 0, max) => (
    <label>
      {label}
      <input
        type="number"
        min={min}
        max={max}
        step="any"
        value={value}
        onChange={e => onChange(
          e.target.value === '' ? '' : Number(e.target.value)
        )}
      />
    </label>
  );

  return (
    <>
      <section>
        <div className="sectionhead">
          <div>
            <h2>Venue registry</h2>
            <small>Manage layouts and monitoring configurations</small>
          </div>
          <span className="pill">
            {active ? 'Custom venue active' : 'Demo mode'}
          </span>
        </div>

        <div className="toolbar">
          <button disabled={busy} onClick={createNew}>
            + Create venue
          </button>
          <button disabled={busy || !active} onClick={() => activate(null)}>
            Switch to demo
          </button>
          <button disabled={busy} onClick={load}>Refresh</button>
        </div>

        {error && <p className="error">{error}</p>}
        {message && <p>{message}</p>}

        {!venues.length && (
          <p>No custom venues saved yet. Create your first venue.</p>
        )}

        {venues.map(v => (
          <div className="event" key={v.id}>
            <div className="sectionhead">
              <h3>{v.name}</h3>
              {active === v.id && <span className="pill">Active</span>}
            </div>

            <p>{v.venue_type} · {v.width} × {v.height} m</p>
            <p>
              Capacity: {v.capacity} · Zones: {v.zone_count}
              {' · '}Exits: {v.exit_count} · Cameras: {v.camera_count}
            </p>

            {v.description && <p>{v.description}</p>}

            <div className="toolbar">
              <button disabled={busy || active === v.id}
                onClick={() => activate(v.id)}>
                Activate
              </button>
              <button disabled={busy} onClick={() => editVenue(v)}>
                Edit
              </button>
              <button disabled={busy} onClick={() => deleteVenue(v.id)}>
                Delete
              </button>
            </div>
          </div>
        ))}
      </section>

      {showForm && (
        <section>
          <div className="sectionhead">
            <h2>{editing ? 'Edit venue' : 'Create venue'}</h2>
            <button onClick={() => setShowForm(false)} disabled={busy}>
              Close
            </button>
          </div>

          <div className="toolbar">
            <label>
              Venue name
              <input value={form.name}
                onChange={e => field('name', e.target.value)} />
            </label>

            <label>
              Venue type
              <select value={form.venue_type}
                onChange={e => field('venue_type', e.target.value)}>
                {['General', 'College', 'Stadium', 'Temple',
                  'Railway station', 'Shopping mall', 'Hospital',
                  'Event ground', 'Airport', 'Bus station'].map(t => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </label>

            {numberField('Capacity', form.capacity,
              v => field('capacity', v), 1, 1000000)}
            {numberField('Width (m)', form.width,
              v => field('width', v), 0.1)}
            {numberField('Height (m)', form.height,
              v => field('height', v), 0.1)}
          </div>

          <label>
            Description
            <textarea value={form.description}
              onChange={e => field('description', e.target.value)} />
          </label>

          <h3>Floor plan</h3>
          <p>Optional image reference. PNG, JPG or WEBP, up to 10 MB.</p>

          <input type="file" accept=".png,.jpg,.jpeg,.webp"
            onChange={e => setFile(e.target.files?.[0] || null)} />

          {editing && venues.find(v => v.id === editing)?.floorplan_url && (
            <div className="toolbar">
              <a href={API + '/venues/' + editing + '/floorplan'}
                target="_blank" rel="noreferrer">
                View saved floor plan
              </a>
              <button onClick={removeFloorplan}>Remove floor plan</button>
            </div>
          )}

          {groups.map(group => (
            <div key={group}>
              <div className="sectionhead">
                <h3>{group[0].toUpperCase() + group.slice(1)}</h3>
                <button onClick={() => addItem(group)}>
                  + Add {group.slice(0, -1)}
                </button>
              </div>

              <small>
                Coordinates are measured in metres from the top-left
                corner of the venue.
              </small>

              {form[group].map((item, index) => (
                <div className="event" key={item.id}>
                  <div className="toolbar">
                    <label>
                      Name
                      <input value={item.name}
                        onChange={e => updateItem(
                          group, index, 'name', e.target.value
                        )} />
                    </label>

                    {numberField('X (m)', item.x,
                      v => updateItem(group, index, 'x', v))}
                    {numberField('Y (m)', item.y,
                      v => updateItem(group, index, 'y', v))}

                    {['zones', 'obstacles', 'exits'].includes(group) &&
                      numberField('Width (m)', item.width,
                        v => updateItem(group, index, 'width', v), 0.1)}

                    {['zones', 'obstacles'].includes(group) &&
                      numberField('Height (m)', item.height,
                        v => updateItem(group, index, 'height', v), 0.1)}

                    {group === 'zones' && (
                      <>
                        {numberField('Zone capacity', item.capacity,
                          v => updateItem(group, index, 'capacity', v), 1)}

                        <label>
                          Zone type
                          <select value={item.zone_type}
                            onChange={e => updateItem(
                              group, index, 'zone_type', e.target.value
                            )}>
                            {['general', 'entrance', 'exit', 'corridor',
                              'gathering', 'restricted'].map(t => (
                              <option key={t}>{t}</option>
                            ))}
                          </select>
                        </label>
                      </>
                    )}

                    {group === 'exits' && (
                      <label>
                        <input type="checkbox" checked={item.blocked}
                          onChange={e => updateItem(
                            group, index, 'blocked', e.target.checked
                          )} />
                        {' '}Blocked
                      </label>
                    )}

                    {group === 'cameras' && (
                      <>
                        {numberField('Direction (°)', item.direction,
                          v => updateItem(group, index, 'direction', v),
                          0, 360)}

                        <label>
                          Source type
                          <select value={item.source_type}
                            onChange={e => updateItem(
                              group, index, 'source_type', e.target.value
                            )}>
                            <option>webcam</option>
                            <option>video</option>
                            <option>rtsp</option>
                          </select>
                        </label>

                        <label>
                          <input type="checkbox" checked={item.enabled}
                            onChange={e => updateItem(
                              group, index, 'enabled', e.target.checked
                            )} />
                          {' '}Enabled
                        </label>
                      </>
                    )}

                    <button onClick={() => removeItem(group, index)}>
                      Remove
                    </button>
                  </div>
                </div>
              ))}
            </div>
          ))}

          <div className="toolbar">
            <button disabled={busy} onClick={save}>
              {busy ? 'Saving...' : 'Save venue'}
            </button>
            <button disabled={busy} onClick={() => setShowForm(false)}>
              Cancel
            </button>
          </div>
        </section>
      )}
    </>
  );
}
