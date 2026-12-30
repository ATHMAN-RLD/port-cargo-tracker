import { useEffect, useState } from 'react'
import { apiGet, apiPost, errorMessages } from './api.js'
import Stats from './Stats.jsx'
import './invoices.css'

// The menu icon for this page (a small receipt).
export function InvoiceIcon() {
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
      <path d="M6 3h12v18l-3-2-3 2-3-2-3 2z" />
      <path d="M9 8h6" />
      <path d="M9 12h6" />
    </svg>
  )
}

// Money with cents. Invoices must show the cents, unlike the summary pages.
const amountFormat = new Intl.NumberFormat('en-US', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})
function kes(value) {
  return `KES ${amountFormat.format(Number(value))}`
}

// Date and time in Kenya's time zone, with the year (an invoice is a record).
const dateTimeFormat = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Africa/Nairobi',
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})
function when(iso) {
  return iso ? dateTimeFormat.format(new Date(iso)) : '-'
}

// The quantity arrives as text like "3.00": show "3".
function quantity(value) {
  return String(Number(value))
}

const STATUS_TEXT = { PAID: 'Paid', PENDING: 'Payment pending', UNPAID: 'Unpaid' }
const BRAND_TEXT = { VISA: 'Visa', MASTERCARD: 'Mastercard' }

// "M-Pesa", "Card (Visa)" or "Cheque 123456 (KCB Bank)": how a payment is named.
function methodText(payment) {
  if (payment.method === 'MPESA') return 'M-Pesa'
  if (payment.method === 'CARD') {
    return `Card (${BRAND_TEXT[payment.card_brand] ?? 'unknown'})`
  }
  return `Cheque ${payment.cheque_number} (${payment.bank_name})`
}

// The wording of the three simulator buttons depends on what is being paid with.
function simulatorLabels(method) {
  return method === 'CHEQUE'
    ? ['Cheque cleared', 'Cheque bounced', 'Cheque withdrawn']
    : ['Customer paid', 'Payment failed', 'Customer cancelled']
}
const PAYMENT_STATUS_TEXT = {
  PENDING: 'Waiting',
  PAID: 'Paid',
  FAILED: 'Failed',
  CANCELLED: 'Cancelled',
}

function StatusBadge({ status }) {
  return <span className={`badge ${status.toLowerCase()}`}>{STATUS_TEXT[status]}</span>
}

