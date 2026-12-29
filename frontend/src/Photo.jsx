import { useEffect, useState } from 'react'
import { PHOTOS } from './images.js'
import './photos.css'

// The file types the site looks for, in this order.
const EXTENSIONS = ['jpg', 'jpeg', 'png', 'webp', 'avif']

// What was found for each file name this visit: the web address of the
// picture, or null when there is none. It saves asking again on every page.
const found = new Map()

function canLoad(url) {
  return new Promise((resolve) => {
    const image = new Image()
    image.onload = () => resolve(true)
    image.onerror = () => resolve(false)
    image.src = url
  })
}

// Returns the address of the photo for a slot, or null if there is no
// photo (yet). Nothing breaks when a picture is missing: the page just
// shows what it showed before.
export function usePhoto(slot) {
  const name = PHOTOS[slot]?.file
  const [url, setUrl] = useState(() => (name ? found.get(name) ?? null : null))

  useEffect(() => {
    if (!name || found.has(name)) return undefined
    let cancelled = false
    async function look() {
      for (const extension of EXTENSIONS) {
        const candidate = `/images/${name}.${extension}`
        if (await canLoad(candidate)) {
          found.set(name, candidate)
          if (!cancelled) setUrl(candidate)
          return
        }
      }
      found.set(name, null)
    }
    look()
    return () => {
      cancelled = true
    }
  }, [name])

  return url
}

// The wide picture at the top of a page. Renders nothing without a photo.
// aria-hidden: it is decoration, the page title says what the page is.
export function PageStrip({ slot }) {
  const url = usePhoto(slot)
  if (!url) return null
  return (
    <div
      className="page-strip"
      style={{ backgroundImage: `url("${url}")` }}
      aria-hidden="true"
    />
  )
}

// The picture at the top of the login card.
export function LoginPhoto() {
  const url = usePhoto('login')
  if (!url) return null
  return (
    <div
      className="login-photo"
      style={{ backgroundImage: `url("${url}")` }}
      aria-hidden="true"
    />
  )
}

// The banner. With a photo it fills the whole banner under the title;
// without one it shows the drawn scene that is passed in as children.
export function HeroScene({ children }) {
  const url = usePhoto('hero')
  return (
    <>
      {url && (
        <div
          className="hero-photo"
          style={{ backgroundImage: `url("${url}")` }}
          aria-hidden="true"
        />
      )}
      <div className="hero-scene">{url ? null : children}</div>
    </>
  )
}

// A faint picture fixed behind the whole page, so the space around the
// cards is not plain. It stays still while the page scrolls.
export function PageBackdrop() {
  const url = usePhoto('backdrop')
  if (!url) return null
  return (
    <div
      className="page-backdrop"
      style={{ backgroundImage: `url("${url}")` }}
      aria-hidden="true"
    />
  )
}

// A tall picture that sits beside a form, filling the space next to it.
// It is used inside a .form-row (see photos.css). Without a photo it
// renders nothing, and the form simply stays on its own.
export function SidePhoto({ slot }) {
  const url = usePhoto(slot)
  if (!url) return null
  return (
    <div
      className="side-photo"
      style={{ backgroundImage: `url("${url}")` }}
      aria-hidden="true"
    />
  )
}

// Wraps a page whose form leaves a blank space on its right (the Gate page).
// With a photo, the form gets a picture drawn beside it, filling that
// space (see .beside-form in photos.css). The page itself is not changed:
// it does not know the picture is there. Without a photo, it adds nothing.
export function BesideForm({ slot, children }) {
  const url = usePhoto(slot)
  if (!url) return children
  return (
    <div className="beside-form" style={{ '--beside-photo': `url("${url}")` }}>
      {children}
    </div>
  )
}

// Up to three photos in a row between the page and the footer. Photos that
// are not in the folder are left out; with none, nothing is shown.
export function Gallery() {
  const first = usePhoto('gallery1')
  const second = usePhoto('gallery2')
  const third = usePhoto('gallery3')
  const tiles = [
    ['gallery1', first],
    ['gallery2', second],
    ['gallery3', third],
  ].filter(([, url]) => url)
  if (tiles.length === 0) return null

  return (
    <section className="wrap gallery" aria-label="Photos of the port">
      {tiles.map(([slot, url]) => (
        <div
          key={slot}
          className="gallery-tile"
          style={{ backgroundImage: `url("${url}")` }}
        >
          {PHOTOS[slot].caption && <span>{PHOTOS[slot].caption}</span>}
        </div>
      ))}
    </section>
  )
}

// The credits for the photos that have one, for the footer.
export function photoCredits() {
  return Object.values(PHOTOS)
    .map((photo) => photo.credit.trim())
    .filter((credit) => credit !== '')
} 