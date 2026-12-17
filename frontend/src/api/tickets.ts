import { apiRequest } from './client'
import type { Ticket, TicketCreateRequest, TicketListResponse } from '../types'

export interface TicketFilters {
  status?: string
  q?: string
}

export function listTickets(filters: TicketFilters = {}): Promise<TicketListResponse> {
  const params = new URLSearchParams()
  if (filters.status && filters.status !== 'ALL') params.set('status', filters.status)
  if (filters.q && filters.q.trim()) params.set('q', filters.q.trim())
  const qs = params.toString()
  return apiRequest<TicketListResponse>(`/api/tickets${qs ? `?${qs}` : ''}`)
}

export function getTicket(ticketCode: string): Promise<Ticket> {
  return apiRequest<Ticket>(`/api/tickets/${encodeURIComponent(ticketCode)}`)
}

export function createTicket(payload: TicketCreateRequest): Promise<Ticket> {
  return apiRequest<Ticket>('/api/tickets', { method: 'POST', body: payload })
}

export function decideTicket(
  ticketCode: string,
  payload: { decision: 'APPROVED' | 'REJECTED'; resolution_note: string },
): Promise<Ticket> {
  return apiRequest<Ticket>(`/api/admin/tickets/${encodeURIComponent(ticketCode)}/decision`, {
    method: 'POST',
    body: payload,
  })
}
