import { useEffect, useRef, useState } from 'react'
import { apiDelete, apiGet, apiUpload, errorMessages } from './api.js'
import Flag from './Flag.jsx'
import { formatTime } from './format.js'
import Stats from './Stats.jsx'
import './vessels.css'

// The same limits the server enforces. Checking here too only saves a
// pointless upload: the server never trusts this check.
const MAX_BYTES = 10 * 1024 * 1024
const ALLOWED_TYPES = ['image/jpeg', 'image/png', 'image/webp']

// The menu icon for this page (a small ship).
export function ShipIcon() {
  return (
    <svg
      className="icon"
      viewBox="0 0 24 24"
      width="20"
      height="20"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M3 17l2 3h14l2-3z" />
      <path d="M6 17v-5h12v5" />
      <path d="M9 12V8h6v4" />
      <path d="M12 8V5" />
    </svg>
  )
}

// Shown on a card that has no photo (yet).
function ShipPlaceholder() {
  return (
    <svg
      className="vessel-placeholder"
      viewBox="0 0 120 70"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M8 46h104l-12 16H22z" fill="currentColor" opacity="0.55" />
      <rect x="30" y="30" width="60" height="16" fill="currentColor" opacity="0.35" />
      <rect x="82" y="18" width="14" height="28" fill="currentColor" opacity="0.5" />
      <rect x="34" y="22" width="10" height="8" fill="currentColor" opacity="0.5" />
      <rect x="46" y="22" width="10" height="8" fill="currentColor" opacity="0.5" />
      <rect x="58" y="22" width="10" height="8" fill="currentColor" opacity="0.5" />
    </svg>
  )
}

// What this vessel is doing now, worked out from its bookings.
function currentState(vesselId, calls) {
  const mine = calls.filter((call) => call.vessel === vesselId)
  const alongside = mine.find((call) => call.status === 'ALONGSIDE')
  if (alongside) {
    return { tone: 'alongside', text: `Alongside ${alongside.berth_name ?? ''}`.trim() }
  }
  const next = mine
    .filter((call) => call.status === 'EXPECTED')
    .sort((a, b) => Date.parse(a.eta) - Date.parse(b.eta))[0]
  if (next) {
    return { tone: 'expected', text: `Expected ${formatTime(next.eta)}` }
  }
  if (mine.some((call) => call.status === 'DEPARTED')) {
    return { tone: 'departed', text: 'Departed' }
  }
  return null
}

function VesselCard({ vessel, state, token, onUnauthorized, onChanged }) {
  const inputRef = useRef(null)
  const [busy, setBusy] = useState(false)
  const [errors, setErrors] = useState([])
  // true when the photo's address did not load (file missing on the server)
  const [pictureFailed, setPictureFailed] = useState(false)

  async function run(action) {
    setBusy(true)
    setErrors([])
    try {
      await action()
      setPictureFailed(false)
      onChanged()
    } catch (err) {
      if (err.status === 401) {
        onUnauthorized()
        return
      }
      setErrors(errorMessages(err))
    } finally {
      setBusy(false)
    }
  }

  function handleChosen(event) {
    const file = event.target.files[0]
    event.target.value = '' // so choosing the same file again still triggers this
    if (!file) return

    if (!ALLOWED_TYPES.includes(file.type)) {
      setErrors(['Use a JPG, PNG or WebP photo.'])
      return
    }
    if (file.size > MAX_BYTES) {
      setErrors(['The photo is larger than 10 MB. Choose a smaller one.'])
      return
    }

    const form = new FormData()
    form.append('photo', file)
    run(() => apiUpload(`/api/vessels/${vessel.id}/photo/`, form, token))
  }

  function handleRemove() {
    if (!window.confirm(`Remove the photo of ${vessel.name}?`)) return
    run(() => apiDelete(`/api/vessels/${vessel.id}/photo/`, token))
  }

  const showPhoto = vessel.photo_url && !pictureFailed

  return (
    <article className="card vessel-card">
      <div className="vessel-photo">
        {showPhoto ? (
          <img
            src={vessel.photo_url}
            alt={`Photo of ${vessel.name}`}
            loading="lazy"
            onError={() => setPictureFailed(true)}
          />
        ) : (
          <ShipPlaceholder />
        )}
      </div>

      <div className="vessel-body">
        <h3 className="vessel-name">{vessel.name}</h3>
        {state ? (
          <span className={`badge ${state.tone}`}>{state.text}</span>
        ) : (
          <span className="hint">No bookings</span>
        )}

        <dl className="vessel-facts">
          <dt>IMO</dt>
          <dd className="mono">{vessel.imo_number}</dd>
          <dt>Flag</dt>
          <dd>
            <Flag name={vessel.flag} />
          </dd>
          <dt>Length</dt>
          <dd>{vessel.length_m} m</dd>
          <dt>Draft</dt>
          <dd>{vessel.draft_m} m</dd>
        </dl>

        {errors.length > 0 && (
          <div className="notice error" role="alert">
            {errors.map((message) => (
              <p key={message}>{message}</p>
            ))}
          </div>
        )}

        <div className="vessel-actions">
          <input
            ref={inputRef}
            type="file"
            accept={ALLOWED_TYPES.join(',')}
            className="sr-only"
            tabIndex={-1}
            aria-label={`Choose a photo for ${vessel.name}`}
            onChange={handleChosen}
          />
          <button
            type="button"
            className="small"
            disabled={busy}
            onClick={() => inputRef.current.click()}
          >
            {busy ? 'Working...' : vessel.photo_url ? 'Change photo' : 'Add photo'}
          </button>
          {vessel.photo_url && (
            <button
              type="button"
              className="small danger"
              disabled={busy}
              onClick={handleRemove}
            >
              Remove photo
            </button>
          )}
        </div>
      </div>
    </article>
  )
}

