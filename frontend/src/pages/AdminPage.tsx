import { useCallback, useEffect, useMemo, useState } from 'react'
import { decideTicket, listTickets } from '../api/tickets'
import type { Ticket, User } from '../types'
import { ChatPanel } from '../components/ChatPanel'
import { ErrorBanner } from '../components/ErrorBanner'
import { Pagination } from '../components/Pagination'
import { formatCategory, formatStatus, priorityTone, statusTone } from '../components/TicketBadge'

type Props = {
  user: User
  onSignOut: () => void
}

const TICKETS_PER_PAGE = 5

const STATUS_OPTIONS = [
  { value: 'ALL', label: 'All' },
  { value: 'PENDING_APPROVAL', label: 'Pending Approval' },
  { value: 'APPROVED', label: 'Approved' },
  { value: 'REJECTED', label: 'Rejected' },
]

export function AdminPage({ user, onSignOut }: Props) {
  const [tickets, setTickets] = useState<Ticket[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [query, setQuery] = useState('')
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [page, setPage] = useState(1)
  const [resolutionNote, setResolutionNote] = useState('')
  const [decisionSubmitting, setDecisionSubmitting] = useState<'APPROVED' | 'REJECTED' | null>(null)
  const [decisionError, setDecisionError] = useState<unknown>(null)
  const [leftTab, setLeftTab] = useState<'queue' | 'assistant'>('queue')

  const loadTickets = useCallback(async () => {
    setPage(1)
    setLoading(true)
    setError(null)
    try {
      const res = await listTickets({ status: statusFilter, q: query })
      setTickets(res.items)
      setSelectedId((prev) => (prev && res.items.some((t) => t.id === prev) ? prev : (res.items[0]?.id ?? null)))
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [statusFilter, query])

  useEffect(() => {
    void loadTickets()
  }, [loadTickets])

  const selected = useMemo(() => tickets.find((t) => t.id === selectedId) ?? null, [tickets, selectedId])
  const pageCount = Math.max(1, Math.ceil(tickets.length / TICKETS_PER_PAGE))
  const currentPage = Math.min(page, pageCount)
  const visibleTickets = useMemo(
    () => tickets.slice((currentPage - 1) * TICKETS_PER_PAGE, currentPage * TICKETS_PER_PAGE),
    [tickets, currentPage],
  )

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])

  useEffect(() => {
    setResolutionNote(selected?.resolution_note ?? '')
    setDecisionError(null)
  }, [selected?.id, selected?.resolution_note])

  const handleDecision = async (decision: 'APPROVED' | 'REJECTED') => {
    if (!selected) return
    const note = resolutionNote.trim()
    if (!note) {
      setDecisionError(new Error('Resolution note is required before approving or rejecting.'))
      return
    }
    setDecisionSubmitting(decision)
    setDecisionError(null)
    try {
      const updated = await decideTicket(selected.ticket_code, { decision, resolution_note: note })
      setTickets((prev) => prev.map((t) => (t.id === updated.id ? updated : t)))
    } catch (err) {
      setDecisionError(err)
    } finally {
      setDecisionSubmitting(null)
    }
  }

  const isClosed = selected?.status === 'APPROVED' || selected?.status === 'REJECTED'

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-header-left">
          <div className="wordmark" aria-label="DeskGuard">
            <span className="wordmark-mark" aria-hidden="true">DG</span>
            <span className="wordmark-name">DeskGuard</span>
          </div>
          <span className="header-divider" aria-hidden="true" />
          <span className="header-context">IT admin queue</span>
        </div>
        <div className="app-header-right">
          <span className="user-chip" title={user.email}>
            <span className="user-dot" aria-hidden="true" />
            {user.display_name}
          </span>
          <button type="button" className="btn btn-ghost btn-small" onClick={onSignOut}>Sign out</button>
        </div>
      </header>

      <main className="workspace workspace-admin">
        <div className="workspace-left">
          <section className="panel admin-left-panel">
            <div className="panel-header panel-header-row">
              <div>
                <p className="panel-eyebrow">Operations</p>
                <h2 className="panel-title">Ticket queue</h2>
                <p className="panel-subtitle">Review requests and use the assistant for policy context.</p>
              </div>
              <div className="segmented" role="tablist" aria-label="Left panel view">
                <button
                  type="button"
                  role="tab"
                  aria-selected={leftTab === 'queue'}
                  className={`segmented-btn ${leftTab === 'queue' ? 'segmented-btn-active' : ''}`}
                  onClick={() => setLeftTab('queue')}
                >
                  Queue
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={leftTab === 'assistant'}
                  className={`segmented-btn ${leftTab === 'assistant' ? 'segmented-btn-active' : ''}`}
                  onClick={() => setLeftTab('assistant')}
                >
                  AI Assistant
                </button>
              </div>
            </div>

            <div
              className="admin-assistant-wrap"
              style={{ display: leftTab === 'assistant' ? 'flex' : 'none' }}
              aria-hidden={leftTab !== 'assistant'}
            >
              <ChatPanel
                role="it_agent"
                userId={user.id}
                title="AI Assistant"
                subtitle="Policy-grounded help for reviewing requests. No ticket actions are taken automatically."
              />
            </div>

            <div style={{ display: leftTab === 'queue' ? 'contents' : 'none' }} aria-hidden={leftTab !== 'queue'}>
              <div className="filters">
                <div className="field filter-field">
                  <label className="field-label" htmlFor="admin-status-filter">Status</label>
                  <select id="admin-status-filter" className="input" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                    {STATUS_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </div>
                <div className="field filter-field filter-field-grow">
                  <label className="field-label" htmlFor="admin-search">Search</label>
                  <input
                    id="admin-search"
                    className="input"
                    type="search"
                    placeholder="Code, title, category, requester"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                </div>
              </div>

              {error ? <ErrorBanner error={error} onDismiss={() => setError(null)} title="Could not load tickets" /> : null}

              <div className="ticket-list admin-ticket-list" aria-label="Ticket queue">
                <div className="ticket-scroll">
                  {loading ? (
                    <div className="skeleton-list" aria-hidden="true">
                      <div className="skeleton-row" />
                      <div className="skeleton-row" />
                      <div className="skeleton-row" />
                      <div className="skeleton-row" />
                    </div>
                  ) : tickets.length === 0 ? (
                    <div className="empty-state">
                      <p className="empty-state-title">No tickets in this view</p>
                      <p className="empty-state-body">Adjust filters or check back when new requests arrive.</p>
                    </div>
                  ) : (
                    <ul className="ticket-items">
                      {visibleTickets.map((t) => (
                        <li key={t.id}>
                          <button
                            type="button"
                            className={`ticket-item ${selectedId === t.id ? 'ticket-item-selected' : ''}`}
                            onClick={() => setSelectedId(t.id)}
                          >
                            <div className="ticket-item-top">
                              <span className="ticket-code">{t.ticket_code}</span>
                              <span className={statusTone(t.status)}>{formatStatus(t.status)}</span>
                            </div>
                            <p className="ticket-item-title">{t.title}</p>
                            <div className="ticket-item-meta">
                              <span className="muted small">{formatCategory(t.category)}</span>
                              <span className={priorityTone(t.priority)}>{t.priority}</span>
                            </div>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <Pagination page={currentPage} pageCount={pageCount} onPageChange={setPage} />
              </div>
            </div>
          </section>
        </div>

        <div className="workspace-right">
          <section className="panel admin-detail-panel" aria-label="Ticket detail">
            <div className="panel-header">
              <div>
                <p className="panel-eyebrow">Review</p>
                <h2 className="panel-title">Ticket detail</h2>
                <p className="panel-subtitle">Approve or reject with a clear resolution note.</p>
              </div>
            </div>

            {!selected ? (
              <div className="empty-state">
                <p className="empty-state-title">No ticket selected</p>
                <p className="empty-state-body">Select a ticket from the queue to review its details.</p>
              </div>
            ) : (
              <div className="admin-detail-content">
                <div className="ticket-detail-header">
                  <div>
                    <p className="ticket-code">{selected.ticket_code}</p>
                    <h3 className="ticket-detail-title">{selected.title}</h3>
                  </div>
                  <span className={statusTone(selected.status)}>{formatStatus(selected.status)}</span>
                </div>

                <dl className="detail-grid">
                  <div>
                    <dt>Requester</dt>
                    <dd>{selected.requester_email ?? `Requester #${selected.requester_id}`}</dd>
                  </div>
                  <div>
                    <dt>Category</dt>
                    <dd>{formatCategory(selected.category)}</dd>
                  </div>
                  <div>
                    <dt>Priority</dt>
                    <dd>{selected.priority}</dd>
                  </div>
                  <div>
                    <dt>Created</dt>
                    <dd>{new Date(selected.created_at).toLocaleString()}</dd>
                  </div>
                </dl>

                <div className="detail-section">
                  <h4>Description</h4>
                  <p className="detail-text">{selected.description}</p>
                </div>

                <div className="detail-section">
                  <h4>AI summary</h4>
                  {selected.ai_summary ? <p className="detail-text">{selected.ai_summary}</p> : <p className="muted">No AI summary recorded.</p>}
                </div>

                <div className="detail-section">
                  <h4>Policy citation</h4>
                  {selected.policy_section ? (
                    <span className="citation-chip" title={selected.policy_doc ?? undefined}>
                      {selected.policy_doc ? <span className="citation-doc">{selected.policy_doc.replace(/\.md$/i, '')}</span> : null}
                      <span className="citation-section">Section {selected.policy_section}</span>
                    </span>
                  ) : (
                    <p className="muted">No policy citation recorded.</p>
                  )}
                </div>

                <div className="detail-section">
                  <label className="field-label" htmlFor="resolution-note">Resolution note <span className="req">*</span></label>
                  <textarea
                    id="resolution-note"
                    className="input"
                    rows={5}
                    value={resolutionNote}
                    onChange={(e) => setResolutionNote(e.target.value)}
                    placeholder="Explain the decision for the requester."
                    disabled={isClosed || decisionSubmitting !== null}
                    maxLength={1000}
                  />
                  <div className="field-meta">
                    <span className="muted small">{isClosed ? 'This ticket is already decided.' : 'Required for approve or reject.'}</span>
                    <span className="char-counter">{resolutionNote.length}/1000</span>
                  </div>
                </div>

                {decisionError ? <ErrorBanner error={decisionError} onDismiss={() => setDecisionError(null)} title="Decision could not be saved" /> : null}

                <div className="admin-actions">
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={isClosed || decisionSubmitting !== null}
                    onClick={() => void handleDecision('APPROVED')}
                  >
                    {decisionSubmitting === 'APPROVED' ? 'Approving...' : 'Approve'}
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger"
                    disabled={isClosed || decisionSubmitting !== null}
                    onClick={() => void handleDecision('REJECTED')}
                  >
                    {decisionSubmitting === 'REJECTED' ? 'Rejecting...' : 'Reject'}
                  </button>
                </div>
              </div>
            )}
          </section>
        </div>
      </main>
    </div>
  )
}



