import { useEffect, useMemo, useState } from 'react'
import { apiGet, apiPost, errorMessages } from './api.js'
import BookingForm from './BookingForm.jsx'
import Stats from './Stats.jsx'
import { formatTime } from './format.js'
import { SidePhoto } from './Photo.jsx'
import './schedule.css'

const HOUR = 60 * 60 * 1000
const DAY = 24 * HOUR

// Kenya is UTC+3 all year (no daylight saving), so a fixed offset is safe.
const EAT_OFFSET = 3 * HOUR

// How wide one day is on the timeline, in pixels.
const DAY_WIDTH = 140

// How many departed bookings to show before "Show all".
const DEPARTED_LIMIT = 8

const STATUS_LABELS = {
  EXPECTED: 'Expected',
  ALONGSIDE: 'Alongside',
  DEPARTED: 'Departed',
}

// The three sections of the booking list, in the order a vessel moves
// through them. "sort" decides the order inside each section: coming
// arrivals soonest first, vessels at the quay by arrival, and departures
// newest first (the one that just left is the one you want to see).
const SECTIONS = [
  {
    status: 'EXPECTED',
    id: 'sched-expected',
    title: 'Expected',
    hint: 'Booked, not arrived yet.',
    none: 'No expected vessels. New bookings appear here.',
    showAction: true,
    sort: (a, b) => Date.parse(a.eta) - Date.parse(b.eta),
  },
  {
    status: 'ALONGSIDE',
    id: 'sched-arrived',
    title: 'Arrived',
    hint: 'Alongside a berth now.',
    none: 'No vessel is alongside right now.',
    showAction: true,
    sort: (a, b) => Date.parse(a.ata ?? a.eta) - Date.parse(b.ata ?? b.eta),
  },
  {
    status: 'DEPARTED',
    id: 'sched-departed',
    title: 'Departed',
    hint: 'Left the berth. Newest first.',
    none: 'No vessel has departed yet.',
    showAction: false,
    sort: (a, b) => Date.parse(b.atd ?? b.etd) - Date.parse(a.atd ?? a.etd),
  },
]

const WHEN_CHOICES = [
  { id: 'all', label: 'Any date' },
  { id: 'today', label: 'Today' },
  { id: 'week', label: 'Next 7 days' },
]

// The API stores times in UTC. The day headings are shown in Nairobi time.
// (formatTime, for exact times, lives in format.js.)
const dayFormat = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Africa/Nairobi',
  weekday: 'short',
  day: 'numeric',
  month: 'short',
})

// Midnight (Nairobi time) at the start of the day that contains this moment.
function startOfDay(ms) {
  return Math.floor((ms + EAT_OFFSET) / DAY) * DAY - EAT_OFFSET
}

// One row per berth (even an empty one, so you can see it is free),
// plus a last row for bookings that have no berth yet.
function groupByBerth(berths, calls) {
  const byArrival = [...calls].sort(
    (a, b) => Date.parse(a.eta) - Date.parse(b.eta),
  )
  const rows = berths.map((berth) => ({
    key: berth.id,
    label: berth.name,
    calls: byArrival.filter((call) => call.berth === berth.id),
  }))
  const unassigned = byArrival.filter((call) => call.berth === null)
  if (unassigned.length > 0) {
    rows.push({ key: 'none', label: 'No berth yet', calls: unassigned })
  }
  return rows
}

