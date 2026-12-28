// The three pages behind the footer links: Contact, Terms and Privacy.
//
// IMPORTANT: change CONTACT_EMAIL to the address where you want to be
// reached before you show this project to anyone. These texts are plain
// templates for a portfolio project. They are not legal advice, so have them
// checked before a real company relies on them.

const CONTACT_EMAIL = 'omaimuta@gmail.com.com'
const OWNER = 'Omari'
const UPDATED = 'December 2026'

function Contact() {
  return (
    <>
      <p>
        Mombasa Port Cargo Tracker is a learning project built by {OWNER}. It
        shows how a container terminal can track vessels, berths, containers and
        gate movements.
      </p>
      <h3>Get in touch</h3>
      <p>
        Questions, bug reports or ideas are welcome. Write to{' '}
        <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>.
      </p>
      <h3>Please note</h3>
      <p>
        This project is not run by the Kenya Ports Authority or any shipping
        line, and it cannot help with real cargo, real vessels or customs
        queries. For those, please contact the port authority or your shipping
        agent directly.
      </p>
    </>
  )
}

function Terms() {
  return (
    <>
      <p>Last updated: {UPDATED}.</p>
      <h3>What this is</h3>
      <p>
        This site is a demonstration. The vessels, containers, berths, fees and
        dates you see are sample data entered for learning and testing.
      </p>
      <h3>Information only</h3>
      <p>
        Nothing here is an official record, invoice, tax document or shipping
        instruction. Do not make real decisions about cargo, money or safety
        based on what this site shows.
      </p>
      <h3>No warranty</h3>
      <p>
        The site is provided as it is, without any promise that it is correct,
        complete or always available. It may change or be taken down at any
        time. To the extent the law allows, the owner is not responsible for
        loss arising from its use.
      </p>
      <h3>Using it fairly</h3>
      <p>
        Please do not try to break into the system, overload it, or use it to
        store information about real people or real shipments.
      </p>
      <h3>Third-party material</h3>
      <p>
        Street maps are provided by OpenStreetMap and its contributors, and are
        shown with the map library Leaflet. Their own terms apply to that
        material.
      </p>
    </>
  )
}

function Privacy() {
  return (
    <>
      <p>Last updated: {UPDATED}.</p>
      <h3>What we keep</h3>
      <p>
        To let you log in, the system keeps your username and a protected form
        of your password. After you log in, a login token is kept in your
        browser so you stay signed in. Logging out removes it.
      </p>
      <h3>What we do not do</h3>
      <p>
        This site does not use advertising, analytics or tracking cookies, and
        it does not sell or share your information. The only cookie is the
        sign-in cookie the administrator pages use to keep an administrator
        logged in.
      </p>
      <h3>Server records</h3>
      <p>
        Like most web servers, the server may record technical details of each
        request, such as the time, the address requested and your network
        address, to find and fix problems.
      </p>
      <h3>Maps</h3>
      <p>
        When the Port map page opens, your browser asks OpenStreetMap&apos;s
        servers for map pictures. They can see your network address, as with any
        website you visit. See OpenStreetMap&apos;s own privacy policy for what
        they do with it.
      </p>
      <h3>Your choices</h3>
      <p>
        Please do not enter personal information about real people. To ask about
        or remove your account data, use the contact page.
      </p>
    </>
  )
}

const PAGES = {
  contact: { title: 'Contact', Body: Contact },
  terms: { title: 'Terms of use', Body: Terms },
  privacy: { title: 'Privacy policy', Body: Privacy },
}

function InfoPage({ id, onBack }) {
  const page = PAGES[id]
  if (!page) return null
  const { title, Body } = page

  return (
    <article className="card info-page">
      <button type="button" className="back-link" onClick={onBack}>
        &larr; Back
      </button>
      <h2>{title}</h2>
      <Body />
    </article>
  )
}

export default InfoPage  