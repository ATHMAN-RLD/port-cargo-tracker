import { useCallback, useState } from 'react'
import { clearToken, getToken, saveToken } from './api.js'
import { Icon, PortScene } from './Art.jsx'
import BerthSchedule from './BerthSchedule.jsx'
import Containers from './Containers.jsx'
import Footer from './Footer.jsx'
import Gate from './Gate.jsx'
import InfoPage from './InfoPages.jsx'
import Invoices, { InvoiceIcon } from './Invoices.jsx'
import Login from './Login.jsx'
import { BesideForm, Gallery, HeroScene, PageBackdrop, PageStrip } from './Photo.jsx'
import PortMap from './PortMap.jsx'
import Vessels, { ShipIcon } from './Vessels.jsx'

// The pages in the menu bar. To add a page later: add a line here
// and one more case below.
const PAGES = [
  {
    id: 'containers',
    label: 'Containers',
    icon: 'containers',
    subtitle: 'Every container in the terminal: where it is and what it owes.',
  },
  {
    id: 'berths',
    label: 'Berth schedule',
    icon: 'berth',
    subtitle: 'Which vessel is at which berth, and when.',
  },
  {
    id: 'vessels',
    label: 'Vessels',
    icon: 'ship',
    subtitle: 'The ships that call at the port, with their photos.',
  },
  {
    id: 'invoices',
    label: 'Invoices',
    icon: 'invoice',
    subtitle: 'What each vessel owes after its visit: charges, tax and total.',
  },
  {
    id: 'gate',
    label: 'Gate',
    icon: 'gate',
    subtitle: 'Release containers to the trucks that collect them.',
  },
  {
    id: 'map',
    label: 'Port map',
    icon: 'map',
    subtitle: 'Where the berths are, and which ones have a vessel alongside.',
  },
]

// 'ship' and 'invoice' are drawn by their own pages; the others come from Art.jsx.
function PageIcon({ name }) {
  if (name === 'ship') return <ShipIcon />
  if (name === 'invoice') return <InvoiceIcon />
  return <Icon name={name} />
}

function App() {
  // The token is the proof of login. No token means show the login page.
  const [token, setToken] = useState(getToken)
  const [page, setPage] = useState('containers')
  // null, or 'contact' / 'terms' / 'privacy': a footer page shown instead of
  // the normal page. It works with or without a login.
  const [info, setInfo] = useState(null)

  function handleLogin(newToken) {
    saveToken(newToken)
    setToken(newToken)
    setInfo(null)
  }

  // useCallback keeps this function the same between renders,
  // so the pages do not reload their data every time.
  const handleLogout = useCallback(() => {
    clearToken()
    setToken(null)
    setInfo(null)
    setPage('containers') // the next person to log in starts on the first page
  }, [])

  function openTab(id) {
    setInfo(null) // choosing a tab always leaves the footer pages
    setPage(id)
  }

  function openInfo(id) {
    setInfo(id)
    window.scrollTo(0, 0) // the link is at the bottom, the page starts at the top
  }

  const currentPage = PAGES.find((item) => item.id === page)

  return (
    <div className="app">
      <PageBackdrop />
      {/* The banner: a sky, a ship and a crane, with the app's name on top. */}
      <header className={token ? 'hero' : 'hero hero-tall'}>
        <div className="wrap hero-inner">
          <div className="brand">
            <span className="brand-mark">
              <Icon name="anchor" />
            </span>
            <div>
              <h1>Mombasa Port Cargo Tracker</h1>
              <p className="tagline">
                {token
                  ? 'Terminal operations'
                  : 'Berths, containers and the gate, in one place.'}
              </p>
            </div>
          </div>
          {token && (
            <button type="button" className="link" onClick={handleLogout}>
              <Icon name="logout" />
              Log out
            </button>
          )}
        </div>
        {/* The picture has its own band. With a photo in public/images the photo
            fills the banner; without one the drawn scene is shown. */}
        <HeroScene>
          <PortScene />
        </HeroScene>
      </header>

      {token && (
        <div className="tabbar">
          <nav className="wrap tabs" aria-label="Main">
            {PAGES.map((item) => {
              const active = item.id === page && info === null
              return (
                <button
                  key={item.id}
                  type="button"
                  className={active ? 'tab active' : 'tab'}
                  aria-current={active ? 'page' : undefined}
                  onClick={() => openTab(item.id)}
                >
                  <PageIcon name={item.icon} />
                  {item.label}
                </button>
              )
            })}
          </nav>
        </div>
      )}

      <main className={token ? 'wrap' : 'wrap over-hero'}>
        {info !== null ? (
          <InfoPage id={info} onBack={() => setInfo(null)} />
        ) : token ? (
          <div className="content-panel">
            <PageStrip key={page} slot={page} />
            <div className="page-head">
              <span className="page-icon">
                <PageIcon name={currentPage.icon} />
              </span>
              <div>
                <h2>{currentPage.label}</h2>
                <p>{currentPage.subtitle}</p>
              </div>
            </div>
            {page === 'containers' && (
              <Containers token={token} onUnauthorized={handleLogout} />
            )}
            {page === 'berths' && (
              <BerthSchedule token={token} onUnauthorized={handleLogout} />
            )}
            {page === 'vessels' && (
              <Vessels token={token} onUnauthorized={handleLogout} />
            )}
            {page === 'invoices' && (
              <Invoices token={token} onUnauthorized={handleLogout} />
            )}
            {page === 'gate' && (
              <BesideForm slot="gateSide">
                <Gate token={token} onUnauthorized={handleLogout} />
              </BesideForm>
            )}
            {page === 'map' && (
              <PortMap token={token} onUnauthorized={handleLogout} />
            )}
          </div>
        ) : (
          <Login onLogin={handleLogin} />
        )}
      </main>

      {token && info === null && <Gallery />}

      <Footer current={info} onOpen={openInfo} />
    </div>
  )
}

export default App 