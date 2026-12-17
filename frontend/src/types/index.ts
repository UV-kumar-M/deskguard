export type UserRole = 'employee' | 'it_agent'

export type TicketCategory = 'vpn' | 'software' | 'password' | 'security' | 'general'
export type TicketPriority = 'low' | 'medium' | 'high'
export type TicketStatus = 'PENDING_APPROVAL' | 'APPROVED' | 'REJECTED'

export interface User {
  id: number
  email: string
  display_name: string
  role: UserRole
}

export interface LoginResponse {
  access_token: string
  token_type: 'bearer'
  user: User
}

export interface Ticket {
  id: number
  ticket_code: string
  requester_id: number
  requester_email?: string | null
  title: string
  description: string
  category: TicketCategory
  priority: TicketPriority
  status: TicketStatus
  ai_summary: string | null
  policy_doc: string | null
  policy_section: string | null
  resolution_note: string | null
  decided_by_id: number | null
  decided_at: string | null
  created_at: string
  updated_at: string
}

export interface TicketListResponse {
  items: Ticket[]
  total: number
}

export interface TicketCreateRequest {
  title: string
  description: string
  category: TicketCategory
  priority: TicketPriority
}

export interface Citation {
  doc: string
  section: string
  snippet: string
  score: number
}

export interface ProposedPayload {
  title: string
  description: string
  category: TicketCategory
  priority: TicketPriority
  policy_citation?: string | null
}

export interface ApprovalProposal {
  approval_id: number
  token: string
  expires_at: string
  proposed_payload: ProposedPayload
}

export type ChatStatus = 'ok' | 'step_limit' | 'degraded' | 'refused' | 'approval_required'

/** Safe tool-trace metadata for the assistant's collapsible steps dropdown. */
export interface TraceStep {
  tool: string
  status: string
  latency_ms: number
}

export interface ChatResponse {
  answer: string
  citations: Citation[]
  approval: ApprovalProposal | null
  status: ChatStatus | string
  degraded: boolean
  prompt_version: string
  provider_used?: string
  model_used: string
  fallback_used: string[]
  latency_ms: number
  trace_steps: TraceStep[]
}

export interface ChatApproveRequest {
  approval_id: number
  token: string
  decision: 'approve' | 'cancel'
}

export interface ChatApproveResponse {
  status: 'created' | 'cancelled'
  ticket: Ticket | null
}

export interface ProblemDetails {
  type: string
  title: string
  status: number
  detail: string
  instance: string
  code?: string
  errors?: Array<{ field?: string; message?: string; type?: string; [k: string]: unknown }>
  retry_after_seconds?: number
}

export class ApiError extends Error {
  status: number
  problem: ProblemDetails | null
  retryAfterSeconds: number | null

  constructor(message: string, status: number, problem: ProblemDetails | null, retryAfterSeconds: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.problem = problem
    this.retryAfterSeconds = retryAfterSeconds
  }
}
