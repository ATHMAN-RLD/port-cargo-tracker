import { flagCode } from './flags.js'

// Every flag picture of the flag-icons package (MIT licence), as web addresses.
// Vite finds the files while building; the browser loads only the flags that
// are actually shown on the page.
const FLAG_FILES = import.meta.glob('../node_modules/flag-icons/flags/4x3/*.svg', {
  query: '?no-inline',
  import: 'default',
  eager: true,
})

// A country's flag picture followed by its name. If the name is not one we
// have a picture for, only the name is shown.
export default function Flag({ name }) {
  if (!name) return '-'
  const code = flagCode(name)
  const url = code ? FLAG_FILES[`../node_modules/flag-icons/flags/4x3/${code}.svg`] : null
  return (
    <span className="flag-line">
      {url && <img className="flag-picture" src={url} alt={`Flag of ${name}`} />}
      {name}
    </span>
  )
} 