import { useCallback, useEffect, useMemo, useState } from 'react'
import { listTickets } from '../api/tickets'
import type { Ticket, User } from '../types'
import { ChatPanel } from '../components/ChatPanel'
import { ErrorBanner } from '../components/ErrorBanner'
import { ManualTicketModal } from '../components/ManualTicketModal'
import { Pagination } from '../components/Pagination'
import { formatCategory, formatStatus, priorityTone, statusTone } from '../components/TicketBadge'

type Props = {
  user: User
  onSignOut: () => void
}

const TICKETS_PER_PAGE = 5

const STATUS_OPTIONS = [
  { value: 'ALL', label: 'All statuses' },
  { value: 'PENDING_APPROVAL', label: 'Pending Approval' },
  { value: 'APPROVED', label: 'Approved' },
  { value: 'REJECTED', label: 'Rejected' },
]

export function EmployeePage({ user, onSignOut }: Props) {
  const [tickets, setTickets] = useState<Ticket[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [query, setQuery] = useState('')
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [page, setPage] = useState(1)
  const [showModal, setShowModal] = useState(false)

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

  const handleCreated = (ticket: Ticket) => {
    setTickets((prev) => [ticket, ...prev.filter((t) => t.id !== ticket.id)])
    setSelectedId(ticket.id)
    setPage(1)
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-header-left">
          <div className="wordmark" aria-label="DeskGuard">
            <span className="wordmark-mark" aria-hidden="true">DG</span>
            <span className="wordmark-name">DeskGuard</span>
          </div>
          <span className="header-divider" aria-hidden="true" />
          <span className="header-context">Employee workspace</span>
        </div>
        <div className="app-header-right">
          <span className="user-chip" title={user.email}>
            <span className="user-dot" aria-hidden="true" />
            {user.display_name}
          </span>
          <button type="button" className="btn btn-ghost btn-small" onClick={onSignOut}>Sign out</button>
        </div>
      </header>

      <main className="workspace workspace-employee">
        <div className="workspace-left">
          <ChatPanel role="employee" userId={user.id} title="AI Assistant" subtitle="Ask policy questions or request access. Confirm before any ticket is created." onTicketCreated={handleCreated} />
        </div>

        <div className="workspace-right">
          <section className="panel tickets-panel">
            <div className="panel-header panel-header-row">
              <div>
                <p className="panel-eyebrow">Requests</p>
                <h2 className="panel-title">My tickets</h2>
                <p className="panel-subtitle">Track status and IT resolution notes.</p>
              </div>
              <button type="button" className="btn btn-primary" onClick={() => setShowModal(true)}>+ New ticket</button>
            </div>

            <div className="filters">
              <div className="field filter-field">
                <label className="field-label" htmlFor="status-filter">Status</label>
                <select id="status-filter" className="input" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                  {STATUS_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
              <div className="field filter-field filter-field-grow">
                <label className="field-label" htmlFor="ticket-search">Search</label>
                <input
                  id="ticket-search"
                  className="input"
                  type="search"
                  placeholder="Search by code, title, or category"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </div>
            </div>

            {error ? <ErrorBanner error={error} onDismiss={() => setError(null)} title="Could not load tickets" /> : null}

            <div className="tickets-layout">
              <div className="ticket-list" aria-label="Ticket list">
                <div className="ticket-scroll">
                  {loading ? (
                    <div className="skeleton-list" aria-hidden="true">
                      <div className="skeleton-row" />
                      <div className="skeleton-row" />
                      <div className="skeleton-row" />
                    </div>
                  ) : tickets.length === 0 ? (
                    <div className="empty-state">
                      <p className="empty-state-title">No tickets found</p>
                      <p className="empty-state-body">Create a new ticket or adjust your filters.</p>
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

              <div className="ticket-detail" aria-label="Ticket detail">
                {!selected ? (
                  <div className="empty-state empty-state-compact">
                    <p className="empty-state-title">Select a ticket</p>
                    <p className="empty-state-body">Choose a ticket to see details and resolution notes.</p>
                  </div>
                ) : (
                  <div className="ticket-detail-card">
                    <div className="ticket-detail-header">
                      <div>
                        <p className="ticket-code">{selected.ticket_code}</p>
                        <h3 className="ticket-detail-title">{selected.title}</h3>
                      </div>
                      <span className={statusTone(selected.status)}>{formatStatus(selected.status)}</span>
                    </div>
                    <dl className="detail-grid">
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
                      <div>
                        <dt>Updated</dt>
                        <dd>{new Date(selected.updated_at).toLocaleString()}</dd>
                      </div>
                    </dl>
                    <div className="detail-section">
                      <h4>Description</h4>
                      <p className="detail-text">{selected.description}</p>
                    </div>
                    {selected.ai_summary ? (
                      <div className="detail-section">
                        <h4>AI summary</h4>
                        <p className="detail-text">{selected.ai_summary}</p>
                      </div>
                    ) : null}
                    <div className="detail-section">
                      <h4>IT resolution note</h4>
                      {selected.resolution_note ? (
                        <p className="detail-text">{selected.resolution_note}</p>
                      ) : (
                        <p className="muted">No resolution note yet.</p>
                      )}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </section>
        </div>
      </main>

      <ManualTicketModal open={showModal} onClose={() => setShowModal(false)} onCreated={handleCreated} />
    </div>
  )
}
