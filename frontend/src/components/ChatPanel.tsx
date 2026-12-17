import { useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { sendChatMessage } from '../api/chat'
import type { ApprovalProposal, Citation, Ticket, TraceStep } from '../types'
import { ConfirmCard } from './ConfirmCard'
import { ErrorBanner } from './ErrorBanner'

type Role = 'employee' | 'it_agent'

type Message = {
  id: string
  role: 'user' | 'assistant'
  text: string
  citations?: Citation[]
  traceSteps?: TraceStep[]
  providerUsed?: string
  modelUsed?: string
  latencyMs?: number
  degraded?: boolean
  status?: string
}

type Props = {
  role: Role
  userId: number
  title?: string
  subtitle?: string
  onTicketCreated?: (ticket: Ticket) => void
}

const STORAGE_PREFIX = 'deskguard_chat_'

function chatStorageKey(userId: number): string {
  return `${STORAGE_PREFIX}${userId}`
}

const MAX_CHARS = 2000
const INLINE_MARKDOWN_RE = /(\*\*[^*]+\*\*|`[^`]+`)/g
const BULLET_RE = /^\s*[-*]\s+(.*)$/

function uid(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

function initialMessages(role: Role): Message[] {
  return [
    {
      id: uid(),
      role: 'assistant',
      text:
        role === 'it_agent'
          ? 'Ask about policy or ticket context. I can help summarize requests and cite the relevant policy sections.'
          : 'Describe your issue or access request. I can answer policy questions and help draft a ticket when confirmation is needed.',
    },
  ]
}

function loadMessages(role: Role, userId: number): Message[] {
  try {
    const raw = sessionStorage.getItem(chatStorageKey(userId))
    if (!raw) return initialMessages(role)
    const parsed = JSON.parse(raw) as unknown
    if (!Array.isArray(parsed)) return initialMessages(role)
    const messages = parsed.filter((m): m is Message => {
      if (!m || typeof m !== 'object') return false
      const r = m as Record<string, unknown>
      return (r.role === 'user' || r.role === 'assistant') && typeof r.text === 'string' && typeof r.id === 'string'
    })
    // Respect an explicit cleared state (empty array).
    return messages
  } catch {
    return initialMessages(role)
  }
}

function sectionLabel(section: string): string {
  const clean = section.replace(/§\s*/g, '').trim()
  return clean.toLowerCase().startsWith('section ') ? clean : `Section ${clean}`
}

/** Render inline **bold** and `code` as React nodes (no raw HTML injection). */
function renderInline(text: string, keyPrefix: string): ReactNode[] {
  return text.split(INLINE_MARKDOWN_RE).map((part, idx) => {
    const key = `${keyPrefix}-${idx}`
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={key}>{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return <code key={key}>{part.slice(1, -1)}</code>
    }
    return part
  })
}

/** Tiny safe Markdown renderer: bold, inline code, bullet lists, line breaks. */
function MarkdownText({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let bullets: string[] = []
  let key = 0

  const flushBullets = () => {
    if (bullets.length === 0) return
    const items = bullets.map((item, idx) => (
      <li key={`bullet-${key}-${idx}`}>{renderInline(item, `bullet-${key}-${idx}`)}</li>
    ))
    blocks.push(
      <ul className="markdown-list" key={`list-${key++}`}>
        {items}
      </ul>,
    )
    bullets = []
  }

  for (const line of text.split('\n')) {
    const bullet = BULLET_RE.exec(line)
    if (bullet) {
      bullets.push(bullet[1] ?? '')
      continue
    }
    flushBullets()
    if (line.trim().length === 0) continue
    blocks.push(<p key={`line-${key++}`}>{renderInline(line, `line-${key}`)}</p>)
  }
  flushBullets()

  if (blocks.length === 0) return null
  return <div className="markdown-body">{blocks}</div>
}

function StepsSources({
  citations,
  traceSteps,
  providerUsed,
  modelUsed,
  latencyMs,
}: {
  citations: Citation[]
  traceSteps: TraceStep[]
  providerUsed?: string
  modelUsed?: string
  latencyMs?: number
}) {
  const tools = [...new Set(traceSteps.map((step) => step.tool))]
  const hasContent =
    tools.length > 0 || citations.length > 0 || Boolean(providerUsed) || latencyMs !== undefined
  if (!hasContent) return null

  return (
    <details className="steps-details">
      <summary>
        <span className="steps-chevron" aria-hidden="true">
          ›
        </span>
        Show steps &amp; sources
      </summary>
      <div className="steps-content">
        {tools.length > 0 ? (
          <div className="steps-row">
            <span className="steps-label">Tools</span>
            <div className="steps-tools">
              {tools.map((tool) => (
                <span key={tool} className="step-chip">
                  {tool}
                </span>
              ))}
            </div>
          </div>
        ) : null}
        {citations.length > 0 ? (
          <div className="steps-row">
            <span className="steps-label">Sources</span>
            <div className="citation-list">
              {citations.map((cit, idx) => {
                const label = sectionLabel(cit.section)
                return (
                  <span
                    key={`${cit.doc}-${cit.section}-${idx}`}
                    className="citation-chip"
                    title={`${cit.doc} ${label}`}
                  >
                    <span className="citation-doc">{cit.doc.replace(/\.md$/i, '')}</span>
                    <span className="citation-section">{label}</span>
                  </span>
                )
              })}
            </div>
          </div>
        ) : null}
        <div className="steps-row steps-meta-row">
          <span className="steps-badge">
            {providerUsed || 'offline'}
            {modelUsed ? ` · ${modelUsed}` : ''}
          </span>
          {latencyMs !== undefined ? (
            <span className="muted small">{Math.round(latencyMs)} ms</span>
          ) : null}
        </div>
      </div>
    </details>
  )
}

export function ChatPanel({ role, userId, title = 'Assistant', subtitle, onTicketCreated }: Props) {
  const storageKey = useMemo(() => chatStorageKey(userId), [userId])
  const [messages, setMessages] = useState<Message[]>(() => loadMessages(role, userId))
  const [input, setInput] = useState('')
  const [pending, setPending] = useState(false)
  const [streamingId, setStreamingId] = useState<string | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [activeApproval, setActiveApproval] = useState<ApprovalProposal | null>(null)
  const [lastDegraded, setLastDegraded] = useState(false)
  const listRef = useRef<HTMLDivElement | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const skipPersistRef = useRef(false)

  useEffect(() => {
    // Do not persist transient loading/streaming flags.
    if (skipPersistRef.current) {
      skipPersistRef.current = false
      sessionStorage.removeItem(storageKey)
      return
    }
    sessionStorage.setItem(storageKey, JSON.stringify(messages))
  }, [messages, storageKey])

  useEffect(() => {
    setMessages(loadMessages(role, userId))
    setActiveApproval(null)
    setError(null)
    setPending(false)
    setStreamingId(null)
  }, [role, userId])

  const remaining = MAX_CHARS - input.length
  const canSend = input.trim().length > 0 && input.length <= MAX_CHARS && !pending

  const helperText = useMemo(() => {
    if (role === 'it_agent') return 'Use for policy lookups and ticket context. Actions remain role-scoped.'
    return 'Ticket creation always requires your confirmation.'
  }, [role])

  const scrollToBottom = () => {
    requestAnimationFrame(() => {
      listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' })
    })
  }

  const handleClearChat = () => {
    abortRef.current?.abort()
    abortRef.current = null
    setPending(false)
    setStreamingId(null)
    setError(null)
    setActiveApproval(null)
    setInput('')
    setLastDegraded(false)
    skipPersistRef.current = true
    sessionStorage.removeItem(storageKey)
    setMessages(initialMessages(role))
  }

  const handleSend = async () => {
    const message = input.trim()
    if (!message || pending) return
    if (message.length > MAX_CHARS) return

    const controller = new AbortController()
    abortRef.current = controller
    setError(null)
    setPending(true)
    setInput('')

    const userMsg: Message = { id: uid(), role: 'user', text: message }
    const assistantId = uid()
    setMessages((prev) => [...prev, userMsg, { id: assistantId, role: 'assistant', text: '' }])
    setStreamingId(assistantId)
    scrollToBottom()

    const history = messages.slice(-6).map((m) => ({ role: m.role, content: m.text }))

    let streamedText = ''
    try {
      const response = await sendChatMessage(
        { message, stream: true, non_streaming_fallback: true, history, signal: controller.signal },
        {
          onStep: (step) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, traceSteps: [...(m.traceSteps ?? []), step] } : m,
              ),
            )
          },
          onToken: (text) => {
            streamedText += text
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, text: streamedText } : m)),
            )
            scrollToBottom()
          },
          onMetadata: (meta) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      // Keep progressively streamed text; fall back to final answer when no tokens arrived.
                      text: streamedText || meta.answer || m.text,
                      citations: meta.citations ?? [],
                      traceSteps: meta.trace_steps?.length ? meta.trace_steps : m.traceSteps,
                      providerUsed: meta.provider_used ?? 'offline',
                      modelUsed: meta.model_used,
                      latencyMs: meta.latency_ms,
                      degraded: meta.degraded,
                      status: meta.status,
                    }
                  : m,
              ),
            )
            setLastDegraded(Boolean(meta.degraded))
            if (meta.approval) setActiveApproval(meta.approval)
            scrollToBottom()
          },
        },
      )

      // Ensure final state is consistent (esp. non-streaming fallback path).
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? {
                ...m,
                text: response.answer || m.text || 'No response received.',
                citations: response.citations ?? [],
                traceSteps: response.trace_steps?.length ? response.trace_steps : m.traceSteps,
                providerUsed: response.provider_used ?? 'offline',
                modelUsed: response.model_used,
                latencyMs: response.latency_ms,
                degraded: response.degraded,
                status: response.status,
              }
            : m,
        ),
      )
      setLastDegraded(Boolean(response.degraded))
      if (response.approval) setActiveApproval(response.approval)
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        // Cleared by user; keep messages as-is.
      } else {
        setError(err)
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? { ...m, text: m.text || 'I could not complete that request. Please try again.', degraded: true }
              : m,
          ),
        )
        setLastDegraded(true)
      }
    } finally {
      if (abortRef.current === controller) abortRef.current = null
      setStreamingId(null)
      setPending(false)
      scrollToBottom()
    }
  }

  const onApprovalResolved = (result: { status: 'created' | 'cancelled'; ticket: Ticket | null }) => {
    setActiveApproval(null)
    if (result.status === 'created' && result.ticket) {
      const createdTicket = result.ticket
      setMessages((prev) => [
        ...prev,
        {
          id: uid(),
          role: 'assistant',
          text: `Ticket ${createdTicket.ticket_code} was created and is pending IT review.`,
        },
      ])
      onTicketCreated?.(createdTicket)
    } else {
      setMessages((prev) => [
        ...prev,
        { id: uid(), role: 'assistant', text: 'Request cancelled. No ticket was created.' },
      ])
    }
    scrollToBottom()
  }

  return (
    <section className="panel chat-panel" aria-label={title}>
      <div className="panel-header panel-header-row">
        <div>
          <p className="panel-eyebrow">Workspace assistant</p>
          <h2 className="panel-title">{title}</h2>
          {subtitle ? <p className="panel-subtitle">{subtitle}</p> : <p className="panel-subtitle">{helperText}</p>}
        </div>
        <button
          type="button"
          className="btn btn-ghost btn-small"
          onClick={handleClearChat}
          disabled={messages.length === 0}
          aria-label="Clear chat"
          title="Clear chat history"
        >
          Clear chat
        </button>
      </div>

      {lastDegraded && (
        <div className="degraded-banner" role="status" aria-live="polite">
          <strong>Degraded mode.</strong> The assistant is using a safe fallback. Answers may be limited and no side effects were taken automatically.
        </div>
      )}

      {error ? <ErrorBanner error={error} onDismiss={() => setError(null)} title="Assistant error" /> : null}

      <div className="chat-messages" ref={listRef} aria-live="polite">
        {messages.map((m) => (
          <div key={m.id} className={`chat-message chat-message-${m.role}`}>
            <div className="chat-message-meta">
              <span className="chat-message-author">{m.role === 'user' ? 'You' : 'DeskGuard Assistant'}</span>
              {m.degraded ? <span className="badge badge-neutral">Degraded</span> : null}
            </div>
            <div className="chat-message-body">
              {m.text ? <MarkdownText text={m.text} /> : null}
              {streamingId === m.id ? (
                <p className="chat-thinking" role="status">
                  <span className="thinking-dot" aria-hidden="true" />
                  Thinking...
                </p>
              ) : null}
            </div>
            {m.role === 'assistant' ? (
              <StepsSources
                citations={m.citations ?? []}
                traceSteps={m.traceSteps ?? []}
                providerUsed={m.providerUsed}
                modelUsed={m.modelUsed}
                latencyMs={m.latencyMs}
              />
            ) : null}
          </div>
        ))}
      </div>

      {activeApproval ? <ConfirmCard proposal={activeApproval} onResolved={onApprovalResolved} /> : null}

      <div className="chat-composer">
        <label className="field-label" htmlFor={`chat-input-${role}`}>
          Message
        </label>
        <textarea
          id={`chat-input-${role}`}
          className="input chat-input"
          rows={4}
          maxLength={MAX_CHARS}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={role === 'it_agent' ? 'Ask about a policy or ticket...' : 'Describe the issue or request...'}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
              e.preventDefault()
              void handleSend()
            }
          }}
          disabled={pending}
        />
        <div className="chat-composer-footer">
          <span className={`char-counter ${remaining < 0 ? 'char-counter-over' : ''}`} aria-live="polite">
            {input.length}/{MAX_CHARS}
          </span>
          <div className="chat-composer-actions">
            <span className="muted small">Ctrl+Enter to send</span>
            <button type="button" className="btn btn-primary" onClick={() => void handleSend()} disabled={!canSend}>
              {pending ? 'Sending...' : 'Send'}
            </button>
          </div>
        </div>
      </div>
    </section>
  )
}
