import { useEffect, useState } from 'react'
import { PHOTOS } from './images.js'

// The helper (non-component) parts of the photo system live here, apart
// from Photo.jsx, because a file that exports components should export
// only components (a rule of the React dev tooling's fast refresh).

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

// The credits for the photos that have one, for the footer.
export function photoCredits() {
  return Object.values(PHOTOS)
    .map((photo) => photo.credit.trim())
    .filter((credit) => credit !== '')
} 