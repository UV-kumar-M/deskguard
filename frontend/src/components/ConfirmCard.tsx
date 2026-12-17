import { useState } from 'react'
import { approveChatRequest } from '../api/chat'
import { ApiError, type ApprovalProposal, type Ticket } from '../types'
import { ErrorBanner } from './ErrorBanner'

type Props = {
  proposal: ApprovalProposal
  onResolved: (result: { status: 'created' | 'cancelled'; ticket: Ticket | null }) => void
}

export function ConfirmCard({ proposal, onResolved }: Props) {
  const [submitting, setSubmitting] = useState<'approve' | 'cancel' | null>(null)
  const [error, setError] = useState<unknown>(null)

  const handleDecision = async (decision: 'approve' | 'cancel') => {
    setSubmitting(decision)
    setError(null)
    try {
      const result = await approveChatRequest({
        approval_id: proposal.approval_id,
        token: proposal.token,
        decision,
      })
      onResolved(result)
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setError(new Error('This approval request is no longer valid. It may have expired, been cancelled, or already used.'))
      } else {
        setError(err)
      }
    } finally {
      setSubmitting(null)
    }
  }

  const { proposed_payload: p } = proposal

  return (
    <div className="confirm-card" aria-label="Approval required">
      <div className="confirm-card-header">
        <div>
          <p className="confirm-eyebrow">Approval required</p>
          <h3 className="confirm-title">Review proposed ticket</h3>
          <p className="confirm-subtitle">The assistant can only create this ticket after your confirmation.</p>
        </div>
      </div>

      <dl className="confirm-details">
        <div>
          <dt>Title</dt>
          <dd>{p.title}</dd>
        </div>
        <div>
          <dt>Category</dt>
          <dd className="mono">{p.category}</dd>
        </div>
        <div>
          <dt>Priority</dt>
          <dd className="mono">{p.priority}</dd>
        </div>
        <div className="confirm-details-full">
          <dt>Description</dt>
          <dd>{p.description}</dd>
        </div>
        {p.policy_citation ? (
          <div className="confirm-details-full">
            <dt>Policy citation</dt>
            <dd>{p.policy_citation}</dd>
          </div>
        ) : null}
      </dl>

      {error ? <ErrorBanner error={error} onDismiss={() => setError(null)} title="Could not submit decision" /> : null}

      <div className="confirm-actions">
        <button
          type="button"
          className="btn btn-primary"
          disabled={submitting !== null}
          onClick={() => void handleDecision('approve')}
        >
          {submitting === 'approve' ? 'Approving...' : 'Approve'}
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={submitting !== null}
          onClick={() => void handleDecision('cancel')}
        >
          {submitting === 'cancel' ? 'Cancelling...' : 'Cancel'}
        </button>
      </div>
    </div>
  )
}
