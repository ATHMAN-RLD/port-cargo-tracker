import { useEffect, useMemo, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { apiGet } from './api.js'
import { formatTime } from './format.js'
import Stats from './Stats.jsx'

// Where the map starts when no berth has a location yet: the port of Mombasa.
const MOMBASA = [-4.0627, 39.6663]

// What is happening at one berth right now:
//   occupied: a vessel is alongside
//   expected: empty, but a vessel is on its way
//   free:     empty and nothing booked
function berthState(berth, calls) {
  const mine = calls.filter((call) => call.berth === berth.id)
  const current = mine.find((call) => call.status === 'ALONGSIDE')
  const upcoming = mine
    .filter((call) => call.status === 'EXPECTED')
    .sort((a, b) => new Date(a.eta) - new Date(b.eta))
  const next = upcoming[0]
  if (current) return { state: 'occupied', current, next }
  if (next) return { state: 'expected', current: null, next }
  return { state: 'free', current: null, next: null }
}

const STATE_LABELS = {
  occupied: 'Occupied',
  expected: 'Vessel expected',
  free: 'Free',
}

// The pin shown on the map. It is built from DOM elements and textContent,
// never from a string of HTML, so a berth or vessel name typed in the admin
// can never inject markup into the page.
function makePin(berth, info) {
  const pin = document.createElement('div')
  pin.className = `berth-pin ${info.state}`

  const name = document.createElement('strong')
  name.textContent = berth.name
  pin.appendChild(name)

  if (info.current) {
    const vessel = document.createElement('span')
    vessel.textContent = info.current.vessel_name
    pin.appendChild(vessel)
  }

  return L.divIcon({ html: pin, className: 'berth-pin-wrap', iconSize: [0, 0] })
}

// The little card that opens when a pin is clicked.
function makePopup(berth, info) {
  const box = document.createElement('div')
  box.className = 'map-popup'

  const add = (tag, text, className) => {
    const element = document.createElement(tag)
    element.textContent = text
    if (className) element.className = className
    box.appendChild(element)
  }

  add('strong', berth.name)
  add('div', STATE_LABELS[info.state], `popup-state ${info.state}`)
  add('div', `${berth.length_m} m long, max draft ${berth.max_draft_m} m`, 'popup-line')

  if (info.current) {
    add('div', `Alongside: ${info.current.vessel_name}`, 'popup-line')
    add('div', `Planned departure ${formatTime(info.current.etd)}`, 'popup-line')
  }
  if (info.next) {
    add('div', `Next: ${info.next.vessel_name}, ${formatTime(info.next.eta)}`, 'popup-line')
  }
  return box
}

// The map itself. Leaflet draws into a plain <div>, outside of React's
// control, so it is created in an effect and removed again when we leave.
function MapPanel({ berths, calls }) {
  const mapElement = useRef(null)
  // useMemo keeps the same list between renders, so the effect below only
  // rebuilds the map when the data really changes.
  const located = useMemo(
    () => berths.filter((berth) => berth.latitude !== null && berth.longitude !== null),
    [berths],
  )

  useEffect(() => {
    const map = L.map(mapElement.current, {
      center: MOMBASA,
      zoom: 14,
      scrollWheelZoom: false, // so scrolling the page does not zoom the map by accident
    })

    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map)

    const points = []
    for (const berth of located) {
      const info = berthState(berth, calls)
      const point = [berth.latitude, berth.longitude]
      points.push(point)
      L.marker(point, { icon: makePin(berth, info), title: berth.name })
        .bindPopup(makePopup(berth, info))
        .addTo(map)
    }

    // Zoom so that every berth is in view. One berth alone gets a fixed zoom.
    if (points.length === 1) {
      map.setView(points[0], 16)
    } else if (points.length > 1) {
      map.fitBounds(points, { padding: [60, 60], maxZoom: 17 })
    }

    return () => map.remove()
  }, [located, calls])

  return <div ref={mapElement} className="map" role="region" aria-label="Map of the berths" />
}

function PortMap({ token, onUnauthorized }) {
  // null means "still loading"
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false

    Promise.all([apiGet('/api/berths/', token), apiGet('/api/vessel-calls/', token)])
      .then(([berths, calls]) => {
        if (!cancelled) setData({ berths, calls })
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
  }, [token, onUnauthorized])

  if (error) return <p className="notice error">{error}</p>
  if (data === null) return <p className="notice">Loading the map...</p>

  const { berths, calls } = data
  const states = berths.map((berth) => berthState(berth, calls).state)
  const missing = berths.filter((berth) => berth.latitude === null || berth.longitude === null)

  return (
    <>
      <Stats
        items={[
          { label: 'Berths occupied', value: states.filter((s) => s === 'occupied').length, tone: 'teal' },
          { label: 'Vessel expected', value: states.filter((s) => s === 'expected').length, tone: 'amber' },
          { label: 'Berths free', value: states.filter((s) => s === 'free').length, tone: 'slate' },
        ]}
      />

      <MapPanel berths={berths} calls={calls} />

      <div className="legend" aria-label="Pin colours">
        <span className="legend-item occupied">Occupied</span>
        <span className="legend-item expected">Vessel expected</span>
        <span className="legend-item free">Free</span>
      </div>

      {berths.length === 0 && (
        <p className="notice">No berths yet. Add some in the admin.</p>
      )}
      {missing.length > 0 && berths.length > 0 && (
        <p className="notice">
          Not on the map yet: {missing.map((berth) => berth.name).join(', ')}. Set a
          latitude and longitude for {missing.length === 1 ? 'it' : 'them'} in the admin.
        </p>
      )}
    </>
  )
}

export default PortMap 