import { getToken } from './client'
import {
  ApiError,
  type ChatApproveRequest,
  type ChatApproveResponse,
  type ChatResponse,
  type ProblemDetails,
  type TraceStep,
} from '../types'

export interface ChatHistoryTurn {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatRequest {
  message: string
  stream?: boolean
  non_streaming_fallback?: boolean
  history?: ChatHistoryTurn[]
  signal?: AbortSignal
}

function parseRetryAfter(value: string | null): number | null {
  if (!value) return null
  const seconds = Number(value)
  if (Number.isFinite(seconds) && seconds >= 0) return seconds
  return null
}

async function parseProblem(response: Response): Promise<ProblemDetails | null> {
  const contentType = response.headers.get('content-type') ?? ''
  if (!contentType.includes('json')) return null
  try {
    return (await response.json()) as ProblemDetails
  } catch {
    return null
  }
}

function throwForBadResponse(response: Response, problem: ProblemDetails | null): never {
  const retryAfterSeconds = problem?.retry_after_seconds ?? parseRetryAfter(response.headers.get('Retry-After'))
  if (response.status === 401) {
    localStorage.removeItem('deskguard_access_token')
    if (window.location.pathname !== '/login') window.location.assign('/login')
  }
  const message = problem?.detail || problem?.title || `Request failed (${response.status})`
  throw new ApiError(message, response.status, problem, retryAfterSeconds)
}

type StreamHandlers = {
  onToken?: (text: string) => void
  onStep?: (step: TraceStep) => void
  onMetadata?: (response: ChatResponse) => void
}

async function readSse(response: Response, handlers: StreamHandlers): Promise<ChatResponse | null> {
  if (!response.body) return null
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let eventName = 'message'
  let dataLines: string[] = []
  let finalResponse: ChatResponse | null = null

  const dispatch = () => {
    if (dataLines.length === 0) return
    const data = dataLines.join('\n')
    if (eventName === 'step') {
      try {
        const parsed = JSON.parse(data) as TraceStep
        if (parsed && typeof parsed.tool === 'string') handlers.onStep?.(parsed)
      } catch {
        // ignore malformed step chunk
      }
    } else if (eventName === 'token') {
      try {
        const parsed = JSON.parse(data) as { text?: string }
        if (parsed.text) handlers.onToken?.(parsed.text)
      } catch {
        // ignore malformed token chunk
      }
    } else if (eventName === 'metadata') {
      try {
        const parsed = JSON.parse(data) as ChatResponse
        // Metadata carries citations/trace; final answer arrives via tokens + done.
        handlers.onMetadata?.(parsed)
      } catch {
        // ignore malformed metadata
      }
    } else if (eventName === 'done' || eventName === 'message') {
      try {
        const parsed = JSON.parse(data) as ChatResponse
        finalResponse = parsed
        handlers.onMetadata?.(parsed)
      } catch {
        // ignore malformed metadata
      }
    }
    eventName = 'message'
    dataLines = []
  }

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split(/\r?\n/)
    buffer = lines.pop() ?? ''
    for (const line of lines) {
      if (line === '') {
        dispatch()
        continue
      }
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim()
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart())
      }
    }
  }
  if (buffer.length > 0) {
    // flush any trailing line
    const line = buffer
    if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart())
  }
  dispatch()
  return finalResponse
}

export async function sendChatMessage(
  request: ChatRequest,
  handlers: StreamHandlers = {},
): Promise<ChatResponse> {
  const token = getToken()
  const headers = new Headers({ 'Content-Type': 'application/json' })
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const { signal, ...payload } = request

  // Try streaming first.
  try {
    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: { ...Object.fromEntries(headers), Accept: 'text/event-stream' },
      cache: 'no-store',
      signal,
      body: JSON.stringify({ ...payload, stream: true, non_streaming_fallback: true }),
    })

    const contentType = response.headers.get('content-type') ?? ''
    if (!response.ok) {
      const problem = await parseProblem(response)
      throwForBadResponse(response, problem)
    }

    if (contentType.includes('text/event-stream')) {
      const streamed = await readSse(response, handlers)
      if (streamed) return streamed
      // fall through to non-streaming fallback
    } else if (contentType.includes('application/json')) {
      const json = (await response.json()) as ChatResponse
      handlers.onMetadata?.(json)
      return json
    }
  } catch (err) {
    // If it was an explicit API error (401/403/409/422/429 etc), surface it.
    if (err instanceof ApiError) throw err
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    // Network/SSE parsing issue: fall back to non-streaming JSON.
  }

  const fallbackHeaders = new Headers({ 'Content-Type': 'application/json' })
  if (token) fallbackHeaders.set('Authorization', `Bearer ${token}`)
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: fallbackHeaders,
    cache: 'no-store',
    signal,
    body: JSON.stringify({ ...payload, stream: false, non_streaming_fallback: true }),
  })
  const contentType = response.headers.get('content-type') ?? ''
  if (!response.ok) {
    const problem = contentType.includes('json') ? ((await response.json()) as ProblemDetails) : null
    throwForBadResponse(response, problem)
  }
  const json = (await response.json()) as ChatResponse
  handlers.onMetadata?.(json)
  return json
}

export async function approveChatRequest(payload: ChatApproveRequest): Promise<ChatApproveResponse> {
  const token = getToken()
  const headers = new Headers({ 'Content-Type': 'application/json' })
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch('/api/chat/approve', {
    method: 'POST',
    headers,
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    const problem = await parseProblem(response)
    throwForBadResponse(response, problem)
  }
  return (await response.json()) as ChatApproveResponse
}
