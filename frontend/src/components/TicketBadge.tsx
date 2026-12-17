import type { TicketPriority, TicketStatus } from '../types'

const STATUS_LABELS: Record<TicketStatus, string> = {
  PENDING_APPROVAL: 'Pending Approval',
  APPROVED: 'Approved',
  REJECTED: 'Rejected',
}

export function formatStatus(status: TicketStatus): string {
  return STATUS_LABELS[status] ?? status
}

export function statusTone(status: TicketStatus): string {
  switch (status) {
    case 'PENDING_APPROVAL':
      return 'badge badge-pending'
    case 'APPROVED':
      return 'badge badge-approved'
    case 'REJECTED':
      return 'badge badge-rejected'
    default:
      return 'badge'
  }
}

export function priorityTone(priority: TicketPriority): string {
  switch (priority) {
    case 'high':
      return 'badge badge-priority-high'
    case 'medium':
      return 'badge badge-priority-medium'
    case 'low':
      return 'badge badge-priority-low'
    default:
      return 'badge'
  }
}

export function formatCategory(category: string): string {
  return category.replace(/_/g, ' ')
}
