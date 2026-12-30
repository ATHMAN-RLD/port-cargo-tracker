import { photoCredits, usePhoto } from './photoUtils.js'
import './footer.css'

// The strip at the bottom of every page. The three links do not go to other
// web addresses: they ask the app to show a page (see InfoPages.jsx).
function Footer({ current, onOpen }) {
  const credits = photoCredits()
  const backdrop = usePhoto('footer')
  const links = [
    { id: 'contact', label: 'Contact' },
    { id: 'terms', label: 'Terms of use' },
    { id: 'privacy', label: 'Privacy policy' },
  ]

  return (
    <footer
      className={backdrop ? 'site-footer has-photo' : 'site-footer'}
      style={backdrop ? { backgroundImage: `url("${backdrop}")` } : undefined}
    >
      <div className="wrap footer-inner">
        <div className="footer-brand">
          <strong>Mombasa Port Cargo Tracker</strong>
          <p>
            A portfolio project for learning how terminal software works. It is
            not connected to, or endorsed by, the Kenya Ports Authority.
          </p>
        </div>

        <nav className="footer-links" aria-label="About this site">
          {links.map((link) => (
            <button
              key={link.id}
              type="button"
              className="footer-link"
              aria-current={current === link.id ? 'page' : undefined}
              onClick={() => onOpen(link.id)}
            >
              {link.label}
            </button>
          ))}
        </nav>

        <p className="footer-note">
          For information only. Times and amounts come from the data entered in
          this system. Map data &copy; OpenStreetMap contributors.
          {credits.length > 0 && <> Photos: {credits.join('; ')}.</>}
        </p>
      </div>
    </footer>
  )
}

export default Footer 