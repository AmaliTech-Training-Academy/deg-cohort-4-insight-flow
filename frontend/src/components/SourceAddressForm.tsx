import { useState } from 'react'
import type { FormEvent } from 'react'
import { clearSourceAddress, setInventoryAddress, setOrdersAddress, SessionExpiredError } from '../api'
import type { Source } from '../api'
import type { ToastKind } from './Toast'

type SourceAddressFormProps = {
  source: Source // "orders_api" or "inventory_db"
  name: string // what people call it, e.g. "Online orders"
  onSaved: (updated: Source) => void // the backend's updated source, to refresh its row
  onClose: () => void
  onNotify: (text: string, kind: ToastKind) => void
  onSessionExpired: () => void
}

// US-04: change where the online orders or the inventory come from.
// The server tests the new address before it saves it.
function SourceAddressForm({ source, name, onSaved, onClose, onNotify, onSessionExpired }: SourceAddressFormProps) {
  const isOrders = source.name === 'orders_api'

  // Online orders: one https address.
  const [url, setUrl] = useState('')
  // Inventory: the four parts of a database address (no password: it stays on the server).
  const [host, setHost] = useState('')
  const [port, setPort] = useState('5432')
  const [database, setDatabase] = useState('')
  const [user, setUser] = useState('')

  const [saving, setSaving] = useState(false)
  // The server's reason when it refuses an address, shown as is.
  const [error, setError] = useState('')

  // Saving and going back to server settings work the same way; only the call differs.
  async function send(call: () => Promise<Source>, doneText: string) {
    setError('')
    setSaving(true)
    try {
      const updated = await call()
      onSaved(updated)
      onNotify(doneText, 'success')
      onClose()
    } catch (err) {
      if (err instanceof SessionExpiredError) {
        onSessionExpired()
      } else {
        setError(err instanceof Error ? err.message : 'Could not save the address.')
      }
    } finally {
      setSaving(false)
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (isOrders) {
      send(() => setOrdersAddress(url.trim()), name + ' now come from the new address.')
    } else {
      const address = { host: host.trim(), port: Number(port), database: database.trim(), user: user.trim() }
      send(() => setInventoryAddress(address), name + ' now comes from the new database.')
    }
  }

  function backToServerSettings() {
    send(() => clearSourceAddress(source.name), name + ' uses the server settings again.')
  }

  return (
    <form className="address-form" onSubmit={handleSubmit}>
      <h3 className="address-title">Change the {name.toLowerCase()} address</h3>
      <p className="section-intro">
        The server tries the new address first and only saves it if it works.
        {!isOrders && ' The password stays on the server.'}
      </p>

      {isOrders ? (
        <label className="field-label address-field">
          Address
          <input
            className="input"
            type="url"
            placeholder="https://orders.example.com/api/orders"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            required
          />
        </label>
      ) : (
        <div className="address-grid">
          <label className="field-label">
            Host
            <input className="input" value={host} onChange={(event) => setHost(event.target.value)} required />
          </label>
          <label className="field-label">
            Port
            <input
              className="input"
              type="number"
              min="1"
              max="65535"
              value={port}
              onChange={(event) => setPort(event.target.value)}
              required
            />
          </label>
          <label className="field-label">
            Database
            <input className="input" value={database} onChange={(event) => setDatabase(event.target.value)} required />
          </label>
          <label className="field-label">
            User
            <input className="input" value={user} onChange={(event) => setUser(event.target.value)} required />
          </label>
        </div>
      )}

      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}

      <div className="address-actions">
        <button type="submit" className="btn pill-primary" disabled={saving}>
          {saving ? 'Checking the address…' : 'Save address'}
        </button>
        <button type="button" className="btn pill-secondary" onClick={onClose} disabled={saving}>
          Cancel
        </button>
        {/* Only when an address was set here: forget it and use the server's own setting. */}
        {source.address !== null && (
          <button type="button" className="text-link" onClick={backToServerSettings} disabled={saving}>
            Use server settings
          </button>
        )}
      </div>
    </form>
  )
}

export default SourceAddressForm
