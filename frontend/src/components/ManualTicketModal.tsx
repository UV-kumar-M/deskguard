import { useState } from 'react'
import { createTicket } from '../api/tickets'
import type { Ticket, TicketCategory, TicketPriority } from '../types'
import { ErrorBanner } from './ErrorBanner'

type Props = {
  open: boolean
  onClose: () => void
  onCreated: (ticket: Ticket) => void
}

const CATEGORIES: { value: TicketCategory; label: string }[] = [
  { value: 'vpn', label: 'VPN' },
  { value: 'software', label: 'Software' },
  { value: 'password', label: 'Password' },
  { value: 'security', label: 'Security' },
  { value: 'general', label: 'General' },
]

const PRIORITIES: { value: TicketPriority; label: string }[] = [
  { value: 'low', label: 'Low' },
  { value: 'medium', label: 'Medium' },
  { value: 'high', label: 'High' },
]

export function ManualTicketModal({ open, onClose, onCreated }: Props) {
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [category, setCategory] = useState<TicketCategory>('general')
  const [priority, setPriority] = useState<TicketPriority>('medium')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  if (!open) return null

  const validate = () => {
    const next: Record<string, string> = {}
    if (!title.trim()) next.title = 'Title is required.'
    else if (title.trim().length > 200) next.title = 'Title must be 200 characters or fewer.'
    if (!description.trim()) next.description = 'Description is required.'
    else if (description.trim().length > 2000) next.description = 'Description must be 2000 characters or fewer.'
    setFieldErrors(next)
    return Object.keys(next).length === 0
  }

  const reset = () => {
    setTitle('')
    setDescription('')
    setCategory('general')
    setPriority('medium')
    setFieldErrors({})
    setError(null)
  }

  const handleClose = () => {
    if (submitting) return
    reset()
    onClose()
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!validate()) return
    setSubmitting(true)
    setError(null)
    try {
      const ticket = await createTicket({
        title: title.trim(),
        description: description.trim(),
        category,
        priority,
      })
      reset()
      onCreated(ticket)
      onClose()
    } catch (err) {
      setError(err)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Create ticket">
      <div className="modal">
        <div className="modal-header">
          <div>
            <p className="panel-eyebrow">Manual fallback</p>
            <h2 className="modal-title">New ticket</h2>
            <p className="panel-subtitle">Create a ticket directly. It will be sent to IT for review.</p>
          </div>
          <button type="button" className="btn btn-ghost" onClick={handleClose} disabled={submitting} aria-label="Close">
            Close
          </button>
        </div>

        {error ? <ErrorBanner error={error} onDismiss={() => setError(null)} title="Could not create ticket" /> : null}

        <form className="form" onSubmit={(e) => void handleSubmit(e)}>
          <div className="field">
            <label className="field-label" htmlFor="ticket-title">Title <span className="req">*</span></label>
            <input
              id="ticket-title"
              className={`input ${fieldErrors.title ? 'input-error' : ''}`}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={200}
              placeholder="Brief summary of the issue"
              disabled={submitting}
            />
            <div className="field-meta">
              {fieldErrors.title ? <span className="field-error">{fieldErrors.title}</span> : <span />}
              <span className="char-counter">{title.length}/200</span>
            </div>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="ticket-description">Description <span className="req">*</span></label>
            <textarea
              id="ticket-description"
              className={`input ${fieldErrors.description ? 'input-error' : ''}`}
              rows={5}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={2000}
              placeholder="What do you need, and any relevant context?"
              disabled={submitting}
            />
            <div className="field-meta">
              {fieldErrors.description ? <span className="field-error">{fieldErrors.description}</span> : <span />}
              <span className="char-counter">{description.length}/2000</span>
            </div>
          </div>

          <div className="form-row">
            <div className="field">
              <label className="field-label" htmlFor="ticket-category">Category</label>
              <select id="ticket-category" className="input" value={category} onChange={(e) => setCategory(e.target.value as TicketCategory)} disabled={submitting}>
                {CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>{c.label}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label className="field-label" htmlFor="ticket-priority">Priority</label>
              <select id="ticket-priority" className="input" value={priority} onChange={(e) => setPriority(e.target.value as TicketPriority)} disabled={submitting}>
                {PRIORITIES.map((p) => (
                  <option key={p.value} value={p.value}>{p.label}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="modal-actions">
            <button type="button" className="btn btn-secondary" onClick={handleClose} disabled={submitting}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? 'Creating...' : 'Create ticket'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