// Paying an invoice. THIS IS A SIMULATOR: no money moves and no real card or
// M-Pesa number is ever needed. It follows the steps of a real payment
// provider: start a payment, wait for the provider's answer, then record it.
// The amount is never sent from here: the server takes it from the invoice.
function PaymentPanel({ invoice, token, onUnauthorized, onChanged }) {
  const [method, setMethod] = useState('MPESA')
  const [phone, setPhone] = useState('')
  const [brand, setBrand] = useState('VISA')
  const [chequeNumber, setChequeNumber] = useState('')
  const [bankName, setBankName] = useState('')
  const [busy, setBusy] = useState(false)
  const [errors, setErrors] = useState([])

  const status = invoice.payment_status
  const waiting = invoice.payments.find((payment) => payment.status === 'PENDING')
  const paid = invoice.payments.find((payment) => payment.status === 'PAID')

  async function run(request) {
    setBusy(true)
    setErrors([])
    try {
      await request()
      onChanged()
    } catch (err) {
      if (err.status === 401) {
        onUnauthorized()
      } else {
        setErrors(errorMessages(err))
      }
    } finally {
      setBusy(false)
    }
  }

  function handlePay(event) {
    event.preventDefault()
    let body = { method }
    if (method === 'MPESA') body = { method, phone }
    if (method === 'CARD') body = { method, card_brand: brand }
    if (method === 'CHEQUE') {
      body = { method, cheque_number: chequeNumber, bank_name: bankName }
    }
    run(() => apiPost(`/api/invoices/${invoice.id}/pay/`, body, token))
  }

  function simulate(outcome) {
    run(() => apiPost(`/api/payments/${waiting.id}/simulate/`, { outcome }, token))
  }

  return (
    <div className="pay-panel">
      <h4>
        Payment <StatusBadge status={status} />
      </h4>

      {status === 'PAID' && paid && (
        <p className="notice no-print">
          Paid {kes(paid.amount_kes)} by {methodText(paid)} on{' '}
          {when(paid.completed_at)}. Receipt <span className="mono">{paid.receipt}</span>{' '}
          (simulated).
        </p>
      )}

      {status === 'PENDING' && waiting && (
        <div className="no-print">
          <p className="notice">
            {waiting.method === 'CHEQUE'
              ? `Cheque received for ${kes(waiting.amount_kes)}. It counts as paid only when the bank clears it.`
              : `Waiting for the payment of ${kes(waiting.amount_kes)} by ${methodText(waiting)}${waiting.phone ? ` (${waiting.phone})` : ''}.`}{' '}
            {waiting.method === 'CHEQUE' ? `${methodText(waiting)}. ` : ''}
            Reference <span className="mono">{waiting.reference}</span>.
          </p>
          <div className="sim-box">
            <p className="hint">
              <strong>Simulator.</strong> A real provider would tell the server the
              result. Choose it here instead:
            </p>
            <div className="sim-buttons">
              {['success', 'failed', 'cancelled'].map((outcome, index) => (
                <button
                  key={outcome}
                  type="button"
                  className="small"
                  disabled={busy}
                  onClick={() => simulate(outcome)}
                >
                  {simulatorLabels(waiting.method)[index]}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {status === 'UNPAID' && Number(invoice.total_kes) <= 0 && (
        <p className="notice no-print">This invoice has nothing to pay.</p>
      )}

      {status === 'UNPAID' && Number(invoice.total_kes) > 0 && (
        <form className="pay-form no-print" onSubmit={handlePay}>
          <label htmlFor={`method-${invoice.id}`}>Payment method</label>
          <select
            id={`method-${invoice.id}`}
            value={method}
            onChange={(event) => setMethod(event.target.value)}
          >
            <option value="MPESA">M-Pesa</option>
            <option value="CARD">Card (Visa or Mastercard)</option>
            <option value="CHEQUE">Cheque</option>
          </select>

          {method === 'MPESA' && (
            <>
              <label htmlFor={`phone-${invoice.id}`}>M-Pesa phone number</label>
              <input
                id={`phone-${invoice.id}`}
                type="tel"
                inputMode="tel"
                autoComplete="tel"
                placeholder="0712 345 678"
                value={phone}
                onChange={(event) => setPhone(event.target.value)}
              />
            </>
          )}

          {method === 'CARD' && (
            <>
              <label htmlFor={`brand-${invoice.id}`}>Card type</label>
              <select
                id={`brand-${invoice.id}`}
                value={brand}
                onChange={(event) => setBrand(event.target.value)}
              >
                <option value="VISA">Visa</option>
                <option value="MASTERCARD">Mastercard</option>
              </select>
              <p className="hint">
                No card number is asked for here. With a real provider, you would
                type it on the provider&apos;s own secure page, never on this one.
              </p>
            </>
          )}

          {method === 'CHEQUE' && (
            <>
              <label htmlFor={`cheque-${invoice.id}`}>Cheque number</label>
              <input
                id={`cheque-${invoice.id}`}
                type="text"
                inputMode="numeric"
                autoComplete="off"
                placeholder="123456"
                value={chequeNumber}
                onChange={(event) => setChequeNumber(event.target.value)}
              />
              <label htmlFor={`bank-${invoice.id}`}>Bank on the cheque</label>
              <input
                id={`bank-${invoice.id}`}
                type="text"
                autoComplete="off"
                placeholder="KCB Bank"
                value={bankName}
                onChange={(event) => setBankName(event.target.value)}
              />
              <p className="hint">
                A cheque is not instant. It is recorded now and counts as paid only
                after the bank clears it.
              </p>
            </>
          )}

          {errors.length > 0 && (
            <div className="notice error" role="alert">
              {errors.map((message) => (
                <p key={message}>{message}</p>
              ))}
            </div>
          )}

          <button type="submit" className="primary" disabled={busy}>
            {busy
              ? 'Working...'
              : method === 'CHEQUE'
                ? `Record cheque for ${kes(invoice.total_kes)}`
                : `Pay ${kes(invoice.total_kes)}`}
          </button>
        </form>
      )}

      {status !== 'UNPAID' && errors.length > 0 && (
        <div className="notice error no-print" role="alert">
          {errors.map((message) => (
            <p key={message}>{message}</p>
          ))}
        </div>
      )}

      {invoice.payments.length > 0 && (
        <ul className="pay-history">
          {invoice.payments.map((payment) => (
            <li key={payment.id}>
              <span className="mono">{payment.reference}</span>
              <span>{methodText(payment)}</span>
              <span>{kes(payment.amount_kes)}</span>
              <span>{PAYMENT_STATUS_TEXT[payment.status]}</span>
              <span className="hint">{when(payment.completed_at ?? payment.created_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function InvoiceDocument({ invoice, token, onUnauthorized, onChanged }) {
  // Print only this invoice: the style sheet hides everything else while
  // the "print-this" class is on, and the class is removed afterwards.
  function handlePrint(event) {
    const doc = event.currentTarget.closest('.invoice-doc')
    doc.classList.add('print-this')
    window.print()
    doc.classList.remove('print-this')
  }

  return (
    <section className="invoice-doc" aria-label={`Invoice ${invoice.number}`}>
      <p className="notice invoice-demo">
        <strong>Demo invoice.</strong> This is a calculation exercise, not a tax
        invoice. A real invoice in Kenya is issued through KRA&apos;s eTIMS.
        Prices and the tax rate are demo values.
      </p>

      <div className="invoice-head">
        <div>
          <h3>Invoice {invoice.number}</h3>
          <p className="hint">Issued {when(invoice.issued_at)}</p>
        </div>
        <button type="button" className="small no-print" onClick={handlePrint}>
          Print
        </button>
      </div>

      <dl className="invoice-facts">
        <dt>Vessel</dt>
        <dd>
          {invoice.vessel_name} <span className="mono">(IMO {invoice.imo_number})</span>
        </dd>
        <dt>Berth</dt>
        <dd>{invoice.berth_name ?? '-'}</dd>
        <dt>Arrived</dt>
        <dd>{when(invoice.arrived)}</dd>
        <dt>Departed</dt>
        <dd>{when(invoice.departed)}</dd>
      </dl>

      <div className="table-wrap">
        <table className="invoice-table">
          <thead>
            <tr>
              <th>Charge</th>
              <th className="num">Quantity</th>
              <th className="num">Unit price</th>
              <th className="num">Amount</th>
            </tr>
          </thead>
          <tbody>
            {invoice.lines.length === 0 ? (
              <tr>
                <td colSpan="4">No charges on this invoice.</td>
              </tr>
            ) : (
              invoice.lines.map((line) => (
                <tr key={line.id}>
                  <td>{line.description}</td>
                  <td className="num">
                    {quantity(line.quantity)} {line.unit}
                  </td>
                  <td className="num">{kes(line.unit_price_kes)}</td>
                  <td className="num">{kes(line.amount_kes)}</td>
                </tr>
              ))
            )}
          </tbody>
          <tfoot>
            <tr>
              <td colSpan="3">Subtotal</td>
              <td className="num">{kes(invoice.subtotal_kes)}</td>
            </tr>
            <tr>
              <td colSpan="3">
                {invoice.tax_name} ({Number(invoice.tax_rate_percent)}%)
              </td>
              <td className="num">{kes(invoice.tax_kes)}</td>
            </tr>
            <tr className="invoice-total">
              <td colSpan="3">Total</td>
              <td className="num">{kes(invoice.total_kes)}</td>
            </tr>
          </tfoot>
        </table>
      </div>

      <PaymentPanel
        invoice={invoice}
        token={token}
        onUnauthorized={onUnauthorized}
        onChanged={onChanged}
      />
    </section>
  )
}

function Invoices({ token, onUnauthorized }) {
  // null means "still loading"
  const [invoices, setInvoices] = useState(null)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [openId, setOpenId] = useState(null)
  const [reloadCount, setReloadCount] = useState(0)

  useEffect(() => {
    let cancelled = false

    apiGet('/api/invoices/', token)
      .then((data) => {
        if (cancelled) return
        setInvoices(data)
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
  if (invoices === null) return <p className="notice">Loading the invoices...</p>

  if (invoices.length === 0) {
    return (
      <p className="notice">
        No invoices yet. An invoice is made automatically when a vessel is
        recorded as departed.
      </p>
    )
  }

  const query = search.trim().toLowerCase()
  const shown = invoices.filter(
    (invoice) =>
      query === '' ||
      `${invoice.number} ${invoice.vessel_name} ${invoice.imo_number}`
        .toLowerCase()
        .includes(query),
  )
  const billed = invoices.reduce((sum, invoice) => sum + Number(invoice.total_kes), 0)
  const tax = invoices.reduce((sum, invoice) => sum + Number(invoice.tax_kes), 0)
  const owed = invoices
    .filter((invoice) => invoice.payment_status !== 'PAID')
    .reduce((sum, invoice) => sum + Number(invoice.total_kes), 0)

  return (
    <>
      <Stats
        items={[
          { label: 'Invoices', value: invoices.length, tone: 'blue' },
          { label: 'Total billed', value: kes(billed), tone: 'teal' },
          { label: 'Not paid yet', value: kes(owed), tone: 'amber' },
          { label: 'Tax included', value: kes(tax), tone: 'orange' },
        ]}
      />

      <div className="toolbar">
        <div className="search">
          <label className="sr-only" htmlFor="invoice-search">
            Search invoices by number, vessel or IMO number
          </label>
          <input
            id="invoice-search"
            type="search"
            placeholder="Search number, vessel or IMO"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
      </div>

      <p className="result-count" aria-live="polite">
        Showing {shown.length} of {invoices.length}{' '}
        {invoices.length === 1 ? 'invoice' : 'invoices'}.
      </p>

      {shown.length === 0 ? (
        <p className="notice">No invoice matches your search.</p>
      ) : (
        <ul className="invoice-list">
          {shown.map((invoice) => {
            const open = invoice.id === openId
            return (
              <li key={invoice.id} className="card invoice-item">
                <div className="invoice-row">
                  <span className="mono invoice-number">{invoice.number}</span>
                  <span className="invoice-vessel">{invoice.vessel_name}</span>
                  <span className="hint">Departed {when(invoice.departed)}</span>
                  <StatusBadge status={invoice.payment_status} />
                  <strong className="invoice-amount">{kes(invoice.total_kes)}</strong>
                  <button
                    type="button"
                    className="small"
                    aria-expanded={open}
                    onClick={() => setOpenId(open ? null : invoice.id)}
                  >
                    {open ? 'Hide' : 'View'}
                  </button>
                </div>
                {open && (
                  <InvoiceDocument
                    invoice={invoice}
                    token={token}
                    onUnauthorized={onUnauthorized}
                    onChanged={() => setReloadCount((count) => count + 1)}
                  />
                )}
              </li>
            )
          })}
        </ul>
      )}
    </>
  )
}

export default Invoices 