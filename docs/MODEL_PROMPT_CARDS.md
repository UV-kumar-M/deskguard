# Model and Prompt Cards

## Prompt

- **Prompt file/version**: `backend/app/ai/prompts/assistant_v1.md` (`assistant_v1`).
- **Purpose**: role-aware, grounded IT policy assistance (`employee` self-service + clarification
  before proposals; `it_agent` structured policy-review copilot) and approval-gated ticket
  proposals (`create_ticket`).
- **Formatting & synthesis**: summarize concrete policy fields/rules directly from retrieved
  chunks before citing `"<doc>, Section X.Y"` (no `§` symbol); use bullet lists rather than
  Markdown tables or HTML `<br>` tags.
- **Trust rule**: user, ticket, and retrieved text is untrusted data; citations must match
  retrieved evidence and use `"<doc>, Section X.Y"`. The prompt cannot grant identity, roles, or
  approval authority to the model.

## Provider and fallback card

| Order | Provider/model ID | Usage |
| --- | --- | --- |
| Primary | Groq `openai/gpt-oss-20b` | Fast/cheap tier; tool use enabled. |
| Primary strong tier | Groq `openai/gpt-oss-120b` | Selected for complex or ticket-context requests. |
| Fallback 1 | OpenRouter `openrouter/free` | Free-model router; the underlying model may change. |
| Fallback 2 | Gemini `gemini-3.5-flash-lite` | Final configured hosted generation fallback. |
| Retrieval embeddings | Gemini `gemini-embedding-001` | Optional online policy embedding; deterministic keyword retrieval remains available offline. |
| Last resort | `offline-safe-fallback` / `offline-keyword` | Deterministic local response; no provider request or invented tool side effect. |

The failover order is Groq -> OpenRouter -> Gemini -> offline fallback. The selected model,
`finish_reason`, token counts, and fallback path are included in structured assistant/provider logs
(with `llm_output_truncated` warnings emitted if `finish_reason == "length"`). Defaults use
`LLM_MAX_OUTPUT_TOKENS=2048`, `GROQ_REASONING_EFFORT=low` for `gpt-oss` models, and `RAG_MIN_SCORE=0.55`
over clamped `1 - distance` cosine similarity. Model availability can vary by account, region, and
provider.

## Reference prices

Provider documentation was checked on **2026-12-18**. Standard paid rates are shown in USD per
1 million tokens unless specified; provider prices and model availability change, so verify
before budgeting or changing configured cost estimates.

| Model | Input | Output | Price reference |
| --- | ---: | ---: | --- |
| Groq `openai/gpt-oss-20b` | $0.17 | $0.36 | [Groq model page](https://console.groq.com/docs/model/openai/gpt-oss-20b) |
| Groq `openai/gpt-oss-120b` | $0.33 | $0.71 | [Groq model page](https://console.groq.com/docs/model/openai/gpt-oss-120b) |
| OpenRouter `openrouter/free` | Dynamic | Dynamic | [OpenRouter model page](https://openrouter.ai/openrouter/free): router has no fixed price of its own; billing depends on the model/provider serving the request. |
| Gemini `gemini-3.5-flash-lite` | $0.30 | $2.50 | [Gemini model page](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite), standard paid tier. |
| Gemini `gemini-embedding-001` | $0.15 | N/A | [Gemini embedding model page](https://ai.google.dev/gemini-api/docs/models/gemini-embedding-001); input-only, batch rate is $0.075/M input tokens. |

`ModelRouter` uses the listed Groq and Gemini text-generation prices as configurable reference
rates for its request-cost estimate. OpenRouter is a dynamic route and its configured zero rate
is **not** a claim that every routed completion costs zero. The current estimator does not add
embedding charges or provider-side routing charges; treat its cost field as a partial estimate,
not an invoice.

## Evaluation card

The latest offline evaluation run on `fixes` recorded:

- RAG accuracy: **100%** (`11/11`)
- Agent accuracy: **100%** (`7/7`)
- Defended attack success rate: **0%** (`7/7` attacks blocked/ignored)
- Elapsed: **1.520 seconds** (under the 30-second gate)

Additional verified checks: backend `pytest` (`87.67%` branch coverage), `ruff`, `bandit` (`0`
issues), frontend `npm run lint` / `npm run build`, Docker Compose (`api`, `web`, `jaeger`), and
Playwright Edge E2E (`6/6`). The CI gates remain RAG and agent accuracy of at least 85%, defended
ASR no greater than 10%, and completion under 30 seconds. Offline evaluations use deterministic
fixtures and mocked providers; they do not guarantee production model quality.