function Vessels({ token, onUnauthorized }) {
  // null means "still loading"
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [reloadCount, setReloadCount] = useState(0)
  const [search, setSearch] = useState('')

  useEffect(() => {
    let cancelled = false

    Promise.all([
      apiGet('/api/vessels/', token),
      apiGet('/api/vessel-calls/', token),
    ])
      .then(([vessels, calls]) => {
        if (cancelled) return
        setData({ vessels, calls })
        setError('')
      })
      .catch((err) => {
        if (cancelled) return
        if (err.status === 401) {
          onUnauthorized()
        } else {
          setError(err.message)
        }
      })

    return () => {
      cancelled = true
    }
  }, [token, onUnauthorized, reloadCount])

  if (error) return <p className="notice error">{error}</p>
  if (data === null) return <p className="notice">Loading the vessels...</p>

  const { vessels, calls } = data
  if (vessels.length === 0) {
    return (
      <p className="notice">
        No vessels yet. Vessels are added in the admin site, then they appear here.
      </p>
    )
  }

  const query = search.trim().toLowerCase()
  const shown = vessels.filter(
    (vessel) =>
      query === '' ||
      `${vessel.name} ${vessel.imo_number} ${vessel.flag}`.toLowerCase().includes(query),
  )
  const withPhoto = vessels.filter((vessel) => vessel.photo_url).length
  const alongside = vessels.filter(
    (vessel) => currentState(vessel.id, calls)?.tone === 'alongside',
  ).length

  return (
    <>
      <Stats
        items={[
          { label: 'Vessels', value: vessels.length, tone: 'blue' },
          { label: 'Alongside now', value: alongside, tone: 'teal' },
          { label: 'With a photo', value: withPhoto, tone: 'orange' },
        ]}
      />

      <div className="toolbar">
        <div className="search">
          <label className="sr-only" htmlFor="vessel-search">
            Search vessels by name, IMO number or flag
          </label>
          <input
            id="vessel-search"
            type="search"
            placeholder="Search name, IMO or flag"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
      </div>

      <p className="result-count" aria-live="polite">
        Showing {shown.length} of {vessels.length}{' '}
        {vessels.length === 1 ? 'vessel' : 'vessels'}.
      </p>

      {shown.length === 0 ? (
        <p className="notice">No vessel matches your search.</p>
      ) : (
        <div className="vessel-grid">
          {shown.map((vessel) => (
            <VesselCard
              key={vessel.id}
              vessel={vessel}
              state={currentState(vessel.id, calls)}
              token={token}
              onUnauthorized={onUnauthorized}
              onChanged={() => setReloadCount((count) => count + 1)}
            />
          ))}
        </div>
      )}
    </>
  )
}

export default Vessels 