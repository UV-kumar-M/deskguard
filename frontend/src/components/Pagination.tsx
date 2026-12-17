type Props = {
  page: number
  pageCount: number
  onPageChange: (page: number) => void
}

/** Compact client-side pagination pinned to the bottom of a ticket list. */
export function Pagination({ page, pageCount, onPageChange }: Props) {
  return (
    <div className="pagination" aria-label="Ticket pages">
      <button
        type="button"
        className="btn btn-ghost btn-small"
        disabled={page <= 1}
        onClick={() => onPageChange(page - 1)}
      >
        Previous
      </button>
      <span className="pagination-status" aria-live="polite">
        Page {page} of {pageCount}
      </span>
      <button
        type="button"
        className="btn btn-ghost btn-small"
        disabled={page >= pageCount}
        onClick={() => onPageChange(page + 1)}
      >
        Next
      </button>
    </div>
  )
}
