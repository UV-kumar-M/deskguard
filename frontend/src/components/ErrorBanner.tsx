import { problemToMessage } from '../api/client'

type Props = {
  error: unknown
  onDismiss?: () => void
  title?: string
}

export function ErrorBanner({ error, onDismiss, title = 'Something went wrong' }: Props) {
  if (!error) return null
  const message = problemToMessage(error)
  return (
    <div className="error-banner" role="alert" aria-live="polite">
      <div className="error-banner-body">
        <p className="error-banner-title">{title}</p>
        <p className="error-banner-message">{message}</p>
      </div>
      {onDismiss && (
        <button type="button" className="btn btn-ghost btn-small" onClick={onDismiss} aria-label="Dismiss error">
          Dismiss
        </button>
      )}
    </div>
  )
}