function Timeline({ rows, calls, now }) {
  // The timeline starts at midnight of the first day with a booking
  // and ends at the end of the last day with one.
  const moments = calls.flatMap((call) => [
    Date.parse(call.eta),
    Date.parse(call.etd),
  ])
  const start = startOfDay(Math.min(...moments))
  const end = startOfDay(Math.max(...moments) - 1) + DAY
  const dayCount = Math.round((end - start) / DAY)
  const trackWidth = dayCount * DAY_WIDTH

  const toPixels = (ms) => ((ms - start) / DAY) * DAY_WIDTH
  const nowIsVisible = now >= start && now <= end

  // aria-hidden: the tables below hold the same information in a form
  // that screen readers can use, so this picture is only for the eyes.
  return (
    <div
      className="timeline"
      style={{ '--day-width': `${DAY_WIDTH}px` }}
      aria-hidden="true"
    >
      <div className="timeline-inner">
        <div className="t-row t-head">
          <div className="t-label">Berth</div>
          <div className="t-track" style={{ width: trackWidth }}>
            {Array.from({ length: dayCount }, (_, index) => (
              <div key={index} className="t-day" style={{ left: index * DAY_WIDTH }}>
                {dayFormat.format(new Date(start + index * DAY))}
              </div>
            ))}
          </div>
        </div>

        {rows.map((row) => (
          <div className="t-row" key={row.key}>
            <div className="t-label">{row.label}</div>
            <div className="t-track" style={{ width: trackWidth }}>
              {row.calls.map((call) => {
                const left = toPixels(Date.parse(call.eta))
                const width = Math.max(toPixels(Date.parse(call.etd)) - left, 24)
                const status = STATUS_LABELS[call.status] ?? call.status
                return (
                  <div
                    key={call.id}
                    className={`bar ${call.status.toLowerCase()}`}
                    style={{ left, width }}
                    title={`${call.vessel_name}: ${formatTime(call.eta)} to ${formatTime(call.etd)} (${status})`}
                  >
                    {call.vessel_name}
                  </div>
                )
              })}
              {nowIsVisible && (
                <div className="now-line" style={{ left: toPixels(now) }} />
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

// Planned time on top, the actual time underneath once it has happened.
// Keeping both in one cell makes a delay easy to see, and keeps the
// table narrow enough to fit without scrolling sideways.
function PlannedAndActual({ planned, actual }) {
  return (
    <>
      <div>{formatTime(planned)}</div>
      <div className="hint">
        {actual ? `actual ${formatTime(actual)}` : 'actual: not yet'}
      </div>
    </>
  )
}

// One table of bookings. It only shows them: the busy flag, the error
// messages and the server calls live in Bookings, so the three sections
// share one "something is being recorded" state.
function CallsTable({ calls, berthLabel, showAction, busyId, onRecord }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Berth</th>
            <th>Vessel</th>
            <th>Arrival</th>
            <th>Departure</th>
            <th>Status</th>
            {showAction && <th>Action</th>}
          </tr>
        </thead>
        <tbody>
          {calls.map((call) => (
            <tr key={call.id}>
              <td>{berthLabel(call)}</td>
              <td>{call.vessel_name}</td>
              <td>
                <PlannedAndActual planned={call.eta} actual={call.ata} />
              </td>
              <td>
                <PlannedAndActual planned={call.etd} actual={call.atd} />
              </td>
              <td>
                <span className={`badge ${call.status.toLowerCase()}`}>
                  {STATUS_LABELS[call.status] ?? call.status}
                </span>
              </td>
              {showAction && (
                <td>
                  {call.status === 'EXPECTED' && (
                    <button
                      type="button"
                      className="small"
                      disabled={busyId !== null}
                      onClick={() => onRecord(call, 'arrive')}
                    >
                      Mark arrived
                    </button>
                  )}
                  {call.status === 'ALONGSIDE' && (
                    <button
                      type="button"
                      className="small"
                      disabled={busyId !== null}
                      onClick={() => onRecord(call, 'depart')}
                    >
                      Mark departed
                    </button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function jumpTo(id) {
  const element = document.getElementById(id)
  if (!element) return
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  element.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'start' })
}

// The search box, the filter chips, the jump menu and the three sections.
// It is its own component so its filter state is kept while the data
// reloads after "Mark arrived" (the page stays on the same filters).
function Bookings({ data, token, onUnauthorized, onChanged }) {
  const [search, setSearch] = useState('')
  const [when, setWhen] = useState('all')
  const [berthFilter, setBerthFilter] = useState('all')
  const [showAllDeparted, setShowAllDeparted] = useState(false)
  const [busyId, setBusyId] = useState(null)
  const [errors, setErrors] = useState([])

  const berthNames = useMemo(
    () => Object.fromEntries(data.berths.map((berth) => [berth.id, berth.name])),
    [data.berths],
  )
  const berthLabel = (call) =>
    call.berth === null ? 'No berth yet' : (berthNames[call.berth] ?? call.berth_name ?? '-')

  // Which button a booking gets depends on its status. The server decides
  // the time (its own clock) and the new status; this page only asks.
  async function record(call, action) {
    const question =
      action === 'arrive'
        ? `Record that ${call.vessel_name} has arrived at ${call.berth_name} now?`
        : `Record that ${call.vessel_name} has left ${call.berth_name} now?`
    if (!window.confirm(question)) return

    setBusyId(call.id)
    setErrors([])
    try {
      await apiPost(`/api/vessel-calls/${call.id}/${action}/`, {}, token)
    } catch (err) {
      if (err.status === 401) {
        onUnauthorized()
        return
      }
      setErrors(errorMessages(err))
    } finally {
      setBusyId(null)
    }
    // Reload after success AND after a refusal: the page may be out of date.
    onChanged()
  }

  const query = search.trim().toLowerCase()
  const dayStart = startOfDay(data.now)
  const windowEnd = when === 'today' ? dayStart + DAY : dayStart + 7 * DAY

  // A booking passes when it fits the berth chip, the date chip and the
  // search words. For the date it uses the real times once they exist,
  // so a vessel that is late is still "today" while it is at the quay.
  function matches(call) {
    if (berthFilter !== 'all' && String(call.berth ?? 'none') !== berthFilter) {
      return false
    }
    if (when !== 'all') {
      const from = Date.parse(call.ata ?? call.eta)
      const to = Date.parse(call.atd ?? call.etd)
      if (!(from < windowEnd && to >= dayStart)) return false
    }
    if (query) {
      const text = `${call.vessel_name} ${berthLabel(call)}`.toLowerCase()
      if (!text.includes(query)) return false
    }
    return true
  }

  const groups = SECTIONS.map((section) => {
    const all = data.calls.filter((call) => call.status === section.status)
    const shown = all.filter(matches).sort(section.sort)
    return { ...section, total: all.length, shown }
  })

  const shownCount = groups.reduce((sum, group) => sum + group.shown.length, 0)
  const filtersOn = query !== '' || when !== 'all' || berthFilter !== 'all'
  const hasUnassigned = data.calls.some((call) => call.berth === null)

  function clearFilters() {
    setSearch('')
    setWhen('all')
    setBerthFilter('all')
  }

  return (
    <>
      <h3>Bookings</h3>
      <p className="notice">
        Each time is the plan. The actual time appears underneath once it has
        happened. Use the buttons to record an arrival or a departure; the
        status changes by itself.
      </p>

      <div className="sched-toolbar" role="search">
        <div>
          <label className="sched-sr" htmlFor="sched-search">
            Search bookings by vessel or berth
          </label>
          <input
            id="sched-search"
            type="search"
            placeholder="Search by vessel or berth"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>

        <div className="sched-group" role="group" aria-label="Filter by date">
          <span className="sched-group-label" aria-hidden="true">When</span>
          {WHEN_CHOICES.map((choice) => (
            <button
              key={choice.id}
              type="button"
              className="sched-chip"
              aria-pressed={when === choice.id}
              onClick={() => setWhen(choice.id)}
            >
              {choice.label}
            </button>
          ))}
        </div>

        <div className="sched-group" role="group" aria-label="Filter by berth">
          <span className="sched-group-label" aria-hidden="true">Berth</span>
          <button
            type="button"
            className="sched-chip"
            aria-pressed={berthFilter === 'all'}
            onClick={() => setBerthFilter('all')}
          >
            All berths
          </button>
          {data.berths.map((berth) => (
            <button
              key={berth.id}
              type="button"
              className="sched-chip"
              aria-pressed={berthFilter === String(berth.id)}
              onClick={() => setBerthFilter(String(berth.id))}
            >
              {berth.name}
            </button>
          ))}
          {hasUnassigned && (
            <button
              type="button"
              className="sched-chip"
              aria-pressed={berthFilter === 'none'}
              onClick={() => setBerthFilter('none')}
            >
              No berth yet
            </button>
          )}
        </div>
      </div>

      <p className="sched-summary" aria-live="polite">
        Showing {shownCount} of {data.calls.length}{' '}
        {data.calls.length === 1 ? 'booking' : 'bookings'}.{' '}
        {filtersOn && (
          <button type="button" className="sched-clear" onClick={clearFilters}>
            Clear search and filters
          </button>
        )}
      </p>

      {errors.length > 0 && (
        <div className="notice error" role="alert">
          {errors.map((message) => (
            <p key={message}>{message}</p>
          ))}
        </div>
      )}

      <nav className="sched-jump" aria-label="Jump to a section">
        {groups.map((group) => (
          <button
            key={group.id}
            type="button"
            className="sched-chip"
            onClick={() => jumpTo(group.id)}
          >
            {group.title}
            <span className="sched-count">{group.shown.length}</span>
          </button>
        ))}
      </nav>

      {groups.map((group) => {
        const isDeparted = group.status === 'DEPARTED'
        const visible =
          isDeparted && !showAllDeparted
            ? group.shown.slice(0, DEPARTED_LIMIT)
            : group.shown
        return (
          <section
            key={group.id}
            id={group.id}
            className={`sched-section ${group.status.toLowerCase()}`}
            aria-labelledby={`${group.id}-title`}
          >
            <div className="sched-section-head">
              <h4 id={`${group.id}-title`}>
                {group.title} ({group.shown.length})
              </h4>
              <p className="hint">{group.hint}</p>
            </div>

            {group.shown.length === 0 ? (
              <p className="sched-empty">
                {group.total === 0
                  ? group.none
                  : 'Nothing here matches your search and filters.'}
              </p>
            ) : (
              <>
                <CallsTable
                  calls={visible}
                  berthLabel={berthLabel}
                  showAction={group.showAction}
                  busyId={busyId}
                  onRecord={record}
                />
                {isDeparted && group.shown.length > DEPARTED_LIMIT && (
                  <button
                    type="button"
                    className="small sched-more"
                    onClick={() => setShowAllDeparted((value) => !value)}
                  >
                    {showAllDeparted
                      ? 'Show fewer'
                      : `Show all ${group.shown.length} departed`}
                  </button>
                )}
              </>
            )}
          </section>
        )
      })}
    </>
  )
}

function countByStatus(calls, status) {
  return calls.filter((call) => call.status === status).length
}

function BerthSchedule({ token, onUnauthorized }) {
  // null means "still loading"
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  // Adding 1 to this number makes the effect below run again: a reload.
  const [reloadCount, setReloadCount] = useState(0)

  useEffect(() => {
    let cancelled = false

    // Three requests at once: the berths, the bookings, and the vessels
    // (the booking form needs them for its dropdown).
    Promise.all([
      apiGet('/api/berths/', token),
      apiGet('/api/vessel-calls/', token),
      apiGet('/api/vessels/', token),
    ])
      .then(([berths, calls, vessels]) => {
        if (cancelled) return
        // "now" is taken here, when the data arrives, so the red line
        // matches the moment the data was fetched.
        setData({ berths, calls, vessels, now: Date.now() })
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
  if (data === null) return <p className="notice">Loading the schedule...</p>

  const rows = groupByBerth(data.berths, data.calls)
  const hasBookings = data.calls.length > 0
  const reload = () => setReloadCount((count) => count + 1)

  return (
    <>
      {hasBookings ? (
        <>
          <Stats
            items={[
              { label: 'Expected', value: countByStatus(data.calls, 'EXPECTED'), tone: 'amber' },
              { label: 'Alongside now', value: countByStatus(data.calls, 'ALONGSIDE'), tone: 'teal' },
              { label: 'Departed', value: countByStatus(data.calls, 'DEPARTED'), tone: 'slate' },
            ]}
          />
          <p className="notice">
            Bars run from planned arrival to planned departure. Times are
            Nairobi time (EAT). The red line is now.
          </p>
          <Timeline rows={rows} calls={data.calls} now={data.now} />
        </>
      ) : (
        <p className="notice">
          No bookings yet. Use the form below to make the first one.
        </p>
      )}

      {/* The form on the left, and a photo filling the space on its right
          (if public/images has the berthSide picture). */}
      <div className="form-row">
        <BookingForm
          token={token}
          vessels={data.vessels}
          berths={data.berths}
          onUnauthorized={onUnauthorized}
          onChanged={reload}
        />
        <SidePhoto slot="berthSide" />
      </div>

      {hasBookings && (
        <Bookings
          data={data}
          token={token}
          onUnauthorized={onUnauthorized}
          onChanged={reload}
        />
      )}
    </>
  )
}

export default BerthSchedule 